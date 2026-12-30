"""
What points at a line of a story (docs/stories.md, "Marks and places"): the lines the user marks
while listening, the place a message to the builder is about, and the links in its answers.

A line is known by its number and its words. The script can be edited after somebody pointed at it,
so it is looked for by its words, next to where it was: find(). The page does the same with the
links of an answer (src/app/story/story-places.ts).
"""

import difflib
import re
from typing import Optional

from backend.database import db

# What can be wrong with a marked line, as the builder is told
REASONS = {
    "loud": "too loud",
    "quiet": "too quiet",
    "voice": "the wrong voice",
    "tone": "the wrong tone",
    "words": "the wrong words",
}
# From how much of the same text on another line in its place is the marked one, changed
ALIKE = 0.5
# A link in an answer of the builder: [scene 3, line 14](#story:3:14), or to a scene (#story:3)
_LINK = re.compile(r"\]\(#story:(\d+)(?::(\d+))?\)")
# The longest words of a line a note quotes
QUOTED = 300


def said(line: dict) -> str:
    """A line in words: "Mara: [dry] Ninety steps." """
    return f"{line['speaker']}: {line['text']}"


def find(lines: list[dict], number: int, words: str) -> Optional[int]:
    """Where a line is now, the nearest that says the same; None if no line does."""
    same = [n for n, line in enumerate(lines) if said(line) == words]
    return min(same, key=lambda n: abs(n - number), default=None)


# =========================================================================
# Marks
# =========================================================================


def shown(rows: list[dict], scenes: list[dict]) -> list[dict]:
    """
    The marks as the page gets them, each at the line it stands at now. One whose line has other
    words or another take than the user heard says so (changed: 'text', 'take') and is no work any
    more, until the user goes back to what they marked. A line whose words are gone has no mark.

    :param rows: db.get_story_marks().
    :param scenes: The scenes of the state, with the takes of their lines (made).
    """
    by_id = {scene["id"]: scene for scene in scenes}
    result = []
    for row in rows:
        scene, number, changed = by_id.get(row["scene_id"]), row["line"], None
        if scene is None:
            continue
        lines = scene["lines"]
        line = find(lines, number, row["text"])
        if line is None:
            if number >= len(lines):
                continue
            alike = difflib.SequenceMatcher(None, said(lines[number]), row["text"])
            if alike.ratio() < ALIKE:
                continue
            line, changed = number, "text"
        elif row["take"] and lines[line]["made"] not in (None, row["take"]):
            changed = "take"
        result.append(
            {
                "id": row["id"],
                "scene": scene["id"],
                "line": line,
                "reason": row["reason"],
                "changed": changed,
            }
        )
    return result


def put(
    story: dict,
    scene: dict,
    line: int,
    reason: Optional[str],
    mark_id: Optional[int] = None,
) -> int:
    """
    Mark a line of a scene, in place of the mark it had, or move or change the mark mark_id.

    :param story: The state, as the user sees it.
    """
    replaced = [
        mark["id"]
        for mark in story["marks"]
        if (mark["scene"], mark["line"]) == (scene["id"], line)
        and mark["id"] != mark_id
    ]
    return db.set_story_mark(
        story["conversationId"],
        mark_id,
        replaced,
        scene_id=scene["id"],
        line=line,
        text=said(scene["lines"][line]),
        take=scene["lines"][line]["made"],
        reason=reason,
    )


def open_marks(story: dict) -> list[dict]:
    """The marked lines there is still something to do about, in the order of the story."""
    numbers = {scene["id"]: scene["number"] for scene in story["scenes"]}
    return sorted(
        (mark for mark in story["marks"] if not mark["changed"]),
        key=lambda mark: (numbers[mark["scene"]], mark["line"]),
    )


def listed(story: dict) -> list[str]:
    """The open marks for the builder: '- Scene 2, line 9, too loud: "Mara: ..."'."""
    scenes = {scene["id"]: scene for scene in story["scenes"]}
    result = []
    for mark in open_marks(story):
        scene = scenes[mark["scene"]]
        why = f", {REASONS[mark['reason']]}" if mark["reason"] in REASONS else ""
        result.append(
            f'- Scene {scene["number"]}, line {mark["line"] + 1}{why}: "{_quote(said(scene["lines"][mark["line"]]))}"'
        )
    return result


def _quote(words: str) -> str:
    return words if len(words) <= QUOTED else words[:QUOTED].rstrip() + " …"


# =========================================================================
# The place a message is about, and links
# =========================================================================


def place_of(story: dict, wanted: dict) -> Optional[dict]:
    """
    The place a message of the user is about, as it is kept with the message; None for nothing.

    :param wanted: What the page says (StoryPlace in the API).
    """
    place = {}
    scene = next((s for s in story["scenes"] if s["id"] == wanted.get("scene")), None)
    if scene:
        place = {
            "scene": scene["id"],
            "number": scene["number"],
            "title": scene["title"],
            "how": wanted.get("how") or "asked",
        }
        line = wanted.get("line")
        if line is not None:
            line = find(scene["lines"], line, wanted.get("text") or "")
        if line is not None:
            place |= {"line": line, "text": said(scene["lines"][line])}
    count = len(open_marks(story)) if wanted.get("marks") else 0
    if count:
        place["marks"] = count
    return place or None


def about_place(place: dict) -> Optional[str]:
    """The place for the builder."""
    if "scene" not in place:
        return None
    where = f"scene {place['number']} ({place['title']})"
    if "line" in place:
        where = f"line {place['line'] + 1} of {where}"
    said_there = f': "{_quote(place["text"])}"' if "text" in place else "."
    how = {
        "playing": "While writing this message, the user is listening and at",
        "paused": "The user listened and stopped at",
    }.get(place["how"], "The user asks about")
    return f"{how} {where}{said_there}"


def links_in(answer: str, story: dict) -> list[dict]:
    """Where the links of an answer lead, by what the scenes and lines are now."""
    result = {}
    for match in _LINK.finditer(answer or ""):
        number, line = int(match[1]), int(match[2]) - 1 if match[2] else None
        if not 1 <= number <= len(story["scenes"]):
            continue
        scene = story["scenes"][number - 1]
        link = {
            "link": f"{number}:{match[2]}" if match[2] else f"{number}",
            "scene": scene["id"],
        }
        if line is not None and 0 <= line < len(scene["lines"]):
            link |= {"line": line, "text": said(scene["lines"][line])}
        result[link["link"]] = link
    return list(result.values())
