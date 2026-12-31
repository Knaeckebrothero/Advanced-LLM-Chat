"""
What the builder of a story is told with the user's messages (docs/stories.md, "What it is told"):
what the user did on the page since its last answer, the marks they give it, and the place in the
story a message is about.

Such a note stays with its message, as the memory notes do (memory_snapshot.with_notes()), so the
history stays as the model saw it and the provider's cache holds.

To see what became another one, the story remembers how the builder knows it (stories.known): as it
was when it was told last, with what it changed itself since.
"""

import logging
from typing import Iterable, List, Optional, Tuple

from backend.database import db
from backend.services.memory_snapshot import noted
from backend.services.story import marks, versions, voices
from backend.services.story import state as states

log = logging.getLogger(__name__)

NOTE_START = "<story-update>"
NOTE_END = "</story-update>"
# Of more scenes with the same change than this, it is only told how many
NAMED = 8
# With more other lines than this a scene was written anew, and they aren't named
LINES_NAMED = 6


# =========================================================================
# What it knows
# =========================================================================


def _known(story: dict) -> dict:
    """What is remembered of a story to see later what became another one."""
    return {
        "title": story["title"],
        "notes": story["notesVersion"],
        "speech": story["speech"],
        "scenes": {
            str(scene["id"]): {
                "title": scene["title"],
                "script": scene["scriptVersion"],
                "lines": [
                    states.text_version(marks.said(line)) for line in scene["lines"]
                ],
                "takes": [line["made"] for line in scene["lines"]],
            }
            for scene in story["scenes"]
        },
    }


def _learn(
    story: dict, known: Optional[dict], scenes: Iterable[int], texts: Iterable[str]
) -> None:
    """
    It knows how these became what they are now: it changed them, or is told in another way. And it
    knows the takes of every text it knows.

    :param known: What it knew, None before its first answer.
    :param scenes: Their ids, also of scenes that are gone.
    :param texts: "title", "notes", "speech" (the voices).
    """
    if known is None:
        return
    now, learned = _known(story), {str(scene_id) for scene_id in scenes}
    kept = {
        scene_id: scene
        for scene_id, scene in known["scenes"].items()
        if scene_id not in learned
    }
    for scene_id, scene in now["scenes"].items():
        same = kept.get(scene_id, {}).get("script") == scene["script"]
        if scene_id in learned or same:
            kept[scene_id] = scene
    db.update_story(
        story["conversationId"],
        known={**known, **{name: now[name] for name in texts}, "scenes": kept},
    )


def turned_back(before: dict, after: dict) -> None:
    """A change was taken back or brought back: it did that itself, or is told so (_turned())."""
    scripts = {scene["id"]: scene["scriptVersion"] for scene in before["scenes"]}
    now = {scene["id"]: scene["scriptVersion"] for scene in after["scenes"]}
    known = (db.get_story(after["conversationId"]) or {}).get("known")
    _learn(
        after,
        known,
        [i for i in {*scripts, *now} if scripts.get(i) != now.get(i)],
        [
            name
            for name, version in (
                ("title", "title"),
                ("notes", "notesVersion"),
                ("speech", "speech"),
            )
            if before[version] != after[version]
        ],
    )


def answer_ended(conversation_id: str, message_id: int) -> None:
    """An answer is stored, in any chat: if it is a builder's, what it changed is complete."""
    try:
        story_of = _story_of(conversation_id)
        if not story_of:
            return
        for version in db.get_open_story_versions(message_id):
            versions.end(version["conversation_id"], version["id"])
        story, known = states.state(story_of), db.get_story(story_of)["known"]
        mine = [c for c in story["changes"] if c["messageId"] == message_id]
        _learn(
            story,
            known,
            [scene["id"] for change in mine for scene in change["scenes"]],
            [
                name
                for name, what in (
                    ("title", "title"),
                    ("notes", "notes"),
                    ("speech", "voices"),
                )
                if any(change[what] for change in mine)
            ],
        )
    except Exception as e:
        # The answer is stored all the same, and versions.changes() ends the change later
        log.error(f"The changes of answer {message_id} stay open: {e}", exc_info=True)


def keep_links(conversation_id: str, message_id: int, answer: str) -> None:
    """An answer is stored: keep where its links lead, which the numbers in them won't say for long."""
    try:
        story_of = _story_of(conversation_id) if "#story:" in (answer or "") else None
        links = marks.links_in(answer, states.state(story_of)) if story_of else []
        if links:
            # An earlier version of the answer may still be shown
            before = db.get_story_places([message_id]).get(message_id) or {}
            by_link = {
                link["link"]: link for link in [*before.get("links", []), *links]
            }
            db.save_story_place(
                message_id, conversation_id, {"links": list(by_link.values())}
            )
    except Exception as e:
        log.error(f"The links of answer {message_id} are not kept: {e}", exc_info=True)


def keep_place(conversation_id: str, message_id: int, wanted: dict) -> Optional[dict]:
    """The user sent a message to a builder: keep the place it is about, and give it back."""
    story_of = _story_of(conversation_id)
    story = states.state(story_of) if story_of else None
    place = marks.place_of(story, wanted) if story else None
    if place:
        db.save_story_place(message_id, conversation_id, {"place": place})
    return place


