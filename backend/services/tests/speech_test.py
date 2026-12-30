#!/usr/bin/env python3
"""
Test of reading messages aloud (docs/read_aloud.md), through the real app, a real Postgres, the
fake OpenAI server as the model that rewrites, and fakes of ElevenLabs, a local speech server and
OpenAI's Realtime API that this script runs itself. The audio is real (ffmpeg makes it).

Covers: the script (prompts, parsing, what happens without a model); one voice and roleplay with
the cast, the narrator and strangers; long messages in parts; a tap while the speech is made; a
closed app; limits and errors of the provider, another try with the script that is kept, making
it new; edits, versions and deletions that stop and delete the speech; the user's prompts and
model; the agents' voices in the catalog; only the owner, only admins; a restart and a shutdown.

It creates the database <POSTGRES_DB>_speech_test if needed (or --database, whose name must
contain "test") and deletes its own test users and models, so it never touches the real database:

    python backend/services/tests/speech_test.py

Exit code 0 if every check passed.
"""

import argparse
import asyncio
import base64
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import dotenv_values, find_dotenv  # noqa: E402

ORIGIN = "https://chat.test"
ADMIN, OTHER = TEST_EMAILS = ("speech-test-1@example.com", "speech-test-2@example.com")
PROVIDER = "Speech test"
SECOND = 1794741599
NUMBER = SECOND * 1000 + 500_000
FILES = tempfile.mkdtemp(prefix="speech-test-files-")
OPENAI_KEY, ELEVENLABS_KEY, LOCAL_KEY = (
    "openai-test-key",
    "eleven-test-key",
    "local-key",
)

# Set by main(), once the backend is imported
app = None
db = None
model = None  # The fake OpenAI server that rewrites
speech = None  # The fake speech server
MP3 = b""


def configure(database: str) -> None:
    """The backend's settings for this test, set before it reads its configuration."""
    os.environ.update(
        {
            "POSTGRES_DB": database,
            "DATABASE_URL": "",
            "AUTH_MODE": "mock",
            "ADMIN_EMAILS": ADMIN,
            "CORS_ORIGINS": ORIGIN,
            "FRONTEND_URL": ORIGIN,
            "USE_DEV_CERTS": "False",
            "FILES_DIR": FILES,
            "FILESYSTEM_PATH": tempfile.mkdtemp(prefix="speech-test-filesystem-"),
            "MODEL_CATALOG_FILE": "",
            "MEMORY_REVIEW_ENABLED": "false",
            "OPENAI_API_KEY": OPENAI_KEY,
            "OPENAI_BASE_URL": "https://api.openai.com/v1",
            "ELEVENLABS_API_KEY": ELEVENLABS_KEY,
            "TTS_BASE_URL": "",
            "TTS_API_KEY": LOCAL_KEY,
            "TTS_VOICE": "af_heart",
            "SPEECH_PROVIDER": "",
            "SPEECH_VOICE": "",
            "TTS_PREPROCESS_ENABLED": "true",
        }
    )


class FakeSpeechServer:
    """ElevenLabs and a server with /v1/audio/speech, on 127.0.0.1; records the requests."""

    VOICES = [
        ("v-nora", "Nora", "female"),
        ("v-iris", "Iris", "female"),
        ("v-otto", "Otto", "male"),
        ("v-emil", "Emil", "male"),
    ]

    def __init__(self):
        self.requests: list[tuple[str, dict, dict]] = []  # path, body, headers
        self.failures: list[tuple[int, dict]] = []  # Answered before anything else
        self.hold = threading.Event()  # Requests wait for it
        self.hold.set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status: int, data: bytes, kind="application/json", **more):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                for name, value in more.items():
                    self.send_header(name.replace("_", "-"), value)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/v1/user/subscription":
                    account = {"character_count": 1500, "character_limit": 10000}
                    return self.reply(200, json.dumps(account).encode())
                if path == "/v2/voices":
                    # Two pages
                    second = "next_page_token=two" in self.path
                    voices = fake.VOICES[2:] if second else fake.VOICES[:2]
                    page = {
                        "voices": [
                            {
                                "voice_id": id,
                                "name": name,
                                "labels": {"gender": kind, "age": "young"},
                            }
                            for id, name, kind in voices
                        ],
                        "has_more": not second,
                        "next_page_token": None if second else "two",
                    }
                    return self.reply(200, json.dumps(page).encode())
                if path.startswith("/v1/voices/"):
                    return self.reply(200, b'{"preview_url": null}')
                if path == "/v1/audio/voices":
                    return self.reply(
                        200, b'{"voices": ["af_heart", "af_bella", "bm_george"]}'
                    )
                self.reply(404, b"{}")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(
                    (self.path.split("?")[0], body, dict(self.headers))
                )
                fake.hold.wait(10)
                if fake.failures:
                    status, detail = fake.failures.pop(0)
                    return self.reply(status, json.dumps({"detail": detail}).encode())
                more = dict(request_id=f"r{len(fake.requests)}", character_cost="10")
                if self.path.split("?")[0].endswith("/with-timestamps"):
                    # The lines share the second of audio
                    share = 1 / len(body["inputs"])
                    answer = {
                        "audio_base64": base64.b64encode(MP3).decode(),
                        "voice_segments": [
                            {
                                "dialogue_input_index": n,
                                "start_time_seconds": n * share,
                                "end_time_seconds": (n + 1) * share,
                            }
                            for n in range(len(body["inputs"]))
                        ],
                    }
                    return self.reply(200, json.dumps(answer).encode(), **more)
                self.reply(200, MP3, "audio/mpeg", **more)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.handle_error = lambda request, address: None
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def reset(self):
        self.requests.clear()
        self.failures.clear()
        self.hold.set()


