"""
The making of a story on the server (docs/stories.md, "How it is made").

One task per story does whatever is still to do, one step after the other, and ends when there is
nothing left: cut the chat into scenes, write the notes, write the scenes that are `todo`, all at
once, join those that were written without knowing each other (`seam`), make the voices of the
scenes that want them. It reads the story anew before every step. So everything else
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
from typing import Awaitable, Callable, Iterable, Optional

from backend.catalog.resolver import resolve_model
from backend.database import db
from backend.llm import complete
from backend.llm.agent_loop import IncompleteAnswer
from backend.llm.common import STOP_REFUSAL
from backend.security.errors import answer_error
from backend.services import answer_runs
from backend.services.conversation_history import estimate_tokens
from backend.services.speech.providers import SpeechError
from backend.services.story import prompts, versions, voices
from backend.services.story.transcript import Transcript, bounds

log = logging.getLogger(__name__)

# How many requests the models get at once, to write scenes or to join them
MODELS_AT_ONCE = 6
# How long a request waits before each new try while its provider has too much to do (429), about ten
# minutes in all. Cortecs sets credit aside for every request that runs, so with little credit left
# only one or two can run. The waits are short so that the next one begins soon after one has ended
BUSY_WAITS = (3, 5, *[10] * 60)
# How many scenes get their voices at once: as many requests as ElevenLabs gets (its PARALLEL), so
# that none of them waits there and is still sent after a Stop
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
    step: Optional[str] = None  # cut, notes, write, join, voices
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
        unwant_again(conversation_id, scene["id"])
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
    todo = {scene["id"] for scene in scenes if scene["todo"] and not scene["error"]}
    if todo:
        run.step = "write"
        _mark_seams(run.conversation_id, scenes, todo)
        await _at_once(todo, scenes, lambda scene_id: _write(run, scene_id, todo))
        return True
    seams = open_seams(scenes)
    if seams:
        run.step = "join"
        await _at_once(seams, scenes, lambda scene_id: _join(run, scene_id))
        return True
    if story["voices_too"]:
        if not any(scene["error"] for scene in scenes):
            want_voices(run.conversation_id)
        db.update_story(run.conversation_id, voices_too=False)
        return True
    if any(missing_parts(run, scene) for scene in scenes):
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
    for tries, wait in enumerate((*BUSY_WAITS, None)):
        try:
            answer, usage = await complete(
                config,
                [{"role": "user", "content": content}],
                system_prompt=system,
                require_complete=True,
            )
            break
        except IncompleteAnswer as e:
            code = "refused" if e.stop_reason == STOP_REFUSAL else "cut_off"
            raise Stopped(code) from e
        except Exception as e:
            # OpenAI's insufficient_quota is a 429 as well, but doesn't pass
            busy = getattr(e, "status_code", None) == 429
            if not busy or wait is None or "insufficient_quota" in str(e):
                raise
            if not tries:
                log.info(f"Story of {run.conversation_id} waits for the provider: {e}")
            await asyncio.sleep(wait)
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
    # Can be taken back, as what the builder changes. Nothing awaits from here on
    version = versions.begin(conversation_id, None)
    there = {scene["id"] for scene in db.get_story_scenes(conversation_id)}
    db.set_story_scenes(
        conversation_id,
        [
            row if set(row) == {"id"} else {**row, "change": version}
            for row in rows
            if "id" not in row or row["id"] in there
        ],
        notes=notes,
        cut_until=until,
        extend=False,
    )
    versions.end(conversation_id, version)


async def _write_notes(run: StoryRun, story: dict, scenes: list[dict]) -> None:
    transcript = Transcript.load(run.conversation_id)
    request = prompts.NOTES.format(scenes=prompts.scene_list(scenes, transcript))
    answer = await _ask(run, story, transcript, request)
    if sum(":" in line for line in answer.splitlines()) < 3:
        raise Stopped("refused", answer)
    db.update_story(run.conversation_id, notes=answer.replace("**", ""))


async def _at_once(
    scene_ids: set[int], scenes: list[dict], work: Callable[[int], Awaitable[None]]
) -> None:
    """
    Do this for these scenes, a few at a time. After a failure no other one begins, but what the
    models are writing already is kept.
    """
    limit, failed = asyncio.Semaphore(MODELS_AT_ONCE), False

    async def one(scene_id: int) -> None:
        nonlocal failed
        async with limit:
            if failed:
                return
            try:
                await work(scene_id)
            except Exception:
                failed = True
                raise

    ordered = [scene["id"] for scene in scenes if scene["id"] in scene_ids]
    results = await asyncio.gather(*map(one, ordered), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


def _around(scenes: list[dict], scene_id: int) -> tuple[Optional[dict], ...]:
    """A scene with the ones before and after it: (before, scene, after), None for what isn't there."""
    for before, scene, after in zip([None, *scenes], scenes, [*scenes[1:], None]):
        if scene["id"] == scene_id:
            return before, scene, after
    return None, None, None


