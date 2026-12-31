"""
Listening to a story's audio (docs/stories.md, "Listening for the builder"): a model that understands
recordings gets a piece of a scene and its lines, and says what it hears. It only reports: nothing is
changed or made because of it.

How it is asked comes from what such models can and can't do (docs/research/story_agent, Q6 and the
live probe, 2026-12-30). They hear words, a wrong voice and plain moods well. So:

- It gets the lines without their tags, and names the mood itself. The code compares that with the
  tags: a listener that knows what is wanted hears it.
- It never gives points and is never asked what could be better, since it always finds something.
- It is told what everybody's voice is like, as the voice service describes it. Without that it missed
  another voice in 10 of 12 tries, on a man's line with only one other line of his to compare with.
  With it, in 2 of 12, both times another man of the same accent, and it found nothing wrong in 24
  clean pieces (2026-12-31).
- Of two takes it has to choose the same one in both orders, and clearly.
- It hears a minute at a time, named by lines. Its own idea of when something was is seconds off.
"""

import asyncio
import base64
import logging
import re
from dataclasses import dataclass, replace
from typing import Optional

from backend.database import db
from backend.llm.agent_loop import IncompleteAnswer, complete
from backend.llm.common import STOP_REFUSAL
from backend.llm.types import ModelConfig
from backend.services.speech import audio
from backend.services.speech.script import TAG, without_tags
from backend.services.story import voices

log = logging.getLogger(__name__)

PIECE_SECONDS = 60
# A line beside the piece goes with it, unless it is longer than this
BESIDE_SECONDS = 20
# Wishes for something else than how a line is spoken
_NO_MOOD = re.compile(r"\b(pauses?|beat|silence)\b")
# Pieces that are heard at the same time
AT_ONCE = 4
# Judging sounds isn't better with more thinking (measured with low and high)
EFFORT = "low"
ANSWER_TOKENS = 8000

MOODS = ("neutral", "happy", "sad", "angry", "whispering", "laughing", "crying")
# Those a listener doesn't take for one another: a line that should have one of them has to be heard so
PLAIN = ("whispering", "laughing", "crying")
# How a tag says the same as one of these, by the beginning of a word
_SAME = {
    "happy": ("happ", "cheer", "joy"),
    "sad": ("sad",),
    "angry": ("ang", "furi"),
    "whispering": ("whisper",),
    "laughing": ("laugh", "chuckl", "giggl"),
    "crying": ("cry", "cries", "sob", "tear"),
}

SYSTEM = """You listen to pieces of an audio play and say what you hear. Judge only by the sound: a sad text can be spoken cheerfully, and what a line says is no reason to hear a mood in it. Never say whether something is good, and never propose anything. "ok" and "?" are normal answers: most recordings have no fault at all."""

CHECK = """This recording should have these lines, one after the other:

{lines}
{beside}{voices}
Compare it with them line by line. Then answer with one row for each of the lines {asked}, and with nothing else:

line | words | voice | mood | sound

- words: ok if all of them are spoken as they are written. Otherwise what is different, with the words, such as: missing / "Rio" instead of "Leo" / the last two words are missing / it also says "pause". Laughs, sighs, breaths and hesitation are acting and no difference.
- voice: ok if it is the voice this speaker has in the other lines{described}, otherwise whose voice it is, or what it is like.
- mood: how it is spoken, one to three of these, with commas: {moods}.
- sound: ok, or what is wrong with the recording: a word that is cut off, a long gap, a jump in loudness, noise.

Where you can't tell, write ?"""

QUESTION = """This recording has these lines, one after the other:

{lines}
{beside}
{question}

Answer in one to three sentences, with the numbers of the lines, and only from what you hear. If you can't tell, or if there is nothing of the kind, say so."""

COMPARE = """You hear the same line twice, first take 1 and then take 2: "{line}"

Which of them is {quality}? Two takes are often equal in this, so "same" is a normal answer. Answer with one row and nothing else:

1, 2 or same | clear or slight | what you hear that decides it, in a few words"""


# What can be wrong with a line, beside its mood
FAULTS = ("words", "voice", "sound")


class NotHeard(Exception):
    """The model didn't listen: `reason` is refused, or a text of the provider's."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Unit:
    """Lines whose place in the scene's audio is known: mostly one, or all of a part."""

    lines: list[int]  # From 0
    start: float
    end: float
    part: dict


@dataclass
class Piece:
    """What is heard at once."""

    units: list[Unit]
    before: Optional[Unit] = None  # Beside it, so that the listener knows the voices
    after: Optional[Unit] = None

    @property
    def lines(self) -> list[int]:
        return [line for unit in self.units for line in unit.lines]

    @property
    def around(self) -> list[Unit]:
        return [u for u in (self.before, *self.units, self.after) if u]