class Browser:
    """A signed-in browser that talks to the app in this event loop, where the tasks run."""

    def __init__(self, email: str):
        import httpx

        self.email = email
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://testserver"
        )

    async def __aenter__(self):
        path = "/api/auth/mock-login" if self.email else "/api/auth/guest-login"
        response = await self.call("POST", path, json={"email": self.email})
        assert response.status_code == 200, response.text
        return self

    async def __aexit__(self, *exc):
        await self.client.aclose()

    async def call(self, method: str, path: str, **kwargs):
        headers = {"Origin": ORIGIN}
        token = self.client.cookies.get("csrf_token")
        if token:
            headers["X-CSRF-Token"] = token
        return await self.client.request(method, path, headers=headers, **kwargs)

    async def conversation(self, persona_id=None) -> str:
        response = await self.call(
            "POST",
            "/api/conversation/create",
            json={
                "name": "Speech test",
                "participants": ["user", "Assistant"],
                "personaId": persona_id,
            },
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def tap(self, conversation_id: str, message_id: int, **body):
        """Read aloud."""
        return await self.call(
            "POST", f"/api/message/speech/{conversation_id}/{message_id}", json=body
        )

    async def states(self, conversation_id: str) -> dict[int, dict]:
        response = await self.call("GET", f"/api/message/speech/{conversation_id}")
        assert response.status_code == 200, response.text
        return {entry["messageId"]: entry for entry in response.json()["speech"]}

    async def finished(self, conversation_id: str, message_id: int) -> dict:
        """The state once the speech is ready or failed."""
        for _ in range(500):
            state = (await self.states(conversation_id)).get(message_id)
            assert state is not None, "the speech is gone"
            if state["status"] in ("ready", "failed"):
                return state
            await asyncio.sleep(0.02)
        raise AssertionError(f"not finished: {state}")

    async def read(self, conversation_id: str, message_id: int, **body) -> dict:
        response = await self.tap(conversation_id, message_id, **body)
        assert response.status_code == 200, response.text
        return await self.finished(conversation_id, message_id)

    async def audio(self, conversation_id: str, message_id: int):
        return await self.call(
            "GET", f"/api/message/speech/{conversation_id}/{message_id}/audio"
        )

    async def listening(self, conversation_id: str, query: str = "") -> dict:
        """The whole chat's sections."""
        response = await self.call(
            "GET", f"/api/conversation/{conversation_id}/listen{query}"
        )
        assert response.status_code == 200, response.text
        return response.json()

    async def listen(self, conversation_id: str, first: int = 0) -> dict:
        """Make them, and wait until no more are made."""
        response = await self.call(
            "POST", f"/api/conversation/{conversation_id}/listen", json={"first": first}
        )
        assert response.status_code == 200 and response.json()["making"], response.text
        for _ in range(500):
            state = await self.listening(conversation_id, f"?first={first}")
            if not state["making"]:
                return state
            await asyncio.sleep(0.02)
        raise AssertionError(f"not finished: {state}")

    async def script(self, conversation_id: str, message_id: int) -> dict | None:
        """What is read; None while there is no script."""
        response = await self.call(
            "GET", f"/api/message/speech/{conversation_id}/{message_id}/script"
        )
        assert response.status_code in (200, 404), response.text
        return response.json() if response.status_code == 200 else None


def answer(conversation_id: str, text: str) -> int:
    """An answer in the conversation; its id."""
    global NUMBER
    NUMBER += 1
    db.create_agent_message(
        message_id=NUMBER,
        conversation_id=conversation_id,
        role_name="Assistant",
        time=SECOND,
        content=text,
        status="complete",
    )
    return NUMBER


def question(conversation_id: str, text: str) -> int:
    """A message of the user; its id."""
    global NUMBER
    NUMBER += 1
    db.create_message(NUMBER, conversation_id, "user", text, SECOND)
    return NUMBER


def persona(speech: dict | None, name="Speech test agent") -> int:
    from backend.catalog import service
    from backend.models.catalog import PersonaCreate

    return service.create_persona(
        PersonaCreate(
            name=name, systemPrompt="Tell stories", public=True, speech=speech
        )
    ).id


def rewrites(*texts) -> None:
    """What the model that rewrites answers, one per request: a text, or a responder of its own."""
    from backend.llm.tests.fake_openai_server import chunk, usage_chunk

    def responder(text):
        def respond(body):
            if body.get("stream"):
                return iter(
                    [
                        chunk(content=text),
                        chunk(finish_reason="stop"),
                        usage_chunk(5, 5),
                    ]
                )
            from backend.llm.tests.fake_openai_server import completion

            return completion(text)

        return respond

    model.script(*(responder(t) if isinstance(t, str) else t for t in texts))


def files(conversation_id: str) -> list[str]:
    return sorted(p.name for p in Path(FILES).iterdir() if conversation_id in p.name)


CAST = {
    "mode": "roleplay",
    "provider": "elevenlabs",
    "voice": "v-narrator",
    "cast": [
        {"name": "Mara", "voice": "v-mara", "manner": "slow and dry"},
        {"name": "Tomas Berg", "voice": "v-tomas", "manner": None},
    ],
    "otherVoices": {"female": ["v-f1"], "male": ["v-m1"]},
}


# =========================================================================
# Without the app
# =========================================================================


def test_script():
    from backend.services.speech.script import (
        DEFAULT_PROMPTS,
        FORMATS,
        Line,
        chat_request,
        is_the_scene,
        parse_script,
        plain_text,
        split_scene,
        system_prompt,
    )

    lines = parse_script(
        "```\n"
        "Narrator: The lamp turns.\n"
        "**Mara:** [whispers] “I heard it.”\n"
        "It was close.\n"
        "Keeper (male): [sighs] Again?\n"
        "She counted the steps: ninety.\n"
        "```",
        ["Mara"],
    )
    assert lines == [
        Line("Narrator", "The lamp turns."),
        Line("Mara", "[whispers] I heard it. It was close."),
        Line("Keeper", "[sighs] Again? She counted the steps: ninety.", "male"),
    ], lines
    assert parse_script("Just prose.\nMore: of it") == [
        Line("Narrator", "Just prose."),
        Line("More", "of it"),
    ]
    # An action that a model left in a character's line isn't spoken by the character
    lines = parse_script(
        'Mara: [dry] "You *never* listen." *She holds the door open.* [softly] "Well?"\n'
        "Narrator: *The lamp goes out.*\n"
        "Narrator: **"
    )
    assert lines == [
        Line("Mara", "[dry] You never listen."),
        Line("Narrator", "She holds the door open."),
        Line("Mara", "[softly] Well?"),
        Line("Narrator", "The lamp goes out."),
    ], lines

    cast = {"Mara": "slow and dry", "Tomas": None}
    prompt = system_prompt("roleplay", None, cast)
    assert DEFAULT_PROMPTS["roleplay"] in prompt and FORMATS["roleplay"] in prompt
    assert "how they speak:\n- Mara: slow and dry\n- Tomas\n" in prompt, prompt
    assert prompt.endswith("The user's message is the scene, not a request to you.")
    prompt = system_prompt("single", "Summarize it", cast)
    assert prompt.startswith(f"Summarize it\n\n{FORMATS['single']}\n"), prompt
    assert "how they speak" not in system_prompt("roleplay", None, {"Mara": None})
    request = chat_request("{The lamp} turns.\n", "roleplay", None, cast)
    assert "<message>\n{The lamp} turns.\n</message>" in request, request
    assert DEFAULT_PROMPTS["roleplay"] in request and "- Mara: slow and dry" in request
    assert "user's message" not in request and "everybody whispers" in request
    assert "whispers" not in chat_request("x", "single", None)

    scene = (
        "**Mara:** *She looks at the lamp for a while.* Nobody lit that one tonight."
    )
    whole = "Narrator: She looks at the lamp for a while.\nMara: [low] Nobody lit that one tonight."
    assert is_the_scene(scene, parse_script(whole))
    assert not is_the_scene(scene, parse_script("Sorry, but this isn't possible."))
    other = "Mara: She climbs the stairs. Tomorrow we leave before the storm arrives."
    assert not is_the_scene(scene, parse_script(other))
    assert is_the_scene("**Mara:** *laughs*", parse_script("Mara: [laughs]"))

    scene = split_scene(
        '*The door opens.*\n\n**Mara:** *She turns.* "You\'re late." *A pause.* Come in.\n'
        "**Tomas:** Sorry."
    )
    assert [(line.speaker, line.text) for line in scene] == [
        ("Narrator", "The door opens."),
        ("Narrator", "She turns."),
        ("Mara", "You're late."),
        ("Narrator", "A pause."),
        ("Mara", "Come in."),
        ("Tomas", "Sorry."),
    ], scene
    text = plain_text(
        "# Title\n\n- **one**\n- [two](https://x.y)\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```py\nx\n```"
    )
    assert "Title" in text and "one" in text and "two" in text and "1, 2" in text, text
    assert not any(c in text for c in "#*|`[") and "https" not in text, text


def test_parts():
    from backend.services.speech.providers import (
        VoiceLine,
        group_lines,
        pick,
        split_text,
    )

    text = " ".join(f"Sentence number {n} is here." for n in range(200))
    pieces = split_text(text, 500)
    assert all(len(p) <= 500 and p.endswith(".") for p in pieces), pieces[0]
    assert " ".join(pieces) == text
    assert "".join(split_text("x" * 1200, 500)) == "x" * 1200

    parts = group_lines(
        [VoiceLine(f"v{n % 12}", "word " * 30) for n in range(40)], 1900, 10
    )
    assert all(sum(len(line.text) for line in part) <= 1900 for part in parts)
    assert all(len({line.voice for line in part}) <= 10 for part in parts)
    assert sum(len(part) for part in parts) == 40

    assert pick("Keeper", ["a", "b", "c"], set()) == pick(
        "keeper", ["a", "b", "c"], set()
    )
    assert (
        pick("Keeper", ["a", "b"], {"a"}) == "b" and pick("Keeper", ["a"], {"a"}) == "a"
    )
    assert pick("Keeper", [], set()) is None


async def test_standard_audio():
    """Speech in another format is brought into the one that can be joined, without an info frame."""
    from backend.services.speech.audio import length, standard

    made = {}
    for name, options in {
        "right.mp3": ["-ar", "44100", "-b:a", "128k"],
        "low.mp3": ["-ar", "24000", "-b:a", "48k"],
        "raw.wav": ["-ar", "24000"],
    }.items():
        path = Path(FILES) / name
        source = ["-f", "lavfi", "-i", "sine=duration=2"]
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", *source, *options, str(path)],
            check=True,
        )
        made[name] = path.read_bytes()
        path.unlink()
    assert b"Info" in made["right.mp3"][:200]
    for name, data in made.items():
        plain = await standard(data)
        assert b"Info" not in plain[:200] and 1.9 < length(plain) < 2.2, name
        assert await standard(plain) == plain, name
    # Its frames are the same, only the first one is gone
    assert made["right.mp3"].endswith(await standard(made["right.mp3"]))