def _mark_seams(conversation_id: str, scenes: list[dict], writing: set[int]) -> None:
    """
    Before these scenes are written: where one of them meets another scene without a text, they are
    written without each other and joined later. Where the other one is there, it is written to fit.
    Marked now and not when they are ready, so that an edit meanwhile counts (_keep_edges()).
    """
    for before, scene in zip(scenes, scenes[1:]):
        if before["id"] in writing or scene["id"] in writing:
            seam = "both" if before["todo"] and scene["todo"] else None
            if scene["seam"] != seam:
                db.update_story_scene(conversation_id, scene["id"], seam=seam)


async def _write(run: StoryRun, scene_id: int, together: set[int]) -> None:
    """
    Write a scene, or write it anew.

    :param together: The scenes that are written at the same time, whose text this one doesn't know.
    """
    run.busy.add(scene_id)
    try:
        await _write_scene(run, scene_id, together)
    finally:
        run.busy.discard(scene_id)


async def _write_scene(run: StoryRun, scene_id: int, together: set[int]) -> None:
    conversation_id = run.conversation_id
    # Waiting for its turn took a while
    story, scenes = db.get_story(conversation_id), db.get_story_scenes(conversation_id)
    before, scene, after = _around(scenes, scene_id)
    if story is None or scene is None or not scene["todo"] or scene["error"]:
        return

    def as_known(other: Optional[dict]) -> Optional[dict]:
        """A scene next to this one, without its script if that is about to be another one."""
        if other and (other["todo"] or other["id"] in together):
            return {**other, "script": None}
        return other

    before, after = as_known(before), as_known(after)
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
        number=scenes.index(scene) + 1,
        count=len(scenes),
        transcript=transcript,
        style=story["style"],
        notes=story["notes"],
        player=player_name(story),
        cast=cast,
        before=before,
        after=after,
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
        scene_id,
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


def open_seams(scenes: list[dict]) -> set[int]:
    """The scenes whose start is still to be joined with the end of the scene before."""
    return {
        scene["id"]
        for before, scene in zip(scenes, scenes[1:])
        if scene["seam"] and all(s["script"] and not s["todo"] for s in (before, scene))
    }


