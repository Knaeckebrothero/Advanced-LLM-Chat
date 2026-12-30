"""
A story's script in parts for the voice service (docs/stories.md, "Voices").

A service takes only so much text at once, so a scene is spoken in parts, each an MP3 of its own
in FILES_DIR, named by what is said and by whom. So a changed line only needs its own part again,
and a part the service refused is known and never sent a second time: the text would have to change.
What was refused is known for the whole story and for good (table story_takes), also when it was
changed or deleted and comes back.

A part as stored (story_scenes.parts):
    key: the hash its file is named by
    lines: the hashes of its lines, to find it again in a changed script
    first, last: the numbers of its first and last line in the script
    characters: with the tags
    status: 'none', 'ready', 'failed' (error says why), 'refused' or 'left_out' (refused, and the
        story goes on without it)
    duration: seconds; starts: the second each line begins at, by its number
"""

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Iterable, Optional

from backend import config
from backend.database import db
from backend.services.speech import audio, providers, runs
from backend.services.speech.providers import Provider, SpeechError, VoiceLine
from backend.services.speech.script import parse_script

log = logging.getLogger(__name__)

# Seconds of silence after a scene, unless the next one goes straight on from it
PAUSE = 1.5
# Characters of a script that take a second to say, with the tags
CHARS_PER_SECOND = 15
# A part in one of these states is kept as long as its lines are the same
KEPT = ("ready", "refused", "left_out")


def _hash(value) -> str:
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:20]


def audio_path(conversation_id: str, key: str) -> Path:
    return Path(config.FILES_DIR) / f"story_{conversation_id}_{key}.mp3"


# =========================================================================
# Who speaks
# =========================================================================


def settings(conversation_id: str, player: Optional[str]) -> dict:
    """
    How the agent of the chat is read aloud, always with a voice per character. The user's
    character is called as the settings say, else as the chat does.
    """
    own = runs.speech_settings(conversation_id)
    user = dict(own.get("user") or {})
    user["name"] = (user.get("name") or "").strip() or (player or "").strip()
    return {**own, "mode": "roleplay", "user": user}


def cast(own: dict) -> dict[str, Optional[str]]:
    """The characters who have a voice, with how they speak."""
    members = [*(own.get("cast") or []), own.get("user") or {}]
    return {
        member["name"].strip(): " ".join((member.get("manner") or "").split()) or None
        for member in members
        if (member.get("name") or "").strip()
    }


def provider_of(own: dict) -> tuple[Provider, str]:
    """The voice service and the narrator's voice. Raises SpeechError 'unavailable'."""
    chosen = providers.choose(own.get("provider"), own.get("voice"))
    if chosen is None:
        raise SpeechError("unavailable")
    return chosen


# =========================================================================
# The parts of a script
# =========================================================================


def plan(voiced: list[VoiceLine], old: Optional[list[dict]], provider: Provider):
    """
    The parts of a script, and what each of them says. Those of `old` whose lines are still there
    one after the other stay as they are, and only what is between them is put into new parts.

    :return: [(part, its lines)], in the script's order.
    """
    units = [
        VoiceLine(line.voice, text, line.number)
        for line in voiced
        for text in providers.split_text(line.text, provider.PART_CHARS)
    ]
    hashes = [_hash([unit.voice, unit.text]) for unit in units]
    kept: dict[int, dict] = {}  # The unit it begins with
    taken = [False] * len(units)
    for part in old or []:
        if part["status"] not in KEPT:
            continue
        size = len(part["lines"])
        for start in range(len(units) - size + 1):
            if hashes[start : start + size] == part["lines"] and not any(
                taken[start : start + size]
            ):
                kept[start] = part
                taken[start : start + size] = [True] * size
                break

    result, gap = [], []

    def close_gap() -> None:
        result.extend((_new_part(lines), lines) for lines in _even_parts(gap, provider))
        gap.clear()

    position = 0
    while position < len(units):
        part = kept.get(position)
        if part is None:
            gap.append(units[position])
            position += 1
            continue
        close_gap()
        lines = units[position : position + len(part["lines"])]
        result.append((moved(part, lines[0].number, lines[-1].number), lines))
        position += len(lines)
    close_gap()
    return result


def moved(part: dict, first: int, last: int) -> dict:
    """A part at these lines: some before it may have come or gone, and its numbers move with them."""
    by = first - part["first"]
    return {
        **part,
        "first": first,
        "last": last,
        "starts": {
            str(int(number) + by): start
            for number, start in (part.get("starts") or {}).items()
        },
    }


