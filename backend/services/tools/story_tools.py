"""
The tools of a story's builder (docs/stories.md, "The builder"): the agent in the chat beside a
story, which changes it as the user asks. They work on the same story as the buttons of the page.

The scenes have the numbers the page shows, from 1. Writing and voices are made by the story's task
(backend/services/story/runs.py); the tools wait for it, so the builder can say how it went.
"""

import asyncio
import time
from typing import Callable, Optional, Sequence

from backend.database import db
from backend.llm.tools import Tool, ToolError, ToolInputError
from backend.llm.types import ModelConfig
from backend.services import answer_runs
from backend.services.speech.providers import SpeechError, Voice
from backend.services.speech.script import NARRATOR, parse_script
from backend.services.story import (
    budget,
    cast,
    listen,
    marks,
    prompts,
    runs,
    told,
    versions,
    voices,
)
from backend.services.story import state as states
from backend.services.story.transcript import Transcript
from backend.services.story.transcript import bounds as places

# How long a tool waits for the story's task; it goes on after that
WAIT_SECONDS = 900
POLL_SECONDS = 1
# How many of the last changes story_read shows, of those that can be taken back
CHANGES_SHOWN = 8
# How many voices a look through them shows
VOICES_SHOWN = 40
# How somebody speaks, as the agents' settings have it (models/catalog.py)
MANNER_CHARS = 300
# The longest audio tag, as backend/services/speech/script.py reads them
TAG_CHARS = 80

STATUS = {
    states.WAITING: "not written yet",
    states.WRITING: "being written",
    states.WRITTEN: "written, no voices yet",
    states.VOICING: "its voices are being made",
    states.VOICED: "written, with its voices",
}
PROBLEMS = {
    "refused": "the model refused to write it",
    "cut_off": "the model's answer was cut off",
    "gone": "its messages are no longer in the chat",
    "too_long": "the chat is too long for the model",
    "interrupted": "the server was restarted in the middle of it",
    "refused_often": "the voice service refused several parts, so no more were sent",
    "quota": "the credits of the voice service are used up",
    "key": "the voice service doesn't accept the server's key",
    "voice": "a voice isn't there any more",
    "unavailable": "no voice service is set up",
}


def _problem(code: str, detail: Optional[str] = None) -> str:
    text = PROBLEMS.get(code, f"it failed ({code})")
    return f'{text}: "{detail}"' if detail else text


def _name(line: dict) -> tuple[int, int]:
    """A line of a budget.Job, whatever it says."""
    return line["scene"], line["line"]


