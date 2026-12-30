"""
The making of a story on the server (docs/stories.md, "How it is made").

One task per story does whatever is still to do, one step after the other, and ends when there is
nothing left: cut the chat into scenes, write the notes, write every scene that is `todo`, make the
voices of the scenes that want them. It reads the story anew before every step. So everything else
only changes the story and calls start(): an edit, a rewrite, a retry and going on after a restart
of the server are all the same.

What a model wrote is only kept if the scene is still the one it was asked for: whatever the user
changes meanwhile stays.

The task lives in this process. A story that is `running` without one was interrupted, and goes on
with another start().
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Iterable, Optional

from backend.catalog.resolver import resolve_model
from backend.database import db
from backend.llm import complete
from backend.llm.agent_loop import IncompleteAnswer
from backend.llm.common import STOP_REFUSAL
from backend.security.errors import answer_error
from backend.services import answer_runs
from backend.services.conversation_history import estimate_tokens
from backend.services.speech.providers import SpeechError
from backend.services.story import prompts, voices
from backend.services.story.transcript import Transcript, bounds

log = logging.getLogger(__name__)

# How many scenes get their voices at once
VOICES_AT_ONCE = 2
# After so many refused parts it stops: a service can count refusals against the account
MAX_REFUSED = 3
# Every other part would fail as well
HOPELESS = ("key", "quota", "voice", "unavailable")
# What a request leaves free in the model's context window, for its answer
ANSWER_TOKENS = 12000
# How much of an answer that was no script the app shows
DETAIL_CHARS = 800


class Stopped(Exception):
    """The story can't go on: a code the app translates, and what there is to know about it."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


@dataclass(eq=False)
class StoryRun:
    conversation_id: str
    user: dict
    task: Optional[asyncio.Task] = None
    step: Optional[str] = None  # cut, notes, write, voices
    busy: set[int] = field(default_factory=set)  # The scenes it works on
    refused: int = 0
    tried: set[str] = field(default_factory=set)  # Parts that failed in this run


_runs: dict[str, StoryRun] = {}


def current(conversation_id: str) -> Optional[StoryRun]:
    """The task that makes the story, if there is one."""
    return _runs.get(conversation_id)


# =========================================================================
# Starting and stopping
# =========================================================================


def start(conversation_id: str, user: dict) -> None:
    """Do what is still to do. A task that is at it already sees what was added."""
    db.update_story(conversation_id, running=True, error=None, error_detail=None)
    if conversation_id in _runs:
        return
    run = StoryRun(conversation_id, user)
    _runs[conversation_id] = run
    run.task = asyncio.create_task(_drive(run), name=f"story-{conversation_id}")
    answer_runs.wait_at_shutdown(run.task)


def go_on(conversation_id: str, user: dict) -> None:
    """Again after it stopped or something failed."""
    for scene in db.get_story_scenes(conversation_id):
        if scene["error"]:
            db.update_story_scene(
                conversation_id, scene["id"], error=None, error_detail=None
            )
    start(conversation_id, user)


def stop(conversation_id: str) -> None:
    """Stop the task. What is ready stays, and nothing more is made until another start."""
    run = _runs.pop(conversation_id, None)
    if run and run.task:
        run.task.cancel()
    for scene in db.get_story_scenes(conversation_id):
        if scene["voice"]:
            db.update_story_scene(conversation_id, scene["id"], voice=False)
    db.update_story(conversation_id, running=False, voices_too=False)


async def forget(conversation_id: str) -> None:
    """Delete the story with everything that belongs to it."""
    builder = db.get_story_builder(conversation_id)
    if builder:
        await answer_runs.stop_conversation(builder["id"])
    run = _runs.pop(conversation_id, None)
    if run and run.task:
        run.task.cancel()
    db.delete_story(conversation_id)
    voices.delete_files(conversation_id)


