"""
Speech that is made on the server on its own (docs/read_aloud.md).

A tap on "read aloud" starts a task of its own, not a part of the request: the app can be closed,
and finds the finished speech when it comes back. One task runs per message, and a second tap
joins it. The state is in message_speech (rewriting, speaking, ready, failed), the audio is a file
in FILES_DIR. The tasks live in this process, so a row that says "speaking" without a task was
interrupted, e.g. by a restart; its script is kept, and another try only makes the audio.

Whoever changes or deletes a message calls forget(), which stops the task and deletes the audio.
"""

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Optional

from backend import config
from backend.catalog.resolver import resolve_speech_model
from backend.database import db
from backend.services import answer_runs
from backend.services.speech import audio, providers
from backend.services.speech.providers import Provider, SpeechError, VoiceLine
from backend.services.speech.script import (
    NARRATOR,
    USER,
    Line,
    Player,
    write_script,
)

log = logging.getLogger(__name__)

RUNNING = ("rewriting", "speaking")


@dataclass(eq=False)
class SpeechRun:
    """The making of one message's speech."""

    message_id: int
    conversation_id: str
    task: Optional[asyncio.Task] = None
    part: int = 0  # Parts that are spoken
    parts: int = 0
    for_chat: bool = (
        False  # Made because somebody listens to the whole chat (listen.py)
    )
    begun: float = field(default_factory=time.monotonic)


# The speech being made, by message
_runs: dict[int, SpeechRun] = {}


def audio_path(conversation_id: str, message_id: int) -> Path:
    return Path(config.FILES_DIR) / f"speech_{conversation_id}_{message_id}.mp3"


def message_text(message: dict) -> str:
    """The text of a stored message; one with attachments is stored as JSON."""
    content = message.get("content") or ""
    if content.startswith("{"):
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict) and isinstance(parsed.get("content"), str):
                content = parsed["content"]
        except ValueError:
            pass
    return content.strip()


# =========================================================================
# State
# =========================================================================


def _state(row: dict) -> Optional[dict]:
    """A message_speech row as the app gets it; None if its audio is gone."""
    message_id, status, error = row["message_id"], row["status"], row["error"]
    run = _runs.get(message_id)
    if status in RUNNING and run is None:
        status, error = "failed", "interrupted"
    if (
        status == "ready"
        and not audio_path(row["conversation_id"], message_id).is_file()
    ):
        return None
    return {
        "messageId": message_id,
        "status": status,
        "part": run.part if run else 0,
        "parts": run.parts if run else 0,
        "elapsed": int(time.monotonic() - run.begun) if run else 0,
        "provider": row["provider"],
        "duration": row["duration"],
        "error": error if status == "failed" else None,
        "madeAt": int(row["updated_at"].timestamp() * 1000),
        "forChat": run.for_chat if run else False,
    }


async def wait_for(message_id: int) -> None:
    """Until the speech of a message isn't being made any more, however that ends."""
    run = _runs.get(message_id)
    if run and run.task:
        await asyncio.wait({run.task})


async def read_audio(conversation_id: str, message_id: int) -> bytes:
    """The finished speech; one from before audio.standard() is brought into that format."""
    path = audio_path(conversation_id, message_id)
    data = path.read_bytes()
    plain = await audio.standard(data)
    if plain != data and path.is_file():
        path.write_bytes(plain)
    return plain


def state(message_id: int) -> Optional[dict]:
    row = db.get_message_speech(message_id)
    return _state(row) if row else None


def conversation_states(conversation_id: str) -> list[dict]:
    """The speech of all messages of a conversation that have one."""
    states = [_state(row) for row in db.get_conversation_speech(conversation_id)]
    return [entry for entry in states if entry]


def script(conversation_id: str, message_id: int) -> Optional[dict]:
    """What is read, once the message is rewritten: the lines, their starts and the voices' names."""
    row = db.get_message_speech(message_id)
    if not row or row["conversation_id"] != conversation_id or not row["script"]:
        return None
    if row["status"] == "rewriting":  # The script is an earlier one
        return None
    kept = row["script"]
    return {
        "mode": kept.get("mode") or "single",
        "lines": kept["lines"],
        "voices": kept.get("voices") or {},
    }