def _story_of(conversation_id: str) -> Optional[str]:
    """The conversation whose story this chat's builder works on; None for any other chat."""
    return (db.get_conversation_by_id(conversation_id) or {}).get("story_of")


# =========================================================================
# What it is told
# =========================================================================


def _happened(known: Optional[dict], story: dict) -> list[str]:
    """What became another one on the page since it knew the story."""
    if known is None:
        return []
    now = _known(story)
    # What it knew before there was this isn't known
    speak = (
        voices.others_speak(known["speech"], now["speech"]) if "speech" in known else []
    )
    named = {str(s["id"]): f"{s['number']} ({s['title']})" for s in story["scenes"]}
    new, other, takes = [], [], []
    for scene_id, scene in now["scenes"].items():
        before = known["scenes"].get(scene_id)
        if before is None:
            new.append(named[scene_id])
        elif before["script"] != scene["script"]:
            # Before there was this the lines weren't kept
            lines = [
                str(number)
                for number, line in enumerate(scene["lines"], 1)
                if "lines" in before and line not in before["lines"]
            ]
            few = 0 < len(lines) <= LINES_NAMED
            where = f"; line {', '.join(lines)})" if few else ")"
            other.append(named[scene_id][:-1] + where)
        else:
            lines = [
                str(number)
                for number, (was, plays) in enumerate(
                    zip(before["takes"], scene["takes"]), 1
                )
                if was and plays and was != plays
            ]
            if lines and not speak:  # Else that is why
                takes.append(
                    f"- Another take plays now: line {', '.join(lines)} of scene {named[scene_id]}"
                )
    gone = [
        scene["title"]
        for scene_id, scene in known["scenes"].items()
        if scene_id not in now["scenes"]
    ]
    said = []
    for what, scenes in (("New", new), ("Another text", other), ("Gone", gone)):
        if len(scenes) > NAMED:
            said.append(f"- {what}: {len(scenes)} scenes")
        elif scenes:
            said.append(
                f"- {what}: scene{'s' if len(scenes) > 1 else ''} {', '.join(scenes)}"
            )
    if speak:
        said.append(
            f"- Another voice, or how they speak: {', '.join(speak)}. The lines around theirs can "
            "have another take as well"
        )
    said += takes
    if known["notes"] != now["notes"]:
        said.append("- Another text: the notes")
    if known["title"] != now["title"]:
        said.append(f'- Another title: "{story["title"]}"')
    return said


def _turned(untold: list[dict]) -> list[str]:
    """What the user took back of its changes, or brought back."""
    return [
        f"- {'Took back' if version['taken_back'] else 'Brought back'}: {versions.named(version['what'])}"
        for version in untold
    ]


def _answered(row: dict, story: dict) -> Optional[str]:
    """What the user said to its proposal to make voices (budget.py), if it wasn't told."""
    proposal = row["proposal"] or {}
    if proposal.get("state") not in ("yes", "no"):
        return None
    numbers = {scene["id"]: scene["number"] for scene in story["scenes"]}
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


def _note(
    story: dict,
    turned: list[str],
    happened: list[str],
    answered: Optional[str],
    place: Optional[dict],
) -> Optional[str]:
    """What it is told with a message, None if there is nothing to tell."""
    lines = []
    if turned:
        lines += [
            "On the story's page, the user did this to what you had changed, before writing this "
            "message:",
            *turned,
        ]
    if happened:
        lines += [
            "Since your last answer this became another one, by the user or the app, not by you:",
            *happened,
        ]
    if answered:
        lines.append(answered)
    if place:
        to_do = marks.listed(story) if place.get("marks") else []
        if to_do:
            lines += ["The lines the user marked while listening:", *to_do]
        about = marks.about_place(place)
        if about:
            lines.append(about)
    return "\n".join([NOTE_START, *lines, NOTE_END]) if lines else None


def with_notes(
    entries: List[Tuple[int, dict]], conversation_id: str, store: bool = True
) -> List[Tuple[int, dict]]:
    """
    The history of the builder's chat (message id, message) with the notes its user messages were
    sent with, and one for the message that is answered now, if there is something to tell. Any
    other conversation's history is left as it is.

    :param store: Keep the note with its message, and count as told what it says.
    """
    story_of = _story_of(conversation_id)
    if not story_of:
        return entries
    asked = [
        message_id for message_id, message in entries if message.get("role") == "user"
    ]
    notes = db.get_story_notes(asked)
    if asked and asked[-1] == entries[-1][0] and asked[-1] not in notes:
        row, story = db.get_story(story_of), states.state(story_of)
        untold = [v for v in db.get_story_versions(story_of) if v["untold"]]
        answered = _answered(row, story)
        place = (db.get_story_places(asked[-1:]).get(asked[-1]) or {}).get("place")
        happened = _happened(row["known"], story)
        note = _note(story, _turned(untold), happened, answered, place)
        if note:
            notes[asked[-1]] = note
        if store:
            if note:
                db.save_story_note(asked[-1], conversation_id, note)
            db.update_story(
                story_of,
                known=_known(story),
                **({"proposal": None} if answered else {}),
            )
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
