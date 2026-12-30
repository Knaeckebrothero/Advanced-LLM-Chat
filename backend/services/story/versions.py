"""
The way back in a story (docs/stories.md, "Taking something back").

A version is what an answer of the builder changed: the story as it was before its first change,
and how the answer left it. Taking it back puts the scenes, the title and the notes it changed back
to what they were, and keeps what was there in their place, so that the same step brings it back.
New messages of the chat that are added to the story are such a change, too.

Every scene has the number of the change that made it as it is (story_scenes.change): the id of a
version, or for a change by hand another number of the same sequence. A scene that goes back to an
earlier text gets the number it had with it. So a scene is still as an answer left it if it has the
number it had then, whatever the writers and the voice service did to it in the meantime, and
everything else was changed since, which nobody takes back without being asked. A scene that was
joined with a changed one has that one's number (runs._join()), and goes back with it.

What is compared are marks: {"title", "notes" (a hash), "cut_until", "scenes": [[id, change], ...]}.
"""

import hashlib
import logging
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from backend.database import db
from backend.database.tables import story_scenes
from backend.services import answer_runs
from backend.services.memory_snapshot import noted
from backend.services.story import voices

log = logging.getLogger(__name__)

# How many versions of a story are kept, with their audio
KEPT = 20
# What a version holds of a scene: everything but that its voices are to be made, since going back
# must never start anything that costs money
SCENE_COLUMNS = [
    column.name
    for column in story_scenes.c
    if column.name not in ("conversation_id", "position", "voice")
]
TEXTS = ("title", "notes", "cut_until")

NOTE_START = "<story-update>"
NOTE_END = "</story-update>"


class ChangedSince(Exception):
    """Something the change touched was changed again since, so somebody has to be asked."""

    def __init__(self, since: "Since"):
        super().__init__("changed since")
        self.since = since


class NoVersion(Exception):
    """There is no such version (any more), or its answer is still being written."""


@dataclass
class Since:
    """What was changed since a change, and stands in its way back."""

    scenes: list[int] = field(default_factory=list)  # Their ids
    gone: list[int] = field(default_factory=list)  # Of scenes that aren't there now
    texts: list[str] = field(default_factory=list)  # "title", "notes"
    # Scenes came or went both with the change and since: all of the story goes back, or nothing
    whole: bool = False
    # Everything the change made was changed since: keeping that leaves nothing to go back
    all: bool = False

    def __bool__(self) -> bool:
        return bool(self.scenes or self.gone or self.texts or self.whole)


# =========================================================================
# Comparing
# =========================================================================


def _held(story: dict, scenes: list[dict]) -> dict:
    """A story as a version holds it."""
    return {
        **{name: story[name] for name in TEXTS},
        "scenes": [{name: scene[name] for name in SCENE_COLUMNS} for scene in scenes],
    }


def _marks(held: dict) -> dict:
    return {
        "title": held["title"],
        "notes": held["notes"]
        and hashlib.sha256(held["notes"].encode()).hexdigest()[:16],
        "cut_until": held["cut_until"],
        "scenes": [[scene["id"], scene["change"]] for scene in held["scenes"]],
    }


def _files(held: dict) -> list[str]:
    """The parts whose audio this story needs, also to go back in a scene."""
    return sorted(
        {
            part["key"]
            for scene in held["scenes"]
            for parts in (scene["parts"], (scene["earlier"] or {}).get("parts"))
            for part in parts or []
        }
    )


@dataclass
class _Compared:
    swapped: set[int]  # The scenes the change made another text of
    relisted: bool  # Scenes came or went with it
    since: Since


def _compare(version: dict, now: dict) -> _Compared:
    """:param now: The marks of the story as it is."""
    was, left, is_now = (
        dict(map(tuple, marks["scenes"]))
        for marks in (version["was"], version["left_as"], now)
    )
    own = version["id"]

    def as_left(scene_id: int) -> bool:
        return is_now[scene_id] in (left.get(scene_id), own)

    swapped = {
        scene_id
        for scene_id in was.keys() & left.keys()
        if was[scene_id] != left[scene_id]
        or (is_now.get(scene_id) == own and was[scene_id] != own)
    }
    relisted = list(was) != list(left)
    since = Since(
        scenes=[
            scene_id
            for scene_id in is_now
            if (scene_id in swapped or (scene_id in left and scene_id not in was))
            and not as_left(scene_id)
        ],
        gone=[scene_id for scene_id in left if scene_id in swapped - is_now.keys()],
        texts=[
            name
            for name in ("title", "notes")
            if version["was"][name] != version["left_as"][name]
            and now[name] != version["left_as"][name]
        ],
    )
    since.whole = relisted and (
        list(is_now) != list(left)
        or any(scene_id not in was for scene_id in since.scenes)
    )
    texts = [
        name
        for name in ("title", "notes")
        if version["was"][name] != version["left_as"][name]
    ]
    since.all = (
        bool(since)
        and not relisted
        and swapped <= {*since.scenes, *since.gone}
        and texts == since.texts
    )
    return _Compared(swapped, relisted, since)


