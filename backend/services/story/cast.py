"""
The voices of a story (docs/stories.md, "The cast").

A story speaks with the voices of its chat's agent (personas.speech) until somebody changes one.
Then all of them are written down as its own (stories.speech), and what is changed in the agent
later doesn't change a finished play. Written down are also the voices that were picked by
themselves, for characters the agent has none for: each is picked from those the others don't have,
so one more taken voice would give somebody else another one. If the agent has other voices by now than
the audio was made with, those of the audio count.

stories.speech has the shape of personas.speech, with these more:
    picked: [{"name", "voice", "manner", "as"}], the characters outside the agent's cast; "as" is who
        of the cast it is by another name, whose voice it has
    own: on everybody whose voice or manner was changed here; on the settings themselves it is the
        narrator's

Another voice makes no audio. The parts it speaks in are missing afterwards (runs.fit_voices()), and
made like all others when somebody asks for that.
"""

import asyncio
import logging
import re
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Callable, Optional

from backend.database import db
from backend.services.speech.providers import Provider, SpeechError, Voice
from backend.services.speech.runs import cast_voices, give_voices, member_of
from backend.services.speech.script import NARRATOR, parse_script
from backend.services.story import runs, versions, voices

log = logging.getLogger(__name__)

# The length of the line a voice is tried with, of those a character has
TRIAL_CHARS = 90
# How many scenes are looked at at once for what a change costs
LOOKS = 4


class UnknownName(Exception):
    """Nobody of that name speaks in the story."""


class UnknownVoice(Exception):
    """The voice service has no such voice."""


@dataclass
class Said:
    scene: int  # Its id
    number: int
    line: int  # From 0
    text: str


@dataclass
class Character:
    """Somebody who speaks in the story."""

    name: str
    role: str = "character"  # Or 'narrator', 'player'
    voice: str = ""
    manner: Optional[str] = None
    chosen: bool = False  # For this story, and not the agent's or picked by itself
    lines: list[Said] = field(default_factory=list)

    @property
    def scenes(self) -> list[int]:
        """The numbers of the scenes they speak in."""
        return list(dict.fromkeys(said.number for said in self.lines))

    @property
    def trial(self) -> Said:
        """A line to try a voice with: not a single word, and not a speech."""
        return min(self.lines, key=lambda said: abs(len(said.text) - TRIAL_CHARS))


# =========================================================================
# Who speaks
# =========================================================================


@dataclass
class _Speaker:
    name: str  # As the scripts have it
    voices: Counter = field(default_factory=Counter)  # By how much they say with them
    heard: Counter = field(default_factory=Counter)  # The same, of the audio there is
    lines: list[Said] = field(default_factory=list)


async def _speakers(
    conversation_id: str, own: dict
) -> tuple[Provider, str, dict[str, _Speaker]]:
    """The voice service, the narrator's voice, and everybody in the scripts by their name in lower case."""
    provider, narrator = voices.provider_of(own)
    names, found, known = voices.cast(own), {}, []
    if not (db.get_story(conversation_id) or {}).get("speech"):
        try:
            known = [voice.id for voice in await provider.voices()]
        except SpeechError as e:
            log.warning(f"The voices of {provider.id} are not known: {e}")
    for number, scene in enumerate(db.get_story_scenes(conversation_id), 1):
        lines = parse_script(scene["script"] or "", names)
        spoken = await give_voices(lines, own, provider, narrator)
        heard = voices.heard_voices(scene, spoken, provider, known) if known else {}
        for line, said in zip(lines, spoken):
            speaker = found.setdefault(line.speaker.casefold(), _Speaker(line.speaker))
            speaker.voices[said.voice] += len(line.text)
            if said.number in heard:
                speaker.heard[heard[said.number]] += len(line.text)
            speaker.lines.append(Said(scene["id"], number, said.number, line.text))
    return provider, narrator, found


