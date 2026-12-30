"""
The stories of conversations (docs/stories.md): a chat retold as an audio play, scene by scene.

The story is made by a task on the server; every request here changes it or starts that task, and
answers at once with the story as it is. The app asks again while it is being made.
"""

import logging
from typing import Literal, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from backend.catalog.resolver import ModelNotAllowed, resolve_model
from backend.database import db
from backend.security.auth import (
    get_current_user,
    is_admin,
    verify_conversation_ownership,
)
from backend.security.logging import crud_logger
from backend.services.speech import providers
from backend.services.speech.providers import SpeechError
from backend.services.speech.script import parse_script, with_line
from backend.services import answer_runs
from backend.services.story import budget, cast, marks, runs, told, versions, voices
from backend.services.story import state as states
from backend.services.llm import generate_conversation_id

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/story/{conversation_id}", tags=["Stories"])

MAX_SCRIPT = 60000


class StoryLine(BaseModel):
    speaker: str
    text: str  # With its audio tags: [teasing] Come in.
    start: Optional[float] = None  # The second of the scene's audio it begins at


class StoryTake(BaseModel):
    """What the voice service once made of a part's text."""

    key: str
    duration: Optional[float] = None


class StoryPart(BaseModel):
    """What was sent to the voice service at once."""

    key: str
    first: int  # The numbers of its lines, from 0
    last: int
    status: str  # none, ready, failed, refused, left_out
    # Also of one that is ready: why there is no other take of it
    error: Optional[str] = None
    characters: int
    again: bool  # It is spoken again, and this take plays until then
    cuttable: bool  # Its lines can probably be spoken again one by one
    takes: list[StoryTake]  # Oldest first. The one with the part's key plays


class StoryScene(BaseModel):
    id: int
    number: int
    title: str
    place: str
    happens: str
    goesOn: (
        bool  # Straight on from the scene before, for the listener it is the same one
    )
    firstMessage: Optional[int] = None  # Numbers of messages in the chat, from 1
    lastMessage: Optional[int] = None
    status: str  # waiting, writing, written, voicing, voiced
    error: Optional[str] = None  # Why it wasn't written
    errorDetail: Optional[str] = None
    instruction: Optional[str] = None
    script: Optional[str] = None
    scriptVersion: str  # Changes with the script, see SceneChange.base
    lines: list[StoryLine]
    parts: list[StoryPart]
    duration: Optional[float] = None  # Seconds of what is ready
    characters: int
    audio: str  # Changes with the audio
    canUndo: bool
    chatChanged: bool  # The chat was changed since it was written
    gone: bool  # Its messages were deleted


class StoryMissing(BaseModel):
    """What the voices that aren't there yet take, about."""

    characters: int
    seconds: int
    credits: Optional[int] = None


class ProposedLine(BaseModel):
    scene: int  # Its number
    line: int  # From 0
    text: str


class StoryProposal(BaseModel):
    """Voices the builder wants to have made, for more than it may spend without asking."""

    id: int
    scenes: list[int]  # The numbers of the scenes whose missing voices it is about
    lines: list[ProposedLine]  # To be spoken again
    seconds: int
    credits: Optional[int] = None


class ChangedScene(BaseModel):
    id: int
    number: int  # When it was changed; of one that is gone, before
    title: str
    how: str  # changed, new, gone


class ChangedSince(BaseModel):
    """What stands in the way of taking a change back."""

    scenes: list[str]  # Their titles
    texts: list[str]  # title, notes, speech (the voices)
    whole: bool  # Scenes came or went with it and since: all of the story goes back, or nothing
    all: bool  # Everything it changed was changed since: keeping that leaves nothing to go back


class StoryChanged(BaseModel):
    """What an answer of the builder changed, and what can be taken back (services/story/versions.py)."""

    id: int
    messageId: Optional[int] = (
        None  # The answer; None: new messages, or it was replaced
    )
    takenBack: bool
    title: bool
    notes: bool
    voices: list[str]  # Who speaks with another voice, or in another way
    scenes: list[ChangedScene]
    since: ChangedSince


class StoryMark(BaseModel):
    """A line the user marked while listening (services/story/marks.py)."""

    id: int
    scene: int  # The scene's id
    line: int  # Where the line is now, from 0
    reason: Optional[str] = None  # loud, quiet, voice, tone, words
    # The line isn't what was marked any more: it has another 'text', or another 'take' plays
    changed: Optional[str] = None