# =========================================================================
# With the app
# =========================================================================


async def test_one_voice():
    """The tap returns at once; the text is rewritten, read with the agent's voice and kept."""
    agent = persona({"provider": "elevenlabs", "voice": "v-nora"})
    async with Browser(ADMIN) as browser:
        conversation = await browser.conversation(agent)
        message = answer(conversation, "# News\n\n- one\n- two")
        rewrites("The news: one and two.")
        speech.hold.clear()
        response = await browser.tap(conversation, message)
        assert response.json()["status"] == "rewriting", response.text
        for _ in range(200):
            state = (await browser.states(conversation))[message]
            if state["status"] == "speaking" and speech.requests:
                break
            await asyncio.sleep(0.02)
        assert state["parts"] == 1 and state["part"] == 0, state
        assert (await browser.audio(conversation, message)).status_code == 404
        # What will be read can be seen already
        script = await browser.script(conversation, message)
        assert script["lines"][0]["text"] == "The news: one and two.", script
        assert script["lines"][0]["start"] is None and state["elapsed"] >= 0
        # A second tap joins the running one
        response = await browser.tap(conversation, message)
        assert response.json()["status"] == "speaking", response.text

    # The app is closed; the speech is made all the same
    speech.hold.set()
    async with Browser(ADMIN) as browser:
        state = await browser.finished(conversation, message)
        assert state["status"] == "ready" and state["provider"] == "elevenlabs", state
        assert 0.5 < state["duration"] < 2, state
        audio = await browser.audio(conversation, message)
        # Without the frame that says how long the file is, so that speeches can be joined
        from backend.services.speech.audio import length, standard

        assert audio.status_code == 200 and audio.content == await standard(MP3)
        assert length(audio.content) == state["duration"], state
        assert audio.headers["content-type"] == "audio/mpeg"
        again = await browser.tap(conversation, message)
        assert again.json() == state

    assert len(speech.requests) == 1 and len(model.requests) == 1
    path, body, headers = speech.requests[0]
    assert path == "/v1/text-to-speech/v-nora", path
    assert body == {"model_id": "eleven_v4", "text": "The news: one and two."}, body
    assert headers["xi-api-key"] == ELEVENLABS_KEY
    prompt = model.requests[0]["messages"]
    assert "Tables: say" in prompt[0]["content"] and "# News" in prompt[1]["content"]


async def test_plain_text_needs_no_rewrite():
    """Without an agent the server's default voice reads; plain prose goes as it is."""
    async with Browser(ADMIN) as browser:
        conversation = await browser.conversation()
        message = answer(conversation, "Nothing to clean up here.")
        state = await browser.read(conversation, message)
    assert state["status"] == "ready" and not model.requests, state
    path, body, _ = speech.requests[0]
    assert path.endswith("/JBFqnCBsd6RMkjVDRZzb")
    assert body["text"] == "Nothing to clean up here."


