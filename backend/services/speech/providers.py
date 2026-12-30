"""
What speaks (docs/read_aloud.md): ElevenLabs, OpenAI, or a server of one's own.

Every provider takes lines, each with the voice that says it, and gives one MP3. A provider is
offered once its key or address is set (available()).

- elevenlabs: one request for all voices (text to dialogue), which plays the turns off each other
  and acts out audio tags. One voice alone uses the text to speech endpoint.
- openai: the Realtime API, one response per piece of text. It is a model that talks, not a
  reader, so what it said is compared with the text.
- local: OpenAI's /audio/speech endpoint on another server, one request per piece of text.
"""

import asyncio
import base64
import difflib
import logging
import os
import re
import zlib
from dataclasses import dataclass, field, replace
from typing import Callable, Optional
from urllib.parse import quote, urlparse

import httpx
from openai import APIStatusError, AsyncOpenAI, OpenAIError

from backend import config
from backend.services.speech import audio
from backend.services.speech.script import TAG, without_tags

log = logging.getLogger(__name__)

# Called with the parts done and all parts
Progress = Callable[[int, int], None]


class SpeechError(Exception):
    """
    Speech that could not be made. The code is what the app shows, translated: 'key', 'quota',
    'voice', 'refused', 'unavailable', 'empty', 'too_long', 'interrupted' or 'failed'.
    """

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    description: str = ""  # "female, young, american"
    kind: Optional[str] = None  # 'female' or 'male', if known


@dataclass(frozen=True)
class VoiceLine:
    """A line and the voice that says it."""

    voice: str
    text: str
    number: int = 0  # Its place in the script


@dataclass
class Spoken:
    """A script that was read: one MP3, and the second each line starts at, as far as it is known."""

    audio: bytes
    starts: dict[int, float] = field(default_factory=dict)  # By VoiceLine.number
    request_id: Optional[str] = None  # Of the service, for Around


@dataclass(frozen=True)
class Around:
    """
    What stands before and after a text that is one part of a longer one, so that it goes on in the
    same tone, for services that can: the requests that spoke it, or else its words.
    """

    ids_before: tuple[str, ...] = ()
    ids_after: tuple[str, ...] = ()
    before: str = ""
    after: str = ""


@dataclass
class _Voices:
    """A provider's voices, kept for a while."""

    voices: list[Voice] = field(default_factory=list)
    until: float = 0.0


def split_text(text: str, limit: int) -> list[str]:
    """A text in pieces of at most `limit` characters, cut between paragraphs, sentences or words."""
    pieces = []
    text = text.strip()
    while len(text) > limit:
        window = text[: limit + 1]
        cut = 0
        for pattern in (r"\n\s*\n", r"[.!?…][\"”']?\s", r"[,;:]\s", r"\s"):
            ends = [match.end() for match in re.finditer(pattern, window)]
            # Not a tiny piece because of an early paragraph
            if ends and ends[-1] >= limit // 3:
                cut = ends[-1]
                break
        cut = min(cut or limit, limit)
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        pieces.append(text)
    return pieces


def group_lines(
    lines: list[VoiceLine], limit: int, max_voices: int
) -> list[list[VoiceLine]]:
    """The lines in parts of at most `limit` characters and `max_voices` voices, cut between lines."""
    parts: list[list[VoiceLine]] = []
    size = 0
    for line in lines:
        for text in split_text(line.text, limit):
            piece = replace(line, text=text)
            voices = {other.voice for other in parts[-1]} if parts else set()
            if (
                not parts
                or size + len(text) > limit
                or len(voices | {piece.voice}) > max_voices
            ):
                parts.append([])
                size = 0
            parts[-1].append(piece)
            size += len(text)
    return parts