class Story(BaseModel):
    conversationId: str
    title: str
    style: str
    modelId: Optional[int] = None
    player: Optional[str] = None
    notes: Optional[str] = None
    notesVersion: str
    running: bool
    step: Optional[str] = None  # cut, notes, write, voices
    error: Optional[str] = None
    errorDetail: Optional[str] = None
    scenes: list[StoryScene]
    leftOut: str  # The messages in no scene: "1–3"
    newMessages: int  # Since the chat was cut
    messages: int
    unjoined: int  # Places where two scenes are still to be joined
    hasVoices: bool  # There is a voice service
    missing: StoryMissing
    # About, None if the voice service doesn't count in credits
    creditsPerCharacter: Optional[float] = None
    proposal: Optional[StoryProposal] = None  # Waits for a yes or no
    seconds: int  # Of what is ready
    changes: list[StoryChanged]  # Oldest first
    marks: list[StoryMark]  # Oldest first
    castVersion: str  # Changes with who speaks and their voices, see StoryCast
    version: str  # Changes with everything above


class StoryStart(BaseModel):
    style: Literal["free", "close"] = "free"
    modelId: Optional[int] = None  # None: the conversation's model
    voices: bool = False  # Make the voices too, without a look at the text


class StoryChange(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=20000)
    notesBase: Optional[str] = (
        None  # The notesVersion that was changed, as SceneChange.base
    )
    modelId: Optional[int] = None


class StoryRunRequest(BaseModel):
    what: Literal["go_on", "voices", "new_messages"] = "go_on"
    scenes: Optional[list[int]] = None  # voices: only these (ids)


class PickedTake(BaseModel):
    part: str  # The key of the part as it plays now
    take: str  # The key of the take that is to play


class LineChange(BaseModel):
    line: int = Field(ge=0)  # Its number, from 0
    text: str = Field(max_length=4000)  # What the same speaker says instead
    speak: bool = False  # The voices the scene lacks then are made right away


class SceneChange(BaseModel):
    """One of these."""

    script: Optional[str] = Field(default=None, max_length=MAX_SCRIPT)
    edit: Optional[LineChange] = None
    # With script and edit: the scriptVersion that was changed. 409 if it is another one by now
    base: Optional[str] = None
    rewrite: Optional[str] = Field(default=None, max_length=4000)  # What should change
    undo: bool = False
    leaveOut: Optional[str] = None  # The key of a refused part
    takeBack: Optional[str] = None  # The key of a part that was left out
    take: Optional[PickedTake] = None


class SpeakAgain(BaseModel):
    line: int = Field(ge=0)  # Its number, from 0
    base: str  # The scriptVersion the line was seen in. 409 if it is another one by now
    whole: bool = False  # Everything that was spoken with it


class MarkLine(BaseModel):
    scene: int  # The scene's id
    line: int = Field(ge=0)  # As the page shows it, from 0
    text: str  # Its words there, "Mara: [dry] Ninety steps.", which find it in a script that was changed
    reason: Optional[Literal["loud", "quiet", "voice", "tone", "words"]] = None
    id: Optional[int] = None  # The mark that goes there, or gets that reason


class Voice(BaseModel):
    id: str
    name: str
    description: str  # "female, young, american"
    kind: Optional[str] = None  # female or male, if known


class TrialLine(BaseModel):
    scene: int  # The scene's id
    line: int  # From 0
    text: str


class CastMember(BaseModel):
    """Somebody who speaks in the story."""

    name: str
    role: str  # narrator, player, character
    voice: str  # A voice's id
    manner: Optional[str] = None  # How they speak, for who writes the scenes
    chosen: bool  # For this story, and not by its agent
    scenes: list[int]  # The numbers of the scenes they speak in
    lines: int
    trial: TrialLine  # What a voice for them can be tried with


class StoryCast(BaseModel):
    """Who speaks with which voice (services/story/cast.py)."""

    version: str  # Story.castVersion
    provider: str  # Its name
    characters: list[CastMember]  # The narrator first, then who says most
    voices: list[Voice]  # All to pick from
    own: bool  # The story has voices of its own, and not its agent's