async def _join(run: StoryRun, scene_id: int) -> None:
    """
    Write the end of a scene and the start of the next one together. If the model doesn't, both
    stay as they are: the story is complete without it.

    :param scene_id: The second one.
    """
    conversation_id = run.conversation_id
    story, scenes = db.get_story(conversation_id), db.get_story_scenes(conversation_id)
    if story is None or scene_id not in open_seams(scenes):
        return
    before, scene, _ = _around(scenes, scene_id)
    sides = scene["seam"]
    asked = {
        "end": prompts.end_of(before["script"])[1],
        "start": prompts.start_of(scene["script"])[0],
    }
    asked = {
        name: old for name, old in asked.items() if sides in ("both", name) and old
    }
    new = None
    if asked:
        request = prompts.join_request(
            before=before,
            scene=scene,
            number=scenes.index(before) + 1,
            sides="both" if len(asked) == 2 else next(iter(asked)),
            notes=story["notes"] or "",
            style=story["style"],
        )
        try:
            answer = await _ask(run, story, Transcript.load(conversation_id), request)
            new = prompts.read_join(answer, asked)
        except Stopped as e:
            answer = str(e)
        if new is None:
            # Not what it said: that is the user's story
            log.warning(
                f"Two scenes of {conversation_id} not joined, the answer has {len(answer)} characters"
            )

    # The scene's other end may be joined at the same time, and the user can change both
    while True:
        before, scene, _ = _around(db.get_story_scenes(conversation_id), scene_id)
        if scene is None or before is None or scene["seam"] != sides:
            return
        if new is None:
            db.update_story_scene(conversation_id, scene_id, seam=None)
            return
        first, end = prompts.end_of(before["script"] or "")
        start, rest = prompts.start_of(scene["script"] or "")
        if asked.get("end", end) != end or asked.get("start", start) != start:
            return  # Another text by now, which is joined in the next step
        changes = []
        for old, name, joined in (
            (before, "end", [*first, *new.get("end", [])]),
            (scene, "start", [*new.get("start", []), *rest]),
        ):
            values = {"seam": None} if old is scene else {}
            if name in new:
                script = "\n".join(joined)
                values["script"] = script
                values["parts"] = await _parts(
                    conversation_id,
                    {**old, "script": script},
                    story["player"],
                    before=old["script"],
                )
                if script != old["script"]:
                    # It goes back with the one it was fitted to (versions.py)
                    values["change"] = (
                        max(before["change"] or 0, scene["change"] or 0) or None
                    )
            changes.append((old, values))
        if all(
            db.update_story_scene(
                conversation_id,
                old["id"],
                {"script": old["script"], "todo": False, "seam": old["seam"]},
                **values,
            )
            for old, values in changes
            if values
        ):
            _tidy_files(conversation_id)
            return


def _earlier(scene: dict) -> Optional[dict]:
    """What Undo goes back to."""
    if not scene["script"]:
        return scene["earlier"]
    return {"script": scene["script"], "parts": voices.calm(scene["parts"])}


# =========================================================================
# The voices
# =========================================================================


async def _parts(
    conversation_id: str, scene: dict, player: Optional[str], **more
) -> Optional[list[dict]]:
    """
    The parts of a scene's script for the voices; None while there is no voice service.

    :param more: voices.plan_scene()'s.
    """
    try:
        planned = await voices.plan_scene(conversation_id, scene, player, **more)
    except SpeechError as e:
        log.info(f"No parts for the story of {conversation_id}: {e}")
        return None
    return [part for part, _ in planned]


def _tidy_files(conversation_id: str) -> None:
    """Delete the audio nothing needs any more, also not to go back or to pick another take."""
    kept, texts = db.get_story_version_files(conversation_id), set()
    for scene in db.get_story_scenes(conversation_id):
        for parts in (scene["parts"], (scene["earlier"] or {}).get("parts")):
            kept |= {part["key"] for part in parts or []}
            texts |= {voices.text_key(part) for part in parts or []}
    takes = db.get_story_takes(conversation_id)
    texts |= {take["text_key"] for take in takes if take["key"] in kept}
    kept |= {take["key"] for take in takes if take["text_key"] in texts}
    db.keep_story_takes(conversation_id, kept)
    voices.delete_files(conversation_id, kept)


async def fit_voices(
    conversation_id: str, earlier: Optional[dict[int, list[dict]]] = None
) -> None:
    """
    The story has other voices (cast.py): what somebody else says now has no voice yet, and isn't
    made by itself. Everything else keeps its audio.

    :param earlier: Parts these scenes (by their ids) had with the voices it has now.
    """
    earlier = earlier or {}
    for scene in db.get_story_scenes(conversation_id):
        while scene and scene["script"] and scene["parts"] is not None:
            story = db.get_story(conversation_id)
            if story is None:
                return
            parts = await _parts(
                conversation_id,
                scene,
                story["player"],
                before=scene["script"],
                earlier=earlier.get(scene["id"]) or [],
                back=scene["id"] in earlier,
            )
            now = scene_of(conversation_id, scene["id"])
            if now and any(now[c] != scene[c] for c in ("script", "parts")):
                scene = now  # Changed meanwhile, so once more with that
                continue
            if now and parts is not None and parts != scene["parts"]:
                after = {**now, "parts": parts}
                more = missing_characters([after]) > missing_characters([now])
                db.update_story_scene(
                    conversation_id,
                    scene["id"],
                    parts=parts,
                    # Voices that are being made go on, if this takes no more than was asked for
                    voice=now["voice"] and not more,
                )
            break
    _tidy_files(conversation_id)


