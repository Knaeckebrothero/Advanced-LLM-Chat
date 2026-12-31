"""
A story's script in parts for the voice service (docs/stories.md, "Voices").

A service takes only so much text at once, so a scene is spoken in parts, each an MP3 of its own
in FILES_DIR, named by what is said and by whom. So a changed line only needs its own part again,
and a part the service refused is known and never sent a second time: the text would have to change.
What was refused is known for the whole story and for good (table story_takes), also when it was
changed or deleted and comes back.

The same text can be spoken more than once: every time is a take, kept in the same table with its
file. The part has the one that plays. So that a single line can be spoken again, a part is cut into
up to three at the pauses around it (split()), each with its piece of the audio.

A part as stored (story_scenes.parts):
    key: what its file is named by: the hash of its text for the first take, another one for the rest
    lines: the hashes of its lines, to find it again in a changed script
    first, last: the numbers of its first and last line in the script
    characters: with the tags
    status: 'none', 'ready', 'failed' (error says why), 'refused' or 'left_out' (refused, and the
        story goes on without it)
    duration: seconds; starts: the second each line begins at, by its number
    again: another take of it is wanted, and this one plays until then; error then says why there is
        none, if the service didn't make one
"""

import difflib
import hashlib
import json
import logging
import os
import re
import secrets
from pathlib import Path
from typing import Iterable, Optional

from backend import config
from backend.database import db
from backend.services.speech import audio, providers, runs
from backend.services.speech.providers import Around, Provider, SpeechError, VoiceLine
from backend.services.speech.script import (
    NARRATOR,
    TAG,
    parse_script,
    without_tags,
)

log = logging.getLogger(__name__)

# Seconds of silence after a scene, unless the next one goes straight on from it
PAUSE = 1.5
# Characters of a script that take a second to say, with the tags
CHARS_PER_SECOND = 15
# A part in one of these states is kept as long as its lines are the same
KEPT = ("ready", "refused", "left_out")
# How far a pause may be from where the service says a line begins, in seconds
NEAR = 0.15
# The shortest pause that can be cut in, and what is left of it on a side whose text is replaced
SHORTEST = 0.1
EDGE = 0.05
# The service knows a request for this long, to go on in its tone
REMEMBERED_SECONDS = 30 * 60
# What is odd about a part's audio: a silence of so many seconds, or a line that takes this much longer
# than its words
LONG_SILENCE = 3
LONG_LINE = 3
# The pauses of so many files are kept, to say what a change costs without listening to all of them again
KEPT_PAUSES = 300
_pauses: dict[tuple, list[tuple[float, float]]] = {}


def _hash(value) -> str:
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:20]


def audio_path(conversation_id: str, key: str) -> Path:
    return Path(config.FILES_DIR) / f"story_{conversation_id}_{key}.mp3"


# =========================================================================
# Who speaks
# =========================================================================


def settings(conversation_id: str, player: Optional[str], agents: bool = False) -> dict:
    """
    With which voices the story speaks: its own, if it has some (cast.py), else as the agent of the
    chat is read aloud, always with a voice per character. The user's character is called as the
    settings say, else as the chat does.

    :param agents: The agent's, also if the story has its own.
    """
    story = {} if agents else db.get_story(conversation_id) or {}
    own = story.get("speech") or runs.speech_settings(conversation_id)
    user = dict(own.get("user") or {})
    user["name"] = (user.get("name") or "").strip() or (player or "").strip()
    return {**own, "mode": "roleplay", "user": user}


def cast(own: dict) -> dict[str, Optional[str]]:
    """The characters who have a voice, with how they speak."""
    others = [one for one in own.get("picked") or [] if one.get("manner")]
    members = [*(own.get("cast") or []), own.get("user") or {}, *others]
    return {
        member["name"].strip(): " ".join((member.get("manner") or "").split()) or None
        for member in members
        if (member.get("name") or "").strip()
    }


def by_name(own: dict) -> dict[str, dict]:
    """
    Everybody in the settings of a story's own voices (cast.py), by their name: each has a "voice",
    a "manner" and "own" if somebody chose that for this story. The narrator is the settings themselves.
    """
    members = [*(own.get("cast") or []), own.get("user") or {}]
    others = own.get("picked") or []
    return {
        NARRATOR: own,
        **{one["name"]: one for one in [*members, *others] if one.get("name")},
    }