class CastChange(BaseModel):
    name: str
    voice: Optional[str] = None  # A voice's id
    manner: Optional[str] = Field(default=None, max_length=300)  # '' for none


class VoicePrice(BaseModel):
    """What has to be spoken anew with another voice, about."""

    characters: int
    scenes: int  # In how many of them
    seconds: int
    credits: Optional[int] = None


class TrialRequest(BaseModel):
    scene: int  # The scene's id
    line: int = Field(ge=0)
    voice: str


class ProposalAnswer(BaseModel):
    id: int
    yes: bool


class TurnBack(BaseModel):
    change: int  # StoryChanged.id
    # What becomes of what was changed since: 'ask' is a 409 if there is anything
    since: Literal["ask", "keep", "take"] = "ask"


class SourceMessage(BaseModel):
    messageId: int
    number: int
    byUser: bool
    text: str
    whole: bool  # All of the message belongs to the scene


class StoryBuilder(BaseModel):
    conversationId: str
    name: str
    # What answers in it, changed like any conversation's (PATCH /api/conversation/{id})
    modelId: Optional[int] = None
    personaId: Optional[int] = None  # None: the builder without an agent
    personaValues: Optional[dict] = None


class StoryCredits(BaseModel):
    left: Optional[int] = None  # Only for admins, and if the service says it


def _owned(conversation_id: str, user: dict = Depends(get_current_user)) -> dict:
    """The user, if the conversation is theirs. Not for guests: a story is far over their limits."""
    if not verify_conversation_ownership(conversation_id, user["user_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this conversation",
        )
    if user.get("is_guest"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not available to guests"
        )
    return user


def _story(conversation_id: str) -> dict:
    story = states.state(conversation_id)
    if story is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This conversation has no story",
        )
    return story


def _changed_meanwhile(what: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail=f"{what} changed meanwhile"
    )


def _check_voices(conversation_id: str) -> None:
    try:
        voices.provider_of(voices.settings(conversation_id, None))
    except SpeechError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e.code)


def _check_model(user: dict, model_id: Optional[int]) -> None:
    if model_id is None:
        return
    try:
        resolve_model(user, model_id)
    except ModelNotAllowed as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))


@router.get("", response_model=Optional[Story])
async def get_story(
    conversation_id: str, version: str = "", user: dict = Depends(_owned)
):
    """The conversation's story, null without one; 204 if it still is the `version` the app has."""
    story = states.state(conversation_id)
    if story and version and story["version"] == version:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return story


@router.post("", response_model=Story)
async def create_story(
    conversation_id: str,
    body: StoryStart = Body(default=StoryStart()),
    user: dict = Depends(_owned),
):
    """Begin the story of a conversation; 409 if it has one."""
    _check_model(user, body.modelId)
    if not db.create_story(
        conversation_id,
        style=body.style,
        model_id=body.modelId,
        voices_too=body.voices,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This conversation has a story already",
        )
    runs.start(conversation_id, user)
    crud_logger.info(f"Story of {conversation_id} started")
    return _story(conversation_id)