# =========================================================================
# Voices
# =========================================================================


def speech_settings(conversation_id: str) -> dict:
    """How the conversation's agent is read aloud (personas.speech); {} without an agent."""
    conversation = db.get_conversation_by_id(conversation_id)
    persona_id = (conversation or {}).get("persona_id")
    persona = db.get_persona_by_id(persona_id) if persona_id is not None else None
    return (persona or {}).get("speech") or {}


def _members(settings: dict) -> list[dict]:
    """The agent's cast, with the user's character (by the name USER if it has none)."""
    members = [m for m in settings.get("cast") or [] if m["name"].strip()]
    user = settings.get("user") or {}
    return [*members, {**user, "name": (user.get("name") or "").strip() or USER}]


def _cast_voice(name: str, cast: dict[str, str]) -> Optional[str]:
    """The voice of a speaker: by the whole name, else by a first name that only one of the cast has."""
    if name.casefold() in cast:
        return cast[name.casefold()]
    first = name.casefold().split()[0] if name.split() else ""
    alike = {voice for known, voice in cast.items() if known.split()[0] == first}
    return alike.pop() if len(alike) == 1 else None


async def give_voices(
    lines: list[Line],
    settings: dict,
    provider: Provider,
    voice: str,
    by_user: bool = False,
) -> list[VoiceLine]:
    """
    Every line with the voice that says it. In roleplay mode the agent's voice is the narrator's;
    a character outside the cast gets a voice picked from its name, so it keeps it in every message.

    :param by_user: A message of the user: with one voice per message, theirs is another one.
    """
    # Voices belong to a provider: if the agent's isn't set up any more, its voices don't count
    own = provider.id == settings.get("provider")
    if settings.get("mode") != "roleplay":
        if by_user:
            theirs = (settings.get("user") or {}).get("voice") if own else None
            voice = theirs or await provider.voice_for_stranger(USER, None, {voice})
        return [VoiceLine(voice, line.text, n) for n, line in enumerate(lines)]
    cast = {
        member["name"].strip().casefold(): member["voice"]
        for member in _members(settings)
        if own and member.get("voice")
    }
    others = (settings.get("otherVoices") or {}) if own else {}
    kinds = {line.speaker.casefold(): line.kind for line in lines if line.kind}
    taken = {voice, *cast.values()}
    chosen = {NARRATOR.casefold(): voice}
    for line in lines:
        name = line.speaker.casefold()
        if name in chosen:
            continue
        found = _cast_voice(line.speaker, cast)
        if found is None:
            kind = kinds.get(name)
            pool = (
                others.get(kind)
                if kind
                else (others.get("female") or []) + (others.get("male") or [])
            )
            found = providers.pick(
                line.speaker, pool or [], taken
            ) or await provider.voice_for_stranger(line.speaker, kind, taken)
        chosen[name] = found
    return [
        VoiceLine(chosen[line.speaker.casefold()], line.text, n)
        for n, line in enumerate(lines)
    ]


async def _voice_names(
    lines: list[Line], spoken: list[VoiceLine], provider: Provider
) -> dict[str, str]:
    """The name of each speaker's voice, for the script the app shows."""
    try:
        names = {voice.id: voice.name for voice in await provider.voices()}
    except SpeechError:
        names = {}
    return {
        line.speaker: names.get(said.voice, said.voice)
        for line, said in zip(lines, spoken)
    }


# =========================================================================
# Making it
# =========================================================================


def max_chars(user: dict) -> int:
    """How long a message may be for the user to have it read aloud."""
    if user.get("is_guest"):
        return min(config.GUEST_MAX_SPEECH_CHARS, config.SPEECH_MAX_CHARS)
    return config.SPEECH_MAX_CHARS