def found_again(
    parts: Optional[list[dict]], scenes: Iterable[dict]
) -> Optional[list[dict]]:
    """The parts of an earlier script, with the audio that was made of them in these scenes since."""
    made = {
        part["key"]: part
        for scene in scenes
        for part in scene["parts"] or []
        if part["status"] in KEPT
    }
    return parts and [
        moved(made[part["key"]], part["first"], part["last"])
        if part["status"] not in KEPT and part["key"] in made
        else part
        for part in parts
    ]


def _even_parts(lines: list[VoiceLine], provider: Provider) -> list[list[VoiceLine]]:
    """As few parts as it takes, of about the same length: the last one isn't a single line."""
    most = provider.PART_CHARS
    parts = providers.group_lines(lines, most, provider.PART_VOICES)
    if len(parts) < 2:
        return parts
    size = sum(len(line.text) for line in lines) // len(parts)
    for limit in range(size, most, 100):
        even = providers.group_lines(lines, limit, provider.PART_VOICES)
        if len(even) == len(parts):
            return even
    return parts


def _new_part(lines: list[VoiceLine]) -> dict:
    hashes = [_hash([line.voice, line.text]) for line in lines]
    return {
        "key": _hash(hashes),
        "lines": hashes,
        "first": lines[0].number,
        "last": lines[-1].number,
        "characters": sum(len(line.text) for line in lines),
        "status": "none",
        "error": None,
        "duration": None,
        "starts": {},
    }


def remember_refused(conversation_id: str, part: dict) -> None:
    """This text isn't sent again in this story, wherever it stands."""
    db.add_refused_take(conversation_id, part["key"], part["lines"], part["characters"])


def _refused(conversation_id: str) -> list[dict]:
    """What the service refused in this story, as parts."""
    return [
        {
            "key": take["text_key"],
            "lines": take["lines"],
            "first": 0,
            "last": 0,
            "characters": take["characters"],
            "status": "refused",
            "error": "refused",
            "duration": None,
            "starts": {},
        }
        for take in db.get_refused_takes(conversation_id)
    ]


async def plan_scene(conversation_id: str, scene: dict, player: Optional[str]):
    """
    The parts of a scene as its script and the agent's voices are now, see plan().

    :raises SpeechError: 'unavailable' without a voice service.
    """
    own = settings(conversation_id, player)
    provider, narrator = provider_of(own)
    lines = parse_script(scene["script"] or "", cast(own))
    voiced = await runs.give_voices(lines, own, provider, narrator)
    parts = scene.get("parts") or []
    for part in parts:
        # Also from before they were kept in a table of their own
        if part["status"] in ("refused", "left_out"):
            remember_refused(conversation_id, part)
    planned = plan(voiced, [*parts, *_refused(conversation_id)], provider)
    for part, _ in planned:
        if part["status"] == "ready" and not (
            audio_path(conversation_id, part["key"]).is_file()
        ):
            part.update(status="none", duration=None, starts={})
    return planned


# =========================================================================
# Making them
# =========================================================================


async def make_part(
    conversation_id: str,
    part: dict,
    lines: list[VoiceLine],
    provider: Provider,
    earlier: dict[str, list[str]],
) -> dict:
    """
    Have a part spoken and keep its file; the part with what became of it.

    :param earlier: Provider.speak()'s, of the scene.
    """
    try:
        made = await provider.speak(lines, lambda done, parts: None, earlier)
        sound = await audio.standard(made.audio)
    except SpeechError as e:
        log.warning(f"A part of the story of {conversation_id} failed ({e.code}): {e}")
        status = "refused" if e.code == "refused" else "failed"
        return {**part, "status": status, "error": e.code}
    path = audio_path(conversation_id, part["key"])
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_bytes(sound)
    os.replace(new, path)
    return {
        **part,
        "status": "ready",
        "error": None,
        "duration": audio.length(sound),
        "starts": {str(number): start for number, start in made.starts.items()},
    }


def pause_after(following: Optional[dict]) -> float:
    """The seconds of silence between a scene and the one that follows it, if one does."""
    return 0 if following and following["goes_on"] else PAUSE


async def scene_audio(conversation_id: str, scene: dict, pause: float) -> bytes:
    """The ready parts of a scene as one MP3, with a pause of so many seconds at the end."""
    sound = b"".join(
        audio_path(conversation_id, part["key"]).read_bytes()
        for part in scene.get("parts") or []
        if part["status"] == "ready"
        and audio_path(conversation_id, part["key"]).is_file()
    )
    return sound + await audio.silence(pause) if sound and pause else sound


def delete_files(conversation_id: str, kept: set[str] = frozenset()) -> None:
    """Delete the story's files but those of the kept keys."""
    folder = Path(config.FILES_DIR)
    prefix = f"story_{conversation_id}_"
    if not folder.is_dir():
        return
    for path in folder.glob(f"{prefix}*"):
        if path.name[len(prefix) :].split(".")[0] not in kept:
            path.unlink(missing_ok=True)