def story_tools(
    conversation_id: str,
    user: dict,
    answer_id: Optional[int] = None,
    config: Optional[ModelConfig] = None,
) -> list[Tool]:
    """
    The builder's tools, bound to the story of a conversation and to its user, for one answer.

    :param config: The model that answers. It gets story_listen if it understands audio: nobody but the
        model the user picked for the chat hears the story.
    :param answer_id: The id of the answer that is written, under which its changes can be taken back.
    """
    version: Optional[int] = None

    def begin() -> int:
        """Before anything is changed: the story is kept as it was before this answer."""
        nonlocal version
        if version is None:
            version = versions.begin(conversation_id, answer_id)
        return version

    def load() -> dict:
        story = states.state(conversation_id)
        if story is None:
            raise ToolError("The story was deleted.")
        return story

    def scene_of(story: dict, number: int) -> dict:
        if not 1 <= number <= len(story["scenes"]):
            raise ToolInputError(
                f"There is no scene {number}, the story has {len(story['scenes'])}."
            )
        return story["scenes"][number - 1]

    def refused_lines(scene: dict) -> list[tuple[int, int]]:
        return [
            (part["first"], part["last"])
            for part in scene["parts"]
            if part["status"] == "refused"
        ]

    def line_about(scene: dict) -> str:
        said = f"{scene['number']}. {scene['title']} ({scene['place']}), messages {scene['firstMessage']} to {scene['lastMessage']}: "
        said += STATUS[scene["status"]]
        if scene["goesOn"]:
            said += ", goes straight on from the scene before"
        if scene["duration"]:
            said += f", {states.duration_text(scene['duration'])}"
        elif scene["characters"]:
            said += f", {scene['characters']} characters"
        if scene["error"]:
            said += f". Problem: {_problem(scene['error'], scene['errorDetail'])}"
        if refused_lines(scene):
            said += ". The voice service refused lines " + " and ".join(
                f"{first + 1} to {last + 1}" for first, last in refused_lines(scene)
            )
        if scene["chatChanged"]:
            said += ". The chat was changed since it was written"
        return said + "."

    async def wait_until(done: Callable[[dict], bool]) -> dict:
        """The story once this is true, or once nobody works on it any more."""
        end = time.monotonic() + WAIT_SECONDS
        while True:
            story = load()
            if done(story) or not story["running"] or time.monotonic() > end:
                return story
            await asyncio.sleep(POLL_SECONDS)

    def outcome(story: dict, numbers: list[int]) -> str:
        said = [line_about(scene_of(story, n)) for n in numbers]
        if story["error"]:
            said.append(
                f"The work stopped: {_problem(story['error'], story['errorDetail'])}."
            )
        return "\n".join(said)

    async def read(scenes: Optional[list[int]] = None) -> str:
        story = load()
        if not scenes:
            said = [f"Title: {story['title']}", "", "Scenes:"]
            said += [line_about(scene) for scene in story["scenes"]]
            if story["leftOut"]:
                said.append(f"In no scene: messages {story['leftOut']}.")
            if story["newMessages"]:
                said.append(
                    f"The chat went on: {story['newMessages']} messages are not in the story yet."
                )
            if story["error"]:
                said.append(
                    f"The work stopped: {_problem(story['error'], story['errorDetail'])}."
                )
            if story["missing"]["credits"]:
                said.append(
                    f"The missing voices take about {story['missing']['credits']} credits. You may spend "
                    f"{budget.left(conversation_id)} more without asking."
                )
            if story["proposal"]:
                said.append("Your proposal to make voices waits for the user's answer.")
            marked = marks.listed(story)
            if marked:
                said += ["", "Lines the user marked while listening:", *marked]
            if story["changes"]:
                said += [
                    "",
                    "The last changes, which can be taken back or brought back:",
                ]
                said += [
                    f"{c['id']}. {versions.named(c)}"
                    + (" (taken back)" if c["takenBack"] else "")
                    for c in story["changes"][-CHANGES_SHOWN:]
                ]
            return "\n".join(
                [*said, "", "Notes for all scenes:", story["notes"] or "-"]
            )
        said = []
        for number in scenes:
            scene = scene_of(story, number)
            said.append(line_about(scene))
            marked = {
                mark[
                    "line"
                ]: f"marked: {marks.REASONS.get(mark['reason'], 'no reason said')}"
                for mark in marks.open_marks(story)
                if mark["scene"] == scene["id"]
            }
            for n, line in enumerate(scene["lines"]):
                refused = any(a <= n <= b for a, b in refused_lines(scene))
                about = [
                    *(["refused"] if refused else []),
                    *([marked[n]] if n in marked else []),
                ]
                said.append(
                    f"{n + 1}{f' ({", ".join(about)})' if about else ''}| {marks.said(line)}"
                )
            said += [*about_takes(scene), *worth_a_look(scene), ""]
        return "\n".join(said).strip()

    def lines_of(part: dict) -> str:
        if part["first"] == part["last"]:
            return f"line {part['first'] + 1}"
        return f"lines {part['first'] + 1} to {part['last'] + 1}"

    def about_takes(scene: dict) -> list[str]:
        """The lines that were spoken more than once, or weren't when they should have been."""
        said = []
        for part in scene["parts"]:
            keys = [take["key"] for take in part["takes"]]
            if len(keys) > 1 and part["key"] in keys:
                said.append(
                    f"{lines_of(part).capitalize()}: {len(keys)} takes, take {keys.index(part['key']) + 1} plays."
                )
            if part["again"]:
                said.append(f"{lines_of(part).capitalize()}: being spoken again.")
            elif part["status"] == "ready" and part["error"]:
                said.append(
                    f"{lines_of(part).capitalize()}: not spoken again, {not_spoken(part['error'])}. "
                    "The take before plays."
                )
        return said

    def worth_a_look(scene: dict) -> list[str]:
        """What is odd without anybody having listened (voices._odd())."""
        said = []
        for part in scene["parts"]:
            for found in part["found"]:
                line = part["first"] + found["line"] + 1
                said.append(
                    {
                        "silent": f"{lines_of(part).capitalize()}: nearly nothing but silence.",
                        "pause": f"Line {line}: a silence of {found['seconds']} seconds.",
                        "long": f"Line {line}: takes {found['seconds']} seconds, far more than its words.",
                    }[found["what"]]
                )
        if said:
            said.insert(
                0, "Worth a listen, found by the app from the length and the silences:"
            )
        odd = [
            str(n)
            for n, line in enumerate(scene["lines"], 1)
            if voices.odd_brackets(line["text"])
        ]
        if odd:
            said.append(
                f"Brackets that are no audio tag, which the voice may read aloud, in: {', '.join(odd)}. A tag "
                f"stands in square brackets and has at most {TAG_CHARS} characters."
            )
        return said

    def not_spoken(code: str) -> str:
        if code == "refused":
            return "the voice service refused it"
        if code == "stopped":
            return "since the user stopped it"
        return PROBLEMS.get(code, f"it failed ({code})")

    def named(scenes: list[dict]) -> str:
        return ", ".join(f"{scene['number']}. {scene['title']}" for scene in scenes)

    def cuts_of(story: dict, scenes: list[dict]) -> list[prompts.SceneCut]:
        """The new list of scenes, checked."""
        if story["step"] == "cut":
            raise ToolError("The chat is just being cut into scenes. Try again soon.")
        transcript = Transcript.load(conversation_id)
        cuts: list[prompts.SceneCut] = []
        for number, scene in enumerate(scenes, 1):
            first = transcript.find(str(scene.get("first") or ""))
            last = transcript.find_end(str(scene.get("last") or ""))
            if first is None or last is None or first.place > last.place:
                raise ToolInputError(
                    f"Scene {number}: first and last have to be paragraphs of the chat, such as 4.1 and 6.3."
                )
            if cuts and first.place <= cuts[-1].last:
                raise ToolInputError(
                    f"Scene {number} begins before scene {number - 1} ends."
                )
            cuts.append(
                prompts.SceneCut(
                    first.place,
                    last.place,
                    str(scene.get("title") or f"Scene {number}")[:80],
                    str(scene.get("place") or "")[:120],
                    str(scene.get("happens") or "")[:300],
                    scene.get("goesOn"),
                )
            )
        return cuts

    def going(
        story: dict, cuts: list[prompts.SceneCut], remove: list[int]
    ) -> list[dict]:
        """
        The scenes whose text and voices go with the new list. Each has to be named in remove: a
        scene that was only forgotten, or whose bounds were copied wrongly, would go without a word.
        """
        named_ones = {scene_of(story, number)["number"] for number in remove}
        bounds = {(cut.first, cut.last) for cut in cuts}
        rows = db.get_story_scenes(conversation_id)
        stay = {row["id"] for row in rows if places(row) in bounds}
        written = {row["id"] for row in rows if row["script"]}
        kept = [s for s in story["scenes"] if s["id"] in stay]
        gone = [s for s in story["scenes"] if s["id"] in written - stay]
        wrong = [scene for scene in kept if scene["number"] in named_ones]
        if wrong:
            raise ToolInputError(
                f"In remove, but still in the list with the same bounds: {named(wrong)}. Nothing was changed."
            )
        missing = [scene for scene in gone if scene["number"] not in named_ones]
        if missing:
            raise ToolInputError(
                f"These scenes would lose their text and voices: {named(missing)}. The list has no scene "
                "with the same first and last paragraph. If one should stay, put it in the list with its bounds as "
                "they are. If it should go, or be merged, split or cut elsewhere, name its number in remove. "
                "Nothing was changed."
            )
        return gone

    async def change(
        title: Optional[str] = None,
        notes: Optional[str] = None,
        scenes: Optional[list[dict]] = None,
        remove: Optional[list[int]] = None,
        back: Optional[int] = None,
        since: str = "ask",
    ) -> str:
        story, said = load(), []
        if back is not None:
            if title or notes or scenes:
                raise ToolInputError("Give back on its own. Nothing was changed.")
            return await turn_back(story, back, since)
        # Checked before anything is changed
        cuts = cuts_of(story, scenes) if scenes else []
        gone = going(story, cuts, remove or []) if scenes else []
        if (title and title.strip()) or (notes and notes.strip()) or scenes:
            begin()
        if title and title.strip():
            db.update_story(conversation_id, title=title.strip()[:120])
            said.append("The title is changed.")
        if notes and notes.strip():
            db.update_story(conversation_id, notes=notes.strip())
            said.append(
                "The notes are changed. They count for what is written from now on; scenes that are "
                "written stay as they are until story_write."
            )
        if scenes:
            new = runs.set_cut(conversation_id, cuts, begin())
            said.append(f"The story has {len(cuts)} scenes now.")
            if gone:
                said.append(f"Gone, with their text and voices: {named(gone)}.")
            joining = load()["unjoined"]
            if new or joining:
                runs.start(conversation_id, user)
                story = await wait_until(lambda s: _written(s, new))
            if joining:
                said.append("The ends and starts of scenes were fitted to each other.")
            if new:
                said.append(outcome(story, new))
        if not said:
            raise ToolInputError("Give a title, notes, scenes or back.")
        return "\n".join(said)

    async def turn_back(story: dict, number: int, since: str) -> str:
        known = next((c for c in story["changes"] if c["id"] == number), None)
        if known is None:
            raise ToolInputError(
                f"There is no change {number}. story_read shows those that can be taken back."
            )
        if since not in ("ask", "keep", "take"):
            raise ToolInputError("since is keep or take.")
        try:
            taken_back = await runs.turn_back(conversation_id, number, since)
        except versions.ChangedSince:
            others = known["since"]
            what = [f'"{title}"' for title in others["scenes"]]
            what += [
                "the voices" if name == "speech" else f"the {name}"
                for name in others["texts"]
            ]
            if others["whole"]:
                raise ToolInputError(
                    "Scenes were added, removed or changed since"
                    + (f" ({', '.join(what)})" if what else "")
                    + ", so only the whole story can go back to what it was then, with everything that was "
                    "changed since. Nothing was changed. Ask the user, and only if they want that call this "
                    "again with since: take."
                )
            if others["all"]:
                raise ToolInputError(
                    f"All of it was changed since then: {', '.join(what)}. Nothing was changed. Ask the user, and "
                    "only if they want to lose that call this again with since: take."
                )
            raise ToolInputError(
                f"Changed since then: {', '.join(what)}. Nothing was changed. Ask the user, then call this again "
                "with since: keep, which leaves those as they are, or since: take, which takes them back too."
            )
        except versions.NoVersion:
            raise ToolError("This change can't be taken back any more.")
        except runs.Stopped:
            raise ToolError("The chat is just being cut into scenes. Try again soon.")
        after = load()
        told.turned_back(story, after)
        known = next(c for c in after["changes"] if c["id"] == number)
        missing = after["missing"]["characters"] and after["hasVoices"]
        return (
            f"{'Taken back' if taken_back else 'Brought back'}: {versions.named(known)}. The scenes have the audio "
            f"they had with that{', some of which is missing' if missing else ''}."
        )

    def _written(story: dict, numbers: list[int]) -> bool:
        waiting = (states.WAITING, states.WRITING)
        return (
            all(
                story["scenes"][n - 1]["status"] not in waiting
                or story["scenes"][n - 1]["error"]
                for n in numbers
                if n <= len(story["scenes"])
            )
            and not story["unjoined"]
        )

    async def write(scenes: list[int], instruction: str) -> str:
        story = load()
        ids = [scene_of(story, n)["id"] for n in scenes]
        runs.write_again(conversation_id, ids, instruction, begin())
        runs.start(conversation_id, user)
        return outcome(await wait_until(lambda s: _written(s, scenes)), scenes)

    def takes_of(scene: dict, wanted: list[dict]) -> list[tuple[str, str]]:
        """The parts, by the takes they have now, with the takes that are to play."""
        result = []
        for pick in wanted:
            line, take = pick.get("line"), pick.get("take")
            part = budget.part_of(scene, (line or 0) - 1)
            takes = part["takes"] if part else []
            if not isinstance(take, int) or not 1 <= take <= len(takes):
                raise ToolInputError(
                    f"Line {line} has {'no takes' if not takes else f'the takes 1 to {len(takes)}'}. "
                    "Nothing was changed."
                )
            result.append((part["key"], takes[take - 1]["key"]))
        return result

    async def edit(
        scene: int,
        edits: Optional[list[dict]] = None,
        takes: Optional[list[dict]] = None,
    ) -> str:
        story = load()
        target = scene_of(story, scene)
        script = target["script"]
        if not script:
            raise ToolError(f"Scene {scene} isn't written yet.")
        if not edits and not takes:
            raise ToolInputError("Give edits or takes.")
        picked = takes_of(target, takes or [])
        for number, change_ in enumerate(edits or [], 1):
            old, new = str(change_.get("old") or ""), str(change_.get("new") or "")
            if not old or script.count(old) != 1:
                raise ToolInputError(
                    f"Edit {number}: its old text is {'missing' if not old else f'there {script.count(old)} times'}. "
                    "It has to be there exactly once, as in the script. Nothing was changed."
                )
            script = script.replace(old, new)
        if not parse_script(script):
            raise ToolInputError("Nothing would be left of the scene.")
        for part, take in picked:
            if not runs.pick_take(conversation_id, target["id"], part, take):
                raise ToolError("This take isn't there any more. Read the scene again.")
        if not edits:
            after = scene_of(load(), scene)
            return "\n".join(["Changed, at no cost.", *about_takes(after)])
        if not await runs.edit_script(conversation_id, target["id"], script, begin()):
            raise ToolError(
                f"Scene {scene} was changed at the same moment, so this was not. Read it again."
            )
        after = scene_of(load(), scene)
        missing = [p for p in after["parts"] if p["status"] in ("none", "failed")]
        return f"Changed. {line_about(after)}" + (
            f" {len(missing)} of its {len(after['parts'])} voice parts have to be made (again)."
            if missing and len(missing) < len(after["parts"])
            else ""
        )

    async def lines_again(story: dict, wanted: list[dict]) -> list[dict]:
        """The lines to be spoken again, as budget.Job has them, checked."""
        result = {}
        for one in wanted:
            number, line = one.get("scene"), one.get("line")
            whole = bool(one.get("whole"))
            if not isinstance(number, int) or not isinstance(line, int):
                raise ToolInputError("again takes a scene and a line, both numbers.")
            scene = scene_of(story, number)
            if not 1 <= line <= len(scene["lines"]):
                raise ToolInputError(
                    f"Scene {number} has the lines 1 to {len(scene['lines'])}. Nothing was made."
                )
            row = runs.scene_of(conversation_id, scene["id"])
            part = budget.part_of(row, line - 1)
            if part is None or part["status"] != "ready":
                raise ToolInputError(
                    f"Line {line} of scene {number} has no voice yet. With scenes: [{number}] its missing voices "
                    "are made. Nothing was made."
                )
            if not whole and not await voices.can_cut_out(
                conversation_id, part, line - 1
            ):
                raise ToolInputError(
                    f"Line {line} of scene {number} can't be cut out of what was spoken with it, {lines_of(part)} "
                    f"({part['characters']} characters). With whole: true all of that is spoken again. Nothing "
                    "was made."
                )
            result[scene["id"], line] = {
                "scene": scene["id"],
                "line": line - 1,
                "text": scene["lines"][line - 1]["text"],
                "whole": whole,
            }
        return list(result.values())

    async def voice(
        scenes: Optional[list[int]] = None, again: Optional[list[dict]] = None
    ) -> str:
        story = load()
        if not story["hasVoices"]:
            raise ToolError(PROBLEMS["unavailable"].capitalize() + ".")
        numbers = scenes or []
        if not scenes and not again:
            numbers = [scene["number"] for scene in story["scenes"]]
        ids = [scene_of(story, n)["id"] for n in numbers]
        lines = await lines_again(story, again or [])

        rows = db.get_story_scenes(conversation_id)
        provider, _ = voices.provider_of(
            voices.settings(conversation_id, story["player"])
        )
        # What the user has already started on the page is theirs
        under_way = {
            r["id"] for r in rows if r["voice"] and runs.current(conversation_id)
        }
        own = budget.Job([i for i in ids if i not in under_way], lines)
        cost = budget.credits(provider, budget.characters(rows, own))
        may = budget.left(conversation_id)
        if not budget.reserve(conversation_id, cost):
            missing = [r["id"] for r in rows if runs.missing_characters([r])]
            budget.propose(
                conversation_id, budget.Job([i for i in ids if i in missing], lines)
            )
            return (
                f"Nothing was made yet. This takes about {cost} credits, and you may spend {may} more without asking. "
                "The user now sees your proposal in this chat, with its price and the buttons Make the voices and No. "
                "If they say yes, the app makes them, without you. End your answer with a sentence about it."
            )

        busy = (states.WAITING, states.WRITING, states.VOICING)

        def done(now: dict) -> bool:
            speaking = any(
                part["again"]
                for scene in now["scenes"]
                for part in scene["parts"]
                for line in lines
                if scene["id"] == line["scene"]
                and part["first"] <= line["line"] <= part["last"]
            )
            return not speaking and all(
                now["scenes"][n - 1]["status"] not in busy for n in numbers
            )

        begun = budget.Begun()
        try:
            await budget.begin(conversation_id, budget.Job(ids, lines), user, begun)
            story = await wait_until(done)
        except asyncio.CancelledError:
            # Stop in the chat: what this answer asked for costs money. What the user started on the
            # page goes on, and a restart of the server only interrupts the voices
            if not answer_runs.server_closing():
                runs.unwant_voices(conversation_id, begun.scenes)
                for line in begun.lines:
                    runs.unwant_again(conversation_id, line["scene"], line["line"])
            raise
        failed = {_name(line): code for line, code in begun.failed}
        for line, take in zip(begun.lines, begun.takes):
            part = part_at(db.get_story_scenes(conversation_id), line)
            if part and part["key"] == take and not part.get("again"):
                failed[_name(line)] = part["error"] or "stopped"
        said = [about_again(story, line, failed) for line in lines]
        if not story["running"]:
            # What wasn't made didn't cost anything
            rows = db.get_story_scenes(conversation_id)
            not_made = [
                line
                for line in lines
                if failed.get(_name(line), "refused") != "refused"
            ]
            rest = budget.characters(rows, budget.Job(own.scenes, not_made))
            budget.give_back(conversation_id, min(cost, budget.credits(provider, rest)))
        if numbers:
            said.append(outcome(story, numbers))
        elif story["error"]:
            said.append(
                f"The work stopped: {_problem(story['error'], story['errorDetail'])}."
            )
        return "\n".join(said)

    def part_at(rows: list[dict], line: dict) -> Optional[dict]:
        row = next((row for row in rows if row["id"] == line["scene"]), None)
        return budget.part_of(row, line["line"])

    def about_again(story: dict, line: dict, failed: dict) -> str:
        scene = next((s for s in story["scenes"] if s["id"] == line["scene"]), None)
        where = f"Line {line['line'] + 1} of scene {scene['number'] if scene else '?'}"
        part = budget.part_of(scene, line["line"])
        if part is None or failed.get(_name(line)) == "changed":
            return f"{where}: changed at the same moment, so it was not spoken again. Read it again."
        code = failed.get(_name(line))
        if code:
            return f"{where}: not spoken again, {not_spoken(code)}. The take before plays on."
        if part["again"]:
            return f"{where}: still being spoken."
        return f"{where}: spoken again. " + (
            f"Take {len(part['takes'])} plays now, the others are kept."
            if len(part["takes"]) > 1
            else "The new take plays now."
        )

    def described(voice: Optional[Voice], known: list[Voice]) -> str:
        """A voice as story_cast takes it: by its name, or by its id if others have the name too."""
        if voice is None:
            return "a voice that isn't there any more"
        alike = [v for v in known if v.name.casefold() == voice.name.casefold()]
        said = voice.name if len(alike) == 1 else f"{voice.id} ({voice.name})"
        return f"{said}: {voice.description}" if voice.description else said

    def in_scenes(numbers: list[int]) -> str:
        """[1, 2, 3, 5] as "scenes 1 to 3, 5"."""
        spans: list[list[int]] = []
        for number in numbers:
            if spans and number == spans[-1][1] + 1:
                spans[-1][1] = number
            else:
                spans.append([number, number])
        said = ", ".join(f"{a}" if a == b else f"{a} to {b}" for a, b in spans)
        return f"scene{'s' if len(numbers) > 1 else ''} {said}"

    async def who_speaks() -> str:
        provider, characters = await cast.characters(conversation_id)
        known = await provider.voices()
        by_id = {voice.id: voice for voice in known}
        if not characters:
            return "Nobody speaks yet: no scene is written."
        used = {who.voice for who in characters}
        other = next((voice.id for voice in known if voice.id not in used), None)
        # What has to be spoken anew is the same with any other voice: theirs, and what can't be cut from it
        takes = await asyncio.gather(
            *(
                cast.price(conversation_id, who.name, other)
                for who in characters
                if other
            )
        )
        said = []
        for number, who in enumerate(characters):
            role = {"narrator": " (tells the story)", "player": " (the player's)"}
            cost = budget.credits(provider, takes[number][0]) if other else None
            said.append(
                f"{who.name}{role.get(who.role, '')}: {described(by_id.get(who.voice), known)}"
                + (" [picked for this story]" if who.chosen else "")
                + (f". Speaks: {who.manner}" if who.manner else "")
                + f". {len(who.lines)} lines in {in_scenes(who.scenes)}"
                + (f", about {cost} credits with another voice" if cost else "")
                + (", another voice costs nothing more now" if cost == 0 else "")
            )
        return "\n".join(said)

    async def look_for(words: str) -> str:
        provider, characters = await cast.characters(conversation_id)
        known = await provider.voices()
        found = cast.matching(known, words)
        if not found:
            kinds = dict.fromkeys(
                word for v in known for word in v.description.split(", ") if word
            )
            return (
                f"None of the {len(known)} voices has all of these words in its name or description. "
                f"Try fewer or others. Words they have: {', '.join([*kinds][:60])}."
            )
        speaks = {}
        for who in characters:
            speaks.setdefault(who.voice, []).append(who.name)
        said = [
            f"- {described(voice, known)}"
            + (f" (speaks {', '.join(speaks[voice.id])})" if voice.id in speaks else "")
            for voice in found[:VOICES_SHOWN]
        ]
        if len(found) > VOICES_SHOWN:
            said.append(f"And {len(found) - VOICES_SHOWN} more: look with more words.")
        return "\n".join(said)

    async def recast(changes: list[dict]) -> str:
        provider, _ = voices.provider_of(voices.settings(conversation_id, None))
        wanted: dict[str, dict] = {}
        for one in changes:
            what = wanted.setdefault(str(one.get("name") or "").strip(), {})
            if one.get("voice"):
                what["voice"] = (await cast.voice_named(provider, str(one["voice"]))).id
            if one.get("manner") is not None:
                manner = " ".join(str(one["manner"]).split())
                what["manner"] = manner[:MANNER_CHARS] or None
        if not all(wanted.values()):
            raise ToolInputError(
                "Every change takes a name with a voice or a manner. Nothing was changed."
            )
        if "manner" in wanted.get(NARRATOR, {}):
            raise ToolInputError(
                "How the narrator tells belongs into the notes (story_change). Nothing was changed."
            )
        before = load()["missing"]["characters"]
        changed = await cast.change(conversation_id, wanted, begin)
        if not changed:
            return "Everybody has that already."
        said = [f"Changed for the whole story: {', '.join(changed)}."]
        if any("manner" in what for what in wanted.values()):
            said.append(
                "How somebody speaks counts for what is written from now on; it changes no voice."
            )
        story = load()
        more = story["missing"]["characters"] - before
        if more > 0:
            which = [
                scene["number"]
                for scene in story["scenes"]
                if any(part["status"] in ("none", "failed") for part in scene["parts"])
            ]
            cost = budget.credits(provider, more)
            said.append(
                "Nothing was made or paid. What they say has no voice until it is made with story_voice, with "
                f"lines around it that can't be cut apart: about {cost} credits more. Voices are missing in "
                f"{in_scenes(which)}. You may spend {budget.left(conversation_id)} credits without asking."
            )
        elif story["missing"]["characters"] == before and any(
            "voice" in what for what in wanted.values()
        ):
            said.append("No audio has to be made anew for it.")
        return "\n".join(said)

    async def casting(
        find: Optional[str] = None, changes: Optional[list[dict]] = None
    ) -> str:
        load()
        try:
            if changes:
                return await recast(changes)
            return await (look_for(find) if find and find.strip() else who_speaks())
        except cast.UnknownName as e:
            _, characters = await cast.characters(conversation_id)
            raise ToolInputError(
                f"Nobody in the scripts is called {e}. There are: {', '.join(who.name for who in characters)}. "
                "Nothing was changed."
            )
        except cast.UnknownVoice as e:
            raise ToolInputError(
                f'There is no voice "{e}", or several have that name. Take a name or id from a look with find. '
                "Nothing was changed."
            )
        except runs.Stopped:
            raise ToolError(
                "The voices were changed at the same moment, so nothing was changed. Try again."
            )
        except SpeechError as e:
            raise ToolError(_problem(e.code).capitalize() + ".")

    def sound_of(scene: dict, line: int, take: int) -> bytes:
        """What was made of a line, as one of its takes."""
        part = budget.part_of(scene, line - 1)
        takes = part["takes"] if part else []
        if not 1 <= take <= len(takes):
            raise ToolInputError(
                f"Line {line} has {'no takes' if not takes else f'the takes 1 to {len(takes)}'}."
            )
        path = voices.audio_path(conversation_id, takes[take - 1]["key"])
        if not path.is_file():
            raise ToolError("The audio of this take isn't there any more.")
        return path.read_bytes()

    async def compared(scene: dict, compare: dict) -> str:
        line, takes = compare.get("line"), compare.get("takes") or []
        quality = str(compare.get("quality") or "").strip()
        if not isinstance(line, int) or len(set(takes)) != 2 or not quality:
            raise ToolInputError(
                "compare takes a line, two of its takes and a quality."
            )
        first, second = takes
        part = budget.part_of(scene, line - 1)
        sounds = [sound_of(scene, line, take) for take in (first, second)]
        said = " ".join(
            one["text"] for one in scene["lines"][part["first"] : part["last"] + 1]
        )
        try:
            which, clear, why = await listen.compare(config, said, quality, *sounds)
        except listen.NotHeard as e:
            return f"Not compared: {listen.why(e.reason)}."
        if not which:
            return (
                f"No difference between take {first} and take {second} of line {line}: neither is {quality} in both "
                "orders they were heard in. The user has to choose."
            )
        winner, other = (first, second) if which == 1 else (second, first)
        if clear:
            return f"Take {winner} of line {line} is clearly {quality} than take {other}: {why}."
        return (
            f"Take {winner} of line {line} may be slightly {quality} than take {other}: {why}. Such a small difference is "
            "also heard between takes that are equal, so leave the choice to the user."
        )

    def numbered(lines: list[int]) -> str:
        return f"line{'s' if len(lines) > 1 else ''} {', '.join(map(str, lines))}"

    def heard_wrong(scene: dict, line: int, row: dict) -> list[str]:
        """What isn't as in the script, of a line that was listened to."""
        words, said = row["words"], []
        if words and words.lower().startswith("missing"):
            return ["it isn't spoken"]
        if words:
            said.append(f"other words, {words}")
        if row["voice"]:
            said.append(
                f"not in {scene['lines'][line]['speaker']}'s voice: {row['voice']}"
            )
        wishes = listen.tags_of(scene["lines"][line]["text"])
        if not listen.mood_fits(row, wishes):
            said.append(
                f"directed as {', '.join(wishes)}, sounds {', '.join(row['mood'])}"
            )
        if row["sound"]:
            said.append(f"the recording: {row['sound']}")
        return said

    async def hear(
        scene: int,
        lines: Optional[list[int]] = None,
        question: Optional[str] = None,
        compare: Optional[dict] = None,
    ) -> str:
        story = load()
        target = scene_of(story, scene)
        if compare:
            return await compared(target, compare)
        voiced = [
            n
            for part in target["parts"]
            if part["status"] == "ready"
            for n in range(part["first"], part["last"] + 1)
        ]
        silent = [n for n in lines or [] if n - 1 not in voiced]
        if silent or not voiced:
            raise ToolInputError(
                f"There is no voice yet for {f'the lines {silent}' if silent else 'this scene'}."
            )
        wanted = sorted({n - 1 for n in lines}) if lines else voiced
        row = runs.scene_of(conversation_id, target["id"])
        if question and question.strip():
            answers = await listen.answer(
                config, conversation_id, row, target["lines"], wanted, question.strip()
            )
            return "\n".join(f"Lines {which}: {said}" for which, said in answers)
        heard, not_heard = await listen.check(
            config, conversation_id, row, target["lines"], wanted
        )
        faults = {n: heard_wrong(target, n, heard[n]) for n in sorted(heard)}
        said = [
            f"Line {n + 1}: {'; '.join(what)}." for n, what in faults.items() if what
        ]
        fine = [n + 1 for n, what in faults.items() if not what]
        if fine:
            said.append(
                f"As in the script, in words, voice and tone, without a gap or a cut word: {numbered(fine)}."
            )
        for reason in dict.fromkeys(not_heard.values()):
            which = [n + 1 for n, why in not_heard.items() if why == reason]
            said.append(f"Not heard, {listen.why(reason)}: {numbered(which)}.")
        return "\n".join(said)

    number = {"type": "integer", "description": "The scene's number, from 1"}
    numbers = {"type": "array", "items": {"type": "integer"}}
    listening = Tool(
        name="story_listen",
        title="Listen",
        description=(
            "Listen to the audio of a scene. Without a question it is compared with the script, line by line: "
            "missing or other words, a wrong voice, whether it sounds as its tags ask for, gaps and cut words. With "
            "a question you get what is heard about it. compare says which of two takes of a line is more "
            "of something. A separate call of your model hears a minute at a time and knows only these lines, not this "
            "conversation. It changes nothing and costs no credits. What was heard is kept until the audio changes."
        ),
        parameters={
            "type": "object",
            "properties": {
                "scene": number,
                "lines": {
                    **numbers,
                    "description": "The numbers of the lines, as in story_read; all of them without it",
                },
                "question": {
                    "type": "string",
                    "description": 'Something that can be heard, asked openly: "How is line 7 spoken?" and not "Is line 7 angry?". Not what could be better: a listener always finds something',
                },
                "compare": {
                    "type": "object",
                    "description": "On its own, with the scene",
                    "properties": {
                        "line": {"type": "integer"},
                        "takes": {
                            **numbers,
                            "description": "The numbers of two takes",
                            "minItems": 2,
                            "maxItems": 2,
                        },
                        "quality": {
                            "type": "string",
                            "description": 'What one of them may be more: "softer", "more nervous". Not "better"',
                        },
                    },
                    "required": ["line", "takes", "quality"],
                },
            },
            "required": ["scene"],
        },
        func=hear,
    )
    return [
        Tool(
            name="story_read",
            title="Read the story",
            description=(
                "The story as it is now. Without scenes: its title, the notes, and all scenes with their messages, "
                "length, state and problems. With scenes: their scripts line by line, with the lines the voice service "
                "refused marked, the takes of lines that were spoken more than once, and what is worth "
                "a listen. The user can change the story on the page too, so read before you change something."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "scenes": {
                        **numbers,
                        "description": "The numbers of the scenes to read",
                    }
                },
                "required": [],
            },
            func=read,
        ),
        Tool(
            name="story_write",
            title="Write scenes",
            description=(
                "Have scenes written anew. Another model writes each of them, with the chat, the notes, the script so "
                "far and your instruction; it doesn't know this conversation, so say everything it needs. For changes "
                "to a whole scene: its length, mood, order, or what is told. Several scenes are written at the same time, "
                "and then joined where they meet. It takes a few minutes, and you get how it went."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "scenes": {**numbers, "description": "The scenes' numbers"},
                    "instruction": {
                        "type": "string",
                        "description": "What should be different, and what has to stay",
                    },
                },
                "required": ["scenes", "instruction"],
            },
            func=write,
        ),
        Tool(
            name="story_edit",
            title="Edit a scene",
            description=(
                "Change single lines of a scene's script yourself, by replacing text: for a word, a line, a tag such "
                "as [teasing], or lines the voice service refused. The script has one line per turn, "
                '"Name: [tag] text", with Narrator for narration. Only what you change has to be spoken anew. Or pick '
                "which take of a line plays, at no cost."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "scene": number,
                    "edits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "old": {
                                    "type": "string",
                                    "description": "The text as it is in the script, there exactly once (without the line's number)",
                                },
                                "new": {
                                    "type": "string",
                                    "description": "What stands there instead; empty deletes it",
                                },
                            },
                            "required": ["old", "new"],
                        },
                    },
                    "takes": {
                        "type": "array",
                        "description": "Lines that were spoken more than once, with the take that is to play",
                        "items": {
                            "type": "object",
                            "properties": {
                                "line": {
                                    "type": "integer",
                                    "description": "The line's number",
                                },
                                "take": {
                                    "type": "integer",
                                    "description": "From 1, the oldest",
                                },
                            },
                            "required": ["line", "take"],
                        },
                    },
                },
                "required": ["scene"],
            },
            func=edit,
        ),
        Tool(
            name="story_change",
            title="Change the story",
            description=(
                "Change the title, the notes for all scenes, or the list of scenes. scenes is the whole new list in "
                "order, also with those that stay: this is how you merge, split, move the bounds of, rename or delete "
                "scenes. A scene whose first and last paragraph stay the same keeps its script and voices, the others "
                "are written, and you get how that went. Every scene that doesn't stay loses its script and voices, "
                "so its number has to be in remove. If goesOn changes, only the end of the scene before and the "
                "start of the scene are written anew: use it when a scene should or shouldn't have an introduction. "
                "back, on its own, takes back all that one of your answers changed, with the voices the scenes had, or "
                "brings it back again. It costs nothing."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "notes": {
                        "type": "string",
                        "description": "The whole notes, in place of the ones before",
                    },
                    "scenes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "first": {
                                    "type": "string",
                                    "description": 'Its first paragraph in the chat, such as "4.1"',
                                },
                                "last": {
                                    "type": "string",
                                    "description": 'Its last paragraph, such as "6.3"',
                                },
                                "title": {
                                    "type": "string",
                                    "description": "One to four words",
                                },
                                "place": {
                                    "type": "string",
                                    "description": "Where and when, short",
                                },
                                "happens": {
                                    "type": "string",
                                    "description": "What happens, in a short sentence",
                                },
                                "goesOn": {
                                    "type": "boolean",
                                    "description": "true: it goes straight on from the scene before, so it has no introduction and no pause. false: something was skipped, so it begins with where and when it is. Without it, that stays as it is",
                                },
                            },
                            "required": ["first", "last", "title", "place", "happens"],
                        },
                    },
                    "remove": {
                        **numbers,
                        "description": "With scenes: the numbers, as they are now, of the scenes that don't stay, because they are deleted, merged, split or get other bounds",
                    },
                    "back": {
                        "type": "integer",
                        "description": "The number of a change, from the list in story_read",
                    },
                    "since": {
                        "type": "string",
                        "enum": ["keep", "take"],
                        "description": "With back, once the user has said it: what becomes of what was changed since then",
                    },
                },
                "required": [],
            },
            func=change,
        ),
        Tool(
            name="story_voice",
            title="Make the voices",
            description=(
                "Have voices made: those that are missing, of these scenes or of all, or lines that have one spoken "
                "again (again), if a line is said wrongly or should sound different. Only this costs the user money. "
                "A small job is done at once, about a minute per scene. For a larger one the app asks the user first, "
                "and you get told. The takes before are kept. What the service refused isn't sent again until its "
                "text or voice is another one."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "scenes": {
                        **numbers,
                        "description": "The scenes whose missing voices are to be made; all of them without scenes and again",
                    },
                    "again": {
                        "type": "array",
                        "description": "Lines to be spoken once more, with the text they have now",
                        "items": {
                            "type": "object",
                            "properties": {
                                "scene": number,
                                "line": {
                                    "type": "integer",
                                    "description": "The line's number, as in story_read",
                                },
                                "whole": {
                                    "type": "boolean",
                                    "description": "true: with all that was spoken together with it, which costs more. Only if the line can't be cut out",
                                },
                            },
                            "required": ["scene", "line"],
                        },
                    },
                },
                "required": [],
            },
            func=voice,
        ),
        Tool(
            name="story_cast",
            title="The voices",
            description=(
                "Who speaks with which voice. Everybody has one voice in the whole story. Without anything: all who "
                "speak, with their voice, how they speak and where. find looks through the voices there are. changes "
                "gives somebody another voice for this story, or says how they speak. It makes no audio and costs "
                "nothing: you get what has to be spoken anew, and story_voice makes it."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "find": {
                        "type": "string",
                        "description": 'Words that all have to be in a voice\'s name or description, such as "female british" or "old"',
                    },
                    "changes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {
                                    "type": "string",
                                    "description": "Who, as in the scripts",
                                },
                                "voice": {
                                    "type": "string",
                                    "description": "The voice's name, or its id if that is shown",
                                },
                                "manner": {
                                    "type": "string",
                                    "description": 'How they speak, for who writes the scenes: "dry, says little, never raises her voice". Empty: nothing said about it',
                                },
                            },
                            "required": ["name"],
                        },
                    },
                },
                "required": [],
            },
            func=casting,
        ),
        *([listening] if config and config.supports_audio else []),
    ]