@dataclass
class SpeechPlan:
    """New speech to make, checked: everything start() needs."""

    message_id: int
    conversation_id: str
    text: str
    settings: dict
    provider: Provider
    voice: str
    user: dict
    script: Optional[dict]  # What an earlier try left
    ask_chat: Optional[Callable[[str], Awaitable[str]]]  # The chat's model, see plan()
    player: Optional[Player]  # The user, if they wrote the message


def plan(
    message: dict,
    conversation_id: str,
    user: dict,
    again: bool = False,
    ask_chat: Optional[Callable[[str], Awaitable[str]]] = None,
) -> dict | SpeechPlan:
    """
    What a tap on "read aloud" does: the state of the speech that is there or being made, or the
    plan for new speech.

    :param again: Make it new, with a new script.
    :param ask_chat: Sends a request to the chat's model after the conversation up to the message,
        for users who want that model to rewrite (user_settings.speech_chat_model).
    :raises SpeechError: 'unavailable' without a provider, 'empty' for a message without text,
        'too_long' over max_chars().
    """
    if not again:
        there = state(message["id"])
        if there and there["status"] != "failed":
            return there
    text = message_text(message)
    if not text:
        raise SpeechError("empty")
    if len(text) > max_chars(user):
        raise SpeechError("too_long")
    settings = speech_settings(conversation_id)
    chosen = providers.choose(settings.get("provider"), settings.get("voice"))
    if chosen is None:
        raise SpeechError("unavailable")
    earlier = None if again else db.get_message_speech(message["id"])
    return SpeechPlan(
        message["id"],
        conversation_id,
        text,
        settings,
        chosen[0],
        chosen[1],
        user,
        (earlier or {}).get("script"),
        ask_chat,
        _player(message, conversation_id, settings),
    )


def _player(message: dict, conversation_id: str, settings: dict) -> Optional[Player]:
    """The user's part, if the message is theirs."""
    if message.get("roleName") != "user":
        return None
    before = [
        earlier
        for earlier in db.get_newest_messages(conversation_id, 5, message["id"])
        if earlier["roleName"] != "system"
    ]
    name = ((settings.get("user") or {}).get("name") or "").strip()
    return Player(name or None, message_text(before[-1]) if before else "")


def start(planned: SpeechPlan, for_chat: bool = False) -> dict:
    """Start making the speech, in place of an earlier one; its state."""
    message_id, conversation_id = planned.message_id, planned.conversation_id
    forget(conversation_id, message_id)
    db.save_message_speech(
        message_id,
        conversation_id,
        "rewriting",
        planned.provider.id,
        script=planned.script,
    )
    run = SpeechRun(message_id, conversation_id, for_chat=for_chat)
    _runs[message_id] = run
    run.task = asyncio.create_task(_make(run, planned), name=f"speech-{message_id}")
    answer_runs.wait_at_shutdown(run.task)
    return state(message_id)


def leave_out(conversation_id: str, message_id: int, error: str) -> None:
    """Keep that a message can't be read, for a chat that is read as a whole."""
    db.save_message_speech(message_id, conversation_id, "failed", None)
    db.update_message_speech(message_id, error=error)


