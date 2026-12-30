"""
Read aloud API endpoints (docs/read_aloud.md).

A message's speech is made by a task of its own on the server: POST starts it and returns at
once, GET tells how far it is, and the audio is there once it is ready. The admins' endpoints
list the voices for the Agents page.
"""

import logging
from functools import partial
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

from backend.api.messages import ask_after_message
from backend.database import db
from backend.security.auth import (
    get_current_user,
    is_admin,
    require_admin,
    verify_conversation_ownership,
)
from backend.security.guest_limits import count_guest_request
from backend.security.logging import crud_logger
from backend.services.hidden_content import family_mode
from backend.services.speech import listen, providers, runs
from backend.services.speech.providers import SpeechError
from backend.services.speech.script import DEFAULT_PROMPTS, FORMATS

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Speech"])

# Samples of voices already loaded, so playing one again costs nothing
_samples: dict[tuple[str, str], bytes] = {}
MAX_SAMPLES = 100


class SpeechState(BaseModel):
    """The speech of a message."""

    messageId: int
    status: str  # rewriting, speaking, ready, failed
    part: int = 0  # Parts that are spoken, of `parts`
    parts: int = 0
    elapsed: int = 0  # Seconds since it was started, while it is being made
    provider: Optional[str] = None
    duration: Optional[float] = None  # Seconds
    error: Optional[str] = None  # Why it failed: SpeechError.code
    madeAt: int  # Changes with the audio
    forChat: bool = False  # Being made because the whole chat is read


class ConversationSpeech(BaseModel):
    available: bool  # Whether the server can read aloud at all
    speech: list[SpeechState]


class ScriptLine(BaseModel):
    speaker: str
    text: str  # With its audio tags: [whispers] Come in.
    start: Optional[float] = None  # The second of the audio it begins at, if known


class SpeechScript(BaseModel):
    """What is read: the message as the model rewrote it."""

    mode: str  # single, roleplay
    lines: list[ScriptLine]
    voices: dict[str, str]  # The name of each speaker's voice


class ListenSection(BaseModel):
    """A message of a chat that is read as a whole."""

    messageId: int
    byUser: bool
    status: str  # none, or as SpeechState.status
    leftOut: bool  # It has no speech and won't get one, see error
    error: Optional[str] = None
    duration: Optional[float] = None
    madeAt: int = 0


class ListenMissing(BaseModel):
    """What the sections that aren't ready take, about."""

    messages: int
    seconds: int  # Of audio
    credits: Optional[int] = None  # Of the voice service, if it counts in them


class ListenState(BaseModel):
    """A chat read as a whole, from a message on."""

    making: bool
    error: Optional[str] = None  # Why the making stopped before the end
    sections: list[ListenSection]
    missing: ListenMissing
    creditsLeft: Optional[int] = None  # Only for admins, and only if asked for


class ListenStart(BaseModel):
    first: int = 0  # The message to begin with, 0: the first one


class SpeechStart(BaseModel):
    again: bool = False  # Make it new, with a new script


class SpeechPrompt(BaseModel):
    rules: str  # The default rules, which users can replace
    format: str  # What the server adds to them


class SpeechPrompts(BaseModel):
    single: SpeechPrompt
    roleplay: SpeechPrompt


class SpeechVoice(BaseModel):
    id: str
    name: str
    description: str = ""
    kind: Optional[str] = None  # female, male


class SpeechProvider(BaseModel):
    id: str
    name: str
    acts: bool  # Acts out audio tags such as [whispers]
    defaultVoice: str
    voices: list[SpeechVoice]
    error: Optional[str] = None  # Why there are no voices: SpeechError.code


class SpeechVoices(BaseModel):
    defaultProvider: Optional[str]  # What reads for agents without a provider
    defaultVoice: Optional[str]
    providers: list[SpeechProvider]


def _check_owner(conversation_id: str, user: dict) -> None:
    if not verify_conversation_ownership(conversation_id, user["user_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this conversation",
        )


@router.get("/message/speech/{conversation_id}", response_model=ConversationSpeech)
async def get_conversation_speech(
    conversation_id: str, current_user: dict = Depends(get_current_user)
):
    """The speech of the conversation's messages: what is ready, being made or failed."""
    _check_owner(conversation_id, current_user)
    return {
        "available": bool(providers.available()),
        "speech": runs.conversation_states(conversation_id),
    }


@router.post(
    "/message/speech/{conversation_id}/{message_id}", response_model=SpeechState
)
async def start_speech(
    conversation_id: str,
    message_id: int,
    request: Request,
    body: SpeechStart = Body(default=SpeechStart()),
    current_user: dict = Depends(get_current_user),
    hide: bool = Depends(family_mode),
):
    """
    Make the speech of a message and return at once. If it is there or being made, only its
    state is returned; `again` makes it new.
    """
    _check_owner(conversation_id, current_user)
    message = db.get_message_by_id(message_id, conversation_id)
    if not message:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Message not found"
        )
    try:
        plan = runs.plan(
            message,
            conversation_id,
            current_user,
            body.again,
            partial(ask_after_message, current_user, conversation_id, message, hide),
        )
        if isinstance(plan, dict):
            return plan
        # Only new speech costs something
        count_guest_request(request, current_user, "speech")
        return runs.start(plan)
    except SpeechError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e.code)