def want_voices(
    conversation_id: str, scene_ids: Optional[Iterable[int]] = None
) -> list[int]:
    """
    Have the voices of these scenes made with the next start(), or of all that are written.

    :return: The scenes whose voices weren't being made already, for unwant_voices().
    """
    wanted = None if scene_ids is None else set(scene_ids)
    new = []
    for scene in db.get_story_scenes(conversation_id):
        if scene["script"] and (wanted is None or scene["id"] in wanted):
            if not (scene["voice"] and conversation_id in _runs):
                new.append(scene["id"])
            db.update_story_scene(conversation_id, scene["id"], voice=True)
    return new


def unwant_voices(conversation_id: str, scene_ids: Iterable[int]) -> None:
    """
    Send nothing more of these scenes to the voice service. What it is speaking right now is still
    taken and kept, since it is paid for.
    """
    for scene_id in scene_ids:
        db.update_story_scene(conversation_id, scene_id, voice=False)


def unwant_again(
    conversation_id: str, scene_id: int, line: Optional[int] = None
) -> None:
    """Send no more lines of a scene to be spoken again, or not the part with this one."""
    scene = scene_of(conversation_id, scene_id)
    parts = (scene or {}).get("parts") or []
    if any(part.get("again") for part in parts):
        db.update_story_scene(
            conversation_id,
            scene_id,
            parts=[
                {**part, "again": False}
                if line is None or part["first"] <= line <= part["last"]
                else part
                for part in parts
            ],
        )


def missing_parts(run: StoryRun, scene: dict) -> list[dict]:
    """The parts of a scene that are still to be made in this run: those it wants, and other takes."""
    if scene["todo"] or not scene["script"]:
        return []
    if scene["parts"] is None:
        return [{"key": None}] if scene["voice"] else []  # Not known yet
    return [part for part in scene["parts"] if _is_wanted(run, scene, part)]


def _is_wanted(run: StoryRun, scene: dict, part: dict) -> bool:
    if part["status"] == "ready":
        return bool(part.get("again"))
    return (
        bool(scene["voice"])
        and part["status"] in ("none", "failed")
        and part["key"] not in run.tried
    )


def missing_characters(scenes: Iterable[dict]) -> int:
    """How much text of these scenes has no voice yet, without what the service refused."""
    total = 0
    for scene in scenes:
        if scene["todo"] or not scene["script"]:
            continue
        if scene["parts"] is None:
            total += len(scene["script"])
        else:
            total += sum(
                part["characters"]
                for part in scene["parts"]
                if part["status"] in ("none", "failed")
            )
    return total


async def _make_voices(run: StoryRun, story: dict) -> None:
    """
    The missing voices, a few scenes at once. Scenes that go straight on from each other are spoken
    one after the other, so that the tone goes on as well.
    """
    waiting: list[list[int]] = []
    last = None
    for scene in db.get_story_scenes(run.conversation_id):
        if not missing_parts(run, scene):
            last = None
            continue
        if last is None or not scene["goes_on"]:
            last = []
            waiting.append(last)
        last.append(scene["id"])

    async def work() -> None:
        while waiting:
            for scene_id in waiting.pop(0):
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


def scene_of(conversation_id: str, scene_id: int) -> Optional[dict]:
    scenes = db.get_story_scenes(conversation_id)
    return next((scene for scene in scenes if scene["id"] == scene_id), None)