async def _make(run: SpeechRun, planned: SpeechPlan) -> None:
    """The task: rewrite, speak, store. A run that was forgotten meanwhile stores nothing."""

    def store(status: str, **values) -> bool:
        if _runs.get(run.message_id) is not run:
            return False
        return db.update_message_speech(run.message_id, status=status, **values)

    provider = planned.provider
    try:
        script = await _script(planned)
        lines = [_line(line) for line in script["lines"]]
        if not lines:
            raise SpeechError("empty")
        voiced = await give_voices(
            lines,
            planned.settings,
            provider,
            planned.voice,
            planned.player is not None,
        )
        script["voices"] = await _voice_names(lines, voiced, provider)
        store("speaking", script=script)

        def progress(done: int, parts: int) -> None:
            run.part, run.parts = done, parts

        made = await provider.speak(voiced, progress)
        sound = await audio.standard(made.audio)
        for number, line in enumerate(script["lines"]):
            line["start"] = made.starts.get(number)
        path = audio_path(run.conversation_id, run.message_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(".new")
        new.write_bytes(sound)
        try:
            seconds = audio.length(sound)
            # No await from here on: a message that is changed or deleted now is seen by forget()
            if store("ready", duration=seconds, error=None, script=script):
                os.replace(new, path)
                log.info(
                    f"Speech of message {run.message_id}: {len(planned.text)} characters, "
                    f"{seconds} s, {provider.id}"
                )
        finally:
            new.unlink(missing_ok=True)
    except asyncio.CancelledError:
        # The server shuts down. The one that takes over may have made it anew meanwhile
        row = db.get_message_speech(run.message_id)
        if row and row["status"] in RUNNING:
            store("failed", error="interrupted")
        raise
    except SpeechError as e:
        log.warning(f"Speech of message {run.message_id} failed ({e.code}): {e}")
        store("failed", error=e.code)
    except Exception as e:
        log.error(f"Speech of message {run.message_id} failed: {e}", exc_info=True)
        store("failed", error="failed")
    finally:
        if _runs.get(run.message_id) is run:
            del _runs[run.message_id]


def _line(kept: dict) -> Line:
    return Line(kept["speaker"], kept["text"], kept.get("kind"))


async def _script(planned: SpeechPlan) -> dict:
    """The script to read: the one of an earlier try, if nothing it came from has changed."""
    text, settings, user = planned.text, planned.settings, planned.user
    earlier = planned.script
    mode = "roleplay" if settings.get("mode") == "roleplay" else "single"
    cast = {
        member["name"].strip(): " ".join((member.get("manner") or "").split()) or None
        for member in _members(settings)
    }
    if not (settings.get("user") or {}).get("name") and planned.player is None:
        cast.pop(USER)  # Nobody the storyteller would write
    own = None if user.get("is_guest") else db.get_user_settings(user["user_id"])
    rules = (own or {}).get(f"speech_prompt_{mode}")
    model = resolve_speech_model(user)
    ask_chat = planned.ask_chat if (own or {}).get("speech_chat_model") else None
    basis = hashlib.sha256(
        json.dumps(
            [
                text,
                mode,
                cast,
                rules,
                model.id if model else None,
                ask_chat is not None,
                planned.player is not None,
            ]
        ).encode()
    ).hexdigest()
    if earlier and earlier.get("basis") == basis:
        lines = [_line(line) for line in earlier["lines"]]
    else:
        lines = await write_script(
            text, mode, model, rules, cast, ask_chat, planned.player
        )
    return {
        "basis": basis,
        "mode": mode,
        "lines": [line.to_json() for line in lines],
    }


# =========================================================================
# Forgetting it
# =========================================================================


def _delete_files(conversation_id: str, gone: Callable[[int], bool]) -> None:
    """
    Delete the audio of those messages of a conversation, with what the version before
    message_speech kept (tts_<conversation>_<message>.mp3 and its texts).
    """
    folder = Path(config.FILES_DIR)
    if not folder.is_dir():
        return
    for prefix in (f"speech_{conversation_id}_", f"tts_{conversation_id}_"):
        for path in folder.iterdir():
            if not path.name.startswith(prefix):
                continue
            number = re.match(r"-?\d+", path.name[len(prefix) :])
            if number is None or not gone(int(number[0])):
                continue
            try:
                path.unlink(missing_ok=True)
            except OSError as e:
                log.error(f"Could not delete the speech {path.name}: {e}")


def forget(
    conversation_id: str, message_id: Optional[int] = None, following: bool = False
) -> None:
    """
    Stop and delete the speech of a message whose text changed or that is gone, with `following`
    also of all later ones; without a message, of the whole conversation. Never awaits, so it also
    works while a stopped answer is stored.
    """

    def gone(number: int) -> bool:
        return (
            message_id is None
            or number == message_id
            or (following and number > message_id)
        )

    for run in list(_runs.values()):
        if run.conversation_id == conversation_id and gone(run.message_id):
            del _runs[run.message_id]
            if run.task is not None:
                run.task.cancel()
    db.delete_message_speech(conversation_id, message_id, following)
    _delete_files(conversation_id, gone)