class Provider:
    """What the three have in common."""

    id = ""
    name = ""
    acts = False  # Audio tags are acted out
    # About what a character of a script costs, with its tags, if the service counts in credits
    credits_per_char: Optional[float] = None
    default_voice = ""
    # The most of a script a story sends at once (backend/services/story/voices.py)
    PART_CHARS = 1900
    PART_VOICES = 10

    def __init__(self):
        self._voices = _Voices()

    def available(self) -> bool:
        raise NotImplementedError

    async def speak(
        self,
        lines: list[VoiceLine],
        progress: Progress,
        around: Optional[Around] = None,
    ) -> Spoken:
        """
        The lines as one MP3. Raises SpeechError.

        :param around: For a part of a longer text (at most PART_CHARS): what is around it.
        """
        raise NotImplementedError

    async def credits_left(self) -> Optional[int]:
        """What is left on the account, None if that isn't known."""
        return None

    async def _load_voices(self) -> list[Voice]:
        raise NotImplementedError

    async def voices(self) -> list[Voice]:
        """The voices to pick from. Raises SpeechError if the provider doesn't answer."""
        now = asyncio.get_running_loop().time()
        if now > self._voices.until:
            self._voices = _Voices(await self._load_voices(), now + 300)
        return self._voices.voices

    async def sample(self, voice: str) -> bytes:
        """A short sample of a voice, as MP3."""
        spoken = await self.speak(
            [VoiceLine(voice, "Hello! This is how I sound when I read to you.")],
            lambda done, total: None,
        )
        return spoken.audio

    async def voice_for_stranger(self, name: str, kind: Optional[str], taken: set[str]):
        """A voice for a character without one, always the same for a name."""
        try:
            voices = await self.voices()
        except SpeechError as e:
            log.warning(f"No voices of {self.id} to choose from: {e}")
            voices = []
        fitting = [v.id for v in voices if v.kind and v.kind == (kind or v.kind)]
        return pick(name, fitting, taken) or self.default_voice


def _place(
    begins: list[dict[int, float]], offsets: list[Optional[float]]
) -> dict[int, float]:
    """The lines' starts in the joined audio, from those in its parts and where the parts start."""
    starts: dict[int, float] = {}
    for begun, offset in zip(begins, offsets):
        if offset is None:
            break
        for number, start in begun.items():
            # A long line can go on in the next part: its first start counts
            starts.setdefault(number, round(offset + start, 2))
    return starts


def pick(name: str, voices: list[str], taken: set[str]) -> Optional[str]:
    """One of the voices by the name, one that isn't taken if there is one."""
    free = [voice for voice in voices if voice not in taken] or voices
    if not free:
        return None
    return free[zlib.crc32(name.casefold().encode()) % len(free)]


# =========================================================================
# ElevenLabs
# =========================================================================


