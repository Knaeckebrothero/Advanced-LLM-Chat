"""A story as the app gets it (docs/stories.md): what is there, what is being made, what is missing."""

import hashlib
import json
from typing import Optional

from backend.database import db
from backend.services.speech.providers import SpeechError
from backend.services.speech.script import parse_script
from backend.services.story import budget, marks, runs, versions, voices
from backend.services.story.transcript import Transcript, bounds

WAITING, WRITING, WRITTEN = "waiting", "writing", "written"
VOICING, VOICED = "voicing", "voiced"


def _numbers(numbers: list[int]) -> str:
    """1, 2, 3, 7 as "1–3, 7"."""
    groups: list[list[int]] = []
    for number in numbers:
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    return ", ".join(f"{g[0]}–{g[-1]}" if len(g) > 1 else str(g[0]) for g in groups)


def text_version(text: Optional[str]) -> str:
    """Changes with a text: who changes it says which one was changed."""
    return hashlib.sha256((text or "").encode()).hexdigest()[:12]


def _status(scene: dict, run: Optional[runs.StoryRun]) -> str:
    busy = run is not None and scene["id"] in run.busy
    if scene["todo"]:
        return WRITING if busy else WAITING
    parts = scene["parts"]
    # Also while a line of it is spoken again: it can be heard as it is
    if parts and all(part["status"] in ("ready", "left_out") for part in parts):
        return VOICED
    if busy and run.step == "voices":  # Else it was changed while a model writes it
        return VOICING
    if run is not None and scene["voice"] and runs.missing_parts(run, scene):
        return VOICING
    return WRITTEN


def _scene(
    scene: dict,
    number: int,
    transcript: Transcript,
    cast: dict,
    run: Optional[runs.StoryRun],
    following: Optional[dict],
    takes: dict[str, list[dict]],
) -> dict:
    """:param takes: What was made of each text, by voices.text_key()."""
    first, last = bounds(scene)
    inside = transcript.between(first, last)
    messages = [m for m in transcript.messages if first[0] <= m.id <= last[0]]
    parts = scene["parts"] or []
    starts, offset = {}, 0.0
    for part in parts:
        if part["status"] != "ready":
            continue
        for line, start in (part.get("starts") or {}).items():
            starts.setdefault(int(line), round(offset + start, 2))
        offset += part["duration"] or 0
    lines = parse_script(scene["script"] or "", cast)
    # When the audio of each line was made, which tells one take from another. A piece that was cut out
    # of a part has the time of the whole
    made: dict[int, str] = {}
    for part in parts:
        for take in takes.get(voices.text_key(part), []):
            if part["status"] == "ready" and take["key"] == part["key"]:
                when = take["made_at"].isoformat()
                made |= dict.fromkeys(range(part["first"], part["last"] + 1), when)
    pause = voices.pause_after(following)
    # What the audio is made of
    sound = [part["key"] for part in parts if part["status"] == "ready"]
    return {
        "id": scene["id"],
        "number": number,
        "title": scene["title"],
        "place": scene["place"],
        "happens": scene["happens"],
        "goesOn": bool(scene["goes_on"]) and number > 1,
        "firstMessage": messages[0].number if messages else None,
        "lastMessage": messages[-1].number if messages else None,
        "status": _status(scene, run),
        "error": scene["error"],
        "errorDetail": scene["error_detail"],
        "instruction": scene["instruction"],
        "script": scene["script"],
        "scriptVersion": text_version(scene["script"]),
        "change": scene["change"],  # Which change made it as it is (versions.py)
        "lines": [
            {
                "speaker": line.speaker,
                "text": line.text,
                "start": starts.get(n),
                # For the marks and the builder (marks.py, told.py)
                "made": made.get(n),
            }
            for n, line in enumerate(lines)
        ],
        "parts": [
            {
                "key": part["key"],
                "first": part["first"],
                "last": part["last"],
                "status": part["status"],
                "error": part["error"],
                "characters": part["characters"],
                "again": bool(part.get("again")),
                "cuttable": part["first"] == part["last"] or voices.can_split(part),
                "takes": [
                    {"key": take["key"], "duration": take["duration"]}
                    for take in takes.get(voices.text_key(part), [])
                ]
                if part["status"] == "ready"
                else [],
                "found": next(  # For the builder
                    (
                        take["found"] or []
                        for take in takes.get(voices.text_key(part), [])
                        if take["key"] == part["key"]
                    ),
                    [],
                ),
            }
            for part in parts
        ],
        # With the pause after it, as it is played
        "duration": round(offset + pause, 1) if offset else None,
        "characters": len(scene["script"] or ""),
        # Another name for the audio whenever it is another one
        "audio": hashlib.sha256(
            json.dumps(sound if pause else [*sound, "goes on"]).encode()
        ).hexdigest()[:12],
        "canUndo": bool(scene["earlier"]),
        "chatChanged": bool(
            scene["script"]
            and scene["source_hash"]
            and scene["source_hash"] != transcript.fingerprint(first, last)
        ),
        "gone": not inside,
    }