async def _drive(run: StoryRun) -> None:
    conversation_id, stopped = run.conversation_id, None
    try:
        while not answer_runs.server_closing() and await _next_step(run):
            pass
        if answer_runs.server_closing():
            return  # Left as running: it was interrupted
    except asyncio.CancelledError:
        raise  # Stopped, deleted, or the server shuts down
    except Stopped as e:
        log.warning(f"The story of {conversation_id} stopped ({e.code}): {e}")
        stopped = e
    except Exception as e:
        log.error(f"The story of {conversation_id} failed: {e}", exc_info=True)
        stopped = Stopped("failed", answer_error(e, run.user))
    finally:
        # Nothing awaits between the last look at the story and this, so no start() is missed
        if _runs.get(conversation_id) is run:
            del _runs[conversation_id]
    db.update_story(
        conversation_id,
        running=False,
        error=stopped.code if stopped else None,
        error_detail=(stopped.detail[:DETAIL_CHARS] or None) if stopped else None,
        extend=False,  # Else a refusal of the new messages would keep everything else from going on
    )


async def _next_step(run: StoryRun) -> bool:
    """Do the next thing that is missing; False if nothing is."""
    story = db.get_story(run.conversation_id)
    if story is None:
        return False
    scenes = db.get_story_scenes(run.conversation_id)
    if story["cut_until"] is None or story["extend"]:
        run.step = "cut"
        await _cut(run, story, scenes)
        return True
    if story["notes"] is None:
        run.step = "notes"
        await _write_notes(run, story, scenes)
        return True
    for index, scene in enumerate(scenes):
        if scene["todo"] and not scene["error"]:
            run.step = "write"
            run.busy = {scene["id"]}
            try:
                await _write(run, story, scenes, index)
            finally:
                run.busy = set()
            return True
    if story["voices_too"]:
        if not any(scene["error"] for scene in scenes):
            want_voices(run.conversation_id)
        db.update_story(run.conversation_id, voices_too=False)
        return True
    if any(scene["voice"] and missing_parts(run, scene) for scene in scenes):
        run.step = "voices"
        await _make_voices(run, story)
        return True
    return False


# =========================================================================
# The models
# =========================================================================


async def _ask(run: StoryRun, story: dict, transcript: Transcript, request: str) -> str:
    """Ask the story's model something about the chat."""
    config = resolve_model(
        run.user, story["model_id"], db.get_conversation_by_id(run.conversation_id)
    )
    player = player_name(story)
    system = prompts.SYSTEM.format(player=player)
    content = f"{transcript.text(player)}\n\n=====\n\n{request}"
    size = estimate_tokens(system) + estimate_tokens(content) + ANSWER_TOKENS
    if config.context_window and size > config.context_window:
        raise Stopped("too_long")
    try:
        answer, usage = await complete(
            config,
            [{"role": "user", "content": content}],
            system_prompt=system,
            require_complete=True,
        )
    except IncompleteAnswer as e:
        raise Stopped("refused" if e.stop_reason == STOP_REFUSAL else "cut_off") from e
    log.info(
        f"Story of {run.conversation_id}, {run.step}: {config.model_id}, "
        f"{usage.input_tokens} tokens in ({usage.cached_input_tokens} cached), {usage.output_tokens} out"
    )
    return answer.strip()


def player_name(story: dict) -> str:
    own = voices.settings(story["conversation_id"], story["player"])
    return own["user"]["name"] or prompts.PLAYER