async def _written_down(
    conversation_id: str,
) -> tuple[Provider, dict, dict[str, _Speaker]]:
    """The voices the story speaks with, all of them, as its own; and who speaks."""
    story = db.get_story(conversation_id) or {}
    own = voices.settings(conversation_id, story.get("player"))
    provider, narrator, speakers = await _speakers(conversation_id, own)
    mine = provider.id == own.get("provider")  # Else its voices are another service's

    def voice_of(name: str) -> Optional[str]:
        speaker = speakers.get(name.casefold())
        return speaker and (speaker.heard or speaker.voices).most_common(1)[0][0]

    def member(one: dict) -> dict:
        name = (one.get("name") or "").strip()
        voice = voice_of(name) or (one.get("voice") if mine else None)
        return {**one, "name": name, "voice": voice}

    result = {
        **own,
        "provider": provider.id,
        "voice": voice_of(NARRATOR) or narrator,
        "cast": [member(one) for one in own.get("cast") or []],
        "user": member(own.get("user") or {}),
        "otherVoices": (own.get("otherVoices") or {}) if mine else {},
        "picked": [member(one) for one in own.get("picked") or []],
    }
    cast = cast_voices(own) if mine else {}
    names = {name.casefold(): name for name in voices.by_name(result)}
    for key, speaker in speakers.items():
        if key not in names:
            alias = member_of(speaker.name, cast)
            result["picked"].append(
                {
                    "name": speaker.name,
                    "voice": voice_of(key),
                    **({"as": names[alias]} if alias else {}),
                }
            )
    return provider, result, speakers


async def characters(conversation_id: str) -> tuple[Provider, list[Character]]:
    """
    Everybody who speaks in the story, the narrator first, then who says most.

    :raises SpeechError: 'unavailable' without a voice service.
    """
    provider, own, speakers = await _written_down(conversation_id)
    player = own["user"]["name"]
    found: dict[str, Character] = {}
    for name, one in voices.by_name(own).items():
        speaker = speakers.get(name.casefold())
        who = found.setdefault(one.get("as") or name, Character(one.get("as") or name))
        who.lines += speaker.lines if speaker else []
        if not one.get("as"):
            who.voice, who.chosen = one["voice"] or "", bool(one.get("own"))
            who.manner = one.get("manner") if name != NARRATOR else None
            who.role = {NARRATOR: "narrator", player: "player"}.get(name, "character")
    return provider, sorted(
        (who for who in found.values() if who.lines),
        key=lambda who: (
            who.role != "narrator",
            -sum(len(said.text) for said in who.lines),
        ),
    )


def matching(known: list[Voice], words: str) -> list[Voice]:
    """The voices whose name or description has all of these words, or words that begin so."""
    wanted = re.findall(r"\w+", words.casefold())
    return [
        voice
        for voice in known
        if all(
            any(
                has.startswith(word)
                for has in re.findall(
                    r"\w+", f"{voice.name} {voice.description}".casefold()
                )
            )
            for word in wanted
        )
    ]


async def voice_named(provider: Provider, wanted: str) -> Voice:
    """
    A voice by its id or its name. ElevenLabs says in a name what the voice is like ("Lily - Velvety
    Actress"): "Lily" is enough.

    :raises UnknownVoice: Also for a name that several have.
    """
    known = await provider.voices()
    name = wanted.strip().casefold()
    found = (
        [v for v in known if v.id == wanted]
        or [v for v in known if v.name.casefold() == name]
        or [v for v in known if re.split(r"\s+[-–—]\s+", v.name.casefold())[0] == name]
    )
    if len(found) != 1:
        raise UnknownVoice(wanted)
    return found[0]


# =========================================================================
# Another voice
# =========================================================================


def _apply(own: dict, name: str, what: dict) -> None:
    """:param what: "voice" and "manner", those that change."""
    everybody = voices.by_name(own)
    names = {known.casefold(): known for known in everybody}
    known = names.get(name.strip().casefold())
    if known is None:
        raise UnknownName(name)
    known = everybody[known].get("as") or known
    one = everybody[known]
    if known == NARRATOR:  # How it tells is for the notes
        what = {key: value for key, value in what.items() if key != "manner"}
    if any((one.get(key) or None) != value for key, value in what.items()):
        one.update(what, own=True)
    for other in own["picked"]:
        if other.get("as") == known and "voice" in what:
            other["voice"] = what["voice"]