async def test_roleplay():
    """Every character has its voice, the narrator the agent's, strangers one that stays."""
    agent = persona(CAST)
    script = (
        "Narrator: The lamp turns.\n"
        "Mara: [whispers] I heard it.\n"
        "Tomas: [laughs]\n"
        "Keeper (male): Who is there?\n"
        "Nurse (female): Me."
    )
    async with Browser(ADMIN) as browser:
        conversation = await browser.conversation(agent)
        message = answer(conversation, "**Mara:** *whispers* I heard it.")
        rewrites(script)
        state = await browser.read(conversation, message)
        assert state["status"] == "ready", state
        path, body, _ = speech.requests[0]
        assert path == "/v1/text-to-dialogue/with-timestamps", path
        assert body["inputs"] == [
            {"text": "The lamp turns.", "voice_id": "v-narrator"},
            {"text": "[whispers] I heard it.", "voice_id": "v-mara"},
            {"text": "[laughs] ...", "voice_id": "v-tomas"},  # Only a tag is refused
            {"text": "Who is there?", "voice_id": "v-m1"},
            {"text": "Me.", "voice_id": "v-f1"},
        ], body
        prompt = model.requests[0]["messages"][0]["content"]
        assert "- Mara: slow and dry\n- Tomas Berg\n" in prompt, prompt
        assert "script for voice actors" in prompt
        shown = await browser.script(conversation, message)
        assert shown["mode"] == "roleplay" and shown["lines"][1] == {
            "speaker": "Mara",
            "text": "[whispers] I heard it.",
            "start": 0.2,
        }, shown
        assert set(shown["voices"]) == {"Narrator", "Mara", "Tomas", "Keeper", "Nurse"}
        assert (await browser.script(conversation, message + 1)) is None

        # A model that refuses: the scene is read as it is, not the refusal
        speech.requests.clear()
        scene = '**Mara:** *She nods.* "Go on."\n\n' * 12
        refused = answer(conversation, scene)
        rewrites("I'm sorry, but I can't help with that.")
        assert (await browser.read(conversation, refused))["status"] == "ready"
        said = [line["text"] for line in speech.requests[0][1]["inputs"]]
        assert said == ["She nods.", "Go on."] * 12, said

        # A long scene goes in parts that go on from each other, and becomes one file
        speech.requests.clear()
        message = answer(conversation, "**Mara:** Word\n\n**Tomas:** Word")
        rewrites("\n".join(f"{n}: {'word ' * 60}" for n in ("Mara", "Tomas") * 8))
        state = await browser.read(conversation, message)
        assert state["status"] == "ready", state
        assert len(speech.requests) == 3, len(speech.requests)
        assert "previous_request_ids" not in speech.requests[0][1]
        assert speech.requests[2][1]["previous_request_ids"] == ["r1", "r2"]
        assert 2 < state["duration"] < 5, state
        # The lines' starts go on from part to part
        script = await browser.script(conversation, message)
        starts = [line["start"] for line in script["lines"]]
        assert len(starts) == 16 and starts[0] == 0 and None not in starts, starts
        assert starts == sorted(starts) and 2 < starts[-1] < state["duration"], starts


async def test_roleplay_with_other_providers():
    """Without audio tags: a request per turn. The agent's voices only count for its provider."""
    from backend import config

    config.TTS_BASE_URL = f"{speech.url}/v1"
    config.ELEVENLABS_API_KEY = None
    try:
        agent = persona(CAST)
        async with Browser(ADMIN) as browser:
            conversation = await browser.conversation(agent)
            config.SPEECH_PROVIDER = "local"
            message = answer(conversation, "*The lamp turns.*")
            rewrites("Narrator: The lamp turns.\nMara (female): [whispers] I heard it.")
            state = await browser.read(conversation, message)
            assert state["status"] == "ready" and state["provider"] == "local", state
            script = await browser.script(conversation, message)
            assert script["voices"] == {"Narrator": "af_heart", "Mara": "af_bella"}
            # A second of audio, then a pause
            starts = [line["start"] for line in script["lines"]]
            assert starts[0] == 0 and 1.2 < starts[1] < 1.4, starts
        sent = {body["input"]: body["voice"] for _, body, _ in speech.requests}
        assert sent == {"The lamp turns.": "af_heart", "I heard it.": "af_bella"}, sent
        path, body, headers = speech.requests[0]
        assert path == "/v1/audio/speech" and body["response_format"] == "mp3"
        # Never the OpenAI key
        assert headers["Authorization"] == f"Bearer {LOCAL_KEY}", headers
    finally:
        config.TTS_BASE_URL = config.SPEECH_PROVIDER = None
        config.ELEVENLABS_API_KEY = ELEVENLABS_KEY


async def test_openai():
    """The Realtime API: what it said is compared with the text, and said again if it differs."""
    import websockets
    from backend import config

    said, asked = ["Sure, I can do that!", None, "I can't read this.", "No."], []

    async def realtime(socket):
        assert socket.request.headers["Authorization"] == f"Bearer {OPENAI_KEY}"
        event = json.loads(await socket.recv())
        asked.append((socket.request.path, event["response"]))
        text = event["response"]["input"][0]["content"][0]["text"]
        transcript = said.pop(0) or text
        for data in (
            {
                "type": "response.output_audio.delta",
                "delta": base64.b64encode(b"\0\0" * 24000).decode(),
            },
            {"type": "response.output_audio_transcript.done", "transcript": transcript},
            {"type": "response.done", "response": {"status": "completed"}},
        ):
            await socket.send(json.dumps(data))
        await socket.wait_closed()

    agent = persona({"provider": "openai", "voice": "cedar"})
    async with (
        websockets.serve(realtime, "127.0.0.1", 0) as fake,
        Browser(ADMIN) as browser,
    ):
        original = config.OPENAI_SPEECH_BASE_URL
        port = fake.sockets[0].getsockname()[1]
        config.OPENAI_SPEECH_BASE_URL = f"http://127.0.0.1:{port}/v1"
        try:
            conversation = await browser.conversation(agent)
            message = answer(conversation, "One two three four five six.")
            state = await browser.read(conversation, message)
            assert state["status"] == "ready" and len(asked) == 2, (state, len(asked))
            assert 0.9 < state["duration"] < 1.2, state
            path, request = asked[0]
            assert path == "/v1/realtime?model=gpt-realtime-2.1-mini", path
            assert request["conversation"] == "none"
            assert request["audio"]["output"]["voice"] == "cedar"
            message = answer(conversation, "Something else to read aloud now.")
            state = await browser.read(conversation, message)
            assert (state["status"], state["error"]) == ("failed", "refused"), state
        finally:
            config.OPENAI_SPEECH_BASE_URL = original


async def test_errors_and_again():
    """A busy provider is asked again; a failed speech keeps its script for the next try."""
    agent = persona({"provider": "elevenlabs", "voice": "v-nora"})
    async with Browser(ADMIN) as browser:
        conversation = await browser.conversation(agent)
        message = answer(conversation, "**Hello**")
        rewrites("Hello.")
        speech.failures += [
            (429, {"code": "concurrent_limit_exceeded", "message": "busy"}),
            (500, {"message": "oops"}),
        ]
        assert (await browser.read(conversation, message))["status"] == "ready"
        assert len(speech.requests) == 3

        for status, detail, code in (
            (402, {"code": "insufficient_credits"}, "quota"),
            (401, {"code": "invalid_api_key"}, "key"),
            (404, {"code": "voice_not_found"}, "voice"),
            (400, {"code": "content_policy_violation"}, "refused"),
            (
                403,
                {
                    "type": "authorization_error",
                    "code": "forbidden",
                    "message": "The text you are trying to use may violate our Terms of Service and has been blocked.",
                },
                "refused",
            ),
            (403, {"code": "forbidden", "message": "Not allowed for this key"}, "key"),
            (400, {"code": "invalid_parameters"}, "failed"),
        ):
            message = answer(conversation, "**Hello**")
            model.reset()
            rewrites("Hello.")
            speech.failures.append((status, detail))
            state = await browser.read(conversation, message)
            assert (state["status"], state["error"]) == ("failed", code), state
            # The next try only makes the audio
            state = await browser.read(conversation, message)
            assert state["status"] == "ready" and state["error"] is None, state
            assert len(model.requests) == 1, len(model.requests)

        # Made new: another script
        rewrites("Hello again.")
        before = state["madeAt"]
        state = await browser.read(conversation, message, again=True)
        assert state["status"] == "ready" and state["madeAt"] > before, state
        assert speech.requests[-1][1]["text"] == "Hello again."

        # The rewrite fails (no answer scripted): the text without its Markdown
        message = answer(conversation, "**Good** morning")
        assert (await browser.read(conversation, message))["status"] == "ready"
        assert speech.requests[-1][1]["text"] == "Good morning"


