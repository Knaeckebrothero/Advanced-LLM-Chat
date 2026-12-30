"""
The tools of a story's builder (docs/stories.md, "The builder"): the agent in the chat beside a
story, which changes it as the user asks. They work on the same story as the buttons of the page.

The scenes have the numbers the page shows, from 1. Writing and voices are made by the story's task
(backend/services/story/runs.py); the tools wait for it, so the builder can say how it went.
"""

import asyncio
import time
from typing import Callable, Optional

from backend.database import db
from backend.llm.tools import Tool, ToolError, ToolInputError
from backend.services import answer_runs
from backend.services.speech.script import parse_script
from backend.services.story import prompts, runs, versions, voices
from backend.services.story import state as states
from backend.services.story.transcript import Transcript
from backend.services.story.transcript import bounds as places

# How long a tool waits for the story's task; it goes on after that
WAIT_SECONDS = 900
POLL_SECONDS = 1
# How many of the last changes story_read shows, of those that can be taken back
CHANGES_SHOWN = 8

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


def story_tools(
    conversation_id: str, user: dict, answer_id: Optional[int] = None
) -> list[Tool]:
    """
    The builder's tools, bound to the story of a conversation and to its user, for one answer.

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
                    f"The missing voices take about {story['missing']['credits']} credits."
                )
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
        cast = voices.cast(voices.settings(conversation_id, story["player"]))
        for number in scenes:
            scene = scene_of(story, number)
            said.append(line_about(scene))
            for n, line in enumerate(parse_script(scene["script"] or "", cast)):
                mark = any(a <= n <= b for a, b in refused_lines(scene))
                said.append(
                    f"{n + 1}{' (refused)' if mark else ''}| {line.speaker}: {line.text}"
                )
            said.append("")
        return "\n".join(said).strip()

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
            return turn_back(story, back, since)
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

    def turn_back(story: dict, number: int, since: str) -> str:
        known = next((c for c in story["changes"] if c["id"] == number), None)
        if known is None:
            raise ToolInputError(
                f"There is no change {number}. story_read shows those that can be taken back."
            )
        if since not in ("ask", "keep", "take"):
            raise ToolInputError("since is keep or take.")
        try:
            taken_back = runs.turn_back(conversation_id, number, since)
        except versions.ChangedSince:
            others = known["since"]
            what = [f'"{title}"' for title in others["scenes"]]
            what += [f"the {name}" for name in others["texts"]]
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
        known = next(c for c in after["changes"] if c["id"] == number)
        missing = after["missing"]["characters"] and after["hasVoices"]
        return (
            f"{'Taken back' if taken_back else 'Brought back'}: {versions.named(known)}. The scenes have the voices "
            f"they had with that text{', some of which are missing' if missing else ''}."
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

    async def edit(scene: int, edits: list[dict]) -> str:
        story = load()
        target = scene_of(story, scene)
        script = target["script"]
        if not script:
            raise ToolError(f"Scene {scene} isn't written yet.")
        for number, change_ in enumerate(edits, 1):
            old, new = str(change_.get("old") or ""), str(change_.get("new") or "")
            if not old or script.count(old) != 1:
                raise ToolInputError(
                    f"Edit {number}: its old text is {'missing' if not old else f'there {script.count(old)} times'}. "
                    "It has to be there exactly once, as in the script. Nothing was changed."
                )
            script = script.replace(old, new)
        if not parse_script(script):
            raise ToolInputError("Nothing would be left of the scene.")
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

    async def voice(scenes: Optional[list[int]] = None) -> str:
        story = load()
        if not story["hasVoices"]:
            raise ToolError(PROBLEMS["unavailable"].capitalize() + ".")
        numbers = scenes or [scene["number"] for scene in story["scenes"]]
        ids = [scene_of(story, n)["id"] for n in numbers]
        asked = runs.want_voices(conversation_id, ids)
        runs.start(conversation_id, user)
        busy = (states.WAITING, states.WRITING, states.VOICING)
        try:
            story = await wait_until(
                lambda s: all(s["scenes"][n - 1]["status"] not in busy for n in numbers)
            )
        except asyncio.CancelledError:
            # Stop in the chat: what this answer asked for costs money. What the user started on the
            # page goes on, and a restart of the server only interrupts the voices
            if not answer_runs.server_closing():
                runs.unwant_voices(conversation_id, asked)
            raise
        return outcome(story, numbers)

    number = {"type": "integer", "description": "The scene's number, from 1"}
    numbers = {"type": "array", "items": {"type": "integer"}}
    return [
        Tool(
            name="story_read",
            title="Read the story",
            description=(
                "The story as it is now. Without scenes: its title, the notes, and all scenes with their messages, "
                "length, state and problems. With scenes: their scripts line by line, with the lines the voice service "
                "refused marked. The user can change the story on the page too, so read before you change something."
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
                '"Name: [tag] text", with Narrator for narration.'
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
                },
                "required": ["scene", "edits"],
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
                "Have the voices made that are missing, of these scenes or of all. The voice service costs the user "
                "money, so only when they ask for it. A part it refused isn't sent again until its text is changed. "
                "It takes about a minute per scene."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "scenes": {
                        **numbers,
                        "description": "The scenes' numbers; all of them without it",
                    }
                },
                "required": [],
            },
            func=voice,
        ),
    ]


# How the builder is told what it is: on its own, or as an agent the user picked for its chat, whose
# own prompt comes before
_BUILDER = "You are the builder of a story"
_AGENT_BUILDER = """# The story
In this chat you are the builder of a story"""
_AGENT_RULES = """
- What is said about you above still holds, and what you know about the people and places helps. But here you work on the story with the user: don't play it, and don't tell scenes in your answers.
- The story retells what happened, it isn't part of it: save nothing of it to your memory or knowledge base unless the user asks."""