@router.patch("", response_model=Story)
async def change_story(
    conversation_id: str, body: StoryChange, user: dict = Depends(_owned)
):
    """Its title, its notes, or the model that writes from now on."""
    story = _story(conversation_id)
    if body.notesBase and body.notes and body.notesBase != story["notesVersion"]:
        raise _changed_meanwhile("The notes were")
    values = {}
    if body.title is not None and body.title.strip():
        values["title"] = body.title.strip()
    if body.notes is not None and body.notes.strip():
        values["notes"] = body.notes.strip()
    if "modelId" in body.model_fields_set:
        _check_model(user, body.modelId)
        values["model_id"] = body.modelId
    if values:
        for name in values.keys() & {"title", "notes"}:
            versions.not_its_own(conversation_id, name, story[name], values[name])
        db.update_story(conversation_id, **values)
    return _story(conversation_id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_story(conversation_id: str, user: dict = Depends(_owned)):
    """Delete the story with its audio and the chat with its builder. The chat it is from stays."""
    await runs.forget(conversation_id)
    crud_logger.info(f"Story of {conversation_id} deleted")


@router.post("/run", response_model=Story)
async def run_story(
    conversation_id: str,
    body: StoryRunRequest = Body(default=StoryRunRequest()),
    user: dict = Depends(_owned),
):
    """Go on with what is still to do, make the voices, or add the chat's new messages."""
    _story(conversation_id)
    if body.what == "voices":
        _check_voices(conversation_id)
        runs.want_voices(conversation_id, body.scenes)
    elif body.what == "new_messages":
        db.update_story(conversation_id, extend=True)
    runs.go_on(conversation_id, user)
    return _story(conversation_id)


@router.post("/stop", response_model=Story)
async def stop_story(conversation_id: str, user: dict = Depends(_owned)):
    """Stop making it. What is ready stays."""
    _story(conversation_id)
    runs.stop(conversation_id)
    return _story(conversation_id)


@router.patch("/scene/{scene_id}", response_model=Story)
async def change_scene(
    conversation_id: str,
    scene_id: int,
    body: SceneChange,
    user: dict = Depends(_owned),
):
    """Edit a scene's script, have it written anew, undo that, or go on without a refused part."""
    story = _story(conversation_id)
    scene = next((s for s in story["scenes"] if s["id"] == scene_id), None)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Scene not found"
        )
    done = True
    if body.script is not None:
        if not parse_script(body.script):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="empty")
        if body.base and body.base != scene["scriptVersion"]:
            raise _changed_meanwhile("The scene was")
        done = await runs.edit_script(conversation_id, scene_id, body.script)
    elif body.edit is not None:
        if body.base != scene["scriptVersion"]:
            raise _changed_meanwhile("The scene was")
        names = voices.cast(voices.settings(conversation_id, story["player"]))
        script = with_line(scene["script"], body.edit.line, body.edit.text, names)
        if script is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="empty")
        if body.edit.speak:
            _check_voices(conversation_id)
        done = await runs.edit_script(conversation_id, scene_id, script)
        if done and body.edit.speak:
            runs.want_voices(conversation_id, [scene_id])
            runs.go_on(conversation_id, user)
    elif body.rewrite is not None:
        runs.write_again(conversation_id, [scene_id], body.rewrite)
        runs.start(conversation_id, user)
    elif body.undo:
        done = await runs.undo(conversation_id, scene_id)
    elif body.leaveOut or body.takeBack:
        done = runs.leave_out(
            conversation_id,
            scene_id,
            body.leaveOut or body.takeBack,
            bool(body.leaveOut),
        )
    elif body.take:
        done = runs.pick_take(conversation_id, scene_id, body.take.part, body.take.take)
    if not done:
        raise _changed_meanwhile("The scene was")
    return _story(conversation_id)


@router.post("/scene/{scene_id}/again", response_model=Story)
async def speak_again(
    conversation_id: str,
    scene_id: int,
    body: SpeakAgain,
    user: dict = Depends(_owned),
):
    """
    Have a line spoken once more. 409 with a code if it isn't: 'whole' if it can only be spoken again
    with everything around it (asked for with `whole`), 'refused' if the voice service refused it
    before, 'no_voice', or 'changed'.
    """
    story = _story(conversation_id)
    scene = next((s for s in story["scenes"] if s["id"] == scene_id), None)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Scene not found"
        )
    try:
        if body.base != scene["scriptVersion"]:
            raise runs.Stopped("changed")
        await runs.speak_again(conversation_id, scene_id, body.line, body.whole)
    except runs.Stopped as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.code)
    runs.start(conversation_id, user)
    return _story(conversation_id)


@router.post("/mark", response_model=Story)
async def mark_line(conversation_id: str, body: MarkLine, user: dict = Depends(_owned)):
    """
    Mark a line that isn't right, or change a mark (with its id). A line has one mark at most. 409 if
    no line of the scene says that any more.
    """
    story = _story(conversation_id)
    scene = next((s for s in story["scenes"] if s["id"] == body.scene), None)
    line = marks.find(scene["lines"], body.line, body.text) if scene else None
    if line is None:
        raise _changed_meanwhile("The scene was")
    if scene["lines"][line]["made"] is None:  # Audio from before takes were kept
        parts = (runs.scene_of(conversation_id, scene["id"]) or {}).get("parts") or []
        for part in parts:
            if part["status"] == "ready" and part["first"] <= line <= part["last"]:
                voices.keep_as_take(conversation_id, part)
                story = _story(conversation_id)
                scene = next(s for s in story["scenes"] if s["id"] == body.scene)
    marks.put(story, scene, line, body.reason, body.id)
    return _story(conversation_id)