def state(conversation_id: str) -> Optional[dict]:
    """The story of a conversation; None without one."""
    story = db.get_story(conversation_id)
    if story is None:
        return None
    run = runs.current(conversation_id)
    transcript = Transcript.load(conversation_id)
    own = voices.settings(conversation_id, story["player"])
    cast = voices.cast(own)
    rows = db.get_story_scenes(conversation_id)
    takes: dict[str, list[dict]] = {}
    for take in db.get_story_takes(conversation_id):
        takes.setdefault(take["text_key"], []).append(take)
    scenes = [
        _scene(row, number, transcript, cast, run, following, takes)
        for number, (row, following) in enumerate(zip(rows, [*rows[1:], None]), 1)
    ]
    cut_until = story["cut_until"]
    in_scenes = [bounds(row) for row in rows]
    left_out = [
        message.number
        for message in transcript.messages
        if cut_until is not None
        and message.id <= cut_until
        and not any(first[0] <= message.id <= last[0] for first, last in in_scenes)
    ]
    try:
        provider = voices.provider_of(own)[0]
    except SpeechError:
        provider = None
    missing = runs.missing_characters(rows)
    interrupted = story["running"] and run is None
    result = {
        "conversationId": conversation_id,
        "title": story["title"],
        "style": story["style"],
        "modelId": story["model_id"],
        "player": own["user"]["name"] or None,
        "notes": story["notes"],
        "notesVersion": text_version(story["notes"]),
        "running": run is not None,
        "step": run.step if run else None,
        "error": "interrupted" if interrupted else story["error"],
        "errorDetail": story["error_detail"],
        "scenes": scenes,
        "leftOut": _numbers(left_out),
        "newMessages": (
            sum(message.id > cut_until for message in transcript.messages)
            if cut_until is not None
            else 0
        ),
        "messages": len(transcript.messages),
        # Scenes that were written without each other, and don't lead over to each other yet
        "unjoined": len(runs.open_seams(rows)),
        "hasVoices": provider is not None,
        "missing": {
            "characters": missing,
            "seconds": voices.seconds_of(missing),
            "credits": (
                round(missing * provider.credits_per_char)
                if provider and provider.credits_per_char
                else None
            ),
        },
        "creditsPerCharacter": provider.credits_per_char if provider else None,
        "proposal": budget.shown(story, rows, provider),
        "seconds": round(sum(scene["duration"] or 0 for scene in scenes)),
        "changes": versions.changes(conversation_id),
        # Changes with who speaks and with which voice
        "castVersion": text_version(
            json.dumps([story["speech"], [row["script"] for row in rows]])
        ),
        "speech": story["speech"],  # For the builder (told.py)
        "marks": marks.shown(db.get_story_marks(conversation_id), scenes),
    }
    result["version"] = hashlib.sha256(json.dumps(result).encode()).hexdigest()[:16]
    return result


def source(conversation_id: str, scene_id: int) -> Optional[list[dict]]:
    """The messages a scene is from, each with the part of it that belongs to the scene."""
    row = next(
        (s for s in db.get_story_scenes(conversation_id) if s["id"] == scene_id), None
    )
    if row is None:
        return None
    first, last = bounds(row)
    result = []
    for message in Transcript.load(conversation_id).messages:
        inside = [p for p in message.paragraphs if first <= p.place <= last]
        if inside:
            result.append(
                {
                    "messageId": message.id,
                    "number": message.number,
                    "byUser": message.by_user,
                    "text": "\n\n".join(p.text for p in inside),
                    "whole": len(inside) == len(message.paragraphs),
                }
            )
    return result


def duration_text(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"