def others_speak(before: Optional[dict], now: Optional[dict]) -> list[str]:
    """
    Who has another voice, or speaks in another way. None is the agent's voices, which are written
    down with the first change (cast.py): that alone changes nobody.
    """
    if before is None or now is None:
        return [n for n, one in by_name(before or now or {}).items() if one.get("own")]
    was = by_name(before)
    return [
        name
        for name, one in by_name(now).items()
        if not one.get("as")
        and name in was
        and any(one.get(what) != was[name].get(what) for what in ("voice", "manner"))
    ]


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
    units = _units(voiced, provider)
    hashes = _hashes(units)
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


def _units(voiced: list[VoiceLine], provider: Provider) -> list[VoiceLine]:
    """The lines, one that is too long for a part as several."""
    return [
        VoiceLine(line.voice, text, line.number)
        for line in voiced
        for text in providers.split_text(line.text, provider.PART_CHARS)
    ]


def _hashes(lines: list[VoiceLine]) -> list[str]:
    return [_hash([line.voice, line.text]) for line in lines]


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


def text_key(part: dict) -> str:
    """The hash of what a part says and with which voices, the same for all of its takes."""
    return _hash(part["lines"])


def found_again(
    parts: Optional[list[dict]], scenes: Iterable[dict]
) -> Optional[list[dict]]:
    """The parts of an earlier script, with the audio that was made of them in these scenes since."""
    made = {
        text_key(part): part
        for scene in scenes
        for part in scene["parts"] or []
        if part["status"] in KEPT
    }
    return parts and [
        moved(made[text_key(part)], part["first"], part["last"])
        if part["status"] not in KEPT and text_key(part) in made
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
    hashes = _hashes(lines)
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
    db.add_refused_take(
        conversation_id, text_key(part), part["lines"], part["characters"]
    )


def is_refused(conversation_id: str, lines: list[str]) -> bool:
    """:param lines: The hashes of what is said, as a part's."""
    return any(
        take["text_key"] == _hash(lines)
        for take in db.get_refused_takes(conversation_id)
    )


def calm(parts: Optional[list[dict]]) -> Optional[list[dict]]:
    """Parts that are kept for later, without what is still to be spoken again: that costs money."""
    return parts and [{k: v for k, v in part.items() if k != "again"} for part in parts]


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


async def _voiced(
    conversation_id: str,
    script: Optional[str],
    player: Optional[str],
    own: Optional[dict] = None,
) -> tuple[Provider, list[VoiceLine], dict]:
    """The voice service, a script's lines with the story's voices as they are now, and cast()."""
    own = own or settings(conversation_id, player)
    provider, narrator = provider_of(own)
    speakers = cast(own)
    lines = parse_script(script or "", speakers)
    return provider, await runs.give_voices(lines, own, provider, narrator), speakers


async def as_made(
    conversation_id: str, scene: dict, player: Optional[str]
) -> Optional[list[tuple[dict, list[VoiceLine]]]]:
    """
    The parts of a scene as they are, with what each says and with whose voice now. Unlike
    plan_scene() it leaves the audio of a voice that was changed since: that isn't asked for if a
    single line is spoken again. None if they don't fit the script.
    """
    provider, voiced, _ = await _voiced(conversation_id, scene["script"], player)
    units, parts = _units(voiced, provider), scene["parts"] or []
    if len(units) != sum(len(part["lines"]) for part in parts):
        return None
    result, at = [], 0
    for part in parts:
        result.append((part, units[at : at + len(part["lines"])]))
        at += len(part["lines"])
    return result


def heard_voices(
    scene: dict, voiced: list[VoiceLine], provider: Provider, known: Iterable[str]
) -> dict[int, str]:
    """
    The voices a scene's audio was made with, by the number of the line, which can be others than the
    agent has now.

    :param voiced: Its lines with the voices they would get now.
    :param known: The ids of the service's voices.
    """
    units = _units(voiced, provider)
    lines = [(line, part) for part in scene["parts"] or [] for line in part["lines"]]
    if len(units) != len(lines):
        return {}
    known, found = [*known], {}
    for unit, (said, part) in zip(units, lines):
        if part["status"] != "ready":
            continue
        voice = next(
            (v for v in (unit.voice, *known) if _hash([v, unit.text]) == said), None
        )
        if voice:
            found[unit.number] = voice
    return found


async def plan_scene(
    conversation_id: str,
    scene: dict,
    player: Optional[str],
    before: Optional[str] = None,
    earlier: Iterable[dict] = (),
    back: bool = False,
    own: Optional[dict] = None,
    dry: bool = False,
):
    """
    The parts of a scene as its script and the story's voices are now, see plan().

    :param before: The script its parts were made of, if that was another one. Where only some lines
        of a part are still there, the part is cut and they keep their voices, if it can be cut.
    :param earlier: Parts of an earlier script of it, whose voices count as well.
    :param back: It is that earlier script again, so they come first.
    :param own: Other voices than the story's, as settings().
    :param dry: Only to know what would have to be spoken: no audio is cut for it.
    :raises SpeechError: 'unavailable' without a voice service.
    """
    provider, voiced, speakers = await _voiced(
        conversation_id, scene["script"], player, own
    )
    parts = scene.get("parts") or []
    for part in parts:
        # Also from before they were kept in a table of their own
        if part["status"] in ("refused", "left_out"):
            remember_refused(conversation_id, part)
    pieces = []
    if before is not None:
        long = [len(line.text) for line in parse_script(before, speakers)]
        for part in parts:
            pieces += await _what_is_left(conversation_id, part, voiced, long, dry)
    known = [[*pieces, *parts], [*earlier]]
    if back:
        known.reverse()
    planned = plan(voiced, [*known[0], *known[1], *_refused(conversation_id)], provider)
    takes = {take["text_key"]: take for take in ready_takes(conversation_id)}
    for part, _ in planned:
        if (
            part["status"] == "ready"
            and not any(part["key"] == piece["key"] for piece in pieces)
            and not audio_path(conversation_id, part["key"]).is_file()
        ):
            part.update(status="none", duration=None, starts={})
        # Also of a text that was spoken once and then refused
        if part["status"] not in ("ready", "left_out") and text_key(part) in takes:
            part.update(as_part(takes[text_key(part)], part["first"]))
    return planned


# =========================================================================
# Takes
# =========================================================================


def ready_takes(conversation_id: str) -> list[dict]:
    """The takes whose files are there, oldest first."""
    return [
        take
        for take in db.get_story_takes(conversation_id)
        if audio_path(conversation_id, take["key"]).is_file()
    ]


def as_part(take: dict, first: int) -> dict:
    """What a part whose text begins at this line has of a take."""
    return {
        "key": take["key"],
        "status": "ready",
        "error": None,
        "duration": take["duration"],
        "starts": {
            str(int(number) + first): start
            for number, start in (take["starts"] or {}).items()
        },
    }


def _keep(conversation_id: str, part: dict, sound: bytes, **more) -> None:
    """Keep a part's audio as a take of its text."""
    path = audio_path(conversation_id, part["key"])
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_bytes(sound)
    os.replace(new, path)
    db.add_story_take(conversation_id, **_as_take(part), **more)


def _as_take(part: dict) -> dict:
    """What as_part() makes a part of."""
    return {
        "text_key": text_key(part),
        "lines": part["lines"],
        "characters": part["characters"],
        "key": part["key"],
        "duration": part["duration"],
        "starts": {
            str(int(number) - part["first"]): start
            for number, start in (part["starts"] or {}).items()
        },
    }


def members(conversation_id: str) -> dict[str, Optional[str]]:
    """The characters of a story who have a voice, see cast()."""
    story = db.get_story(conversation_id) or {}
    return cast(settings(conversation_id, story.get("player")))


def sizes(conversation_id: str, script: Optional[str]) -> list[int]:
    """The characters of a script's lines, as they are sent."""
    return [
        len(line.text) for line in parse_script(script or "", members(conversation_id))
    ]


def can_split(part: dict) -> bool:
    """
    Whether single lines of a part can be cut out of its audio: the start of every line has to be
    known. If there is a pause at the right place is only seen when it is cut.
    """
    count = part["last"] - part["first"] + 1
    return (
        part["status"] == "ready"
        and len(part["lines"]) == count
        and all(
            str(n) in (part.get("starts") or {})
            for n in range(part["first"], part["last"] + 1)
        )
    )


def around_line(part: dict, line: int) -> list[tuple[int, int]]:
    """A line of a part and what is before and after it, as split() takes it."""
    at, count = line - part["first"], part["last"] - part["first"] + 1
    ranges = [(0, at), (at, at + 1), (at + 1, count)]
    return [(start, end) for start, end in ranges if start < end]


def said(planned: list[tuple[dict, list[VoiceLine]]], part: dict) -> list[str]:
    """What a part of as_made() says now, as is_refused() takes it."""
    return next(_hashes(lines) for one, lines in planned if one["key"] == part["key"])


async def can_cut_out(conversation_id: str, part: dict, line: int) -> bool:
    """Whether this line can be spoken again without the rest of its part."""
    if part["first"] == part["last"]:
        return True
    if not can_split(part):
        return False
    sound, pauses = await _sound(conversation_id, part)
    return bool(_places(part, sound, pauses, around_line(part, line)))


async def _sound(
    conversation_id: str, part: dict
) -> tuple[bytes, list[tuple[float, float]]]:
    """A part's audio, and the pauses in it."""
    path = audio_path(conversation_id, part["key"])
    sound, about = path.read_bytes(), path.stat()
    known = (path.name, about.st_size, about.st_mtime_ns)
    if known not in _pauses:
        pauses = await audio.silences(sound)
        while len(_pauses) >= KEPT_PAUSES:
            _pauses.pop(next(iter(_pauses)))
        _pauses[known] = pauses
    return sound, _pauses[known]


def _places(
    part: dict,
    sound: bytes,
    pauses: list[tuple[float, float]],
    ranges: list[tuple[int, int]],
) -> Optional[list[tuple[float, float]]]:
    """From which second to which these lines are; None if there is no pause to cut in."""
    first, count = part["first"], len(part["lines"])

    def pause_at(line: int) -> Optional[tuple[float, float]]:
        """The pause before a line."""
        begins = part["starts"][str(first + line)]
        near = [
            p
            for p in pauses
            if p[0] - NEAR <= begins <= p[1] + NEAR and p[1] - p[0] >= SHORTEST
        ]
        return max(near, key=lambda p: p[1] - p[0]) if near else None

    kept_from = {start for start, _ in ranges}
    kept_to = {end for _, end in ranges}
    places = []
    for start, end in ranges:
        begins, ends = 0.0, len(sound) / audio.BYTES_PER_SECOND
        if start > 0:
            pause = pause_at(start)
            if pause is None:
                return None
            # In the middle of the pause, or with all of it if something else comes before
            begins = (
                sum(pause) / 2 if start in kept_to else min(pause[0] + EDGE, pause[1])
            )
        if end < count:
            pause = pause_at(end)
            if pause is None:
                return None
            ends = (
                sum(pause) / 2 if end in kept_from else max(pause[1] - EDGE, pause[0])
            )
        begins, ends = audio.border(begins), audio.border(ends)
        if ends <= begins:
            return None
        places.append((begins, ends))
    return places


async def split(
    conversation_id: str,
    part: dict,
    ranges: list[tuple[int, int]],
    sizes: list[int],
    dry: bool = False,
) -> Optional[list[dict]]:
    """
    Parts of their own for some of the lines of a part, each with its piece of the audio. It is cut in
    the pauses between lines, and encoded once more for that. What the caller doesn't put into a scene
    is tidied away.

    :param ranges: From which line to before which, counted from the part's first line, in order.
    :param sizes: The characters of the scene's lines.
    :param dry: Only what they would be, without audio.
    :return: None if it can't be cut there.
    """
    if not can_split(part):
        return None
    first = part["first"]
    sound, pauses = await _sound(conversation_id, part)
    places = _places(part, sound, pauses, ranges)
    if not places:
        return None
    sounds = [b""] * len(places) if dry else await audio.cut(sound, places)

    take = next(
        (t for t in db.get_story_takes(conversation_id) if t["key"] == part["key"]),
        None,
    )
    result = []
    for (start, end), (begins, _), piece in zip(ranges, places, sounds):
        lines = part["lines"][start:end]
        new = {
            **part,
            "key": secrets.token_hex(10),
            "lines": lines,
            "first": first + start,
            "last": first + end - 1,
            "characters": sum(sizes[first + start : first + end]),
            "duration": audio.length(piece),
            "starts": {
                str(n): round(max(0.0, part["starts"][str(n)] - begins), 2)
                for n in range(first + start, first + end)
            },
            "error": None,
        }
        new.pop("again", None)
        if not dry:
            _keep(conversation_id, new, piece, **_about_lines(take, start, end))
        result.append(new)
    return result


def _about_lines(take: Optional[dict], start: int, end: int) -> dict:
    """What is known of a take, for these of its lines."""
    if take is None:
        return {}
    heard = {
        model: {
            str(int(n) - start): row for n, row in rows.items() if start <= int(n) < end
        }
        for model, rows in (take["heard"] or {}).items()
    }
    found = [
        {**one, "line": one["line"] - start}
        for one in take["found"] or []
        if start <= one["line"] < end
    ]
    return {
        "request_id": take["request_id"],
        "made_at": take["made_at"],
        "heard": heard or None,
        "found": found or None,
    }


async def _what_is_left(
    conversation_id: str,
    part: dict,
    voiced: list[VoiceLine],
    sizes: list[int],
    dry: bool = False,
) -> list[dict]:
    """The pieces of a part whose lines are still in a changed script, if only some of them are."""
    if not can_split(part) or not audio_path(conversation_id, part["key"]).is_file():
        return []
    matcher = difflib.SequenceMatcher(
        None, part["lines"], _hashes(voiced), autojunk=False
    )
    blocks = [(b.a, b.a + b.size) for b in matcher.get_matching_blocks() if b.size]
    left = sum(end - start for start, end in blocks)
    # Single lines out of a text that is another one now would only be joints without need
    if left == len(part["lines"]) and len(blocks) == 1 or left * 2 < len(part["lines"]):
        return []
    return await split(conversation_id, part, blocks, sizes, dry) or []


def around(
    conversation_id: str,
    planned: list[tuple[dict, list[VoiceLine]]],
    index: int,
    before: Optional[dict],
) -> Around:
    """
    What is spoken before and after a part.

    :param planned: The parts of its scene with their lines.
    :param before: The scene before, if this one goes straight on from it.
    """
    known = {
        take["key"]: take["request_id"]
        for take in db.get_story_takes(conversation_id)
        if take["request_id"] and take["age"] < REMEMBERED_SECONDS
    }

    def ids(parts: list[dict]) -> tuple[str, ...]:
        """One after the other without the same one twice: a part that was cut has one for all."""
        found = [
            known[p["key"]]
            for p in parts
            if p["status"] == "ready" and p["key"] in known
        ]
        return tuple(dict.fromkeys(found))

    def words(at: int) -> str:
        """What a part beside it says, unless the service refused that: it is never sent again."""
        if not 0 <= at < len(planned) or planned[at][0]["status"] in (
            "refused",
            "left_out",
        ):
            return ""
        return " ".join(without_tags(line.text) for line in planned[at][1])

    earlier = [part for part, _ in planned[:index]]
    if before:
        earlier = [*(before["parts"] or []), *earlier]
    return Around(
        ids_before=ids(earlier[-3:]),
        ids_after=ids([part for part, _ in planned[index + 1 : index + 4]]),
        before=words(index - 1),
        after=words(index + 1),
    )


# =========================================================================
# Making them
# =========================================================================


def keep_as_take(conversation_id: str, part: dict) -> None:
    """The audio a part has, also if it is from before there were takes."""
    if not any(t["key"] == part["key"] for t in db.get_story_takes(conversation_id)):
        db.add_story_take(conversation_id, **_as_take(part))


async def make_part(
    conversation_id: str,
    part: dict,
    lines: list[VoiceLine],
    provider: Provider,
    beside: Around,
) -> dict:
    """
    Have a part spoken, once more if it says so (again), and keep that as a take; the part with what
    became of it. If there is no other take, it keeps the one it has.
    """
    again = part.get("again")
    part = {key: value for key, value in part.items() if key != "again"}
    said = _hashes(lines)  # With the voices as they are now
    try:
        if is_refused(conversation_id, said):  # Whichever way it came here
            raise SpeechError("refused", "was refused before")
        made = await provider.speak(lines, lambda done, parts: None, beside)
        sound = await audio.standard(made.audio)
    except SpeechError as e:
        log.warning(f"A part of the story of {conversation_id} failed ({e.code}): {e}")
        if e.code == "refused":
            remember_refused(conversation_id, {**part, "lines": said})
        if again:
            return {**part, "error": e.code}
        status = "refused" if e.code == "refused" else "failed"
        return {**part, "status": status, "error": e.code}
    moved_by = 0.0
    if again:
        old = audio_path(conversation_id, part["key"])
        if old.is_file():  # It takes its place without another pause around it
            sound, moved_by = await audio.fit(sound, old.read_bytes())
    starts = {
        str(number): round(max(0.0, start + moved_by), 2)
        for number, start in made.starts.items()
    }
    part = {
        **part,
        "lines": said,
        "key": secrets.token_hex(10) if again else _hash(said),
        "status": "ready",
        "error": None,
        "duration": audio.length(sound),
        "starts": starts,
    }
    odd = _odd(part, lines, await audio.silences(sound))
    _keep(conversation_id, part, sound, request_id=made.request_id, found=odd or None)
    return part


async def described(conversation_id: str, scene: dict) -> dict[int, str]:
    """What the voice of each line of a scene is like ("female, young, american"), by line from 0."""
    player = (db.get_story(conversation_id) or {}).get("player")
    try:
        provider, voiced, _ = await _voiced(conversation_id, scene["script"], player)
        about = {voice.id: voice.description for voice in await provider.voices()}
    except SpeechError as e:
        log.info(f"What the voices are like isn't known: {e}")
        return {}
    return {line.number: about[line.voice] for line in voiced if about.get(line.voice)}


async def try_line(
    conversation_id: str, provider: Provider, voice: str, text: str
) -> bytes:
    """A line with another voice, only to hear it: it isn't kept. Raises SpeechError."""
    said = [VoiceLine(voice, text)]
    if is_refused(conversation_id, _hashes(said)):
        raise SpeechError("refused", "was refused before")
    try:
        made = await provider.speak(said, lambda done, parts: None)
    except SpeechError as e:
        if e.code == "refused":
            remember_refused(conversation_id, _new_part(said))
        raise
    return await audio.standard(made.audio)


def _odd(
    part: dict, lines: list[VoiceLine], pauses: list[tuple[float, float]]
) -> list[dict]:
    """
    What is worth a listen, found without a model: [{"what": "silent"|"pause"|"long", "line": counted
    from the part's first, "seconds"}].
    """
    seconds = part["duration"]
    if sum(end - start for start, end in pauses) > 0.9 * seconds:
        return [{"what": "silent", "line": 0, "seconds": seconds}]
    starts = sorted(
        (start, int(n) - part["first"]) for n, start in part["starts"].items()
    )
    found = []
    for start, end in pauses:
        if end - start >= LONG_SILENCE:
            line = max((n for at, n in starts if at <= end), default=0)
            found.append(
                {"what": "pause", "line": line, "seconds": round(end - start, 1)}
            )
    if len(starts) == len(lines):
        for (start, n), (end, _) in zip(starts, [*starts[1:], (seconds, 0)]):
            said = len(without_tags(lines[n].text)) / CHARS_PER_SECOND
            if end - start > 4 + LONG_LINE * said:
                found.append(
                    {"what": "long", "line": n, "seconds": round(end - start, 1)}
                )
    return found


def odd_brackets(text: str) -> bool:
    """Whether a line has brackets that are no audio tag, which the voice may read aloud."""
    return bool(re.search(r"[\[\](){}]", TAG.sub("", text)))


def pause_after(following: Optional[dict]) -> float:
    """The seconds of silence between a scene and the one that follows it, if one does."""
    return 0 if following and following["goes_on"] else PAUSE


def seconds_of(characters: int) -> int:
    """About how long a text of so many characters is to hear."""
    return round(characters / CHARS_PER_SECOND)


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