def _now(conversation_id: str) -> tuple[dict, dict]:
    """The story as it is, and its marks."""
    held = _held(
        db.get_story(conversation_id) or dict.fromkeys(TEXTS),
        db.get_story_scenes(conversation_id),
    )
    return held, _marks(held)


# =========================================================================
# Changes
# =========================================================================


def begin(conversation_id: str, message_id: Optional[int]) -> int:
    """
    Keep the story as it is, before it is changed.

    :param message_id: The answer that changes it, None for new messages.
    :return: The version's id, the number for the scenes that are changed now.
    """
    held, marks = _now(conversation_id)
    return db.add_story_version(
        conversation_id,
        KEPT,
        message_id=message_id,
        other=held,
        was=marks,
        files=_files(held),
    )


def end(conversation_id: str, version_id: int) -> None:
    """The change is complete: note how it left the story, and what it was, if anything."""
    version = db.get_story_version(conversation_id, version_id)
    if version is None or version["left_as"] is not None:
        return
    held, marks = _now(conversation_id)
    before = {scene["id"]: scene for scene in version["other"]["scenes"]}
    there = {scene["id"] for scene in held["scenes"]}
    scenes = [
        {
            "id": scene["id"],
            "number": number,
            "title": scene["title"],
            "how": "changed" if scene["id"] in before else "new",
        }
        for number, scene in enumerate(held["scenes"], 1)
        if scene["change"] == version_id
    ] + [
        {"id": scene_id, "number": number, "title": scene["title"], "how": "gone"}
        for number, (scene_id, scene) in enumerate(before.items(), 1)
        if scene_id not in there
    ]
    what = {
        "title": version["was"]["title"] != marks["title"],
        "notes": version["was"]["notes"] != marks["notes"],
        "scenes": scenes,
    }
    if not any(what.values()):
        db.delete_story_version(version_id)
        return
    # What was changed by hand meanwhile isn't its own: a scene as it was before, or one that the
    # list didn't have
    marks["scenes"] = [
        [
            scene_id,
            change
            if change == version_id or scene_id not in before
            else before[scene_id]["change"],
        ]
        for scene_id, change in marks["scenes"]
        if change == version_id or scene_id in before
    ]
    db.update_story_version(version_id, left_as=marks, what=what)


def answer_ended(message_id: int) -> None:
    """An answer was stored: if it changed a story, that change is complete."""
    try:
        for version in db.get_open_story_versions(message_id):
            end(version["conversation_id"], version["id"])
    except (
        Exception
    ) as e:  # The answer is stored all the same, and changes() ends it later
        log.error(f"The changes of answer {message_id} stay open: {e}", exc_info=True)


def answer_replaced(message_id: int) -> None:
    """An answer is written anew under its id: what the one before changed isn't the new one's."""
    db.release_story_versions(message_id)


def changes(conversation_id: str) -> list[dict]:
    """What can be taken back, or brought back, oldest first; see StoryChanged in the API."""
    versions = db.get_story_versions(conversation_id)
    if any(version["left_as"] is None for version in versions):
        # Without its answer the server was restarted in the middle of it
        builder = db.get_story_builder(conversation_id)
        if not (builder and answer_runs.running(builder["id"])):
            for version in versions:
                end(conversation_id, version["id"])
            versions = db.get_story_versions(conversation_id)
    versions = [version for version in versions if version["left_as"] is not None]
    if not versions:
        return []
    held, now = _now(conversation_id)
    titles = {scene["id"]: scene["title"] for scene in held["scenes"]}
    result = []
    for version in versions:
        since, what = _compare(version, now).since, version["what"]
        known = {scene["id"]: scene["title"] for scene in what["scenes"]}
        result.append(
            {
                "id": version["id"],
                "messageId": version["message_id"],
                "takenBack": version["taken_back"],
                "title": what["title"],
                "notes": what["notes"],
                "scenes": what["scenes"],
                "since": {
                    "scenes": [titles[scene_id] for scene_id in since.scenes]
                    + [known.get(scene_id, "") for scene_id in since.gone],
                    "texts": since.texts,
                    "whole": since.whole,
                    "all": since.all,
                },
            }
        )
    return result


# =========================================================================
# Going back
# =========================================================================