def units_of(parts: list[dict]) -> list[Unit]:
    """Where the lines of a scene are in its audio, as voices.scene_audio() puts it together."""
    units, offset = [], 0.0
    for part in parts:
        if part["status"] != "ready":
            continue
        end = offset + (part["duration"] or 0)
        lines = list(range(part["first"], part["last"] + 1))
        if voices.can_split(part):
            starts = [offset + part["starts"][str(n)] for n in lines]
            starts[0] = offset
            for n, start, stop in zip(lines, starts, [*starts[1:], end]):
                units.append(Unit([n], start, stop, part))
        else:
            units.append(Unit(lines, offset, end, part))
        offset = end
    return units


def pieces_of(units: list[Unit]) -> list[Piece]:
    """All of a scene, in pieces of about a minute, always cut at the same lines."""
    pieces: list[Piece] = []
    for unit in units:
        last = pieces[-1].units if pieces else []
        if last and unit.end - last[0].start <= PIECE_SECONDS:
            last.append(unit)
        else:
            pieces.append(Piece([unit]))
    for piece, following in zip(pieces, pieces[1:]):
        if following.units[0].end - following.units[0].start <= BESIDE_SECONDS:
            piece.after = following.units[0]
        if piece.units[-1].end - piece.units[-1].start <= BESIDE_SECONDS:
            following.before = piece.units[-1]
    return pieces


def tags_of(text: str) -> list[str]:
    """What the audio tags of a line ask for: "[low, amused] So." has two wishes."""
    wishes = [
        wish.strip().lower()
        for tag in TAG.findall(text)
        for wish in re.split(r",|;| and | but ", tag.strip("[] "))
    ]
    return list(dict.fromkeys(w for w in wishes if w and not _NO_MOOD.search(w)))


def _numbered(lines: list[dict], shown: list[int]) -> str:
    """The lines as the listener gets them: without tags, which say how they should sound."""
    return "\n".join(
        f"{n + 1}. {lines[n]['speaker']}: {without_tags(lines[n]['text'])}"
        for n in shown
    )


def _described(lines: list[dict], shown: list[int], voice_of: dict[int, str]) -> str:
    """What the voices of these lines are like."""
    known = {
        lines[n]["speaker"]: voice_of[n]
        for n in shown
        if n < len(lines) and voice_of.get(n)
    }
    if not known:
        return ""
    said = "; ".join(f"{name} ({about})" for name, about in known.items())
    return f"\nThe voices, as they are described: {said}.\n"


def _moods(lines: list[dict], asked: list[int]) -> list[str]:
    """What the listener can choose from: the tags of these lines among plain moods."""
    tags = list(dict.fromkeys(tag for n in asked for tag in tags_of(lines[n]["text"])))
    plain = [m for m in MOODS if not any(_is_mood(tag, m) for tag in tags)]
    return sorted([*tags, *plain])


def _is_mood(tag: str, mood: str) -> bool:
    return any(
        word.startswith(start)
        for word in re.findall(r"[a-z]+", tag)
        for start in _SAME.get(mood, (mood,))
    )


def as_directed(tags: list[str], moods: list[str]) -> bool:
    """
    Whether a line was heard as its tags ask for: in one of these ways, and in all of those that are
    PLAIN. Moods beside each other, such as teasing and amused, are often taken for one another.
    """

    def heard(tag: str) -> bool:
        return any(
            tag == mood
            or _is_mood(tag, mood)
            or any(_is_mood(tag, m) and _is_mood(mood, m) for m in MOODS)
            for mood in moods
        )

    plain = [tag for tag in tags if any(_is_mood(tag, m) for m in PLAIN)]
    return all(map(heard, plain)) and any(map(heard, tags))


def read_rows(answer: str, asked: list[int]) -> dict[int, dict]:
    """The rows of an answer to CHECK, by line from 0. What isn't there wasn't heard."""
    rows = {}
    for raw in answer.splitlines():
        cells = [cell.strip() for cell in raw.strip(" |*`").split("|")]
        number = re.match(r"\D*(\d+)", cells[0]) if len(cells) >= 5 else None
        if number and int(number[1]) - 1 in asked:
            words, voice, mood, sound = cells[1:5]
            if words.lower().strip(".") == "missing":
                voice, mood, sound = "", "", ""  # There is nothing to hear
            rows[int(number[1]) - 1] = {
                "words": _fault(words),
                "voice": _fault(voice),
                "mood": [m.strip().lower() for m in mood.split(",") if m.strip(" ?")],
                "sound": _fault(sound),
            }
    return rows