@router.delete("/mark/{mark_id}", response_model=Story)
async def remove_mark(conversation_id: str, mark_id: int, user: dict = Depends(_owned)):
    """Take a mark away, also one that is gone already."""
    db.delete_story_mark(conversation_id, mark_id)
    return _story(conversation_id)


@router.post("/proposal", response_model=Story)
async def answer_proposal(
    conversation_id: str, body: ProposalAnswer, user: dict = Depends(_owned)
):
    """Say yes or no to the voices the builder wants made; 409 if that isn't asked any more."""
    _story(conversation_id)
    try:
        await budget.answer(conversation_id, body.id, body.yes, user)
    except budget.ProposalGone:
        raise _changed_meanwhile("The proposal was")
    return _story(conversation_id)


@router.post("/back", response_model=Story)
async def turn_back(conversation_id: str, body: TurnBack, user: dict = Depends(_owned)):
    """
    Take back what an answer of the builder changed, or bring it back again. 409 while the builder
    answers or the chat is cut, and if something of it was changed since and `since` doesn't say
    what becomes of that.
    """
    before = _story(conversation_id)
    builder = db.get_story_builder(conversation_id)
    if builder and answer_runs.running(builder["id"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="The builder is answering"
        )
    try:
        await runs.turn_back(conversation_id, body.change, body.since, by_user=True)
    except versions.NoVersion:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="This can't be taken back"
        )
    except versions.ChangedSince:
        raise _changed_meanwhile("Something of it was")
    except runs.Stopped:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="The chat is being cut"
        )
    after = _story(conversation_id)
    told.turned_back(before, after)
    return after


def _voice_failed(error: Exception) -> HTTPException:
    """What went wrong with a voice, by its code."""
    if isinstance(error, SpeechError):
        if error.code == "unavailable":
            return HTTPException(status.HTTP_400_BAD_REQUEST, detail=error.code)
        logger.warning(f"The voices of a story: {error}")
        return HTTPException(status.HTTP_502_BAD_GATEWAY, detail=error.code)
    if isinstance(error, runs.Stopped):
        return _changed_meanwhile("The cast was")
    what = "voice" if isinstance(error, cast.UnknownVoice) else "name"
    return HTTPException(status.HTTP_404_NOT_FOUND, detail=f"unknown_{what}")


VOICE_ERRORS = (cast.UnknownName, cast.UnknownVoice, runs.Stopped, SpeechError)


@router.get("/cast", response_model=StoryCast)
async def get_cast(conversation_id: str, user: dict = Depends(_owned)):
    """Who speaks in the story with which voice, and the voices there are."""
    story = _story(conversation_id)
    try:
        provider, characters = await cast.characters(conversation_id)
        known = await provider.voices()
    except SpeechError as e:
        raise _voice_failed(e)
    return {
        "version": story["castVersion"],
        "provider": provider.name,
        "characters": [
            {
                "name": who.name,
                "role": who.role,
                "voice": who.voice,
                "manner": who.manner,
                "chosen": who.chosen,
                "scenes": who.scenes,
                "lines": len(who.lines),
                "trial": vars(who.trial),
            }
            for who in characters
        ],
        "voices": [vars(voice) for voice in known],
        "own": story["speech"] is not None,
    }


@router.patch("/cast", response_model=Story)
async def change_cast(
    conversation_id: str, body: CastChange, user: dict = Depends(_owned)
):
    """
    Give somebody another voice for this story, or say how they speak. Nothing is made: what they say
    is missing its voice then. 404 'unknown_name' or 'unknown_voice', 409 if the cast was changed at
    the same moment.
    """
    _story(conversation_id)
    what = {}
    if body.voice:
        what["voice"] = body.voice
    if body.manner is not None:
        what["manner"] = " ".join(body.manner.split()) or None
    try:
        await cast.change(conversation_id, {body.name: what})
    except VOICE_ERRORS as e:
        raise _voice_failed(e)
    return _story(conversation_id)


@router.delete("/cast", response_model=Story)
async def forget_cast(conversation_id: str, user: dict = Depends(_owned)):
    """Have the story speak with its agent's voices again."""
    _story(conversation_id)
    try:
        await cast.forget(conversation_id)
    except VOICE_ERRORS as e:
        raise _voice_failed(e)
    return _story(conversation_id)