def turn(conversation_id: str, version_id: int, since: str, by_user: bool) -> bool:
    """
    Take a change back, or bring it back if it was. Nothing is asked of a model or the voice
    service: every scene comes with the voices it had. Nothing awaits in here, so nobody can change
    the story in between.

    :param since: What becomes of what was changed since: 'ask' (nothing happens, ChangedSince),
        'keep' it, or 'take' it back as well.
    :param by_user: On the page: the builder is told with the next message (with_notes()).
    :return: Whether it is taken back now.
    :raises NoVersion:
    :raises ChangedSince: Also for 'keep', if it is all or nothing, or nothing would go back.
    """
    version = db.get_story_version(conversation_id, version_id)
    if version is None or version["left_as"] is None:
        raise NoVersion(version_id)
    held, now = _now(conversation_id)
    compared = _compare(version, now)
    asks = since == "ask" or compared.since.whole or compared.since.all
    if compared.since and since != "take" and asks:
        raise ChangedSince(compared.since)
    everything = since == "take" and (compared.since.whole or compared.since.gone)

    other = version["other"]
    before = {scene["id"]: scene for scene in other["scenes"]}
    there = {scene["id"]: scene for scene in held["scenes"]}
    goes_back = compared.swapped - (
        set() if since == "take" else set(compared.since.scenes)
    )
    if everything or compared.relisted:
        order = list(before)
    else:
        order = list(there)
    rows = [
        _put_back(before[scene_id], there)
        if everything or scene_id in goes_back or scene_id not in there
        else {"id": scene_id}
        for scene_id in order
    ]
    texts = {
        name: other[name]
        for name in TEXTS
        if everything
        or (
            version["was"][name] != version["left_as"][name]
            and (since == "take" or now[name] == version["left_as"][name])
        )
    }
    db.set_story_scenes(conversation_id, rows, **texts)
    db.update_story_version(
        version_id,
        other=held,
        was=now,
        files=_files(held),
        left_as=_now(conversation_id)[1],
        # What stayed as it was isn't a part of it any more
        what={
            **{
                name: version["what"][name] and name in texts
                for name in ("title", "notes")
            },
            "scenes": [
                scene
                for scene in version["what"]["scenes"]
                if everything or scene["how"] != "changed" or scene["id"] in goes_back
            ],
        },
        taken_back=not version["taken_back"],
        # Taken back and brought back again: there is nothing to tell
        untold=by_user and not version["untold"],
    )
    return not version["taken_back"]


def _put_back(scene: dict, there: dict[int, dict]) -> dict:
    """The columns of a scene as it was, with the voices that were made of its text since."""
    same = there.get(scene["id"])
    if same and same["script"] == scene["script"] and same["parts"]:
        parts = same["parts"]
    else:
        parts = voices.calm(voices.found_again(scene["parts"], there.values()))
    return {**scene, "parts": parts, "voice": False}


# =========================================================================
# What the builder is told
# =========================================================================


def named(change: dict) -> str:
    """What was changed, in words: "scene 3 (The Lamp), the notes"."""
    said = [
        f"scene {scene['number']} ({scene['title']})"
        + {"new": ", new", "gone": ", removed"}.get(scene["how"], "")
        for scene in change["scenes"]
    ]
    said += [f"the {name}" for name in ("title", "notes") if change[name]]
    return "; ".join(said)


def _note(told: list[dict], answered: Optional[str]) -> str:
    """:param answered: What the user said to a proposal, see _answered()."""
    lines = []
    if told:
        lines = [
            "On the story's page, the user did this to what you had changed, before writing this "
            "message:",
            *(
                f"- {'Took back' if version['taken_back'] else 'Brought back'}: {named(version['what'])}"
                for version in told
            ),
        ]
    if answered:
        lines.append(answered)
    return "\n".join([NOTE_START, *lines, NOTE_END])


def _answered(conversation_id: str) -> Optional[str]:
    """What the user said to the builder's proposal to make voices (budget.py), if it wasn't told."""
    proposal = (db.get_story(conversation_id) or {}).get("proposal") or {}
    if proposal.get("state") not in ("yes", "no"):
        return None
    scenes = db.get_story_scenes(conversation_id)
    numbers = {scene["id"]: number for number, scene in enumerate(scenes, 1)}
    about = [f"scene {numbers[i]}" for i in proposal["scenes"] if i in numbers]
    about += [
        f"line {line['line'] + 1} of scene {numbers[line['scene']]} again"
        for line in proposal["lines"]
        if line["scene"] in numbers
    ]
    said = (
        "yes, and the app had them made or is at it"
        if proposal["state"] == "yes"
        else "no, so nothing was made"
    )
    return f"To the voices you proposed ({', '.join(about) or 'of scenes that are gone'}) the user said {said}."


def with_notes(
    entries: List[Tuple[int, dict]], conversation_id: str, store: bool = True
) -> List[Tuple[int, dict]]:
    """
    The history of the builder's chat (message id, message) with the notes its user messages were
    sent with, and a note for the newest one if the user took something back, or answered a
    proposal, since the last answer.
    As memory_snapshot.with_notes(): a note stays with its message, so the history stays as the
    model saw it. Any other conversation's history is left as it is.
    """
    story_of = (db.get_conversation_by_id(conversation_id) or {}).get("story_of")
    if not story_of:
        return entries
    asked = [
        message_id for message_id, message in entries if message.get("role") == "user"
    ]
    notes = db.get_story_notes(asked)
    if asked and asked[-1] not in notes:
        untold = [v for v in db.get_story_versions(story_of) if v["untold"]]
        answered = _answered(story_of)
        if untold or answered:
            notes[asked[-1]] = _note(untold, answered)
            if store:
                db.save_story_note(asked[-1], conversation_id, notes[asked[-1]])
                if answered:
                    db.update_story(story_of, proposal=None)
                for version in untold:
                    db.update_story_version(version["id"], untold=False)
    return [
        (
            message_id,
            {**message, "content": noted(message["content"], notes[message_id])},
        )
        if message_id in notes and message.get("role") == "user"
        else (message_id, message)
        for message_id, message in entries
    ]