def is_as_written(row: dict, tags: list[str]) -> bool:
    """Whether a line was heard as the script has it."""
    return not (row["words"] or row["voice"] or row["sound"]) and mood_fits(row, tags)


def mood_fits(row: dict, tags: list[str]) -> bool:
    return not tags or not row["mood"] or as_directed(tags, row["mood"])


def in_both(first: dict, second: dict, tags: list[str]) -> dict:
    """What two hearings of a line agree on. A listener now and then hears a fault that isn't there."""
    return {
        **{key: first[key] if second[key] else None for key in FAULTS},
        "mood": second["mood"] if mood_fits(second, tags) else first["mood"],
    }


def _fault(cell: str) -> Optional[str]:
    """What is wrong; None for ok, and if the listener can't tell."""
    cell = cell.strip().strip(".")
    return None if cell.lower() in ("ok", "", "-", "?") else cell


async def _hear(config: ModelConfig, text: str, *sounds: bytes) -> str:
    """Ask the model about recordings. It isn't asked again if it refuses."""
    content = [{"type": "text", "text": text}]
    for number, sound in enumerate(sounds, 1):
        if len(sounds) > 1:
            content.append({"type": "text", "text": f"Take {number}:"})
        data = base64.b64encode(sound).decode()
        content.append(
            {"type": "input_audio", "input_audio": {"data": data, "format": "mp3"}}
        )
    if config.reasoning_effort:
        config = replace(config, reasoning_effort=EFFORT)
    try:
        answer, usage = await complete(
            config,
            [{"role": "user", "content": content}],
            system_prompt=SYSTEM,
            max_output_tokens=min(
                ANSWER_TOKENS, config.max_output_tokens or ANSWER_TOKENS
            ),
            require_complete=True,
        )
    except IncompleteAnswer as e:
        raise NotHeard(
            "refused" if e.stop_reason == STOP_REFUSAL else "its answer was cut off"
        ) from e
    except Exception as e:
        log.warning(f"{config.model_id} did not listen: {e}")
        raise NotHeard(" ".join(str(e).split())[:200] or type(e).__name__) from e
    log.info(
        f"Listened with {config.model_id}: {sum(map(audio.length, sounds)):.0f} s, "
        f"{usage.input_tokens} tokens in, {usage.output_tokens} out"
    )
    return answer.strip()


async def _all(tasks: list) -> list:
    """The results in order, a NotHeard in place of one; a few at the same time."""
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(task):
        async with gate:
            try:
                return await task
            except NotHeard as e:
                return e

    return await asyncio.gather(*(one(task) for task in tasks))


async def _sounds(
    conversation_id: str, scene: dict, pieces: list[Piece]
) -> list[bytes]:
    if not pieces:
        return []
    sound = await voices.scene_audio(conversation_id, scene, 0)
    return await audio.cut(
        sound, [(piece.around[0].start, piece.around[-1].end) for piece in pieces]
    )


def _beside(piece: Piece) -> str:
    """The lines that are only there for context."""
    others = [n + 1 for u in (piece.before, piece.after) if u for n in u.lines]
    if not others:
        return ""
    named = " and ".join(map(str, others))
    return f"\nOnly for context, and perhaps cut at the edge: {named}.\n"


def _range(lines: list[int]) -> str:
    return f"{lines[0] + 1} to {lines[-1] + 1}" if len(lines) > 1 else f"{lines[0] + 1}"