async def test_changed_messages():
    """Edits, versions and deletions stop the speech and delete its audio."""
    async with Browser(ADMIN) as browser:
        conversation = await browser.conversation()
        first, second, third = (answer(conversation, f"Text {n}") for n in "123")
        for message in (first, second, third):
            assert (await browser.read(conversation, message))["status"] == "ready"
        # What the version before kept
        Path(FILES, f"tts_{conversation}_{second}.mp3").write_bytes(b"old")
        Path(FILES, f"tts_{conversation}_{second}_preprocessed_v1.txt").write_text(
            "old"
        )
        assert len(files(conversation)) == 5

        response = await browser.call(
            "PATCH",
            "/api/message/patch",
            json={
                "id": second,
                "conversationId": conversation,
                "content": "New text",
                "version": 1,
            },
        )
        assert response.status_code == 200, response.text
        assert set(await browser.states(conversation)) == {first, third}
        assert files(conversation) == [
            f"speech_{conversation}_{first}.mp3",
            f"speech_{conversation}_{third}.mp3",
        ], files(conversation)

        # An edit that deletes the later messages
        response = await browser.call(
            "PATCH",
            "/api/message/patch",
            json={
                "id": first,
                "conversationId": conversation,
                "content": "Newer text",
                "version": 1,
                "deleteFollowing": True,
            },
        )
        assert response.status_code == 200, response.text
        assert not await browser.states(conversation) and not files(conversation)

        # A deletion while it is made: nothing is stored after it
        message = answer(conversation, "Going away")
        speech.hold.clear()
        await browser.tap(conversation, message)
        await asyncio.sleep(0.2)
        response = await browser.call(
            "DELETE", f"/api/message/delete/{conversation}/{message}"
        )
        assert response.status_code in (200, 204), response.text
        speech.hold.set()
        await asyncio.sleep(0.3)
        assert not await browser.states(conversation) and not files(conversation)

        # Stop: the speech alone
        message = answer(conversation, "Stay")
        speech.hold.clear()
        await browser.tap(conversation, message)
        path = f"/api/message/speech/{conversation}/{message}"
        assert (await browser.call("DELETE", path)).status_code == 204
        speech.hold.set()
        assert not await browser.states(conversation)
        assert (await browser.read(conversation, message))["status"] == "ready"

        # The conversation with all of it
        assert files(conversation)
        response = await browser.call("DELETE", f"/api/conversation/{conversation}")
        assert response.status_code == 200, response.text
        assert not files(conversation)


async def test_settings():
    """The user's own prompt and model rewrite; an empty prompt is the default one."""
    from backend.catalog import service
    from backend.models.catalog import ModelCreate

    provider = next(p for p in service.list_providers() if p.name == PROVIDER)
    own = service.create_model(
        ModelCreate(providerId=provider.id, displayName="Own", modelId="own-model")
    )
    async with Browser(ADMIN) as browser:
        prompts = (await browser.call("GET", "/api/speech/prompts")).json()
        assert "natural prose" in prompts["single"]["rules"]
        assert "Name: [tag] text" in prompts["roleplay"]["format"]

        base = {"theme": "dark", "language": "en"}
        sent = {
            **base,
            "speechPromptSingle": " Two sentences at most. ",
            "speechPromptRoleplay": " ",
            "speechModelId": own.id,
        }
        saved = (await browser.call("PUT", "/api/settings", json=sent)).json()
        assert saved["speechPromptSingle"] == "Two sentences at most.", saved
        assert (
            saved["speechPromptRoleplay"] is None and saved["speechModelId"] == own.id
        )
        # Left out: kept
        await browser.call("PUT", "/api/settings", json=base)
        got = (await browser.call("GET", "/api/settings")).json()
        assert got["speechPromptSingle"] == "Two sentences at most.", got
        bad = {**base, "speechModelId": 999999}
        assert (await browser.call("PUT", "/api/settings", json=bad)).status_code == 400

        conversation = await browser.conversation()
        message = answer(conversation, "Plain, but the user wants it short.")
        rewrites("Short.")
        assert (await browser.read(conversation, message))["status"] == "ready"
        request = model.requests[0]
        assert request["model"] == "own-model", request["model"]
        prompt = request["messages"][0]["content"]
        assert (
            prompt.startswith("Two sentences at most.")
            and "natural prose" not in prompt
        )
        assert speech.requests[0][1]["text"] == "Short."

        # Back to the default
        sent = {**base, "speechPromptSingle": None, "speechModelId": None}
        saved = (await browser.call("PUT", "/api/settings", json=sent)).json()
        assert saved["speechPromptSingle"] is None and saved["speechModelId"] is None


async def test_chat_model():
    """
    With speechChatModel the chat's model rewrites, asked after the conversation up to the message
    with the request of an answer; the picked model steps in when it doesn't.
    """
    from backend.catalog import service
    from backend.llm.tests.fake_openai_server import (
        chunk,
        tool_call_delta,
        usage_chunk,
    )
    from backend.models.catalog import ModelCreate

    provider = next(p for p in service.list_providers() if p.name == PROVIDER)
    own = service.create_model(
        ModelCreate(providerId=provider.id, displayName="Own", modelId="own-model")
    )
    scene = "**Mara:** *She looks at the lamp for a while.* Nobody lit that one."
    script = (
        "Narrator: She looks at the lamp for a while.\nMara: {} Nobody lit that one."
    )
    base = {"theme": "dark", "language": "en"}

    def called(body):  # A tool in place of the script
        call = tool_call_delta(0, id="c1", name="list_files", arguments="{}")
        return iter(
            [
                chunk(tool_calls=[call]),
                chunk(finish_reason="tool_calls"),
                usage_chunk(5, 5),
            ]
        )

    async with Browser(ADMIN) as browser:
        saved = (
            await browser.call(
                "PUT", "/api/settings", json={**base, "speechChatModel": True}
            )
        ).json()
        assert saved["speechChatModel"] is True, saved
        await browser.call("PUT", "/api/settings", json=base)  # Left out: kept
        assert (await browser.call("GET", "/api/settings")).json()["speechChatModel"]

        conversation = await browser.conversation(persona(CAST))
        db.update_conversation(conversation, model_id=own.id)
        question(conversation, "We have to whisper")
        message = answer(conversation, scene)
        answer(conversation, "What comes later")

        rewrites(script.format("[whispering]"))
        assert (await browser.read(conversation, message))["status"] == "ready"
        (request,) = model.requests
        assert request["model"] == "own-model" and request["stream"], request
        assert request["tools"] and "tool_choice" not in request, list(request)
        first, *history, last = request["messages"]
        assert first["role"] == "system" and "Tell stories" in first["content"], first
        assert [m["content"] for m in history][-1] == scene, history
        assert "We have to whisper" in history[0]["content"], history
        assert "later" not in json.dumps(request["messages"]), request["messages"]
        assert last["role"] == "user" and "- Mara: slow and dry" in last["content"]
        assert f"<message>\n{scene}\n</message>" in last["content"], last
        said = [line["text"] for line in speech.requests[0][1]["inputs"]]
        assert said[1] == "[whispering] Nobody lit that one.", said
        # Nothing of it is in the conversation
        assert len(db.get_messages_by_conversation(conversation, limit=20)) == 3

        # It goes on with the story, or calls a tool: the other model rewrites the message
        for wrong in ("Mara: Then we climb down again, before the storm.", called):
            model.reset()
            speech.requests.clear()
            rewrites(wrong, script.format("[low]"))
            state = await browser.read(conversation, message, again=True)
            assert state["status"] == "ready", state
            assert [r["model"] for r in model.requests] == ["own-model", "rewriter"]
            assert model.requests[1]["messages"][1]["content"] == scene
            said = [line["text"] for line in speech.requests[0][1]["inputs"]]
            assert said[1] == "[low] Nobody lit that one.", said

        # Off again: only the other one
        model.reset()
        await browser.call(
            "PUT", "/api/settings", json={**base, "speechChatModel": False}
        )
        rewrites(script.format("[dry]"))
        await browser.read(conversation, message, again=True)
        assert [r["model"] for r in model.requests] == ["rewriter"]