class ElevenLabs(Provider):
    """https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert"""

    id = "elevenlabs"
    name = "ElevenLabs"
    acts = True
    # Billed for this model on 2026-12-30, tags included, as its list price says. A voice with a
    # higher rate costs more
    credits_per_char = 0.40
    default_voice = "JBFqnCBsd6RMkjVDRZzb"  # George, a storyteller every account has

    # "Keep the total at or below 2,000 characters per request for reliable generation"
    DIALOGUE_CHARS = 1900
    DIALOGUE_VOICES = 10
    SINGLE_CHARS = 2500
    AROUND_CHARS = 100  # More of the text around it is refused
    # An account may run only a few requests at once (Starter: 3)
    PARALLEL = 2
    RETRY_DELAYS = (2, 5, 10, 20)

    def __init__(self):
        super().__init__()
        self._slots: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}

    def available(self) -> bool:
        return bool(config.ELEVENLABS_API_KEY)

    def _slot(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if loop not in self._slots:
            self._slots = {loop: asyncio.Semaphore(self.PARALLEL)}
        return self._slots[loop]

    async def _request(self, client: httpx.AsyncClient, method: str, path: str, **kw):
        """A request, tried again while the account is at its limit or the service has a hiccup."""
        for delay in (*self.RETRY_DELAYS, None):
            try:
                response = await client.request(method, path, **kw)
            except httpx.TransportError as e:
                if delay is None:
                    raise SpeechError(
                        "failed", f"ElevenLabs: {type(e).__name__}"
                    ) from e
                log.warning(f"ElevenLabs didn't answer ({type(e).__name__}), again")
            else:
                if response.is_success:
                    return response
                error = self._error(response)
                if delay is None or not (
                    response.status_code >= 500 or error.code == "busy"
                ):
                    raise SpeechError(
                        "failed" if error.code == "busy" else error.code, str(error)
                    )
                log.warning(f"{error}, again in {delay} s")
            await asyncio.sleep(delay)

    @staticmethod
    def _error(response: httpx.Response) -> SpeechError:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        detail = detail if isinstance(detail, dict) else {"message": str(detail)}
        code = f"{detail.get('code') or ''} {detail.get('status') or ''}"
        text = (
            f"ElevenLabs {response.status_code} {code.strip()}: {detail.get('message')}"
        )
        if "quota" in code or "credits" in code or response.status_code == 402:
            return SpeechError("quota", text)
        if response.status_code == 429:
            return SpeechError("busy", text)
        if "voice" in code:
            return SpeechError("voice", text)
        # A text it won't read is a 403 "forbidden" as well, only the message tells it from a wrong key
        if re.search(r"content|policy|safety|moderat|terms", code) or re.search(
            r"violat|terms of service", str(detail.get("message")), re.IGNORECASE
        ):
            return SpeechError("refused", text)
        if response.status_code in (401, 403):
            return SpeechError("key", text)
        return SpeechError("failed", text)

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=config.ELEVENLABS_BASE_URL,
            headers={"xi-api-key": config.ELEVENLABS_API_KEY or ""},
            timeout=httpx.Timeout(config.TTS_TIMEOUT, connect=15),
        )

    async def credits_left(self) -> Optional[int]:
        """None also for a key that may not read the account."""
        try:
            async with self._client() as client:
                response = await client.get("/v1/user/subscription", timeout=10)
                response.raise_for_status()
                account = response.json()
            return max(0, account["character_limit"] - account["character_count"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.info(f"The credits of the ElevenLabs account aren't known: {e}")
            return None

    async def speak(
        self,
        lines: list[VoiceLine],
        progress: Progress,
        around: Optional[Around] = None,
    ) -> Spoken:
        # A line with only tags is refused ("empty text after removing speaker tags")
        lines = [
            line
            if re.search(r"\w", without_tags(line.text))
            else replace(line, text=f"{line.text} ...")
            for line in lines
        ]
        # A part of a longer text is always a dialogue: only that says where each line begins, and a
        # request can only refer to others of its own kind. It sounds and costs the same
        single = around is None and len({line.voice for line in lines}) == 1
        if single:
            text = "\n\n".join(line.text for line in lines)
            parts = [
                [replace(lines[0], text=piece)]
                for piece in split_text(text, self.SINGLE_CHARS)
            ]
        else:
            parts = group_lines(lines, self.DIALOGUE_CHARS, self.DIALOGUE_VOICES)

        around = around or Around()
        ids = list(around.ids_before)  # The requests before
        made, cost = [], 0
        begins: list[dict[int, float]] = []  # The lines' starts within each part
        async with self._slot(), self._client() as client:
            for number, part in enumerate(parts):
                progress(number, len(parts))
                body: dict = {"model_id": config.ELEVENLABS_MODEL}
                if single:
                    path = f"/v1/text-to-speech/{quote(part[0].voice, safe='')}"
                    body["text"] = part[0].text
                else:
                    # The same speech and price as without the timestamps
                    path = "/v1/text-to-dialogue/with-timestamps"
                    body["inputs"] = [
                        {"text": line.text, "voice_id": line.voice} for line in part
                    ]
                if ids:  # The part goes on in the tone of the ones before it
                    body["previous_request_ids"] = ids[-3:]
                elif around.before:
                    body["previous_text"] = around.before[-self.AROUND_CHARS :]
                if number == len(parts) - 1:
                    if around.ids_after:
                        body["next_request_ids"] = list(around.ids_after[:3])
                    elif around.after:
                        body["future_text"] = around.after[: self.AROUND_CHARS]
                response = await self._request(
                    client,
                    "POST",
                    path,
                    params={"output_format": "mp3_44100_128"},
                    json=body,
                )
                if single:
                    made.append(response.content)
                    begins.append({part[0].number: 0.0})
                else:
                    answer = response.json()
                    made.append(base64.b64decode(answer["audio_base64"]))
                    begins.append(self._line_starts(answer, part))
                if response.headers.get("request-id"):
                    ids.append(response.headers["request-id"])
                cost += int(response.headers.get("character-cost") or 0)
        progress(len(parts), len(parts))
        log.info(
            f"ElevenLabs: {sum(len(line.text) for line in lines)} characters in "
            f"{len(parts)} part(s), {cost} credits"
        )
        joined, offsets = await audio.join(made)
        return Spoken(joined, _place(begins, offsets), ids[-1] if ids else None)

    @staticmethod
    def _line_starts(answer: dict, part: list[VoiceLine]) -> dict[int, float]:
        starts: dict[int, float] = {}
        for segment in answer.get("voice_segments") or []:
            index, start = (
                segment.get("dialogue_input_index"),
                segment.get("start_time_seconds"),
            )
            if isinstance(index, int) and 0 <= index < len(part) and start is not None:
                number = part[index].number
                starts[number] = min(starts.get(number, start), start)
        return starts

    async def _load_voices(self) -> list[Voice]:
        voices, token = [], None
        async with self._client() as client:
            while True:
                params = {"page_size": 100, "sort": "name", "sort_direction": "asc"}
                if token:
                    params["next_page_token"] = token
                page = (
                    await self._request(client, "GET", "/v2/voices", params=params)
                ).json()
                for voice in page.get("voices") or []:
                    labels = voice.get("labels") or {}
                    kind = (labels.get("gender") or "").lower()
                    voices.append(
                        Voice(
                            id=voice["voice_id"],
                            name=voice.get("name") or voice["voice_id"],
                            description=", ".join(
                                str(labels[key]).replace("_", " ")
                                for key in ("gender", "age", "accent", "descriptive")
                                if labels.get(key)
                            ),
                            kind=kind if kind in ("female", "male") else None,
                        )
                    )
                token = page.get("next_page_token")
                if not page.get("has_more") or not token:
                    return voices

    async def sample(self, voice: str) -> bytes:
        """The sample ElevenLabs has of every voice: it costs nothing."""
        async with self._client() as client:
            details = (
                await self._request(
                    client, "GET", f"/v1/voices/{quote(voice, safe='')}"
                )
            ).json()
        url = details.get("preview_url")
        if not url or urlparse(url).scheme != "https":
            return await super().sample(voice)
        # A public file elsewhere: without the key
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            response = await client.get(url)
        if not response.is_success:
            raise SpeechError("failed", f"The voice's sample: {response.status_code}")
        return response.content


# =========================================================================
# One request per piece of text: OpenAI and a server of one's own
# =========================================================================


class _PieceByPiece(Provider):
    """Speaks each voice's text on its own and joins the pieces."""

    PIECE_CHARS = 1800
    PARALLEL = 3
    PCM_RATE = 0

    async def _speak_piece(self, voice: str, text: str) -> bytes:
        raise NotImplementedError

    async def speak(
        self,
        lines: list[VoiceLine],
        progress: Progress,
        around: Optional[Around] = None,
    ) -> Spoken:
        # Neighbouring lines of one voice are one text
        turns: list[VoiceLine] = []
        for line in lines:
            if turns and turns[-1].voice == line.voice:
                turns[-1] = replace(turns[-1], text=f"{turns[-1].text}\n\n{line.text}")
            else:
                turns.append(line)
        pieces = [
            replace(turn, text=text)
            for turn in turns
            for text in split_text(turn.text, self.PIECE_CHARS)
            if re.search(r"\w", without_tags(text))
        ]
        if not pieces:
            raise SpeechError("empty")
        slots, done = asyncio.Semaphore(self.PARALLEL), 0
        progress(0, len(pieces))

        async def one(piece: VoiceLine) -> bytes:
            nonlocal done
            async with slots:
                made = await self._speak_piece(piece.voice, piece.text)
            done += 1
            progress(done, len(pieces))
            return made

        tasks = [asyncio.create_task(one(piece)) for piece in pieces]
        try:
            made = await asyncio.gather(*tasks)
        finally:
            for task in tasks:  # One failed, or all of it was cancelled
                task.cancel()
        several = len({piece.voice for piece in pieces}) > 1
        joined, offsets = await audio.join(
            list(made), pcm_rate=self.PCM_RATE, gap=0.3 if several else 0.1
        )
        return Spoken(
            joined, _place([{piece.number: 0.0} for piece in pieces], offsets)
        )


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def likeness(said: str, text: str) -> float:
    """How much of a text was said, 0 to 1, by its words."""
    return difflib.SequenceMatcher(
        None, _words(said), _words(text), autojunk=False
    ).ratio()


class OpenAISpeech(_PieceByPiece):
    """
    https://developers.openai.com/api/docs/guides/text-to-speech: the speech models of
    /audio/speech end on 2027-01-06, and the Realtime API takes their place.
    """

    id = "openai"
    name = "OpenAI"
    default_voice = "marin"
    PCM_RATE = 24000
    VOICES = (
        ("marin", "female"),
        ("cedar", "male"),
        ("alloy", None),
        ("ash", "male"),
        ("ballad", "male"),
        ("coral", "female"),
        ("echo", "male"),
        ("sage", "female"),
        ("shimmer", "female"),
        ("verse", "male"),
    )
    # Said less alike than this: once more. Numbers and abbreviations are said in other words
    ALIKE = 0.9
    REFUSED = 0.5

    def available(self) -> bool:
        base_url = os.getenv("OPENAI_BASE_URL") or config.OPENAI_SPEECH_BASE_URL
        return bool(os.getenv("OPENAI_API_KEY")) and (
            urlparse(base_url).hostname == "api.openai.com"
        )

    async def _load_voices(self) -> list[Voice]:
        return [
            Voice(id=name, name=name.capitalize(), description=kind or "", kind=kind)
            for name, kind in self.VOICES
        ]

    async def _say(self, voice: str, text: str, manner: str) -> tuple[bytes, str]:
        """One Realtime response: its audio (PCM) and what it said."""
        instructions = (
            "You are a narrator. Read the supplied text aloud exactly as written, in its own "
            "language, with natural feeling. Say nothing else, and don't answer it."
        )
        if manner:
            instructions += f" How it sounds: {manner}."
        pcm, said = bytearray(), ""
        # http -> ws, https -> wss
        socket_url = config.OPENAI_SPEECH_BASE_URL.replace("http", "ws", 1)
        async with (
            AsyncOpenAI(
                api_key=os.getenv("OPENAI_API_KEY"),
                base_url=config.OPENAI_SPEECH_BASE_URL,
                websocket_base_url=socket_url,
            ) as client,
            client.realtime.connect(model=config.OPENAI_SPEECH_MODEL) as line,
        ):
            await line.response.create(
                response={
                    "conversation": "none",
                    "output_modalities": ["audio"],
                    "instructions": instructions,
                    "audio": {
                        "output": {
                            "voice": voice,
                            "format": {"type": "audio/pcm", "rate": self.PCM_RATE},
                        }
                    },
                    "input": [
                        {
                            "type": "message",
                            "role": "user",
                            "content": [{"type": "input_text", "text": text}],
                        }
                    ],
                }
            )
            async for event in line:
                if event.type == "response.output_audio.delta":
                    pcm += base64.b64decode(event.delta)
                elif event.type == "response.output_audio_transcript.done":
                    said += f" {event.transcript}"
                elif event.type == "error":
                    raise SpeechError(
                        _openai_code(getattr(event.error, "code", None)),
                        f"OpenAI: {event.error.message}",
                    )
                elif event.type == "response.done":
                    if event.response.status != "completed":
                        details = event.response.status_details
                        error = getattr(details, "error", None)
                        reason = getattr(details, "reason", None)
                        raise SpeechError(
                            "refused"
                            if reason == "content_filter"
                            else _openai_code(getattr(error, "code", None)),
                            f"OpenAI: {event.response.status} {reason or ''}",
                        )
                    break
        return bytes(pcm), said

    async def _speak_piece(self, voice: str, text: str) -> bytes:
        manner = ", ".join(tag.strip("[]") for tag in TAG.findall(text)[:4])
        words = without_tags(text)
        best, best_score = b"", -1.0
        for _ in range(2):
            try:
                pcm, said = await asyncio.wait_for(
                    self._say(voice, words, manner), config.TTS_TIMEOUT
                )
            except asyncio.TimeoutError as e:
                raise SpeechError("failed", "OpenAI: no answer in time") from e
            except (OpenAIError, OSError) as e:
                raise _openai_error(e, "OpenAI") from e
            except Exception as e:
                if isinstance(e, SpeechError):
                    raise
                # The websocket's own errors: the handshake's status says what is wrong
                status = getattr(getattr(e, "response", None), "status_code", None)
                raise SpeechError(
                    "key" if status in (401, 403) else "failed",
                    f"OpenAI: {type(e).__name__} {status or ''}",
                ) from e
            score = likeness(said, words)
            if score > best_score:
                best, best_score = pcm, score
            if score >= self.ALIKE:
                break
            log.warning(f"OpenAI said {score:.0%} of a text of {len(words)} characters")
        if best_score < self.REFUSED or not best:
            raise SpeechError("refused", "OpenAI said something else than the text")
        return best


def _openai_code(code: Optional[str]) -> str:
    if code in ("insufficient_quota", "billing_hard_limit_reached"):
        return "quota"
    if code in ("invalid_api_key", "invalid_authentication"):
        return "key"
    return "failed"


def _openai_error(error: Exception, name: str) -> SpeechError:
    status = getattr(error, "status_code", None)
    code = _openai_code(getattr(error, "code", None))
    if code == "failed" and status in (401, 403):
        code = "key"
    if code == "failed" and isinstance(error, APIStatusError):
        if "voice" in str(error).lower():
            code = "voice"
    return SpeechError(code, f"{name}: {type(error).__name__} {status or ''}")


class LocalSpeech(_PieceByPiece):
    """A server with OpenAI's /audio/speech endpoint, e.g. Kokoro or Qwen3-TTS."""

    id = "local"
    name = "Local"

    def __init__(self):
        super().__init__()
        self.default_voice = config.TTS_VOICE

    def available(self) -> bool:
        return bool(config.TTS_BASE_URL) and (
            urlparse(config.TTS_BASE_URL).hostname != "api.openai.com"
        )

    def _client(self) -> AsyncOpenAI:
        # Never the OpenAI key: the SDK would take it from the environment without one here
        return AsyncOpenAI(
            api_key=config.TTS_API_KEY or "none",
            base_url=config.TTS_BASE_URL,
            timeout=config.TTS_TIMEOUT,
            max_retries=3,
        )

    async def _speak_piece(self, voice: str, text: str) -> bytes:
        try:
            async with self._client() as client:
                response = await client.audio.speech.create(
                    model=config.TTS_MODEL,
                    voice=voice,
                    input=without_tags(text),
                    response_format="mp3",
                )
                return response.content
        except OpenAIError as e:
            raise _openai_error(e, "The speech server") from e

    async def _load_voices(self) -> list[Voice]:
        """GET /audio/voices, which Kokoro-FastAPI and others have; else TTS_VOICES."""
        names: list[str] = []
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(
                    f"{config.TTS_BASE_URL.rstrip('/')}/audio/voices",
                    headers={"Authorization": f"Bearer {config.TTS_API_KEY or 'none'}"},
                )
            if response.is_success:
                data = response.json()
                found = data.get("voices") if isinstance(data, dict) else data
                for voice in found or []:
                    if isinstance(voice, dict):
                        voice = voice.get("id") or voice.get("name")
                    if isinstance(voice, str) and voice:
                        names.append(voice)
        except (httpx.HTTPError, ValueError) as e:
            log.info(f"The speech server lists no voices: {type(e).__name__}")
        names = names or config.TTS_VOICES or [self.default_voice]
        return [
            Voice(id=name, name=name, description=kind or "", kind=kind)
            for name in names
            for kind in [_kokoro_kind(name)]
        ]


def _kokoro_kind(name: str) -> Optional[str]:
    """Kokoro names its voices by language and gender: af_heart, bm_george."""
    match = re.match(r"^[a-z]([fm])_", name)
    return {"f": "female", "m": "male"}[match[1]] if match else None


# =========================================================================

PROVIDERS: dict[str, Provider] = {
    provider.id: provider for provider in (ElevenLabs(), OpenAISpeech(), LocalSpeech())
}


# Samples of voices already loaded, so playing one again costs nothing
_samples: dict[tuple[str, str], bytes] = {}
MAX_SAMPLES = 100


async def sample_of(provider: Provider, voice: str) -> Optional[bytes]:
    """How a voice sounds, an MP3. None if the provider has no such voice; raises SpeechError."""
    if voice not in {known.id for known in await provider.voices()}:
        return None
    sample = _samples.get((provider.id, voice))
    if sample is None:
        sample = await provider.sample(voice)
        if len(_samples) >= MAX_SAMPLES:
            _samples.pop(next(iter(_samples)))
        _samples[(provider.id, voice)] = sample
    return sample


def available() -> list[Provider]:
    """The providers that are set up."""
    return [provider for provider in PROVIDERS.values() if provider.available()]


def choose(
    wanted: Optional[str], voice: Optional[str]
) -> Optional[tuple[Provider, str]]:
    """
    The provider and voice to read with: an agent's, if that provider is (still) set up, else the
    server's (SPEECH_PROVIDER, SPEECH_VOICE), else the first one. None: nothing can speak.
    """
    provider = PROVIDERS.get(wanted or "")
    if provider is not None and provider.available():
        return provider, voice or (
            config.SPEECH_VOICE
            if provider.id == config.SPEECH_PROVIDER and config.SPEECH_VOICE
            else provider.default_voice
        )
    provider = PROVIDERS.get(config.SPEECH_PROVIDER or "")
    if provider is not None and provider.available():
        return provider, config.SPEECH_VOICE or provider.default_voice
    ready = available()
    return (ready[0], ready[0].default_voice) if ready else None