async def check(
    config: ModelConfig,
    conversation_id: str,
    scene: dict,
    lines: list[dict],
    wanted: list[int],
) -> tuple[dict[int, dict], dict[int, str]]:
    """
    Listen to these lines and compare them with the script. What was heard is kept with the take, so
    that the same audio is only listened to once by a model.

    :param scene: The stored scene; `lines` what its script says ({speaker, text}).
    :param wanted: Lines with a voice, from 0.
    :return: What was heard, by line (read_rows()), and why the others weren't.
    """
    for part in scene["parts"]:
        if part["status"] == "ready":
            voices.keep_as_take(conversation_id, part)
    known = _known(config, conversation_id, scene["parts"])
    pieces = [
        piece
        for piece in pieces_of(units_of(scene["parts"]))
        if any(n in wanted and n not in known for n in piece.lines)
    ]
    sounds = await _sounds(conversation_id, scene, pieces)
    voice_of = await voices.described(conversation_id, scene) if pieces else {}

    async def once(piece: Piece, sound: bytes) -> dict[int, dict]:
        shown = [n for unit in piece.around for n in unit.lines]
        described = _described(lines, shown, voice_of)
        answer = await _hear(
            config,
            CHECK.format(
                lines=_numbered(lines, shown),
                beside=_beside(piece),
                voices=described,
                described=" and is described with" if described else "",
                asked=_range(piece.lines),
                moods=", ".join(_moods(lines, piece.lines)),
            ),
            sound,
        )
        rows = read_rows(answer, piece.lines)
        if not rows:
            log.warning(f"{config.model_id} answered in another form: {answer[:200]!r}")
            raise NotHeard(
                "refused" if len(answer) < 400 else "it gave no clear answer"
            )
        return rows

    async def one(piece: Piece, sound: bytes) -> dict[int, dict]:
        """What is wrong has to be heard twice."""
        rows = await once(piece, sound)
        tags = {n: tags_of(lines[n]["text"]) for n in rows}
        if all(is_as_written(row, tags[n]) for n, row in rows.items()):
            return rows
        try:
            again = await once(piece, sound)
        except NotHeard:  # Better one hearing than none
            return rows
        return {
            n: in_both(row, again[n], tags[n]) if n in again else row
            for n, row in rows.items()
        }

    not_heard: dict[int, str] = {}
    results = await _all([one(p, s) for p, s in zip(pieces, sounds)])
    for piece, result in zip(pieces, results):
        if isinstance(result, NotHeard):
            not_heard.update({n: result.reason for n in piece.lines})
            continue
        known.update(result)
        _remember(config, conversation_id, piece, result)
        not_heard.update(
            {n: "it left the line out" for n in piece.lines if n not in result}
        )
    return (
        {n: known[n] for n in wanted if n in known},
        {n: why for n, why in not_heard.items() if n in wanted and n not in known},
    )


def _known(config: ModelConfig, conversation_id: str, parts: list[dict]) -> dict:
    """What this model heard in the takes that play now."""
    heard = {
        take["key"]: take["heard"]
        for take in db.get_story_takes(conversation_id)
        if take["heard"]
    }
    return {
        part["first"] + int(place): row
        for part in parts
        if part["status"] == "ready"
        for place, row in heard.get(part["key"], {}).get(config.model_id, {}).items()
    }


def _remember(
    config: ModelConfig, conversation_id: str, piece: Piece, rows: dict[int, dict]
) -> None:
    takes = {take["key"]: take for take in db.get_story_takes(conversation_id)}
    for part in {unit.part["key"]: unit.part for unit in piece.units}.values():
        take = takes.get(part["key"])
        if take is None:  # Changed meanwhile
            continue
        heard = dict(take["heard"] or {})
        heard[config.model_id] = {
            **heard.get(config.model_id, {}),
            **{
                str(n - part["first"]): row
                for n, row in rows.items()
                if part["first"] <= n <= part["last"]
            },
        }
        db.set_story_take_heard(conversation_id, part["key"], heard)


async def answer(
    config: ModelConfig,
    conversation_id: str,
    scene: dict,
    lines: list[dict],
    wanted: list[int],
    question: str,
) -> list[tuple[str, str]]:
    """Ask something about these lines: (which lines, what the listener says) for every piece."""
    pieces = [
        piece
        for piece in pieces_of(units_of(scene["parts"]))
        if any(n in wanted for n in piece.lines)
    ]
    sounds = await _sounds(conversation_id, scene, pieces)
    asked = [
        _hear(
            config,
            QUESTION.format(
                lines=_numbered(lines, [n for u in piece.around for n in u.lines]),
                beside=_beside(piece),
                question=question,
            ),
            sound,
        )
        for piece, sound in zip(pieces, sounds)
    ]
    return [
        (
            _range(piece.lines),
            f"not heard, {why(result.reason)}"
            if isinstance(result, NotHeard)
            else result,
        )
        for piece, result in zip(pieces, await _all(asked))
    ]


def why(reason: str) -> str:
    return "the model refused to listen" if reason == "refused" else reason


async def compare(
    config: ModelConfig, line: str, quality: str, first: bytes, second: bytes
) -> tuple[int, bool, str]:
    """
    Which of two takes of a line is more of something. Asked in both orders: it counts only if both
    answers name the same one, since a listener that has to choose finds a winner every time.

    :return: 1, 2, or 0 for no difference; whether both answers call it clear; what decided it.
    """
    text = COMPARE.format(line=without_tags(line), quality=quality)
    results = await _all(
        [_hear(config, text, first, second), _hear(config, text, second, first)]
    )
    for result in results:
        if isinstance(result, NotHeard):
            raise result
    rows = [[cell.strip() for cell in str(r).split("|")] for r in results]
    chosen = [re.sub(r"\D", "", row[0]) for row in rows]
    if chosen not in (["1", "2"], ["2", "1"]):
        return 0, False, ""
    clear = all(len(row) > 1 and row[1].lower().startswith("clear") for row in rows)
    return int(chosen[0]), clear, rows[0][2] if len(rows[0]) > 2 else ""