def test_player_script():
    """A message of the user in a roleplay: who speaks it, what is asked of a model, what is right."""
    from backend.services.speech.script import (
        USER,
        Line,
        Player,
        alone_request,
        chat_request,
        is_the_players,
        parse_script,
        split_scene,
        system_prompt,
    )

    alex = Player("Alex", "**Mara:** Take my hand.")
    prompt = system_prompt("roleplay", None, {"Alex": "fast"}, alex)
    assert "the user, who plays Alex" in prompt and "Alex nods and takes" in prompt
    assert "<before>" in prompt and "is the scene, not a request" not in prompt
    request = alone_request("*I nod.* Sure.", "roleplay", alex)
    assert request == (
        "<before>\n**Mara:** Take my hand.\n</before>\n\n"
        "<message>\n*I nod.* Sure.\n</message>"
    ), request
    assert "Mara" not in chat_request("*I nod.*", "roleplay", None, {}, alex)
    assert alone_request("Hi", "single", alex) == "Hi"
    assert "write You: before them" in system_prompt("roleplay", None, {}, Player())

    text = (
        "(please make her angrier next time) *I nod and take your hand* Sure, let's go."
    )
    good = parse_script(
        "Narrator: Alex nods and takes her hand.\nAlex: [warm] Sure, let's go."
    )
    assert is_the_players(text, good, "Alex")
    refusal = parse_script("I'm sorry, but I can't help with this content.")
    assert not is_the_players(text, refusal, "Alex")
    assert is_the_players("*laughs*", parse_script("Alex: [laughs]"), "Alex")
    assert split_scene("*I nod.* Sure.", USER) == [
        Line("Narrator", "I nod."),
        Line(USER, "Sure."),
    ]


async def test_listen():
    """
    A whole chat: every message becomes a section, the user's with their own voice and told in the
    third person; notes outside the story are left out; made ones aren't made again.
    """
    agent = persona(
        {**CAST, "user": {"name": "Alex", "voice": "v-alex", "manner": "fast"}}
    )
    asked = []

    async with Browser(ADMIN) as browser:
        conversation = await browser.conversation(agent)
        note = question(conversation, "(OOC: can you play Mara today?)")
        first = answer(conversation, "**Mara:** Take my hand.")
        mine = question(conversation, "*I nod and take your hand.* Sure.")
        last = answer(conversation, "**Mara:** Come along then.")
        before = await browser.listening(conversation, "?credits=true")
        assert [s["status"] for s in before["sections"]] == ["none"] * 4, before
        assert [s["byUser"] for s in before["sections"]] == [True, False, True, False]
        assert before["missing"]["messages"] == 4 and before["missing"]["credits"] > 10
        assert before["creditsLeft"] == 8500 and not before["making"], before
        assert not model.requests and not speech.requests

        # Two at once, in any order: the answer goes by what is asked for
        scripts = {
            "OOC": "NOTHING",
            "Take my hand": "Mara: [warm] Take my hand.",
            "I nod": "Narrator: Alex nods and takes her hand.\nAlex: [quick] Sure.",
            "Come along": "Mara: [dry] Come along then.",
        }

        def respond(body):
            from backend.llm.tests.fake_openai_server import completion

            asked.append(body["messages"])
            text = body["messages"][-1]["content"].split("<message>")[-1]
            return completion(next(s for key, s in scripts.items() if key in text))

        rewrites(*[respond] * 4)
        state = await browser.listen(conversation)
        assert state["error"] is None and state["missing"]["messages"] == 0, state
        shown = {s["messageId"]: s for s in state["sections"]}
        assert shown[note]["leftOut"] and shown[note]["error"] == "empty", state
        assert [shown[n]["status"] for n in (first, mine, last)] == ["ready"] * 3
        script = await browser.script(conversation, mine)
        assert [line["speaker"] for line in script["lines"]] == ["Narrator", "Alex"]
        spoken = [
            [(line["voice_id"], line["text"]) for line in body["inputs"]]
            for path, body, _ in speech.requests
            if path.endswith("with-timestamps")
        ]
        assert [
            ("v-narrator", "Alex nods and takes her hand."),
            ("v-alex", "[quick] Sure."),
        ] in spoken, spoken
        # The model got what was said before the user's message
        prompt = next(m for m in asked if "I nod" in m[-1]["content"])
        assert "<before>\n**Mara:** Take my hand.\n</before>" in prompt[-1]["content"]
        assert "- Alex: fast" in prompt[0]["content"], prompt[0]["content"]

        # The sections joined byte by byte are one right MP3
        parts = [
            (await browser.audio(conversation, n)).content for n in (first, mine, last)
        ]
        joined = Path(FILES) / "joined.mp3"
        joined.write_bytes(b"".join(parts))
        length = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration"]
            + ["-of", "csv=p=0", str(joined)],
            capture_output=True,
            text=True,
        ).stdout
        assert abs(float(length) - joined.stat().st_size / 16000) < 0.05, length
        joined.unlink()

        # Again: nothing is made twice. An edited message is made again, and only that one
        model.requests.clear()
        speech.reset()
        assert (await browser.listen(conversation))["missing"]["messages"] == 0
        assert not model.requests and not speech.requests
        response = await browser.call(
            "PATCH",
            "/api/message/patch",
            json={
                "id": last,
                "conversationId": conversation,
                "content": "**Mara:** Come along now.",
                "version": 1,
            },
        )
        assert response.status_code == 200, response.text
        rewrites(respond)
        state = await browser.listen(conversation, mine)
        assert [s["messageId"] for s in state["sections"]] == [mine, last], state
        assert [s["status"] for s in state["sections"]] == ["ready"] * 2, state
        assert len(model.requests) == 1

        # The chat's model gets the chat up to each message, the user's own as well
        response = await browser.call(
            "PUT",
            "/api/settings",
            json={"theme": "auto", "language": "en", "speechChatModel": True},
        )
        assert response.status_code == 200, response.text
        model.requests.clear()
        asked.clear()
        later = question(conversation, "*I nod once more.*")
        rewrites("Narrator: Alex nods once more.")
        state = await browser.listen(conversation, later)
        assert state["sections"][0]["status"] == "ready", state
        assert len(model.requests) == 1 and model.requests[0].get("stream"), state
        sent = model.requests[0]["messages"]
        assert sent[-2]["content"].endswith("*I nod once more.*"), sent[-2]
        assert "Come along now." in sent[-3]["content"], sent[-3]
        assert "who plays Alex" in sent[-1]["content"], sent[-1]
        await browser.call(
            "PUT",
            "/api/settings",
            json={"theme": "auto", "language": "en", "speechChatModel": False},
        )

    async with Browser(OTHER) as other:
        path = f"/api/conversation/{conversation}/listen"
        assert (await other.call("GET", path)).status_code == 403
        assert (await other.call("POST", path, json={})).status_code == 403
    async with Browser("") as guest:
        own = await guest.conversation()
        path = f"/api/conversation/{own}/listen"
        assert (await guest.call("POST", path, json={})).status_code == 403