async def change(
    conversation_id: str,
    changes: dict[str, dict],
    begin: Optional[Callable[[], int]] = None,
) -> list[str]:
    """
    Give characters another voice, or say how they speak. What they say has no voice then until it is
    asked for.

    :param changes: By their name, {"voice": an id, "manner": how they speak}, each only if it changes.
    :param begin: Of the answer that does it, which begins its version. None for the user on the page,
        whose change is a version of its own.
    :return: Who changed; nothing happened if that is nobody.
    :raises UnknownName, UnknownVoice: Nothing was changed.
    :raises runs.Stopped: 'changed' if the voices were changed at the same moment.
    """
    before = (db.get_story(conversation_id) or {}).get("speech")
    provider, was, _ = await _written_down(conversation_id)
    own = deepcopy(was)
    for name, what in changes.items():
        if what.get("voice"):
            await voice_named(provider, what["voice"])
        _apply(own, name, what)
    changed = voices.others_speak(was, own)
    if changed:
        await _put(conversation_id, before, was, own, begin)
    return changed


async def forget(conversation_id: str) -> None:
    """
    The user has the story speak with the agent's voices again, as they are now.

    :raises runs.Stopped: As change().
    """
    before = (db.get_story(conversation_id) or {}).get("speech")
    if before is not None:
        await _put(conversation_id, before, before, None, None)


async def _put(
    conversation_id: str,
    before: Optional[dict],
    was: dict,
    now: Optional[dict],
    begin: Optional[Callable[[], int]],
) -> None:
    """:param was: What the story had before, written down. A change goes back to that."""
    # Nothing awaits until all of it is stored
    story = db.get_story(conversation_id)
    if story is None or story["speech"] != before:
        raise runs.Stopped("changed")
    if before is None:
        db.update_story(conversation_id, speech=was)
        versions.not_its_own(conversation_id, "speech", None, was)
    if begin:
        begin()
        db.update_story(conversation_id, speech=now)
    else:
        versions.not_its_own(conversation_id, "speech", was, now)
        version = versions.begin(conversation_id, None)
        db.update_story(conversation_id, speech=now)
        versions.end(conversation_id, version)
    await runs.fit_voices(conversation_id)


async def price(
    conversation_id: str, name: Optional[str] = None, voice: Optional[str] = None
) -> tuple[int, int]:
    """
    What it would take to give somebody this voice, or everybody the agent's again: how many
    characters have to be spoken for it, and in how many scenes. Lines around theirs are among them
    where theirs can't be cut out.

    :raises UnknownName, UnknownVoice:
    """
    player = (db.get_story(conversation_id) or {}).get("player")
    if name and voice:
        provider, own, _ = await _written_down(conversation_id)
        await voice_named(provider, voice)
        _apply(own, name, {"voice": voice})
    else:
        own = voices.settings(conversation_id, player, agents=True)
    looks = asyncio.Semaphore(LOOKS)

    async def more(scene: dict) -> int:
        """How much of a scene would be without a voice that has one."""
        if not scene["script"] or scene["parts"] is None:
            return 0
        async with looks:
            planned = await voices.plan_scene(
                conversation_id,
                scene,
                player,
                before=scene["script"],
                own=own,
                dry=True,
            )
        after = {**scene, "parts": [part for part, _ in planned]}
        missing = runs.missing_characters([after]) - runs.missing_characters([scene])
        return max(0, missing)

    scenes = db.get_story_scenes(conversation_id)
    found = await asyncio.gather(*(more(scene) for scene in scenes))
    return sum(found), sum(count > 0 for count in found)


async def try_voice(
    conversation_id: str, scene_id: int, line: int, voice: str
) -> bytes:
    """
    A line of the story with another voice, as MP3. It costs what the line costs, and isn't kept.

    :raises UnknownName: There is no such line.
    :raises UnknownVoice:
    :raises SpeechError: 'refused' also for a line that was refused with this voice before.
    """
    story = db.get_story(conversation_id) or {}
    own = voices.settings(conversation_id, story.get("player"))
    provider, _ = voices.provider_of(own)
    scene = runs.scene_of(conversation_id, scene_id) or {}
    lines = parse_script(scene.get("script") or "", voices.cast(own))
    if not 0 <= line < len(lines) or len(lines[line].text) > provider.PART_CHARS:
        raise UnknownName(line)
    known = await voice_named(provider, voice)
    return await voices.try_line(conversation_id, provider, known.id, lines[line].text)