async def _voice_scene(run: StoryRun, story: dict, scene_id: int) -> None:
    conversation_id = run.conversation_id
    before, scene, _ = _around(db.get_story_scenes(conversation_id), scene_id)
    if scene is None or not missing_parts(run, scene):
        return
    if not scene["goes_on"]:
        before = None
    script = scene["script"]
    try:
        provider, _ = voices.provider_of(
            voices.settings(conversation_id, story["player"])
        )
        # The agent's voices may have changed since the script was written
        # A line that is spoken again leaves the others alone, also if their voice is another one by now
        missing = any(p.get("status") != "ready" for p in missing_parts(run, scene))
        look = voices.plan_scene if missing else voices.as_made
        planned = await look(conversation_id, scene, story["player"])
    except SpeechError as e:
        raise Stopped(e.code, str(e)) from e
    if (
        planned is None
    ):  # Another voice service by now, which takes the text in other pieces
        return unwant_again(conversation_id, scene_id)
    now = scene_of(conversation_id, scene_id)
    if now is None or now["script"] != script or now["parts"] != scene["parts"]:
        return  # Changed while the voices were looked up: the next step begins with what it is now
    db.update_story_scene(
        conversation_id, scene_id, parts=[part for part, _ in planned]
    )
    for index, (part, lines) in enumerate(planned):
        # What is wanted by now, and not what was wanted at the start: a line can be asked for or be
        # taken back meanwhile, and the same words twice in a scene are paid once
        now = scene_of(conversation_id, scene_id)
        if now is None or now["script"] != script:
            return
        wanted = next((p for p in now["parts"] or [] if _is_the_part(p, part)), None)
        if wanted is None or not _is_wanted(run, now, wanted):
            continue
        beside = voices.around(conversation_id, planned, index, before)
        made = await voices.make_part(conversation_id, wanted, lines, provider, beside)
        planned[index] = (made, lines)
        # The script may be another one by now: the part counts where it is still in it
        scene = scene_of(conversation_id, scene_id)
        if scene is None:
            return
        if made["status"] != "ready":
            run.tried.add(part["key"])
        db.update_story_scene(
            conversation_id,
            scene_id,
            parts=[
                voices.moved(made, old["first"], old["last"])
                if _is_the_part(old, wanted)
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


def _is_the_part(one: dict, other: dict) -> bool:
    """
    The same text without a voice yet, or with another take of it on its way. The one that plays may
    be another by now, since the user can pick one meanwhile.
    """
    if voices.text_key(one) != voices.text_key(other):
        return False
    if other.get("again"):
        return bool(one.get("again")) and one["status"] == "ready"
    return one["key"] == other["key"]


# =========================================================================
# What the user and the builder change
# =========================================================================


async def _planned(
    conversation_id: str, scene: dict, script: str
) -> tuple[Optional[dict], Optional[list[dict]]]:
    """
    The scene with the parts of another script for it, both as they are now: a part that was made
    while the voices were looked up counts. Lines that are as they were before the last change have
    the voices they had. (None, None) if the scene's text became another one meanwhile.
    """
    while True:
        story = db.get_story(conversation_id)
        if story is None:
            return None, None
        earlier = scene["earlier"] or {}
        parts = await _parts(
            conversation_id,
            {**scene, "script": script},
            story["player"],
            before=scene["script"],
            earlier=earlier.get("parts") or [],
            back=script == earlier.get("script"),
        )
        now = scene_of(conversation_id, scene["id"])
        if now is None or any(now[c] != scene[c] for c in ("script", "earlier")):
            return None, None
        if now["parts"] == scene["parts"]:
            return now, parts
        scene = now


async def edit_script(
    conversation_id: str, scene_id: int, script: str, change: Optional[int] = None
) -> bool:
    """
    A script written by hand, in place of what the scene had. False if the scene is gone, or was
    changed at the same moment.

    :param change: The version it belongs to (versions.begin()); None for the user on the page.
    """
    scene = scene_of(conversation_id, scene_id)
    if scene is None:
        return False
    script = script.strip()
    if script == (scene["script"] or "").strip():
        return True
    scene, parts = await _planned(conversation_id, scene, script)
    if scene is None:
        return False
    transcript = Transcript.load(conversation_id)
    _keep_edges(conversation_id, scene_id)
    done = db.update_story_scene(
        conversation_id,
        scene_id,
        change=change or db.next_story_change(),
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


def _keep_edges(conversation_id: str, scene_id: int) -> None:
    """What the user wrote stays when its scene is joined: only the scenes around it can change."""
    _, scene, after = _around(db.get_story_scenes(conversation_id), scene_id)
    for one, mine in ((scene, "start"), (after, "end")):
        if one and one["seam"] in ("both", mine):
            other = "end" if mine == "start" else "start"
            seam = other if one["seam"] == "both" else None
            db.update_story_scene(conversation_id, one["id"], seam=seam)


async def undo(conversation_id: str, scene_id: int) -> bool:
    """Back to the script before the last change, which takes its place: another undo is a redo."""
    scene = scene_of(conversation_id, scene_id)
    if scene is None or not scene["earlier"]:
        return False
    before = scene["earlier"]
    scene, parts = await _planned(conversation_id, scene, before["script"])
    if scene is None:
        return False
    _keep_edges(conversation_id, scene_id)
    done = db.update_story_scene(
        conversation_id,
        scene_id,
        change=db.next_story_change(),
        script=before["script"],
        parts=parts,
        earlier=_earlier(scene),
        todo=False,
        instruction=None,
        error=None,
        error_detail=None,
        voice=False,
    )
    _tidy_files(conversation_id)
    return done


def write_again(
    conversation_id: str,
    scene_ids: Iterable[int],
    instruction: str,
    change: Optional[int] = None,
) -> None:
    """
    Have scenes written anew with the next start(); until then they keep their script.

    :param change: As edit_script()'s.
    """
    change = change or db.next_story_change()
    for scene_id in scene_ids:
        db.update_story_scene(
            conversation_id,
            scene_id,
            change=change,
            todo=True,
            instruction=instruction.strip() or None,
            error=None,
            error_detail=None,
        )


def leave_out(conversation_id: str, scene_id: int, key: str, left_out: bool) -> bool:
    """Go on without a part the service refused, or take that back."""
    scene = scene_of(conversation_id, scene_id)
    before, after = ("refused", "left_out") if left_out else ("left_out", "refused")
    parts = (scene or {}).get("parts") or []
    if not any(p["key"] == key and p["status"] == before for p in parts):
        return False
    return db.update_story_scene(
        conversation_id,
        scene_id,
        parts=[
            (
                {**part, "status": after}
                if part["key"] == key and part["status"] == before
                else part
            )
            for part in parts
        ],
    )


async def speak_again(
    conversation_id: str, scene_id: int, line: int, whole: bool = False
) -> dict:
    """
    Have a line spoken once more with the next start(). It is cut out of its part for that, so that
    the lines around it stay as they are; the take that is there plays on until the new one is ready.

    :param line: Its number in the script, from 0.
    :param whole: All that was spoken with it, for a line that can't be cut out.
    :return: The part that is spoken again.
    :raises Stopped: 'no_voice' if it has none yet, 'refused' if the service refused this text with
        this voice, 'whole' if it can't be cut out, 'changed' if the scene was changed at the same
        moment, 'unavailable' without a voice service.
    """
    scene = scene_of(conversation_id, scene_id)
    parts = (scene or {}).get("parts") or []
    index = next(
        (n for n, part in enumerate(parts) if part["first"] <= line <= part["last"]),
        None,
    )
    if index is None or parts[index]["status"] != "ready":
        raise Stopped("no_voice")
    part, count = parts[index], parts[index]["last"] - parts[index]["first"] + 1
    pieces = [part]
    if count > 1 and not whole:
        pieces = await voices.split(
            conversation_id,
            part,
            voices.around_line(part, line),
            voices.sizes(conversation_id, scene["script"]),
        )
        if pieces is None:
            raise Stopped("whole")
    changed = [*parts[:index], *pieces, *parts[index + 1 :]]
    try:
        # With the voices as they are now: one that was refused may speak with another
        says = await voices.as_made(
            conversation_id,
            {**scene, "parts": changed},
            db.get_story(conversation_id)["player"],
        )
    except SpeechError as e:
        raise Stopped(e.code, str(e)) from e
    # Nothing awaits from here on
    now = scene_of(conversation_id, scene_id)
    if now is None or now["script"] != scene["script"] or now["parts"] != parts:
        raise Stopped("changed")
    # Another change may have tidied away what was cut
    if says is None or not all(
        voices.audio_path(conversation_id, piece["key"]).is_file() for piece in pieces
    ):
        raise Stopped("changed")
    pieces = [
        {**piece, "again": True, "error": None}
        if piece["first"] <= line <= piece["last"]
        else piece
        for piece in pieces
    ]
    target = next(piece for piece in pieces if piece.get("again"))
    if voices.is_refused(conversation_id, voices.said(says, target)):
        _tidy_files(conversation_id)
        raise Stopped("refused")
    voices.keep_as_take(conversation_id, target)
    db.update_story_scene(
        conversation_id, scene_id, parts=[*parts[:index], *pieces, *parts[index + 1 :]]
    )
    _tidy_files(conversation_id)
    return target


def pick_take(conversation_id: str, scene_id: int, key: str, take_key: str) -> bool:
    """
    Have another take of a part play. False if one of them isn't there (any more).

    :param key: The one that plays now.
    """
    scene = scene_of(conversation_id, scene_id)
    parts = (scene or {}).get("parts") or []
    part = next((p for p in parts if p["key"] == key and p["status"] == "ready"), None)
    take = part and next(
        (
            take
            for take in voices.ready_takes(conversation_id)
            if take["key"] == take_key and take["text_key"] == voices.text_key(part)
        ),
        None,
    )
    if not take:
        return False
    return db.update_story_scene(
        conversation_id,
        scene_id,
        parts=[
            {**old, **voices.as_part(take, old["first"])} if old is part else old
            for old in parts
        ],
    )


async def turn_back(
    conversation_id: str, version_id: int, since: str = "ask", by_user: bool = False
) -> bool:
    """
    Take a change back, or bring it back: versions.turn(), whose arguments and errors these are.
    What the models still write for a scene that went back isn't taken (see _write_scene()).

    :raises Stopped: 'cut' while the chat is cut, whose answer replaces the list of scenes.
    """
    run = current(conversation_id)
    if run and run.step == "cut":
        raise Stopped("cut")
    spoke = (db.get_story(conversation_id) or {}).get("speech")
    before = db.get_story_version(conversation_id, version_id)
    taken_back = versions.turn(conversation_id, version_id, since, by_user)
    speaks = db.get_story(conversation_id)["speech"]
    if speaks != spoke:
        # A scene that says the same as then has its voices already
        scripts = {s["id"]: s["script"] for s in db.get_story_scenes(conversation_id)}
        earlier = {
            scene["id"]: scene["parts"] or []
            for scene in before["other"]["scenes"]
            if scripts.get(scene["id"]) != scene["script"]
        }
        await fit_voices(conversation_id, earlier)
    elif speaks:  # A scene may be back with a voice that somebody doesn't have any more
        await fit_voices(conversation_id)
    _tidy_files(conversation_id)
    return taken_back


def set_cut(
    conversation_id: str, cuts: list[prompts.SceneCut], change: Optional[int] = None
) -> list[int]:
    """
    A new list of scenes. A scene with the same bounds stays as it is but for its title, place and
    sentence; every other one is written with the next start(). One that now goes straight on from
    the scene before, or no longer does, is joined with it anew.

    :param change: As edit_script()'s.
    :return: The numbers (from 1) of the scenes that have to be written.
    """
    old = {bounds(scene): scene for scene in db.get_story_scenes(conversation_id)}
    rows, new = [], []
    change = change or db.next_story_change()
    for number, cut in enumerate(cuts, 1):
        same = old.pop((cut.first, cut.last), None)
        row = cut.columns()
        if same is None or any(same[column] != row[column] for column in row):
            row["change"] = change
        if same:
            row["id"] = same["id"]
            goes_on = row.get("goes_on", same["goes_on"])
            if number > 1 and bool(goes_on) != bool(same["goes_on"]):
                row["seam"] = "both"
        rows.append(row)
        if same is None or same["todo"]:
            new.append(number)
    db.set_story_scenes(conversation_id, rows)
    _tidy_files(conversation_id)
    return new