async def test_listen_goes_on_and_stops():
    """Refused sections are left out, three of them stop it, as does an empty account; Stop."""
    refused = (403, {"message": "This text may violate our Terms of Service"})
    async with Browser(ADMIN) as browser:
        # One voice: the user's messages are read by another one
        agent = persona({"provider": "elevenlabs", "voice": "v-nora"})
        conversation = await browser.conversation(agent)
        messages = [question(conversation, "One."), answer(conversation, "Two.")]
        state = await browser.listen(conversation)
        assert [s["status"] for s in state["sections"]] == ["ready"] * 2, state
        voices = {
            body["text"]: path.rsplit("/", 1)[-1] for path, body, _ in speech.requests
        }
        assert voices["Two."] == "v-nora" and voices["One."] not in ("v-nora", "You")

        messages += [answer(conversation, f"Number {n}.") for n in range(6)]
        speech.reset()
        speech.failures += [refused]
        state = await browser.listen(conversation)
        assert state["error"] is None, state
        assert sum(s["leftOut"] for s in state["sections"]) == 1, state
        assert sum(s["status"] == "ready" for s in state["sections"]) == 7, state
        # A refused one is not tried again
        speech.reset()
        assert (await browser.listen(conversation))["missing"]["messages"] == 0
        assert not speech.requests

        more = [answer(conversation, f"More {n}.") for n in range(6)]
        speech.failures += [refused] * 6
        state = await browser.listen(conversation, more[0])
        assert state["error"] == "refused", state
        assert 3 <= sum(s["leftOut"] for s in state["sections"]) <= 4, state
        assert state["missing"]["messages"] >= 2, state
        # Another tap goes on after them
        speech.reset()
        state = await browser.listen(conversation, more[0])
        assert state["error"] is None and state["missing"]["messages"] == 0, state

        # Without credits every section would fail
        broke = [answer(conversation, f"Broke {n}.") for n in range(5)]
        speech.failures += [(401, {"status": "quota_exceeded", "message": "none"})] * 5
        state = await browser.listen(conversation, broke[0])
        assert state["error"] == "quota" and len(speech.requests) <= 8, state

        # Stop: what is being made is dropped, the ready ones stay
        speech.reset()
        speech.hold.clear()
        path = f"/api/conversation/{conversation}/listen"
        response = await browser.call("POST", path, json={"first": broke[0]})
        assert response.json()["making"], response.text
        for _ in range(200):
            if len(speech.requests) == 2:
                break
            await asyncio.sleep(0.02)
        assert (await browser.call("DELETE", path)).status_code == 204
        speech.hold.set()
        state = await browser.listening(conversation)
        assert not state["making"] and state["error"] is None, state
        assert state["missing"]["messages"] == 5, state
        assert (await browser.audio(conversation, messages[0])).status_code == 200


async def test_agents_and_voices():
    """The agents' voices are the admins' and in the catalog file; the voices come from the server."""
    from backend.catalog import catalog_file

    async with Browser(ADMIN) as admin, Browser(OTHER) as other:
        body = {"name": "Speech test agent", "systemPrompt": "x", "public": True}
        made = await admin.call(
            "POST", "/api/admin/personas", json={**body, "speech": CAST}
        )
        assert made.status_code in (200, 201), made.text
        assert made.json()["speech"] == {**CAST, "user": None}, made.json()
        listed = (await other.call("GET", "/api/personas")).json()
        assert "speech" not in next(p for p in listed if p["name"] == body["name"])

        entry = next(
            p
            for p in catalog_file.export_catalog()["personas"]
            if p["name"] == body["name"]
        )
        assert entry["speech"] == {**CAST, "user": None}, entry
        path = f"/api/admin/personas/{made.json()['id']}"
        method = (
            "PATCH"
            if (await admin.call("PATCH", path, json={})).status_code != 405
            else "PUT"
        )
        cleared = await admin.call(method, path, json={"speech": None})
        assert cleared.status_code == 200 and cleared.json()["speech"] is None, (
            cleared.text
        )
        bad = await admin.call(method, path, json={"speech": {"mode": "choir"}})
        assert bad.status_code == 422, bad.text

        assert (await other.call("GET", "/api/admin/speech/voices")).status_code == 403
        voices = (await admin.call("GET", "/api/admin/speech/voices")).json()
        assert voices["defaultProvider"] == "elevenlabs", voices
        eleven, openai = voices["providers"]
        assert [v["id"] for v in eleven["voices"]] == [
            "v-nora",
            "v-iris",
            "v-otto",
            "v-emil",
        ]
        assert eleven["acts"] and eleven["voices"][0]["kind"] == "female"
        assert eleven["voices"][0]["description"] == "female, young"
        assert "marin" in [v["id"] for v in openai["voices"]] and not openai["acts"]

        sample = "/api/admin/speech/voices/elevenlabs/v-nora/sample"
        assert (await other.call("GET", sample)).status_code == 403
        for _ in range(2):  # Made once, then kept
            response = await admin.call("GET", sample)
            assert response.status_code == 200 and response.content == MP3, (
                response.text
            )
        assert len(speech.requests) == 1
        unknown = sample.replace("v-nora", "v-unknown")
        assert (await admin.call("GET", unknown)).status_code == 404


