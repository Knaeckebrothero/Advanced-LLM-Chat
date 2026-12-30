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

A change of the story's voices (stories.speech) is one of the story, like the title: it changes no
scene, so it goes back without what was written since, and the other way round. runs.turn_back() then
gives every scene the audio it has with these voices.

What is compared are marks: {"title", "notes" and "speech" (hashes), "cut_until",
"scenes": [[id, change], ...]}. A version from before a story had voices of its own has no "speech".
"""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Optional

from backend.database import db
from backend.database.tables import story_scenes
from backend.services import answer_runs
from backend.services.story import voices

# How many versions of a story are kept, with their audio
KEPT = 20
# What a version holds of a scene: everything but that its voices are to be made, since going back
# must never start anything that costs money
SCENE_COLUMNS = [
    column.name
    for column in story_scenes.c
    if column.name not in ("conversation_id", "position", "voice")
]
TEXTS = ("title", "notes", "cut_until", "speech")
# Those of them somebody can want to keep
OWN_TEXTS = ("title", "notes", "speech")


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
    texts: list[str] = field(default_factory=list)  # Of OWN_TEXTS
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
        "speech": held.get("speech")
        and hashlib.sha256(
            json.dumps(held["speech"], sort_keys=True).encode()
        ).hexdigest()[:16],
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


def _changes(version: dict, name: str) -> bool:
    """Whether the change made another one of TEXTS."""
    return version["was"].get(name) != version["left_as"].get(name)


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
            for name in OWN_TEXTS
            if _changes(version, name) and now[name] != version["left_as"].get(name)
        ],
    )
    since.whole = relisted and (
        list(is_now) != list(left)
        or any(scene_id not in was for scene_id in since.scenes)
    )
    texts = [name for name in OWN_TEXTS if _changes(version, name)]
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


def not_its_own(conversation_id: str, name: str, before, now) -> None:
    """
    One of OWN_TEXTS is another one, and not by an answer that is being written: its change began
    with that, and doesn't take it back.
    """
    for known in db.get_story_versions(conversation_id):
        if known["left_as"] is not None:
            continue
        version = db.get_story_version(conversation_id, known["id"])
        if version["other"].get(name) == before:
            other = {**version["other"], name: now}
            db.update_story_version(known["id"], other=other, was=_marks(other))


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
        # The names of those who speak with another voice
        "voices": voices.others_speak(version["other"].get("speech"), held["speech"]),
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
                "voices": what.get("voices") or [],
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
    :param by_user: On the page: the builder is told with the next message (told.py).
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
    texts = {
        name: other[name]
        for name in TEXTS
        if name in other
        and (
            everything
            or (
                _changes(version, name)
                and (since == "take" or now[name] == version["left_as"].get(name))
            )
        )
    }
    speaks_as_then = "speech" in texts and texts["speech"] != held["speech"]
    rows = [
        _put_back(before[scene_id], there, speaks_as_then)
        if everything or scene_id in goes_back or scene_id not in there
        else _voices_back(before.get(scene_id), there[scene_id])
        if speaks_as_then
        else {"id": scene_id}
        for scene_id in order
    ]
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
            "voices": (version["what"].get("voices") or [])
            if "speech" in texts
            else [],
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


def _says_the_same(one: dict, other: dict) -> bool:
    """The same words with the same voices, however they are cut into parts."""
    ours, theirs = (
        [line for part in scene["parts"] or [] for line in part["lines"]]
        for scene in (one, other)
    )
    return one["script"] == other["script"] and ours == theirs


def _voices_back(scene: Optional[dict], there: dict) -> dict:
    """The columns of a scene that stays, when the story speaks with the voices it had again."""
    if (
        scene is None
        or not scene["parts"]
        or scene["script"] != there["script"]
        or _says_the_same(scene, there)  # Nobody in it had another voice
    ):
        return {"id": there["id"]}
    parts = voices.calm(voices.found_again(scene["parts"], [there]))
    return {"id": there["id"], "parts": parts, "voice": False}


def _put_back(scene: dict, there: dict[int, dict], speaks_as_then: bool) -> dict:
    """The columns of a scene as it was, with the voices that were made of its text since."""
    same = there.get(scene["id"])
    if (
        same
        and same["script"] == scene["script"]
        and same["parts"]
        and (not speaks_as_then or _says_the_same(scene, same))
    ):
        parts = same["parts"]
    else:
        parts = voices.calm(voices.found_again(scene["parts"], there.values()))
    return {**scene, "parts": parts, "voice": False}


def named(change: dict) -> str:
    """What was changed, in words: "scene 3 (The Lamp), the notes"."""
    said = [
        f"scene {scene['number']} ({scene['title']})"
        + {"new": ", new", "gone": ", removed"}.get(scene["how"], "")
        for scene in change["scenes"]
    ]
    said += [f"the {name}" for name in ("title", "notes") if change[name]]
    if change.get("voices"):
        said.append(f"the voice of {' and '.join(change['voices'])}")
    return "; ".join(said)