@router.get("/message/speech/{conversation_id}/{message_id}/audio")
async def get_speech_audio(
    conversation_id: str,
    message_id: int,
    current_user: dict = Depends(get_current_user),
):
    """The finished speech of a message, an MP3."""
    _check_owner(conversation_id, current_user)
    speech = db.get_message_speech(message_id)
    if (
        not speech
        or speech["conversation_id"] != conversation_id
        or speech["status"] != "ready"
        or not runs.audio_path(conversation_id, message_id).is_file()
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No speech for this message"
        )
    return Response(
        content=await runs.read_audio(conversation_id, message_id),
        media_type="audio/mpeg",
        headers={"Cache-Control": "private, no-cache"},
    )


@router.get(
    "/message/speech/{conversation_id}/{message_id}/script",
    response_model=SpeechScript,
)
async def get_speech_script(
    conversation_id: str,
    message_id: int,
    current_user: dict = Depends(get_current_user),
):
    """What is read, as soon as the message is rewritten; the lines' starts once it is ready."""
    _check_owner(conversation_id, current_user)
    script = runs.script(conversation_id, message_id)
    if script is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No script for this message"
        )
    return script


@router.delete(
    "/message/speech/{conversation_id}/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_speech(
    conversation_id: str,
    message_id: int,
    current_user: dict = Depends(get_current_user),
):
    """Stop making the speech of a message, or delete it."""
    _check_owner(conversation_id, current_user)
    runs.forget(conversation_id, message_id)
    crud_logger.info(f"Speech of message {message_id} deleted")


def _check_listener(conversation_id: str, user: dict) -> None:
    _check_owner(conversation_id, user)
    # A whole chat is far more than the guests' limit of speeches
    if user.get("is_guest"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not available to guests"
        )


@router.get("/conversation/{conversation_id}/listen", response_model=ListenState)
async def get_listen_state(
    conversation_id: str,
    first: int = 0,
    credits: bool = False,
    current_user: dict = Depends(get_current_user),
):
    """The sections of a chat that is read as a whole; `credits` also asks for what is left."""
    _check_listener(conversation_id, current_user)
    state = listen.state(conversation_id, first)
    if credits and state["missing"]["credits"] and is_admin(current_user):
        state["creditsLeft"] = await listen.credits_left(conversation_id)
    return state


@router.post("/conversation/{conversation_id}/listen", response_model=ListenState)
async def start_listening(
    conversation_id: str,
    body: ListenStart = Body(default=ListenStart()),
    current_user: dict = Depends(get_current_user),
    hide: bool = Depends(family_mode),
):
    """Make the sections that are missing, from a message on, and return at once."""
    _check_listener(conversation_id, current_user)
    try:
        listen.start(
            conversation_id,
            body.first,
            current_user,
            lambda message: partial(
                ask_after_message, current_user, conversation_id, message, hide
            ),
        )
    except SpeechError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e.code)
    return listen.state(conversation_id, body.first)


@router.delete(
    "/conversation/{conversation_id}/listen", status_code=status.HTTP_204_NO_CONTENT
)
async def stop_listening(
    conversation_id: str, current_user: dict = Depends(get_current_user)
):
    """Make no more sections. The ready ones stay."""
    _check_listener(conversation_id, current_user)
    listen.stop(conversation_id)


@router.get("/speech/prompts", response_model=SpeechPrompts)
async def get_speech_prompts(current_user: dict = Depends(get_current_user)):
    """The default rewrite prompts, and the format the server adds to a prompt."""
    return {
        mode: {"rules": DEFAULT_PROMPTS[mode], "format": FORMATS[mode]}
        for mode in DEFAULT_PROMPTS
    }


@router.get("/admin/speech/voices", response_model=SpeechVoices)
async def get_voices(admin: dict = Depends(require_admin)):
    """The providers that are set up, with their voices, for the Agents page."""
    default = providers.choose(None, None)
    result = []
    for provider in providers.available():
        voices, error = [], None
        try:
            voices = await provider.voices()
        except SpeechError as e:
            logger.warning(f"No voices of {provider.id}: {e}")
            error = e.code
        result.append(
            {
                "id": provider.id,
                "name": provider.name,
                "acts": provider.acts,
                "defaultVoice": provider.default_voice,
                "voices": [vars(voice) for voice in voices],
                "error": error,
            }
        )
    return {
        "defaultProvider": default[0].id if default else None,
        "defaultVoice": default[1] if default else None,
        "providers": result,
    }


@router.get("/admin/speech/voices/{provider_id}/{voice}/sample")
async def get_voice_sample(
    provider_id: str, voice: str, admin: dict = Depends(require_admin)
):
    """How a voice sounds: an MP3, through this server since the app loads no other one's."""
    provider = providers.PROVIDERS.get(provider_id)
    if provider is None or not provider.available():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No such provider"
        )
    try:
        if voice not in {known.id for known in await provider.voices()}:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="No such voice"
            )
        sample = _samples.get((provider_id, voice))
        if sample is None:
            sample = await provider.sample(voice)
            if len(_samples) >= MAX_SAMPLES:
                _samples.pop(next(iter(_samples)))
            _samples[(provider_id, voice)] = sample
    except SpeechError as e:
        logger.warning(f"No sample of voice {voice} of {provider_id}: {e}")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=e.code)
    return Response(content=sample, media_type="audio/mpeg")