async def _cut(run: StoryRun, story: dict, scenes: list[dict]) -> None:
    """Cut the chat into scenes, or only what is new since then."""
    conversation_id = run.conversation_id
    transcript = Transcript.load(conversation_id)
    until = transcript.last_id
    if not transcript.messages:
        raise Stopped("nothing")
    if not (story["extend"] and scenes):
        answer = await _ask(run, story, transcript, prompts.CUT)
        cut = prompts.read_cut(answer, transcript)
        if not cut.scenes:
            if cut.title:
                raise Stopped("nothing")
            raise Stopped("refused", answer)
        db.set_story_scenes(
            conversation_id,
            [scene.columns() for scene in cut.scenes],
            title=story["title"] or cut.title,
            player=cut.player,
            cut_until=until,
            extend=False,
        )
        return

    last_end = bounds(scenes[-1])[1]
    new = next((p for p in transcript.paragraphs if p.place > last_end), None)
    cut = None
    if new:
        request = prompts.EXTEND.format(
            scenes=prompts.scene_list(scenes, transcript), new=new.ref
        )
        answer = await _ask(run, story, transcript, request)
        cut = prompts.read_cut(answer, transcript)
        if not cut.scenes and len(answer) > 60:  # Not just "none"
            raise Stopped("refused", answer)
    rows = [{"id": scene["id"]} for scene in scenes]
    for scene in cut.scenes if cut else []:
        if scene.first > last_end:
            rows.append(scene.columns())
        elif scene.last > last_end:  # The last scene goes on
            rows[len(scenes) - 1].update(
                last_message=scene.last[0],
                last_paragraph=scene.last[1],
                happens=scene.happens,
                todo=True,
                error=None,
            )
    notes = story["notes"]
    if notes and rows != [{"id": scene["id"]} for scene in scenes]:
        by_id = {scene["id"]: scene for scene in scenes}
        merged = [{**by_id.get(row.get("id"), {}), **row} for row in rows]
        answer = await _ask(
            run,
            story,
            transcript,
            prompts.NOTES_EXTEND.format(
                scenes=prompts.scene_list(merged, transcript), notes=notes
            ),
        )
        # The user may have changed them meanwhile, and a refusal is shorter than the notes were
        kept = (db.get_story(conversation_id) or {}).get("notes")
        notes = answer if kept == notes and len(answer) > 0.7 * len(notes) else kept
    there = {scene["id"] for scene in db.get_story_scenes(conversation_id)}
    db.set_story_scenes(
        conversation_id,
        [row for row in rows if "id" not in row or row["id"] in there],
        notes=notes,
        cut_until=until,
        extend=False,
    )


async def _write_notes(run: StoryRun, story: dict, scenes: list[dict]) -> None:
    transcript = Transcript.load(run.conversation_id)
    request = prompts.NOTES.format(scenes=prompts.scene_list(scenes, transcript))
    answer = await _ask(run, story, transcript, request)
    if sum(":" in line for line in answer.splitlines()) < 3:
        raise Stopped("refused", answer)
    db.update_story(run.conversation_id, notes=answer.replace("**", ""))


async def _write(run: StoryRun, story: dict, scenes: list[dict], index: int) -> None:
    """Write a scene, or write it anew."""
    conversation_id, scene = run.conversation_id, scenes[index]
    transcript = Transcript.load(conversation_id)
    source = "\n\n".join(p.text for p in transcript.between(*bounds(scene)))
    # Only if nobody changed the scene meanwhile
    expected = {
        column: scene[column]
        for column in (
            "first_message",
            "first_paragraph",
            "last_message",
            "last_paragraph",
            "script",
            "instruction",
            "todo",
        )
    }

    def failed(code: str, detail: str = "") -> None:
        db.update_story_scene(
            conversation_id,
            scene["id"],
            expected,
            error=code,
            error_detail=detail[:DETAIL_CHARS] or None,
        )

    if not source:
        return failed("gone")
    cast = voices.cast(voices.settings(conversation_id, story["player"]))
    request = prompts.write_request(
        scene=scene,
        number=index + 1,
        count=len(scenes),
        transcript=transcript,
        style=story["style"],
        notes=story["notes"],
        player=player_name(story),
        cast=cast,
        before=scenes[index - 1]["script"] if index else None,
    )
    try:
        answer = await _ask(run, story, transcript, request)
    except Stopped as e:
        if e.code == "too_long":
            raise
        return failed(e.code, e.detail)
    answer = "\n".join(
        line for line in answer.splitlines() if not line.strip().startswith("```")
    ).strip()
    if not prompts.is_a_script(answer, source, cast):
        return failed("refused", answer)
    parts = await _parts(conversation_id, {**scene, "script": answer}, story["player"])
    db.update_story_scene(
        conversation_id,
        scene["id"],
        expected,
        script=answer,
        parts=parts,
        earlier=_earlier(scene),
        source_hash=transcript.fingerprint(*bounds(scene)),
        todo=False,
        instruction=None,
        error=None,
        error_detail=None,
        voice=False,
    )
    _tidy_files(conversation_id)