# How the builder is told what it is: on its own, or as an agent the user picked for its chat, whose
# own prompt comes before
_BUILDER = "You are the builder of a story"
_AGENT_BUILDER = """# The story
In this chat you are the builder of a story"""
_AGENT_RULES = """
- What is said about you above still holds, and what you know about the people and places helps. But here you work on the story with the user: don't play it, and don't tell scenes in your answers.
- The story retells what happened, it isn't part of it: save nothing of it to your memory or knowledge base unless the user asks."""

_HEARS = """- You can listen to the audio with story_listen. Do it when the user asks, when they say that something sounds wrong and you have to find out what or where, and once after a line was spoken again because of a fault that can be heard. Say whether you listened or only read the text.
- What it reports about words, a wrong voice, whispering, laughing and crying is mostly right. A mood heard as one beside it, such as teasing as amused, is no fault. Whether the acting fits, a scene works or a take is better is for the user to say. Have a line spoken again for a fault you can name or because the user wants it, never because another take might be better."""
_DEAF = "- You can't hear the audio. If something sounds wrong, the user has to say what it is."
_OTHERS_HEAR = " If they want you to listen, they can pick a model that can for this chat, below the message field: {models}."

BUILDER = """{{who}}: a roleplay chat between a player and a storyteller is retold as an audio play. It was cut into scenes, notes were written that hold for all of them, each scene was written as a script by another model, and a voice service speaks it. The user sees the story on a page, with this chat beside it, and tells you what should be different.

- Do what the user asks with your tools, then say in a sentence or two what changed. The page shows the scripts, so don't repeat them.
- Use the scenes' numbers and titles when you talk about them.
- Read what you are about to change first: the user can edit everything on the page as well.
- The chat below is the source. {{player}} is the player's character. Paragraphs are numbered [message.paragraph], which is how story_change names where a scene begins and ends.
- The story may leave out, merge, reorder and reword what the chat says, dialogue too. It should sound like a story, not like a chat.
- Voices cost money. Make them when the user asks, or when what they ask for can only be heard with new ones, such as a line of a finished scene that you changed for them. For a large job the app asks the user itself: then end your answer, and don't ask in words as well.
{{hearing}}
- If a line sounds wrong, have that line spoken again and not its scene, and change one thing per try: first only another take, then its tag, then its punctuation or length, then its words. After two or three tries say that it doesn't work, and what else they could do.
- If a voice doesn't fit somebody, story_cast gives them another one, everywhere in the story. You know the voices only by their descriptions, while the user can listen to samples on the page, under Voices. So name two or three that may fit and let them choose, unless they named one or leave it to you. All that this character says is then spoken anew: say what it takes.
- When the voice service refused something, it doesn't say why, and nothing is sent again by itself. Tell the user, and settle with them what to do: other words that keep the moment, another voice, the narrator leading over it, or leaving it out. Then do that and have it spoken.
- If a tool says that something failed, tell the user what and why.
- What you change can be taken back: the user has Undo under your answer, and you have story_change with back. When they want something as it was before, use that instead of writing it again.
- A <story-update> at the start of a message is from the app. It says what changed on the page since your last answer, and the place in the story where the user is or that they ask about. "This", "here" and "that line" mean this place. If the message names another one, that one counts, and a message about the whole story isn't about the place.
- While listening, the user marks lines that aren't right, if they want with a word such as "too loud". The marks are in story_read, and in the <story-update> if they give them to you. When they ask you to go through them, take care of each marked line and of no other: go by the word, and by what you hear if you can listen. If a mark has no word and you can't tell what is wrong, ask. A mark goes by itself once its line has another take or text. If other lines had to be spoken again with it, say which, so that the user can listen to them too. Something wrong that isn't marked you only name.
- When you name a line or scene the user may want to see or hear, write it as a link with its numbers: [Scene 3, line 14](#story:3:14), or [Scene 3](#story:3). It opens the place on the page, and plays from there. Nothing plays or moves by itself.{{rules}}

The chat:

{{chat}}"""


def builder_prompt(
    conversation_id: str,
    agent: bool = False,
    hears: bool = False,
    listeners: Sequence[str] = (),
) -> str:
    """
    The builder's system prompt, with the chat the story is from. For an agent the user picked for
    the builder's chat (agent) it is the section after the agent's own prompt.

    :param hears: The model has story_listen.
    :param listeners: The names of the models that would have it, for one that hasn't.
    """
    hearing = _HEARS if hears else _DEAF
    if not hears and listeners:
        hearing += _OTHERS_HEAR.format(models=", ".join(listeners))
    story = db.get_story(conversation_id)
    player = runs.player_name(story) if story else prompts.PLAYER
    chat = Transcript.load(conversation_id).text(player)
    return (
        BUILDER.replace("{{who}}", _AGENT_BUILDER if agent else _BUILDER)
        .replace("{{rules}}", _AGENT_RULES if agent else "")
        .replace("{{hearing}}", hearing)
        .replace("{{player}}", player)
        .replace("{{chat}}", chat)
    )