BUILDER = """{{who}}: a roleplay chat between a player and a storyteller is retold as an audio play. It was cut into scenes, notes were written that hold for all of them, each scene was written as a script by another model, and a voice service speaks it. The user sees the story on a page, with this chat beside it, and tells you what should be different.

- Do what the user asks with your tools, then say in a sentence or two what changed. The page shows the scripts, so don't repeat them.
- Use the scenes' numbers and titles when you talk about them.
- Read what you are about to change first: the user can edit everything on the page as well.
- The chat below is the source. {{player}} is the player's character. Paragraphs are numbered [message.paragraph], which is how story_change names where a scene begins and ends.
- The story may leave out, merge, reorder and reword what the chat says, dialogue too. It should sound like a story, not like a chat.
- Voices cost money. Make them only when the user asks. One exception: after you reworded lines the voice service refused, have that scene spoken again, since that is what it was for.
- When the service refused lines, it doesn't say why. Offer to reword them so that the moment stays, or to let the narrator lead over it.
- If a tool says that something failed, tell the user what and why.
- What you change can be taken back: the user has Undo under your answer, and you have story_change with back. When they want something as it was before, use that instead of writing it again. A <story-update> at the start of a message is from the app and says what they took back themselves.{{rules}}

The chat:

{{chat}}"""


def builder_prompt(conversation_id: str, agent: bool = False) -> str:
    """
    The builder's system prompt, with the chat the story is from. For an agent the user picked for
    the builder's chat (agent) it is the section after the agent's own prompt.
    """
    story = db.get_story(conversation_id)
    player = runs.player_name(story) if story else prompts.PLAYER
    chat = Transcript.load(conversation_id).text(player)
    return (
        BUILDER.replace("{{who}}", _AGENT_BUILDER if agent else _BUILDER)
        .replace("{{rules}}", _AGENT_RULES if agent else "")
        .replace("{{player}}", player)
        .replace("{{chat}}", chat)
    )