def _earlier(scene: dict) -> Optional[dict]:
    """What Undo goes back to."""
    if not scene["script"]:
        return scene["earlier"]
    return {"script": scene["script"], "parts": scene["parts"]}


# =========================================================================
# The voices
# =========================================================================


async def _parts(
    conversation_id: str, scene: dict, player: Optional[str]
) -> Optional[list[dict]]:
    """The parts of a scene's script for the voices; None while there is no voice service."""
    try:
        planned = await voices.plan_scene(conversation_id, scene, player)
    except SpeechError as e:
        log.info(f"No parts for the story of {conversation_id}: {e}")
        return None
    return [part for part, _ in planned]


def _tidy_files(conversation_id: str) -> None:
    """Delete the audio nothing needs any more, also not to go back."""
    kept = set()
    for scene in db.get_story_scenes(conversation_id):
        for parts in (scene["parts"], (scene["earlier"] or {}).get("parts")):
            kept |= {part["key"] for part in parts or []}
    voices.delete_files(conversation_id, kept)


def want_voices(
    conversation_id: str, scene_ids: Optional[Iterable[int]] = None
) -> None:
    """Have the voices of these scenes made with the next start(), or of all that are written."""
    wanted = None if scene_ids is None else set(scene_ids)
    for scene in db.get_story_scenes(conversation_id):
        if scene["script"] and (wanted is None or scene["id"] in wanted):
            db.update_story_scene(conversation_id, scene["id"], voice=True)


def missing_parts(run: StoryRun, scene: dict) -> list[dict]:
    """The parts of a scene that are still to be made in this run."""
    if scene["todo"] or not scene["script"]:
        return []
    if scene["parts"] is None:
        return [{"key": None}]  # Not known yet
    return [
        part
        for part in scene["parts"]
        if part["status"] in ("none", "failed") and part["key"] not in run.tried
    ]


async def _make_voices(run: StoryRun, story: dict) -> None:
    """The missing voices, scene after scene and a few scenes at once."""
    waiting = [
        scene["id"]
        for scene in db.get_story_scenes(run.conversation_id)
        if scene["voice"] and missing_parts(run, scene)
    ]

    async def work() -> None:
        while waiting:
            scene_id = waiting.pop(0)
            run.busy.add(scene_id)
            try:
                await _voice_scene(run, story, scene_id)
            finally:
                run.busy.discard(scene_id)

    workers = [asyncio.create_task(work()) for _ in range(VOICES_AT_ONCE)]
    try:
        await asyncio.gather(*workers)
    finally:
        for worker in workers:
            worker.cancel()
        run.busy.clear()


def _scene(conversation_id: str, scene_id: int) -> Optional[dict]:
    scenes = db.get_story_scenes(conversation_id)
    return next((scene for scene in scenes if scene["id"] == scene_id), None)


async def _voice_scene(run: StoryRun, story: dict, scene_id: int) -> None:
    conversation_id = run.conversation_id
    scene = _scene(conversation_id, scene_id)
    if scene is None or not scene["script"] or scene["todo"]:
        return
    script = scene["script"]
    try:
        provider, _ = voices.provider_of(
            voices.settings(conversation_id, story["player"])
        )
        # The agent's voices may have changed since the script was written
        planned = await voices.plan_scene(conversation_id, scene, story["player"])
    except SpeechError as e:
        raise Stopped(e.code, str(e)) from e
    parts = [part for part, _ in planned]
    if not db.update_story_scene(
        conversation_id, scene_id, {"script": script}, parts=parts
    ):
        return
    earlier: dict[str, list[str]] = {}
    for part, lines in planned:
        if part["status"] not in ("none", "failed") or part["key"] in run.tried:
            continue
        made = await voices.make_part(conversation_id, part, lines, provider, earlier)
        # The script may be another one by now: the part counts where it is still in it
        scene = _scene(conversation_id, scene_id)
        if scene is None:
            return
        if made["status"] != "ready":
            run.tried.add(part["key"])
        db.update_story_scene(
            conversation_id,
            scene_id,
            parts=[
                {**made, "first": old["first"], "last": old["last"]}
                if old["key"] == part["key"]
                else old
                for old in scene["parts"] or []
            ],
        )
        if made["error"] in HOPELESS:
            raise Stopped(made["error"])
        if made["error"] == "refused":
            run.refused += 1
            if run.refused >= MAX_REFUSED:
                raise Stopped("refused_often")
        if scene["script"] != script or not scene["voice"]:
            return