@router.get("/cast/price", response_model=VoicePrice)
async def get_voice_price(
    conversation_id: str,
    name: Optional[str] = None,
    voice: Optional[str] = None,
    user: dict = Depends(_owned),
):
    """What has to be spoken anew if somebody gets this voice, or without both, with the agent's voices."""
    story = _story(conversation_id)
    try:
        characters, scenes = await cast.price(conversation_id, name, voice)
    except VOICE_ERRORS as e:
        raise _voice_failed(e)
    rate = story["creditsPerCharacter"]
    return {
        "characters": characters,
        "scenes": scenes,
        "seconds": voices.seconds_of(characters),
        "credits": round(characters * rate) if rate else None,
    }


@router.get("/voice/{voice}/sample")
async def get_voice_sample(
    conversation_id: str, voice: str, user: dict = Depends(_owned)
):
    """How a voice sounds, the voice service's own sample, an MP3."""
    _story(conversation_id)
    try:
        provider, _ = voices.provider_of(voices.settings(conversation_id, None))
        sample = await providers.sample_of(provider, voice)
    except SpeechError as e:
        raise _voice_failed(e)
    if sample is None:
        raise _voice_failed(cast.UnknownVoice(voice))
    return _sound(sample)


@router.post("/cast/trial")
async def try_voice(
    conversation_id: str, body: TrialRequest, user: dict = Depends(_owned)
):
    """A line of the story with another voice, an MP3. It costs what the line does, and isn't kept."""
    _story(conversation_id)
    try:
        sound = await cast.try_voice(conversation_id, body.scene, body.line, body.voice)
    except VOICE_ERRORS as e:
        raise _voice_failed(e)
    return _sound(sound)


def _sound(sound: bytes) -> Response:
    return Response(
        content=sound,
        media_type="audio/mpeg",
        headers={"Cache-Control": "private, no-cache"},
    )


@router.get("/scene/{scene_id}/source", response_model=list[SourceMessage])
async def get_source(conversation_id: str, scene_id: int, user: dict = Depends(_owned)):
    """The messages of the chat a scene is from."""
    source = states.source(conversation_id, scene_id)
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Scene not found"
        )
    return source


@router.get("/scene/{scene_id}/audio")
async def get_audio(conversation_id: str, scene_id: int, user: dict = Depends(_owned)):
    """What is ready of a scene, an MP3 in the format that can be joined (audio.standard())."""
    sound = b""
    scenes = db.get_story_scenes(conversation_id)
    for scene, following in zip(scenes, [*scenes[1:], None]):
        if scene["id"] == scene_id:
            pause = voices.pause_after(following)
            sound = await voices.scene_audio(conversation_id, scene, pause)
    if not sound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No audio for this scene"
        )
    return _sound(sound)


@router.get("/credits", response_model=StoryCredits)
async def get_credits(conversation_id: str, user: dict = Depends(_owned)):
    """What is left on the voice service's account."""
    if not is_admin(user):
        return {"left": None}
    try:
        provider, _ = voices.provider_of(voices.settings(conversation_id, None))
    except SpeechError:
        return {"left": None}
    return {"left": await provider.credits_left()}


@router.post("/builder", response_model=StoryBuilder)
async def get_builder(conversation_id: str, user: dict = Depends(_owned)):
    """The chat with the story's builder, a conversation of its own that is only shown there."""
    _story(conversation_id)
    builder = db.get_story_builder(conversation_id)
    if builder is None:
        story, chat = (
            db.get_story(conversation_id),
            db.get_conversation_by_id(conversation_id),
        )
        builder = db.create_conversation(
            conversation_id=generate_conversation_id(),
            user_id=user["user_id"],
            name=f"Story: {story['title'] or chat['name']}"[:200],
            participants='["user", "Assistant"]',
            model_id=story["model_id"] or chat.get("model_id"),
            hidden=bool(chat.get("hidden")),
            story_of=conversation_id,
        )
    return {
        "conversationId": builder["id"],
        "name": builder["name"],
        "modelId": builder.get("model_id"),
        "personaId": builder.get("persona_id"),
        "personaValues": builder.get("persona_values"),
    }