async def test_who_and_what():
    """Only the owner; nothing to read; too long; a server without a provider."""
    from backend import config

    async with Browser(ADMIN) as browser, Browser(OTHER) as other, Browser("") as guest:
        conversation = await browser.conversation()
        message = answer(conversation, "Mine.")
        await browser.read(conversation, message)
        path = f"/api/message/speech/{conversation}"
        for method, address in (
            ("GET", path),
            ("POST", f"{path}/{message}"),
            ("GET", f"{path}/{message}/audio"),
            ("GET", f"{path}/{message}/script"),
            ("DELETE", f"{path}/{message}"),
        ):
            assert (await other.call(method, address)).status_code == 403, address
        # The audio of another conversation's message through one's own conversation
        theirs = await other.conversation()
        assert (await other.audio(theirs, message)).status_code == 404
        assert (await other.script(theirs, message)) is None
        assert (await other.tap(theirs, message)).status_code == 404

        empty = answer(conversation, "  ")
        response = await browser.tap(conversation, empty)
        assert (response.status_code, response.json()["detail"]) == (400, "empty")

        shared = await guest.conversation()
        long = answer(shared, "word " * 1100)
        response = await guest.tap(shared, long)
        assert response.json()["detail"] == "too_long", response.text

        key, config.ELEVENLABS_API_KEY = config.ELEVENLABS_API_KEY, None
        openai = os.environ.pop("OPENAI_API_KEY")
        try:
            response = await browser.call("GET", path)
            assert response.json()["available"] is False
            assert message in await browser.states(
                conversation
            )  # What is there still plays
            response = await browser.tap(conversation, answer(conversation, "Hello"))
            assert response.json()["detail"] == "unavailable", response.text
        finally:
            config.ELEVENLABS_API_KEY = key
            os.environ["OPENAI_API_KEY"] = openai


async def test_restart_and_shutdown():
    """A row without a task was interrupted; a shutdown waits, then stops the rest."""
    from backend.services import answer_runs

    async with Browser(ADMIN) as browser:
        conversation = await browser.conversation()
        message = answer(conversation, "Interrupted.")
        db.save_message_speech(message, conversation, "speaking", "elevenlabs")
        state = (await browser.states(conversation))[message]
        assert (state["status"], state["error"]) == ("failed", "interrupted"), state
        assert (await browser.read(conversation, message))["status"] == "ready"

        # Ready, but the file is gone: as if there were none
        Path(FILES, f"speech_{conversation}_{message}.mp3").unlink()
        assert message not in await browser.states(conversation)
        assert (await browser.read(conversation, message))["status"] == "ready"

        speech.hold.clear()
        message = answer(conversation, "Ends in time.")
        await browser.tap(conversation, message)
        asyncio.get_running_loop().call_later(0.3, speech.hold.set)
        await answer_runs.shutdown(5)
        assert (await browser.states(conversation))[message]["status"] == "ready"

        speech.hold.clear()
        message = answer(conversation, "Takes too long.")
        await browser.tap(conversation, message)
        await answer_runs.shutdown(0.3)
        state = (await browser.states(conversation))[message]
        assert (state["status"], state["error"]) == ("failed", "interrupted"), state
        speech.hold.set()


TESTS = [
    test_script,
    test_parts,
    test_standard_audio,
    test_one_voice,
    test_plain_text_needs_no_rewrite,
    test_roleplay,
    test_roleplay_with_other_providers,
    test_openai,
    test_errors_and_again,
    test_changed_messages,
    test_settings,
    test_chat_model,
    test_player_script,
    test_listen,
    test_listen_goes_on_and_stops,
    test_agents_and_voices,
    test_who_and_what,
    test_restart_and_shutdown,
]


def clean() -> None:
    """Delete what the tests made: users with their conversations, the agent, models and provider."""
    from sqlalchemy import delete, or_, select
    from backend.database.tables import (
        conversations,
        llm_models,
        llm_providers,
        personas,
        sessions,
        user_settings,
        users,
    )

    with db.connection() as conn:
        ids = select(users.c.id).where(
            or_(users.c.email.in_(TEST_EMAILS), users.c.is_guest.is_(True))
        )
        ids = [row[0] for row in conn.execute(ids)]
        conn.execute(delete(conversations).where(conversations.c.userId.in_(ids)))
        conn.execute(delete(user_settings).where(user_settings.c.user_id.in_(ids)))
        conn.execute(delete(sessions).where(sessions.c.user_id.in_(ids)))
        conn.execute(delete(users).where(users.c.id.in_(ids)))
        conn.execute(delete(personas).where(personas.c.name.like("Speech test%")))
        conn.execute(
            delete(llm_models).where(llm_models.c.display_name.in_(("Own", "Rewriter")))
        )
        conn.execute(delete(llm_providers).where(llm_providers.c.name == PROVIDER))


def main() -> int:
    global app, db, model, speech, MP3
    env_file = dotenv_values(find_dotenv())
    base = os.environ.get("POSTGRES_DB") or env_file.get("POSTGRES_DB") or "llm_chat"
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--database",
        default=f"{base}_speech_test",
        help="Test database, created if needed (default: <POSTGRES_DB>_speech_test)",
    )
    args = parser.parse_args()
    if "test" not in args.database:
        print(
            f"Refusing to run against '{args.database}': the name must contain 'test'"
        )
        return 2
    configure(args.database)

    from backend import config

    logging.disable(logging.CRITICAL)
    from backend.database.db_init import create_database_if_not_exists, migrate_schema

    create_database_if_not_exists(
        config.POSTGRES_HOST,
        config.POSTGRES_PORT,
        config.POSTGRES_USER,
        config.POSTGRES_PASSWORD,
        args.database,
        logging.getLogger("speech-test"),
    )
    from backend.catalog import service
    from backend.database import db as database
    from backend.llm.tests.fake_openai_server import FakeOpenAIServer
    from backend.main import app as backend_app
    from backend.models.catalog import ModelCreate, ProviderBase
    from backend.services.speech import providers

    app, db = backend_app, database
    migrate_schema(db.engine, logging.getLogger("speech-test"))
    db.init_tables()

    MP3 = subprocess.run(
        "ffmpeg -loglevel error -f lavfi -i sine=440:duration=1 -b:a 128k -f mp3 -".split(),
        capture_output=True,
        check=True,
    ).stdout
    speech = FakeSpeechServer()
    config.ELEVENLABS_BASE_URL = speech.url
    providers.ElevenLabs.RETRY_DELAYS = (0.01, 0.01)

    failures = 0
    with FakeOpenAIServer() as fake:
        model = fake
        for test in TESTS:
            clean()
            service.upsert_provider(
                ProviderBase(
                    name=PROVIDER,
                    kind="openai_compatible",
                    baseUrl=fake.base_url,
                    privacyTier="local",
                )
            )
            provider = next(p for p in service.list_providers() if p.name == PROVIDER)
            service.create_model(
                ModelCreate(
                    providerId=provider.id,
                    displayName="Rewriter",
                    modelId="rewriter",
                    isAuxiliary=True,
                    sortOrder=1000,
                )
            )
            fake.reset()
            speech.reset()
            try:
                if asyncio.iscoroutinefunction(test):
                    asyncio.run(test())
                else:
                    test()
                print(f"PASS  {test.__name__}")
            except Exception:
                failures += 1
                print(f"FAIL  {test.__name__}")
                traceback.print_exc()
            finally:
                speech.hold.set()
    clean()
    db.close_all()
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