# =========================================================================
# What the user and the builder change
# =========================================================================


async def edit_script(conversation_id: str, scene_id: int, script: str) -> bool:
    """A script written by hand, in place of what the scene had. False if the scene is gone."""
    scene, story = _scene(conversation_id, scene_id), db.get_story(conversation_id)
    if scene is None or story is None:
        return False
    script = script.strip()
    if script == (scene["script"] or "").strip():
        return True
    parts = await _parts(conversation_id, {**scene, "script": script}, story["player"])
    transcript = Transcript.load(conversation_id)
    done = db.update_story_scene(
        conversation_id,
        scene_id,
        script=script,
        parts=parts,
        earlier=_earlier(scene),
        source_hash=scene["source_hash"] or transcript.fingerprint(*bounds(scene)),
        todo=False,
        instruction=None,
        error=None,
        error_detail=None,
        voice=False,
    )
    _tidy_files(conversation_id)
    return done


async def undo(conversation_id: str, scene_id: int) -> bool:
    """Back to the script before the last change, which takes its place: another undo is a redo."""
    scene, story = _scene(conversation_id, scene_id), db.get_story(conversation_id)
    if scene is None or story is None or not scene["earlier"]:
        return False
    before = {**scene, **scene["earlier"]}
    return db.update_story_scene(
        conversation_id,
        scene_id,
        script=before["script"],
        parts=await _parts(conversation_id, before, story["player"]),
        earlier=_earlier(scene),
        todo=False,
        instruction=None,
        error=None,
        error_detail=None,
        voice=False,
    )


def write_again(
    conversation_id: str, scene_ids: Iterable[int], instruction: str
) -> None:
    """Have scenes written anew with the next start(); until then they keep their script."""
    for scene_id in scene_ids:
        db.update_story_scene(
            conversation_id,
            scene_id,
            todo=True,
            instruction=instruction.strip() or None,
            error=None,
            error_detail=None,
        )


def leave_out(conversation_id: str, scene_id: int, key: str, left_out: bool) -> bool:
    """Go on without a part the service refused, or take that back."""
    scene = _scene(conversation_id, scene_id)
    before, after = ("refused", "left_out") if left_out else ("left_out", "refused")
    parts = (scene or {}).get("parts") or []
    if not any(p["key"] == key and p["status"] == before for p in parts):
        return False
    return db.update_story_scene(
        conversation_id,
        scene_id,
        parts=[
            {**part, "status": after}
            if part["key"] == key and part["status"] == before
            else part
            for part in parts
        ],
    )


def set_cut(conversation_id: str, cuts: list[prompts.SceneCut]) -> list[int]:
    """
    A new list of scenes. A scene with the same bounds stays as it is but for its title, place and
    sentence; every other one is written with the next start().

    :return: The numbers (from 1) of the scenes that have to be written.
    """
    old = {bounds(scene): scene for scene in db.get_story_scenes(conversation_id)}
    rows, new = [], []
    for number, cut in enumerate(cuts, 1):
        same = old.pop((cut.first, cut.last), None)
        rows.append({**cut.columns(), **({"id": same["id"]} if same else {})})
        if same is None or same["todo"]:
            new.append(number)
    db.set_story_scenes(conversation_id, rows)
    _tidy_files(conversation_id)
    return new
