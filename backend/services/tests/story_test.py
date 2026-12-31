#!/usr/bin/env python3
"""
Test of the stories of chats (docs/stories.md), through the real app, a real Postgres, the fake
OpenAI server as the model that writes and builds, and speech_test.py's fake of ElevenLabs.

Covers: reading a model's cut, the parts of a script for the voices; a story from the cut to the
voices, that goes on without the browser and stops before the voices; edits, rewrites and undo,
where only what changed is spoken again; what the user changes while a model writes; refusals of
the model and of the voice service, trying again, leaving out; scenes that are written at the same
time and joined, also with what the user edits meanwhile, and without a model that does it; the messages since then; the
builder's chat and its tools; taking back what it changed, also with what was changed since;
changes at the same moment; texts that were refused; lines that are spoken again, what the
builder may spend, and the model that listens; other voices for a story, and what of it is
spoken anew; marks, places and links; stop, a restart, deleting; only the owner,
no guests.

It creates the database <POSTGRES_DB>_story_test if needed (or --database, whose name must
contain "test") and deletes its own test users and models, so it never touches the real database:

    python backend/services/tests/story_test.py

Exit code 0 if every check passed.
"""

import argparse
import asyncio
import base64
import json
import logging
import os
import re
import subprocess
import sys
import threading
import traceback
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Callable
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[3]
for folder in (PROJECT_ROOT, Path(__file__).parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from sqlalchemy import text  # noqa: E402

import speech_test as base  # noqa: E402
from speech_test import ADMIN, OTHER, answer, persona, question, rewrites  # noqa: E402

CAST = {
    "mode": "roleplay",
    "provider": "elevenlabs",
    "voice": "v-narrator",
    "cast": [{"name": "Mara", "voice": "v-mara", "manner": "slow and dry"}],
    "otherVoices": {"female": ["v-f1"], "male": ["v-m1"]},
    "user": {"name": "Alex", "voice": "v-alex", "manner": None},
}
CUT = """Title: The Lamp
Player: Alex
1.1 | 2.1 | On the Stairs | Lighthouse, night | They climb.
2.2 | 4.1 | The Lamp | The top room, later | The lamp goes out."""
NOTES = "People: Mara keeps the lamp.\nThreads: the matches.\nTone: calm."
ONE = "Narrator: The lighthouse, at night.\nMara: [dry] Ninety steps.\nAlex: [out of breath] Only ninety?"
TWO = "Narrator: Later, in the top room.\nMara: [startled] It went out.\nAlex: [calm] I have matches."


class Browser(base.Browser):
    async def chat(self, speech=CAST) -> tuple[str, list[int]]:
        """A conversation of four messages; its id and theirs."""
        agent = persona(speech, f"Speech test {uuid4()}") if speech else None
        conversation = await self.conversation(agent)
        ids = [
            question(conversation, "*I start climbing.* Is it far?"),
            answer(
                conversation,
                "**Mara:** Ninety steps.\n\n*Later, in the top room, the lamp goes out.* **Mara:** Oh.",
            ),
            question(conversation, "*I search my pockets.* I have matches."),
            answer(conversation, "**Mara:** *She laughs.* Of course you do."),
        ]
        return conversation, ids

    async def story(self, conversation: str, method="GET", path="", **kwargs) -> dict:
        response = await self.call(method, f"/api/story/{conversation}{path}", **kwargs)
        assert response.status_code == 200, f"{response.status_code} {response.text}"
        return response.json()

    async def settled(self, conversation: str) -> dict:
        """The story once nobody works on it any more."""
        for _ in range(500):
            story = await self.story(conversation)
            if not story["running"]:
                return story
            await asyncio.sleep(0.02)
        raise AssertionError(f"not finished: {story}")

    async def written(self, speech=CAST, **start) -> tuple[str, list[int], dict]:
        """A chat with its story, both scenes written."""
        conversation, ids = await self.chat(speech)
        rewrites(CUT, NOTES, *told(ONE, TWO))
        await self.story(conversation, "POST", json={"modelId": writer(), **start})
        story = await self.settled(conversation)
        assert [s["status"] for s in story["scenes"]] != [], story
        base.model.requests.clear()
        return conversation, ids, story

    async def change(self, conversation: str, scene: dict, **body) -> dict:
        return await self.story(
            conversation, "PATCH", f"/scene/{scene['id']}", json=body
        )

    async def voiced(self, conversation: str, **body) -> dict:
        await self.story(conversation, "POST", "/run", json={"what": "voices", **body})
        return await self.settled(conversation)


def writer(name="Writer") -> int:
    from backend.catalog import service

    return next(m.id for m in service.list_models() if m.displayName == name)


def content_of(body: dict) -> str:
    return body["messages"][-1]["content"]


def passages(request: str) -> dict[str, str]:
    """The end and the start in a request to join two scenes."""
    end = re.search(r"\[END\]\n(.*?)\n\nScene", request, re.DOTALL)
    start = re.search(r"\[START\]\n(.*?)\n\[REST\]", request, re.DOTALL)
    return {"END": end[1], "START": start[1]}


def told(*scripts, first=1, join=None) -> list:
    """
    The answers for scenes that are written at the same time, whichever asks first, and for joining
    them: the passages as they are, or what join(request) says.
    """

    def respond(body):
        from backend.llm.tests.fake_openai_server import completion

        request = content_of(body).split("\n\n=====\n\n")[1]
        number = re.match(r"Write scene (\d+)", request)
        if number:
            return completion(scripts[int(number[1]) - first])
        assert request.startswith("Join scene"), request[:200]
        if join:
            return completion(join(request))
        return completion(
            "\n".join(f"[{k}]\n{v}" for k, v in passages(request).items())
        )

    return [respond] * (2 * len(scripts) - 1)


def statuses(story: dict) -> list[str]:
    return [scene["status"] for scene in story["scenes"]]


def parts(scene: dict) -> list[str]:
    return [part["status"] for part in scene["parts"]]


def asked(number: int) -> str:
    """What the model was asked, the user's message of a request."""
    return base.model.requests[number]["messages"][-1]["content"]


def spoken(number: int) -> list[str]:
    return [line["text"] for line in base.speech.requests[number][1]["inputs"]]


def lines(count: int, word="Line") -> str:
    """A long script: four of its lines fill a part, with two voices in each."""
    return "\n".join(
        f"{('Mara', 'Alex')[n % 2]}: {word} {n}{' word' * 90}" for n in range(count)
    )


def files(conversation: str) -> list[str]:
    return [name for name in base.files(conversation) if name.startswith("story_")]


# =========================================================================
# Without the app
# =========================================================================


def rows(*texts: str) -> list[dict]:
    return [
        {
            "id": n * 10,
            "roleName": "user" if n % 2 else "Assistant",
            "type": "text",
            "content": text,
        }
        for n, text in enumerate(texts, 1)
    ]


def test_cut():
    from backend.services.story.prompts import is_a_script, read_cut
    from backend.services.story.transcript import Transcript

    chat = Transcript(rows("One.\n\nTwo.", "Three.\n\nFour.\n\nFive.", "", "Six."))
    assert [p.ref for p in chat.paragraphs] == [
        "1.1",
        "1.2",
        "2.1",
        "2.2",
        "2.3",
        "4.1",
    ]
    assert "--- Message 2, by the storyteller\n[2.1] Three." in chat.text("Alex")
    assert "by the player, who plays Alex\n[1.1] One." in chat.text("Alex")
    assert chat.find("[2]").ref == "2.1" and chat.find_end("2").ref == "2.3"
    assert chat.find("9.1") is None and chat.find_end("2.9") is None

    # Decorated, overlapping, out of order, and lines that are no scenes
    cut = read_cut(
        "**Title:** Counting\nPlayer: -\n\n"
        "| 2.2 | 4 | **The End** | Outside, later | They stop. |\n"
        "first | last | title | place | what\n"
        '1.1 | 2.2 | "The Start" | Inside | They count. | To five.\n'
        "7.1 | 8.1 | Nowhere | - | Not there.",
        chat,
    )
    assert cut.title == "Counting" and cut.player is None, cut
    assert [(s.first, s.last, s.title) for s in cut.scenes] == [
        ((10, 1), (20, 2), "The Start"),
        ((20, 3), (40, 1), "The End"),
    ], cut.scenes
    assert [s.goes_on for s in cut.scenes] == [None, None], cut.scenes
    assert not read_cut("I'm sorry, I can't help with that.", chat).scenes
    # Whether a scene goes straight on from the one before
    cut = read_cut(
        "1.1 | 1.2 | A | Inside | New | One.\n2.1 | 2.3 | B | Inside | *goes on* | Two.\n"
        "4.1 | 4.1 | C | Inside | later on | Three.",
        chat,
    )
    assert [(s.goes_on, s.happens) for s in cut.scenes] == [
        (False, "One."),
        (True, "Two."),
        (None, "later on Three."),
    ], cut.scenes

    source = "Word " * 1000
    assert is_a_script("Narrator: " + "A long night. " * 60, source, {})
    assert not is_a_script("Narrator: Short.", source, {})
    assert not is_a_script("I'm sorry, but no. " * 50, source, {})


def test_parts():
    from backend.services.speech.providers import Provider, VoiceLine
    from backend.services.story.voices import plan

    class Small(Provider):
        PART_CHARS, PART_VOICES = 100, 10

    def lines(*texts):
        return [VoiceLine("v", text, n) for n, text in enumerate(texts)]

    def shape(planned):
        return [(p["first"], p["last"], p["status"]) for p, _ in planned]

    texts = [f"{n} " + "x" * 38 for n in range(7)]
    planned = plan(lines(*texts), None, Small())
    # Four parts, the last one not much shorter than the others where that is possible
    assert shape(planned) == [
        (0, 1, "none"),
        (2, 3, "none"),
        (4, 5, "none"),
        (6, 6, "none"),
    ]
    old = [
        {**part, "status": "ready", "starts": {str(part["first"]): 0}}
        for part, _ in planned
    ]
    old[1]["status"] = "refused"

    # A new line within the refused part, and one before everything: the others only move
    texts[3] = "other"
    after = plan(lines("new", *texts), old, Small())
    assert shape(after) == [
        (0, 0, "none"),
        (1, 2, "ready"),
        (3, 4, "none"),
        (5, 6, "ready"),
        (7, 7, "ready"),
    ], shape(after)
    assert after[1][0]["starts"] == {"1": 0} and after[1][0]["key"] == old[0]["key"]
    assert after[3][0]["starts"] == {"5": 0}
    assert [line.text for line in after[2][1]] == [texts[2], "other"]
    # The same words of another voice are another part
    other = [VoiceLine("w", line.text, line.number) for line in lines(*texts)]
    assert {status for _, _, status in shape(plan(other, old, Small()))} == {"none"}


# =========================================================================
# Through the app
# =========================================================================


async def test_story():
    """Cut, notes and scenes are made without the browser, then it waits for a look at the text."""
    async with Browser(ADMIN) as browser:
        conversation, ids = await browser.chat()
        assert await browser.story(conversation) is None
        rewrites(CUT, NOTES, *told(ONE, TWO))
        story = await browser.story(conversation, "POST", json={"modelId": writer()})
        assert story["running"] and story["scenes"] == [], story
        again = await browser.call("POST", f"/api/story/{conversation}", json={})
        assert again.status_code == 409, again.text

    async with Browser(ADMIN) as browser:
        story = await browser.settled(conversation)
        assert story["error"] is None and statuses(story) == ["written"] * 2, story
        assert story["title"] == "The Lamp" and story["notes"] == NOTES, story
        assert story["player"] == "Alex" and story["leftOut"] == "", story
        first, second = story["scenes"]
        assert (first["firstMessage"], first["lastMessage"]) == (1, 2), first
        assert (second["firstMessage"], second["lastMessage"]) == (2, 4), second
        assert first["title"] == "On the Stairs" and first["script"] == ONE, first
        assert first["lines"][1] == {
            "speaker": "Mara",
            "text": "[dry] Ninety steps.",
            "start": None,
        }, first
        assert not base.speech.requests and parts(first) == ["none"], first
        assert story["missing"]["characters"] > 100, story["missing"]
        assert story["missing"]["credits"] == round(
            story["missing"]["characters"] * 0.4
        )

        # Every request begins with the same chat, for the provider's cache
        requests = base.model.requests
        assert len(requests) == 5, len(requests)
        chat = asked(0).split("\n\n=====\n\n")[0]
        assert "[2.2] *Later, in the top room" in chat, chat
        assert "who plays Alex" in chat, chat
        for n, request in enumerate(requests):
            assert request["model"] == "writer", request["model"]
            assert request["messages"][0] == requests[0]["messages"][0]
            assert asked(n).startswith(chat + "\n\n=====\n\n"), n
        assert "1. [1.1] to [2.1] On the Stairs" in asked(1), asked(1)[-1500:]
        # The scenes at the same time: each knows of the other, but not its text
        one, two = sorted([asked(2), asked(3)], key=lambda r: "scene 2 of 2" in r)
        assert "scene 1 of 2, paragraphs [1.1] to [2.1]" in one, one[-3000:]
        assert "- Mara: slow and dry\n- Alex\n" in one and NOTES in one
        assert "The scene before" not in one and "It begins with" not in one
        assert "The scene after it: The top room, later. The lamp goes out." in one
        assert "The scene before: Lighthouse, night. They climb." in two, two[-3000:]
        assert "It ended with" not in two and "The scene after it" not in two
        # Then where they meet
        assert "Join scene 1 and scene 2." in asked(4) and NOTES in asked(4), asked(4)
        assert passages(asked(4)) == {
            "END": ONE.splitlines()[-1],
            "START": "\n".join(TWO.splitlines()[:2]),
        }, asked(4)
        assert story["unjoined"] == 0, story

        source = await browser.story(conversation, path=f"/scene/{second['id']}/source")
        assert [(m["number"], m["whole"], m["byUser"]) for m in source] == [
            (2, False, False),
            (3, True, True),
            (4, True, False),
        ], source
        assert source[0]["text"].startswith("*Later"), source[0]
        path = f"/api/story/{conversation}/scene/{first['id']}/audio"
        assert (await browser.call("GET", path)).status_code == 404

        # Nothing new: nothing is sent
        same = await browser.call(
            "GET", f"/api/story/{conversation}?version={story['version']}"
        )
        assert same.status_code == 204 and same.content == b"", same.text

        story = await browser.voiced(conversation)
        assert statuses(story) == ["voiced"] * 2 and story["error"] is None, story
        assert len(base.speech.requests) == 2, base.speech.requests
        first = story["scenes"][0]
        said = next(b for _, b, _ in base.speech.requests if "night" in str(b))
        assert said["inputs"] == [
            {"text": "The lighthouse, at night.", "voice_id": "v-narrator"},
            {"text": "[dry] Ninety steps.", "voice_id": "v-mara"},
            {"text": "[out of breath] Only ninety?", "voice_id": "v-alex"},
        ], said
        assert [line["start"] for line in first["lines"]] == [0, 0.33, 0.67], first
        assert 2 < first["duration"] < 3 and story["missing"]["characters"] == 0
        audio = await browser.call("GET", path)
        from backend.services.speech.audio import length

        assert audio.headers["content-type"] == "audio/mpeg"
        assert abs(length(audio.content) - first["duration"]) < 0.2, first
        # Once more makes nothing: everything is there
        story = await browser.voiced(conversation)
        assert len(base.speech.requests) == 2 and len(files(conversation)) == 2

        # Voices without a look at the text
        base.speech.requests.clear()
        _, _, story = await browser.written(voices=True)
        assert statuses(story) == ["voiced"] * 2, story
        # Without an agent there are voices as well: the default one and strangers'
        _, _, story = await browser.written(speech=None, voices=True, style="close")
        assert statuses(story) == ["voiced"] * 2 and story["player"] == "Alex", story
        assert story["style"] == "close", story


async def test_edits():
    """Only what changed is spoken again; what the user does wins over what a model writes."""
    async with Browser(ADMIN) as browser:
        conversation, ids, story = await browser.written()
        long = lines(9)
        story = await browser.change(conversation, story["scenes"][0], script=long)
        first = story["scenes"][0]
        assert parts(first) == ["none"] * 3 and first["canUndo"], first
        story = await browser.voiced(conversation, scenes=[first["id"]])
        first, second = story["scenes"]
        assert (first["status"], second["status"]) == ("voiced", "written"), story
        assert len(base.speech.requests) == 3
        assert base.speech.requests[2][1]["previous_request_ids"] == ["r1", "r2"]

        base.speech.requests.clear()
        story = await browser.change(
            conversation, first, script=long.replace("Line 4", "[loud] Line four")
        )
        first = story["scenes"][0]
        assert parts(first) == ["ready", "none", "ready"], first
        assert first["status"] == "written" and first["duration"] > 2, first
        assert story["missing"]["characters"] < 2500, story["missing"]
        story = await browser.voiced(conversation, scenes=[first["id"]])
        first = story["scenes"][0]
        assert len(base.speech.requests) == 1 and "four" in str(spoken(0)), spoken(0)
        starts = [line["start"] for line in first["lines"]]
        assert starts == sorted(starts) and len(set(starts)) == 9, starts

        # Undo, with the voices it had, and back again
        story = await browser.change(conversation, first, undo=True)
        assert story["scenes"][0]["script"] == long and statuses(story)[0] == "voiced"
        story = await browser.change(conversation, first, undo=True)
        assert "Line four" in story["scenes"][0]["script"], story
        assert statuses(story)[0] == "voiced" and len(base.speech.requests) == 1

        # Written anew with a wish; the old one stays until then, and to go back to
        rewrites(TWO.replace("matches", "a torch"))
        story = await browser.change(
            conversation, story["scenes"][1], rewrite="A torch, please"
        )
        assert story["scenes"][1]["script"] == TWO and story["running"], story
        assert statuses(story)[1] in ("waiting", "writing"), story
        story = await browser.settled(conversation)
        second = story["scenes"][1]
        assert "torch" in second["script"] and second["canUndo"], second
        assert second["instruction"] is None, second
        assert f"This scene was written before:\n{TWO}" in asked(0), asked(0)
        assert "with this change: A torch, please" in asked(0)

        # The user edits the scene while the model writes it: the edit stays
        begun, go = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()

        def slow(body):
            from backend.llm.tests.fake_openai_server import completion

            loop.call_soon_threadsafe(begun.set)
            go.wait(10)
            return completion(ONE)

        rewrites(slow)
        await browser.change(conversation, second, rewrite="Shorter")
        await asyncio.wait_for(begun.wait(), 10)
        assert statuses(await browser.story(conversation))[1] == "writing"
        mine = "Mara: This is mine."
        await browser.change(conversation, second, script=mine)
        go.set()
        story = await browser.settled(conversation)
        assert story["scenes"][1]["script"] == mine, story["scenes"][1]
        assert (
            await browser.call(
                "PATCH",
                f"/api/story/{conversation}/scene/{second['id']}",
                json={"script": " \n "},
            )
        ).status_code == 400

        # Title and notes
        story = await browser.story(
            conversation, "PATCH", json={"title": "Ninety", "notes": "Tone: dry"}
        )
        assert (story["title"], story["notes"]) == ("Ninety", "Tone: dry"), story

        # The chat is edited: only the scene it belongs to says so
        assert not any(s["chatChanged"] for s in story["scenes"])
        response = await browser.call(
            "PATCH",
            "/api/message/patch",
            json={
                "id": ids[0],
                "conversationId": conversation,
                "version": 1,
                "content": "*I run.*",
            },
        )
        assert response.status_code == 200, response.text
        story = await browser.story(conversation)
        assert [s["chatChanged"] for s in story["scenes"]] == [True, False], story


async def test_join():
    """Scenes that were written at the same time are fitted to each other where they meet."""
    from backend.services.story import prompts, runs

    def turns(name: str, count=9) -> list[str]:
        return [f"{('Mara', 'Alex')[n % 2]}: {name} {n}." for n in range(count)]

    # A scene's two ends never share a turn, however short it is
    for count in range(1, 15):
        script = "\n".join(turns("Turn", count))
        start, end = prompts.start_of(script)[0], prompts.end_of(script)[1]
        assert len(start) + len(end) <= count and start, (count, start, end)
        assert sum(prompts.start_of(script), []) == turns("Turn", count)
        assert sum(prompts.end_of(script), []) == turns("Turn", count)
    assert prompts.turns("Mara: One\ngoes on.\n\nAlex: Two.") == [
        "Mara: One\ngoes on.",
        "Alex: Two.",
    ]
    old = {"end": ["Mara: Good night."], "start": ["Narrator: Morning."]}
    both = "```\n**[END]**\nMara: Sleep well.\n\n[START]\nNarrator: The morning.\n```"
    assert prompts.read_join(both, old) == {
        "end": ["Mara: Sleep well."],
        "start": ["Narrator: The morning."],
    }
    for bad in (
        "I'm sorry, but I can't write this.",
        "[END]\nMara: Sleep well.",
        "[END]\nMara: Sleep well.\n[START]\nI won't write that.",
        "[END]\nMara: Sleep well.\n[START]\nNarrator: " + "Morning. " * 60,
    ):
        assert prompts.read_join(bad, old) is None, bad

    cut = (
        "Title: T\nPlayer: Alex\n1.1 | 1.1 | A | Here | One.\n"
        "2.1 | 2.2 | B | There | Two.\n3.1 | 4.1 | C | Home | Three."
    )
    a, b, c = (turns(name) for name in "ABC")

    def fitted(request: str) -> str:
        """Each passage once more, with its last or first turn marked."""
        found = passages(request)
        end, start = found["END"].splitlines(), found["START"].splitlines()
        said = []
        if "the end of scene" in request.split("\n")[0].split("(")[0]:
            said += ["[END]", *end[:-1], end[-1] + " Fitted."]
        if "the start of scene" in request.split("\n")[0].split("(")[0]:
            said += ["[START]", start[0] + " Fitted.", *start[1:]]
        return "\n".join(said)

    async with Browser(ADMIN) as browser:

        async def begin(*answers) -> str:
            conversation, _ = await browser.chat()
            base.model.requests.clear()
            rewrites(cut, NOTES, *answers)
            await browser.story(conversation, "POST", json={"modelId": writer()})
            return conversation

        scripts = ["\n".join(turns) for turns in (a, b, c)]
        story = await browser.settled(await begin(*told(*scripts, join=fitted)))
        assert statuses(story) == ["written"] * 3 and story["unjoined"] == 0, story
        # The scene in the middle at both ends, though both were joined at the same time
        assert [scene["script"].splitlines() for scene in story["scenes"]] == [
            [*a[:-1], a[-1] + " Fitted."],
            [b[0] + " Fitted.", *b[1:-1], b[-1] + " Fitted."],
            [c[0] + " Fitted.", *c[1:]],
        ], story
        assert parts(story["scenes"][1]) == ["none"] and len(base.model.requests) == 7
        assert not any(scene["canUndo"] for scene in story["scenes"]), story

        # A model that won't: the scenes stay as they are, and it isn't asked again
        no = told(*scripts, join=lambda request: "I'm sorry, no.")
        story = await browser.settled(await begin(*no))
        assert [scene["script"] for scene in story["scenes"]] == scripts, story
        assert story["error"] is None and story["unjoined"] == 0, story
        assert len(base.model.requests) == 7

        # The provider has too much to do at once: that request waits and is made again
        from backend.llm.tests.fake_openai_server import HTTPError

        busy = {"error": {"message": "Credits reserved by other requests"}}
        waits, runs.BUSY_WAITS = runs.BUSY_WAITS, (0.01, 0.01)
        turned_away = []

        def crowded(body):
            """Scene 2 is turned away as often as the SDK tries by itself, and once more."""
            if "Write scene 2" in content_of(body) and len(turned_away) < 4:
                turned_away.append(body)
                return HTTPError(429, busy)
            return told(*scripts)[0](body)

        story = await browser.settled(await begin(*[crowded] * 9))
        assert statuses(story) == ["written"] * 3 and story["error"] is None, story
        assert len(turned_away) == 4 and story["scenes"][1]["script"] == scripts[1]
        # But not for ever
        runs.BUSY_WAITS = ()
        conversation = await begin(*[lambda body: HTTPError(429, busy)] * 9)
        base.model.reset()
        rewrites(*[lambda body: HTTPError(429, busy)] * 3)
        story = await browser.settled(conversation)
        assert story["error"] == "failed" and "reserved" in story["errorDetail"], story
        runs.BUSY_WAITS = waits

        # What the user writes while the others are being written stays, the others are fitted to it
        go = threading.Event()
        answers = told(*scripts, join=fitted)

        def last_waits(body):
            if "Write scene 3" in content_of(body):
                go.wait(10)
            return answers[0](body)

        conversation = await begin(*[last_waits] * 5)
        for _ in range(300):
            story = await browser.story(conversation)
            if statuses(story) == ["written", "written", "writing"]:
                break
            await asyncio.sleep(0.02)
        assert statuses(story) == ["written", "written", "writing"], story
        assert story["step"] == "write", story
        mine = "\n".join(turns("Mine"))
        await browser.change(conversation, story["scenes"][1], script=mine)
        go.set()
        story = await browser.settled(conversation)
        assert [scene["script"].splitlines() for scene in story["scenes"]] == [
            [*a[:-1], a[-1] + " Fitted."],
            mine.splitlines(),
            [c[0] + " Fitted.", *c[1:]],
        ], story

        # Stopped before that: it is what is still to do, also before the voices
        first, second, third = story["scenes"]
        base.db.update_story_scene(conversation, second["id"], seam="both")
        story = await browser.story(conversation)
        assert story["unjoined"] == 1 and not story["running"], story
        base.model.requests.clear()
        base.speech.requests.clear()
        rewrites(*told("", join=fitted))
        story = await browser.voiced(conversation)
        assert statuses(story) == ["voiced"] * 3 and story["unjoined"] == 0, story
        assert "Fitted. Fitted." in str(base.speech.requests), base.speech.requests

        # One scene alone knows what is around it, and nothing has to be joined
        base.model.requests.clear()
        rewrites("\n".join(turns("New")))
        await browser.change(conversation, second, rewrite="Another one")
        story = await browser.settled(conversation)
        assert statuses(story) == ["voiced", "written", "voiced"], story
        assert len(base.model.requests) == 1 and story["unjoined"] == 0, story
        around = "\n".join(c[1:4])
        assert f"It begins with:\n{c[0]} Fitted.\n{around}\n" in asked(0), asked(0)
        assert "It ended with:\n" + a[5] in asked(0), asked(0)
        assert runs.current(conversation) is None


async def test_goes_on():
    """A scene that goes straight on has no introduction, no pause before it, and the same tone."""
    from backend.services.story import voices

    cut = (
        "Title: T\nPlayer: Alex\n1.1 | 1.1 | A | Here | new | One.\n"
        "2.1 | 2.2 | B | Here | goes on | Two.\n3.1 | 4.1 | C | Home | new | Three."
    )
    async with Browser(ADMIN) as browser:
        conversation, _ = await browser.chat()
        scripts = [lines(3, word) for word in "ABC"]
        base.model.requests.clear()
        rewrites(cut, NOTES, *told(*scripts))
        await browser.story(conversation, "POST", json={"modelId": writer()})
        story = await browser.settled(conversation)
        assert [s["goesOn"] for s in story["scenes"]] == [False, True, False], story
        assert story["scenes"][1]["happens"] == "Two.", story

        def request(start: str) -> str:
            found = [
                content_of(r).split("\n=====\n")[-1].strip()
                for r in base.model.requests
            ]
            return next(r for r in found if r.startswith(start))

        one, two, three = (request(f"Write scene {n}") for n in (1, 2, 3))
        assert "the first scene of the story" in one and "don't round it off" in one, (
            one
        )
        assert "so it has no introduction" in two and "last strong moment" in two, two
        assert "Something was skipped since" in three, three
        assert "without a pause" in request("Join scene 1"), request("Join scene 1")
        assert "hears a short pause" in request("Join scene 2"), request("Join scene 2")

        # The second scene is spoken after the first, with it as the reference, and nothing between
        base.speech.requests.clear()
        story = await browser.voiced(conversation)
        first, second, third = story["scenes"]
        said = {}
        for number, (_, body, _) in enumerate(base.speech.requests, 1):
            word = body["inputs"][0]["text"][0]
            said[word] = (number, body.get("previous_request_ids"))
        assert said["B"][1] == [f"r{said['A'][0]}"], said
        assert said["A"][1] is None and said["C"][1] is None, said
        sizes = []
        for scene in story["scenes"]:
            path = f"/api/story/{conversation}/scene/{scene['id']}/audio"
            sizes.append(len((await browser.call("GET", path)).content))
        assert abs(sizes[1] - sizes[0] - voices.PAUSE * 16000) < 3000, sizes
        assert first["duration"] == round(second["duration"] - voices.PAUSE, 1), story

        # The builder makes one that begins anew go on: only where they meet is written again
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        scenes = [
            {"first": a, "last": b, "title": t, "place": "Here", "happens": "-", **more}
            for a, b, t, more in (
                ("1.1", "1.1", "A", {}),
                ("2.1", "2.2", "B", {}),
                ("3.1", "4.1", "C", {"goesOn": True}),
            )
        ]
        base.model.requests.clear()
        rewrites(calls("story_change", {"scenes": scenes}), *told(""), "Done.")
        await browser.call(
            "POST",
            "/api/message/send",
            json={
                "conversationId": builder,
                "roleName": "user",
                "type": "text",
                "content": "Go",
            },
        )
        response = await browser.call(
            "POST",
            "/api/message/stream-generate",
            json={"conversationId": builder, "modelId": writer()},
        )
        assert "were fitted to each other" in response.text, response.text
        assert len(base.model.requests) == 3 and "Join scene 2 and scene 3" in asked(1)
        after = await browser.settled(conversation)
        assert [s["goesOn"] for s in after["scenes"]] == [False, True, True], after
        assert statuses(after) == ["voiced"] * 3 and after["unjoined"] == 0, after
        # Without the pause it is another audio
        assert after["scenes"][1]["audio"] != second["audio"], after
        assert after["scenes"][0]["audio"] == first["audio"], after
        assert after["scenes"][2]["script"] == third["script"], after


async def test_model_refuses():
    """A refusal is shown at its scene, the others are written; it can be tried again."""
    no = "I'm sorry, but I can't write this."
    async with Browser(ADMIN) as browser:
        conversation, _ = await browser.chat()
        rewrites(CUT, NOTES, *told(no, TWO)[:2])
        await browser.story(
            conversation, "POST", json={"modelId": writer(), "voices": True}
        )
        story = await browser.settled(conversation)
        first, second = story["scenes"]
        assert first["error"] == "refused" and first["errorDetail"] == no, first
        assert first["script"] is None and second["script"] == TWO, story
        # Voices without a look only if there is nothing to look at
        assert second["status"] == "written" and not base.speech.requests, second
        assert story["error"] is None, story

        # The first one now knows what it leads over to, so there is nothing to join
        base.model.requests.clear()
        rewrites(ONE)
        await browser.story(conversation, "POST", "/run", json={})
        story = await browser.settled(conversation)
        assert statuses(story) == ["written"] * 2 and not story["scenes"][0]["error"]
        assert f"It begins with:\n{TWO}" in asked(0) and story["unjoined"] == 0, story
        assert len(base.model.requests) == 1, base.model.requests

        # Not even the cut: the story says so and begins again when asked
        other, _ = await browser.chat()
        rewrites(no)
        await browser.story(other, "POST", json={"modelId": writer()})
        story = await browser.settled(other)
        assert story["error"] == "refused" and story["errorDetail"] == no, story
        rewrites(CUT, "I won't.", NOTES, *told(ONE, TWO))
        await browser.story(other, "POST", "/run", json={})
        story = await browser.settled(other)
        assert story["error"] == "refused" and len(story["scenes"]) == 2, story
        await browser.story(other, "POST", "/run", json={})
        assert statuses(await browser.settled(other)) == ["written"] * 2

        # The model's server is down
        from backend.llm.tests.fake_openai_server import HTTPError

        broken, _ = await browser.chat()
        rewrites(*[lambda body: HTTPError(400, {"error": {"message": "broken"}})] * 3)
        await browser.story(broken, "POST", json={"modelId": writer()})
        story = await browser.settled(broken)
        assert story["error"] == "failed" and "broken" in story["errorDetail"], story

        # A chat that doesn't fit the model
        base.model.reset()
        long, _ = await browser.chat()
        answer(long, "Word. " * 20000)
        await browser.story(long, "POST", json={"modelId": writer("Small")})
        story = await browser.settled(long)
        assert story["error"] == "too_long" and not base.model.requests, story


REFUSED = (
    400,
    {"status": "content_refused", "message": "This text violates our terms"},
)


async def test_voices_refuse():
    """A refused part isn't sent again until it says something else, or is left out."""
    script = lines(9)
    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        story = await browser.change(conversation, story["scenes"][0], script=script)
        base.speech.failures.append(REFUSED)
        scenes = [story["scenes"][0]["id"]]
        story = await browser.voiced(conversation, scenes=scenes)
        first = story["scenes"][0]
        assert parts(first) == ["refused", "ready", "ready"], (
            first,
            base.speech.requests,
        )
        assert first["status"] == "written" and story["error"] is None, story
        assert first["lines"][0]["start"] is None and first["lines"][3]["start"] == 0
        assert len(base.speech.requests) == 3
        story = await browser.voiced(conversation, scenes=scenes)
        assert len(base.speech.requests) == 3, "sent again"

        key = first["parts"][0]["key"]
        story = await browser.change(conversation, first, leaveOut=key)
        assert statuses(story)[0] == "voiced" and story["scenes"][0]["duration"] > 3
        story = await browser.change(conversation, first, takeBack=key)
        assert parts(story["scenes"][0])[0] == "refused"
        # Reworded, only that part is sent
        story = await browser.change(
            conversation, first, script=script.replace("Line 0", "Dear reader")
        )
        assert parts(story["scenes"][0]) == ["none", "ready", "ready"], story
        story = await browser.voiced(conversation, scenes=scenes)
        assert statuses(story)[0] == "voiced" and len(base.speech.requests) == 4
        assert spoken(3)[0].startswith("Dear reader"), spoken(3)

        # Many refusals: it stops, to protect the account
        many = lines(23, "Other")
        story = await browser.change(conversation, first, script=many)
        assert len(story["scenes"][0]["parts"]) == 6
        base.speech.requests.clear()
        base.speech.failures.extend([REFUSED] * 6)
        story = await browser.voiced(conversation, scenes=scenes)
        assert story["error"] == "refused_often", story
        assert parts(story["scenes"][0]) == ["refused"] * 3 + ["none"] * 3, story
        assert len(base.speech.requests) == 3

        # No credits: it stops at once, and goes on later
        base.speech.failures.clear()
        base.speech.failures.append(
            (401, {"status": "quota_exceeded", "message": "No"})
        )
        story = await browser.voiced(conversation, scenes=scenes)
        assert story["error"] == "quota", story
        assert parts(story["scenes"][0]) == ["refused"] * 3 + ["failed", "none", "none"]
        story = await browser.voiced(conversation, scenes=scenes)
        assert parts(story["scenes"][0]) == ["refused"] * 3 + ["ready"] * 3, story


async def test_new_messages():
    """The chat goes on: the last scene gets longer, a new one follows, the others stay."""
    async with Browser(ADMIN) as browser:
        conversation, ids, _ = await browser.written()
        story = await browser.voiced(conversation)
        first, second = story["scenes"]
        assert story["newMessages"] == 0
        question(conversation, "*I light it.*")
        answer(conversation, "**Mara:** Better.\n\n*The next morning they sail.*")
        story = await browser.story(conversation)
        assert story["newMessages"] == 2 and statuses(story) == ["voiced"] * 2, story

        more = NOTES + "\nArc: they leave."
        two, three = TWO + "\nMara: Better.", "Narrator: The next morning, at sea."
        rewrites(
            "2.2 | 6.1 | The Lamp | The top room | The lamp burns again.\n"
            "6.2 | 6.2 | At Sea | A boat, morning | They leave.",
            more,
            *told(two, three, first=2),
        )
        base.model.requests.clear()
        base.speech.requests.clear()
        await browser.story(conversation, "POST", "/run", json={"what": "new_messages"})
        story = await browser.settled(conversation)
        assert statuses(story) == ["voiced", "written", "written"], story
        assert story["notes"] == more and story["newMessages"] == 0, story
        assert [s["title"] for s in story["scenes"]] == [
            "On the Stairs",
            "The Lamp",
            "At Sea",
        ]
        assert story["scenes"][1]["id"] == second["id"], story
        assert (
            story["scenes"][1]["lastMessage"] == 6
            and story["scenes"][2]["script"] == three
        )
        assert "New are the paragraphs from [5.1] on" in asked(0), asked(0)
        assert not base.speech.requests

        # Nothing that belongs to the story: nothing changes, and it isn't asked for again
        question(conversation, "(Thanks, that was fun!)")
        rewrites("none")
        await browser.story(conversation, "POST", "/run", json={"what": "new_messages"})
        story = await browser.settled(conversation)
        assert len(story["scenes"]) == 3 and story["newMessages"] == 0, story
        assert story["leftOut"] == "7" and story["error"] is None, story


@asynccontextmanager
async def may_spend(credits: int):
    """What a builder may spend without asking."""
    from backend import config

    before = config.STORY_CREDITS_WITHOUT_ASKING
    config.STORY_CREDITS_WITHOUT_ASKING = credits
    try:
        yield
    finally:
        config.STORY_CREDITS_WITHOUT_ASKING = before


def calls(name: str, arguments: dict):
    """The model calls a tool."""
    from backend.llm.tests.fake_openai_server import chunk, tool_call_delta, usage_chunk

    return lambda body: iter(
        [
            chunk(
                tool_calls=[
                    tool_call_delta(
                        0, id="c1", name=name, arguments=json.dumps(arguments)
                    )
                ]
            ),
            chunk(finish_reason="tool_calls"),
            usage_chunk(5, 5),
        ]
    )


def asker(browser: Browser, builder: str):
    """How the builder is asked: ask(text, *the model's turns)."""

    async def ask(text: str, *script, **request) -> tuple[list[str], str]:
        """The tools' results and the answer."""
        base.model.requests.clear()
        base.speech.requests.clear()
        rewrites(*script, "Done.")
        if text:
            await said(browser, builder, text)
        response = await browser.call(
            "POST",
            "/api/message/stream-generate",
            json={"conversationId": builder, "modelId": writer(), **request},
        )
        assert response.status_code == 200 and "event: done" in response.text, (
            response.text
        )
        last = base.model.requests[-1]["messages"]
        return [m["content"] for m in last if m["role"] == "tool"], response.text

    return ask


async def said(browser: Browser, builder: str, text: str, **more) -> None:
    response = await browser.call(
        "POST",
        "/api/message/send",
        json={
            "conversationId": builder,
            "roleName": "user",
            "type": "text",
            "content": text,
            **more,
        },
    )
    assert response.status_code in (200, 201), response.text


async def test_builder():
    """The chat with the builder: its own prompt and tools, which change the same story."""
    async with Browser(ADMIN) as browser:
        conversation, ids, story = await browser.written()
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        again = await browser.story(conversation, "POST", "/builder")
        assert again["conversationId"] == builder != conversation
        listed = (await browser.call("GET", "/api/conversations")).text
        assert conversation in listed and builder not in listed, listed

        ask = asker(browser, builder)

        results, _ = await ask("What is there?", calls("story_read", {}))
        assert "Title: The Lamp" in results[-1] and NOTES in results[-1], results
        assert (
            "1. On the Stairs (Lighthouse, night), messages 1 to 2: written, no voices yet"
            in results[-1]
        ), results
        request = base.model.requests[0]
        prompt = request["messages"][0]["content"]
        assert "You are the builder of a story" in prompt and "[2.2] *Later" in prompt
        assert "Tell stories" not in prompt and "{{" not in prompt, prompt[-300:]
        assert {t["function"]["name"] for t in request["tools"]} == {
            "story_read",
            "story_write",
            "story_edit",
            "story_change",
            "story_voice",
            "story_cast",
        }, request["tools"]

        results, _ = await ask("Read the first", calls("story_read", {"scenes": [1]}))
        assert "2| Mara: [dry] Ninety steps." in results[-1], results

        edits = [{"old": "[dry] Ninety", "new": "[amused] Ninety"}]
        results, _ = await ask(
            "Amused", calls("story_edit", {"scene": 1, "edits": edits})
        )
        assert results[-1].startswith("Changed."), results
        story = await browser.story(conversation)
        assert "[amused] Ninety steps" in story["scenes"][0]["script"], story
        # Once more: the text isn't there any more
        results, _ = await ask(
            "Again", calls("story_edit", {"scene": 1, "edits": edits})
        )
        assert "there 0 times" in results[-1] and "Nothing was changed" in results[-1]

        # The writer is asked in between
        results, _ = await ask(
            "Shorter",
            calls("story_write", {"scenes": [2], "instruction": "Half as long"}),
            TWO + "\nNarrator: The end.",
        )
        assert "2. The Lamp" in results[-1] and "written, no voices yet" in results[-1]
        assert "with this change: Half as long" in asked(1), asked(1)[-900:]
        story = await browser.story(conversation)
        assert story["scenes"][1]["script"].endswith("The end."), story

        # Voices, one part refused, reworded and spoken again
        base.speech.failures.append(REFUSED)
        results, _ = await ask("Speak it", calls("story_voice", {"scenes": [1]}))
        assert "The voice service refused lines 1 to 3" in results[-1], results
        results, _ = await ask("Show", calls("story_read", {"scenes": [1]}))
        assert "1 (refused)| Narrator:" in results[-1], results
        edits = [{"old": "Only ninety?", "new": "Just ninety?"}]
        results, _ = await ask(
            "Fix it",
            calls("story_edit", {"scene": 1, "edits": edits}),
            calls("story_voice", {"scenes": [1]}),
        )
        assert "written, with its voices, 0:02" in results[-1], results

        # A list without the second scene, forgotten or with a bound copied wrongly: nothing changes
        before, had = await browser.story(conversation), files(conversation)
        scenes = [
            {
                "first": "1.1",
                "last": last,
                "title": "One Night",
                "place": "Lighthouse",
                "happens": "All",
            }
            for last in ("2.1", "4.1")
        ]
        for wrong, named in (
            ({"scenes": scenes[:1]}, "voices: 2. The Lamp."),
            ({"scenes": scenes[1:]}, "voices: 1. On the Stairs, 2. The Lamp."),
            ({"scenes": scenes[1:], "remove": [1]}, "voices: 2. The Lamp."),
            ({"scenes": scenes[:1], "remove": [1, 2]}, "bounds: 1. On the Stairs."),
            ({"scenes": scenes[1:], "remove": [3]}, "There is no scene 3"),
        ):
            results, _ = await ask(
                "Change it", calls("story_change", {**wrong, "title": "Lost"})
            )
            assert named in results[-1], (wrong, results)
            assert await browser.story(conversation) == before, wrong
        assert files(conversation) == had and had, had

        # Both scenes as one: the last bounds are new, so it is written
        scenes = scenes[1:]
        merge = {"scenes": scenes, "remove": [1, 2], "title": "Night"}
        results, _ = await ask(
            "Merge them", calls("story_change", merge), ONE + "\n" + TWO
        )
        assert "The story has 1 scenes now." in results[-1], results
        assert "voices: 1. On the Stairs, 2. The Lamp." in results[-1], results
        story = await browser.story(conversation)
        assert story["title"] == "Night" and len(story["scenes"]) == 1, story
        assert story["scenes"][0]["script"] == ONE + "\n" + TWO, story
        assert files(conversation) == had, files(conversation)  # To go back to
        # The same bounds again keep the text
        scenes[0]["title"] = "A Night"
        results, _ = await ask("Rename it", calls("story_change", {"scenes": scenes}))
        story = await browser.story(conversation)
        assert story["scenes"][0]["title"] == "A Night", story
        assert story["scenes"][0]["script"] == ONE + "\n" + TWO, story
        bad = [{**scenes[0], "first": "9.1"}]
        results, _ = await ask("Wrong", calls("story_change", {"scenes": bad}))
        assert "have to be paragraphs of the chat" in results[-1], results

        # An agent picked for it brings its tools and memory. Its prompt is only background, so that it
        # doesn't play its role here, and it saves nothing on its own
        from backend.catalog import service
        from backend.models.catalog import PersonaCreate

        agent = service.create_persona(
            PersonaCreate(
                name=f"Archivist {uuid4().hex[:8]}",
                systemPrompt="You are the archivist of the lighthouse.",
                tools=["knowledge_base"],
                public=True,
            )
        )
        response = await browser.call(
            "PATCH", f"/api/conversation/{builder}", json={"personaId": agent.id}
        )
        assert response.status_code == 200, response.text
        found = await browser.story(conversation, "POST", "/builder")
        assert found["conversationId"] == builder and found["personaId"] == agent.id
        results, _ = await ask("What is there now?", calls("story_read", {}))
        assert "Title: Night" in results[-1], results
        request = base.model.requests[0]
        prompt = request["messages"][0]["content"]
        assert prompt.startswith("You are the builder of a story"), prompt[:200]
        assert (
            "<agent>\nYou are the archivist of the lighthouse.\n</agent>" in prompt
            and f"you are not {agent.name}" in prompt
        ), prompt
        assert "only when the user asks" in prompt or "if the user asks" in prompt
        assert "In this chat you are the builder of a story" in prompt, prompt
        assert "[2.2] *Later" in prompt and "{{" not in prompt, prompt[-300:]
        assert prompt.index("## ") < prompt.index("# The story"), prompt
        tools = {t["function"]["name"] for t in request["tools"]}
        assert {"story_read", "story_voice", "kb_search", "memory_add"} <= tools, tools
        # What is said about the story isn't about the user: no memory review and no journal
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        day = timedelta(days=1)
        reviewed = base.db.get_conversations_for_memory_review(
            now + day, now - day, now
        )
        dreamed = base.db.get_memory_dream_activity(0, 2**62)
        assert builder not in {row["id"] for row in reviewed}, reviewed
        assert builder not in {row["conversation_id"] for row in dreamed}, dreamed

        # It isn't one of the user's chats: the past chats don't have it
        from backend.services import past_chats

        assert "story_of" in Path(past_chats.__file__).read_text()
        # The story goes, and the builder's chat with it
        response = await browser.call("DELETE", f"/api/story/{conversation}")
        assert response.status_code == 204, response.text
        assert await browser.story(conversation) is None
        assert base.db.get_conversation_by_id(builder) is None
        assert base.db.get_conversation_by_id(conversation) is not None


async def test_stop_in_the_chat():
    """Stop in the builder's chat: the voices the answer asked for end, those of the page go on."""
    async with Browser(ADMIN) as browser, may_spend(100_000):
        conversation, _, story = await browser.written()
        for scene in story["scenes"]:
            story = await browser.change(
                conversation, scene, script=lines(12, scene["title"])
            )
        assert [parts(scene) for scene in story["scenes"]] == [["none"] * 3] * 2, story
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]

        async def stopped_while(sent: int, scenes: list[int]) -> dict:
            """Has the builder make voices and stops it while the service speaks."""
            rewrites(calls("story_voice", {"scenes": scenes}))
            await said(browser, builder, "Speak it")
            answer = asyncio.create_task(
                browser.call(
                    "POST",
                    "/api/message/stream-generate",
                    json={"conversationId": builder, "modelId": writer()},
                )
            )
            for _ in range(300):
                if len(base.speech.requests) >= sent and all(
                    scene["voice"]
                    for scene in base.db.get_story_scenes(conversation)[: max(scenes)]
                ):
                    break
                await asyncio.sleep(0.02)
            assert len(base.speech.requests) == sent, len(base.speech.requests)
            response = await browser.call(
                "POST", "/api/message/stop", json={"conversationId": builder}
            )
            assert response.json()["stopped"], response.text
            await answer
            base.speech.hold.set()
            return await browser.settled(conversation)

        # Both scenes: what the service was speaking is kept, and nothing else is sent
        base.speech.requests.clear()
        base.speech.hold.clear()
        story = await stopped_while(2, [1, 2])
        assert len(base.speech.requests) == 2, len(base.speech.requests)
        assert [parts(s) for s in story["scenes"]] == [["ready", "none", "none"]] * 2
        assert statuses(story) == ["written"] * 2 and not story["error"], story

        # The page has the first scene made already, the builder is asked for both
        base.speech.requests.clear()
        base.speech.hold.clear()
        ids = [scene["id"] for scene in story["scenes"]]
        await browser.story(
            conversation, "POST", "/run", json={"what": "voices", "scenes": ids[:1]}
        )
        story = await stopped_while(1, [1, 2])
        assert parts(story["scenes"][0]) == ["ready"] * 3, story
        assert parts(story["scenes"][1]) == ["ready", "none", "none"], story

        # The next answer knows what the stopped ones did
        await asker(browser, builder)("Go on")
        told = base.model.requests[0]["messages"]
        results = [m["content"] for m in told if m["role"] == "tool"]
        assert len(results) == 2 and "stopped before this tool was done" in results[0]
        named = [
            m["tool_calls"][0]["function"]["name"] for m in told if "tool_calls" in m
        ]
        assert named == ["story_voice"] * 2, told


def same(story: dict, other: dict) -> bool:
    """Two states of a story are the same one for the user."""
    left_out = ("version", "changes")
    return all(story[key] == other[key] for key in story if key not in left_out)


async def test_long_work():
    """While the builder waits: how far it is, the user's next message, and the end of its patience."""
    from backend.services import answer_runs
    from backend.services.tools import story_tools

    def steps(stream: str) -> list[dict]:
        """The steps that say how far the work is."""
        events = [
            json.loads(line[6:])
            for line in stream.splitlines()
            if line.startswith("data: {")
        ]
        return [e for e in events if (e.get("metadata") or {}).get("progress")]

    async with Browser(ADMIN) as browser, may_spend(100_000):
        conversation, _, story = await browser.written()
        first = story["scenes"][0]
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)

        # One step that replaces itself says how far it is
        both = {"scenes": [1, 2], "instruction": "Shorter"}
        results, stream = await ask(
            "Write both", calls("story_write", both), *told(ONE, TWO)
        )
        shown = steps(stream)
        assert len({step["id"] for step in shown}) == 1, shown
        assert shown[0]["title"] == "Scenes written: 0 of 2", shown
        assert shown[-1]["metadata"]["progress"] == {
            "what": "Scenes written",
            "done": 2,
            "of": 2,
        } and shown[-1]["duration"], shown
        assert "goes on without you" not in results[-1], results

        async def while_it_waits(then) -> tuple[list[str], str]:
            """The voices are asked for, and this happens before one is made."""
            base.speech.hold.clear()
            answer = asyncio.create_task(
                ask("Speak it", calls("story_voice", {"scenes": [1, 2]}))
            )
            for _ in range(300):
                if base.speech.requests:
                    break
                await asyncio.sleep(0.02)
            assert base.speech.requests and not answer.done()
            await then()
            try:
                return await asyncio.wait_for(answer, 5)
            finally:
                base.speech.hold.set()

        async def writes(waits: bool = True, who: Browser = browser) -> int:
            response = await who.call(
                "POST",
                "/api/message/waits",
                json={"conversationId": builder, "waits": waits},
            )
            return response.status_code

        # The user writes something: the wait ends, the voices are made all the same
        async def twice() -> None:
            async with Browser("other@example.com") as other:
                assert await writes(who=other) == 403
            assert await writes(False) == 204
            await asyncio.sleep(0.1)
            assert answer_runs.running(builder), "nothing waits, but it went on"
            assert await writes() == 204

        results, _ = await while_it_waits(twice)
        assert "The user has just written something new" in results[-1], results
        story = await browser.settled(conversation)
        assert statuses(story) == ["voiced"] * 2, story
        # What was still made when the answer ended is its change as well
        assert await writes() == 204  # Nothing is written now: nothing happens

        # Nothing new is begun then
        def meanwhile(turn):
            def said_so(body):
                answer_runs.running(builder).message_waits = True
                return turn(body)

            return said_so

        before = await browser.story(conversation)
        for turn in (
            calls("story_write", {"scenes": [1], "instruction": "Shorter"}),
            calls("story_voice", {"again": [{"scene": 1, "line": 1, "whole": True}]}),
        ):
            results, _ = await ask("Do it", meanwhile(turn))
            assert "Not done: the user has just written" in results[-1], results
        assert await browser.story(conversation) == before
        assert not base.speech.requests

        # It doesn't wait for ever
        for scene in story["scenes"]:
            await browser.change(conversation, scene, script=lines(3, scene["title"]))
        patience, story_tools.WAIT_SECONDS = story_tools.WAIT_SECONDS, 0.2
        try:

            async def nothing() -> None:
                pass

            results, stream = await while_it_waits(nothing)
        finally:
            story_tools.WAIT_SECONDS = patience
        assert "the user sees on the page how far it is" in results[-1], results
        assert steps(stream)[-1]["title"] == "Voices made: 0 of 2", steps(stream)
        story = await browser.settled(conversation)
        assert statuses(story) == ["voiced"] * 2, story

        # What the user writes on the page meanwhile is theirs, and it is told so
        theirs = ONE.replace(ONE.splitlines()[0], "Narrator: Nobody else wrote this.")

        def edited(turn):
            def by_hand(body):
                base.db.update_story_scene(
                    conversation,
                    first["id"],
                    script=theirs,
                    change=base.db.next_story_change(),
                )
                return turn(body)

            return by_hand

        write = calls("story_write", {"scenes": [1], "instruction": "Shorter"})
        results, _ = await ask("Shorten it", calls("story_read", {}), edited(write))
        assert "while you were at it" in results[-1], results
        assert "1| Narrator: Nobody else wrote this." in results[-1], results
        assert "Nothing was written." in results[-1], results
        story = await browser.story(conversation)
        assert story["scenes"][0]["script"] == theirs, story
        # Said once, then it is up to the builder
        await browser.change(conversation, story["scenes"][0], script=ONE)
        results, _ = await ask(
            "Shorten it", calls("story_read", {}), edited(write), write, ONE
        )
        assert "Nothing was written." in results[-2], results
        assert "while you were at it" not in results[-1], results

        # A play takes more steps than other answers
        results, stream = await ask("Look", *[calls("story_read", {})] * 20)
        assert len(results) >= 20 and len(base.model.requests) == 21, len(results)


async def test_versions():
    """What an answer changed goes back at once, with its voices, and comes back again."""
    async with Browser(ADMIN) as browser:
        conversation, ids, _ = await browser.written()
        before = await browser.voiced(conversation)
        assert statuses(before) == ["voiced"] * 2 and before["changes"] == [], before
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)

        async def back(change: dict, code=200, **body) -> dict:
            """Takes it back on the page, for which nothing is asked of a model or the service."""
            base.model.requests.clear()
            base.speech.requests.clear()
            response = await browser.call(
                "POST",
                f"/api/story/{conversation}/back",
                json={"change": change["id"], **body},
            )
            assert response.status_code == code, response.text
            assert not base.model.requests and not base.speech.requests
            story = await browser.story(conversation)
            assert not story["running"], story
            return story

        async def heard(story: dict) -> None:
            for scene in story["scenes"]:
                response = await browser.call(
                    "GET", f"/api/story/{conversation}/scene/{scene['id']}/audio"
                )
                assert response.status_code == 200 and response.content, response.text

        def edit(scene: int, old: str, new: str):
            return calls(
                "story_edit", {"scene": scene, "edits": [{"old": old, "new": new}]}
            )

        # An answer without a change has nothing to take back, also one that only reads or fails
        await ask("What is there?", calls("story_read", {}), edit(1, "Nowhere", "x"))
        assert (await browser.story(conversation))["changes"] == []

        # Both scenes as one, with other notes and new voices
        merge = {
            "scenes": [
                {
                    "first": "1.1",
                    "last": "4.1",
                    "title": "One Night",
                    "place": "Lighthouse",
                    "happens": "All",
                }
            ],
            "remove": [1, 2],
            "notes": "Tone: brisk",
        }
        _, sent = await ask(
            "Merge them",
            calls("story_change", merge),
            ONE + "\n" + TWO,
            calls("story_voice", {}),
        )
        merged = await browser.story(conversation)
        assert statuses(merged) == ["voiced"] and merged["notes"] == "Tone: brisk"
        [change] = merged["changes"]
        assert f'"messageId": {change["messageId"]}' in sent, (change, sent)
        assert change["notes"] and not change["title"] and not change["takenBack"]
        assert [(s["number"], s["title"], s["how"]) for s in change["scenes"]] == [
            (1, "One Night", "new"),
            (1, "On the Stairs", "gone"),
            (2, "The Lamp", "gone"),
        ], change
        nothing = {"scenes": [], "texts": [], "whole": False, "all": False}
        assert change["since"] == nothing, change

        story = await back(change)
        assert same(story, before), (story, before)
        assert story["changes"][0]["takenBack"], story["changes"]
        await heard(story)
        story = await back(change)
        assert same(story, merged) and not story["changes"][0]["takenBack"], story
        await heard(story)
        story = await back(change)
        assert same(story, before), story

        # The builder is told with the next message, and the message stays as it was sent
        await ask("And now?")
        told = content_of(base.model.requests[0])
        assert told.startswith("<story-update>") and told.endswith("And now?"), told
        assert "- Took back: scene 1 (One Night), new; scene 1 (On the Stairs)" in told
        await ask("Fine")
        asked_now = [
            m["content"]
            for m in base.model.requests[0]["messages"]
            if m["role"] == "user"
        ]
        assert asked_now[-2:] == [told, "Fine"], asked_now

        # Two answers that change the same scene go back one after the other, without a question
        await ask("Amused", edit(1, "[dry]", "[amused]"))
        await ask("Now loud", edit(1, "[amused]", "[loud]"), edit(2, "[calm]", "[low]"))
        story = await browser.story(conversation)
        first, second = story["changes"][-2:]
        assert first["since"]["scenes"] == ["On the Stairs"], first
        assert first["since"]["all"] and not second["since"]["all"], (first, second)
        await back(first, code=409, since="keep")
        story = await back(first, code=409)
        assert "[loud]" in story["scenes"][0]["script"], story
        story = await back(second)
        assert "[amused]" in story["scenes"][0]["script"], story
        story = await back(first)
        assert same(story, before), story
        # And come again, in their order
        await back(first)
        story = await back(second)
        assert "[loud]" in story["scenes"][0]["script"], story
        assert "[low]" in story["scenes"][1]["script"], story

        # What the user wrote since stays, if they want that
        mine = "Mara: This is mine."
        await browser.change(conversation, story["scenes"][1], script=mine)
        story = await browser.story(conversation)
        assert story["changes"][-1]["since"]["scenes"] == ["The Lamp"], story["changes"]
        story = await back(second, code=409)
        assert "[loud]" in story["scenes"][0]["script"], story
        story = await back(second, since="keep")
        assert "[amused]" in story["scenes"][0]["script"], story
        assert story["scenes"][1]["script"] == mine, story
        # What stayed isn't named as taken back
        named = [s["title"] for s in story["changes"][-1]["scenes"]]
        assert named == ["On the Stairs"], story["changes"][-1]
        story = await back(second)
        assert "[loud]" in story["scenes"][0]["script"], story
        assert story["scenes"][1]["script"] == mine, story
        story = await back(second)
        story = await back(first)
        assert story["scenes"][0]["script"] == ONE, story
        assert story["scenes"][1]["script"] == mine, story
        await browser.change(conversation, story["scenes"][1], script=TWO)
        spoken_again = await browser.voiced(conversation)
        assert statuses(spoken_again) == ["voiced"] * 2, spoken_again

        # The list of scenes: what the user changed of a new scene goes only with all of it
        await ask("Merge", calls("story_change", merge), ONE + "\n" + TWO)
        story = await browser.story(conversation)
        change = story["changes"][-1]
        await browser.change(conversation, story["scenes"][0], script=mine)
        story = await browser.story(conversation)
        assert story["changes"][-1]["since"]["whole"], story["changes"][-1]
        story = await back(change, code=409, since="keep")
        assert story["scenes"][0]["script"] == mine, story
        story = await back(change, since="take")
        assert [s["script"] for s in story["scenes"]] == [ONE, TWO], story
        story = await back(change)
        assert [s["script"] for s in story["scenes"]] == [mine], story
        assert same(await back(change), spoken_again)

        # The builder itself: the list, a question, and back
        await ask("Amused", edit(1, "[dry]", "[amused]"))
        await browser.change(
            conversation,
            (await browser.story(conversation))["scenes"][0],
            script=mine,
        )
        number = (await browser.story(conversation))["changes"][-1]["id"]
        results, _ = await ask("Which?", calls("story_read", {}))
        assert f"\n{number}. scene 1 (On the Stairs)\n" in results[-1], results[-1]
        results, _ = await ask("Back", calls("story_change", {"back": number}))
        assert 'All of it was changed since then: "On the Stairs"' in results[-1], (
            results[-1]
        )
        results, _ = await ask(
            "Mine too", calls("story_change", {"back": number, "since": "take"})
        )
        assert "Taken back: scene 1 (On the Stairs)." in results[-1], results[-1]
        story = await browser.story(conversation)
        assert [s["script"] for s in story["scenes"]] == [ONE, TWO], story
        assert story["changes"][-1]["takenBack"], story["changes"][-1]
        results, _ = await ask("No", calls("story_change", {"back": 987654}))
        assert "There is no change 987654" in results[-1], results[-1]
        assert "<story-update>" not in content_of(base.model.requests[0])

        # Answered anew: the changes of the answer before belong to no answer any more
        _, sent = await ask("Once more", edit(1, "[dry]", "[amused]"))
        answered = int(re.search(r'"messageId": (\d+)', sent)[1])
        story = await browser.story(conversation)
        assert story["changes"][-1]["messageId"] == answered, story["changes"][-1]
        await back(story["changes"][-1])
        await ask("", edit(2, "[calm]", "[low]"), regenerateId=answered)
        assert "<story-update>" not in str(base.model.requests[0]["messages"][-1])
        story = await browser.story(conversation)
        old, new = story["changes"][-2:]
        assert (old["messageId"], new["messageId"]) == (None, answered), story[
            "changes"
        ]
        assert new["scenes"][0]["title"] == "The Lamp", new
        # With an instruction as well: the model isn't shown the answer whose changes are undone
        await back(new)
        await ask(
            "", edit(2, "[calm]", "[soft]"), regenerateId=answered, instruction="softer"
        )
        first = base.model.requests[0]["messages"]
        assert first[-1]["content"].endswith("say or do: softer]"), first[-1]
        assert first[-2]["role"] == "user", first[-2]
        await ask("Fine")
        assert "<story-update>" not in content_of(base.model.requests[0])

        # Only the newest are kept, with their audio
        from backend.services.story import versions

        kept, versions.KEPT = versions.KEPT, 2
        try:
            for word in ("[a]", "[b]", "[c]"):
                script = (await browser.story(conversation))["scenes"][0]["script"]
                tag = re.search(r"\[\w+\]", script)[0]
                await ask("Again", edit(1, tag, word))
        finally:
            versions.KEPT = kept
        story = await browser.story(conversation)
        assert len(story["changes"]) == 2, story["changes"]
        await back(old, code=404)
        assert (await browser.call("DELETE", f"/api/story/{conversation}")).is_success
        assert files(conversation) == []


async def test_versions_and_the_task():
    """Going back while models write or new messages are added, and after a restart."""
    async with Browser(ADMIN) as browser:
        conversation, ids, before = await browser.written()
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        begun, go = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()

        def slow(body):
            from backend.llm.tests.fake_openai_server import completion

            loop.call_soon_threadsafe(begun.set)
            go.wait(10)
            return completion(TWO.replace("matches", "a torch"))

        async def stopped_while_written() -> dict:
            begun.clear()
            go.clear()
            rewrites(
                calls("story_write", {"scenes": [2], "instruction": "A torch"}), slow
            )
            await said(browser, builder, "A torch")
            answer = asyncio.create_task(
                browser.call(
                    "POST",
                    "/api/message/stream-generate",
                    json={"conversationId": builder, "modelId": writer()},
                )
            )
            await asyncio.wait_for(begun.wait(), 10)
            story = await browser.story(conversation)
            assert story["changes"] == [], story["changes"]  # Not while it answers
            response = await browser.call(
                "POST",
                f"/api/story/{conversation}/back",
                json={"change": 1},
            )
            assert response.status_code == 409, response.text
            await browser.call(
                "POST", "/api/message/stop", json={"conversationId": builder}
            )
            await answer
            [change] = (await browser.story(conversation))["changes"]
            assert change["scenes"][0]["title"] == "The Lamp", change
            return change

        async def back(change: dict) -> dict:
            return await browser.story(
                conversation, "POST", "/back", json={"change": change["id"]}
            )

        # The writer is done after the answer: that is still the answer's change
        change = await stopped_while_written()
        go.set()
        story = await browser.settled(conversation)
        assert "torch" in story["scenes"][1]["script"], story
        assert not story["changes"][0]["since"]["scenes"], story["changes"]
        story = await back(change)
        assert same(story, before), story
        base.db.delete_story_version(change["id"])

        # Back before the writer is done: what it writes isn't taken
        change = await stopped_while_written()
        story = await back(change)
        assert statuses(story) == ["written"] * 2, story
        go.set()
        story = await browser.settled(conversation)
        assert same(story, before), story

        # The server went away in the middle of an answer: its change ends with the next look
        from backend.services.story import runs, versions

        number = versions.begin(conversation, 4711)
        scene = story["scenes"][0]
        await runs.edit_script(conversation, scene["id"], TWO, number)
        story = await browser.story(conversation)
        assert story["changes"][-1]["messageId"] == 4711, story["changes"]
        story = await back(story["changes"][-1])
        assert same(story, before), story

        # New messages: the scenes, the notes and what is new go back, and can be added again
        question(conversation, "*I light it.*")
        answer(conversation, "**Mara:** Better.\n\n*The next morning they sail.*")
        waiting = await browser.story(conversation)
        assert waiting["newMessages"] == 2, waiting
        two, three = TWO + "\nMara: Better.", "Narrator: The next morning, at sea."
        rewrites(
            "2.2 | 6.1 | The Lamp | The top room | The lamp burns again.\n"
            "6.2 | 6.2 | At Sea | A boat, morning | They leave.",
            NOTES + "\nArc: they leave.",
            *told(two, three, first=2),
        )
        await browser.story(conversation, "POST", "/run", json={"what": "new_messages"})
        added = await browser.settled(conversation)
        change = added["changes"][-1]
        assert change["messageId"] is None and change["notes"], change
        assert [(s["title"], s["how"]) for s in change["scenes"]] == [
            ("The Lamp", "changed"),
            ("At Sea", "new"),
        ], change
        assert same(await back(change), waiting)
        story = await back(change)
        assert same(story, added) and len(story["scenes"]) == 3, story


async def test_conflicts():
    """Who changes a text says which one: nobody replaces what they haven't seen."""
    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        first = story["scenes"][0]
        path = f"/api/story/{conversation}/scene/{first['id']}"
        mine = {"script": "Mara: Mine.", "base": first["scriptVersion"]}
        response = await browser.call("PATCH", path, json=mine)
        assert response.status_code == 200, response.text
        late = {"script": "Mara: Too late.", "base": first["scriptVersion"]}
        response = await browser.call("PATCH", path, json=late)
        assert response.status_code == 409, response.text
        story = await browser.story(conversation)
        assert story["scenes"][0]["script"] == "Mara: Mine.", story
        late["base"] = story["scenes"][0]["scriptVersion"]
        response = await browser.call("PATCH", path, json=late)
        assert response.status_code == 200, response.text

        for notes, base_of, code in (
            ("Tone: dry", story["notesVersion"], 200),
            ("Tone: late", story["notesVersion"], 409),
        ):
            response = await browser.call(
                "PATCH",
                f"/api/story/{conversation}",
                json={"notes": notes, "notesBase": base_of},
            )
            assert response.status_code == code, response.text
        assert (await browser.story(conversation))["notes"] == "Tone: dry"

        # While the voices are looked up, a part gets ready and another text is written
        from backend.services.story import runs, voices

        planned = voices.plan_scene
        scene = base.db.get_story_scenes(conversation)[1]

        async def meanwhile(change):
            async def plan(*args, **more):
                result = await planned(*args, **more)
                if voices.plan_scene is plan:
                    voices.plan_scene = planned
                    change()
                return result

            voices.plan_scene = plan
            try:
                return await runs.edit_script(
                    conversation, scene["id"], scene["script"] + "\nMara: Yes."
                )
            finally:
                voices.plan_scene = planned

        def other_text():
            base.db.update_story_scene(conversation, scene["id"], script="Mara: No.")

        def ready():
            made = [{**scene["parts"][0], "status": "ready", "duration": 1.0}]
            base.db.update_story_scene(conversation, scene["id"], parts=made)
            voices.audio_path(conversation, made[0]["key"]).write_bytes(b"x")

        assert not await meanwhile(other_text)
        assert (await browser.story(conversation))["scenes"][1]["script"] == "Mara: No."
        base.db.update_story_scene(conversation, scene["id"], script=scene["script"])
        assert await meanwhile(ready)
        story = await browser.story(conversation)
        assert parts(story["scenes"][1]) == ["ready", "none"], story["scenes"][1]


async def test_refused_for_good():
    """A text the service refused isn't sent again, also when it was changed and comes back."""
    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        first, second = story["scenes"]
        base.speech.failures.append(REFUSED)
        story = await browser.voiced(conversation, scenes=[first["id"]])
        assert parts(story["scenes"][0]) == ["refused"], story
        await browser.change(conversation, first, script="Mara: Something else.")
        await browser.change(conversation, first, script="Mara: And another.")
        base.speech.requests.clear()
        # In its scene again, with another line, and in another scene
        story = await browser.change(
            conversation, first, script=ONE + "\nMara: And one more."
        )
        assert parts(story["scenes"][0]) == ["refused", "none"], story["scenes"][0]
        story = await browser.change(
            conversation, second, script="Mara: Before.\n" + ONE
        )
        assert parts(story["scenes"][1]) == ["none", "refused"], story["scenes"][1]
        story = await browser.voiced(conversation)
        assert [parts(s) for s in story["scenes"]] == [
            ["refused", "ready"],
            ["ready", "refused"],
        ], story
        assert "Only ninety?" not in str(base.speech.requests), base.speech.requests

        # A line that comes before a part while it is spoken: the text follows the audio
        script = lines(8)
        await browser.change(
            conversation, first, script="\n".join(script.split("\n")[:4])
        )
        await browser.voiced(conversation, scenes=[first["id"]])
        story = await browser.change(conversation, first, script=script)
        assert parts(story["scenes"][0]) == ["ready", "none"], story["scenes"][0]
        base.speech.requests.clear()
        base.speech.hold.clear()
        await browser.story(
            conversation,
            "POST",
            "/run",
            json={"what": "voices", "scenes": [first["id"]]},
        )
        for _ in range(200):
            if base.speech.requests:
                break
            await asyncio.sleep(0.02)
        await browser.change(conversation, first, script="Narrator: New.\n" + script)
        base.speech.hold.set()
        story = await browser.settled(conversation)
        scene = story["scenes"][0]
        assert parts(scene) == ["none", "ready", "ready"], scene["parts"]
        starts = [line["start"] is not None for line in scene["lines"]]
        assert starts == [False] + [True] * 8, starts
        starts = [line["start"] for line in scene["lines"][1:]]
        assert starts == sorted(starts) and len(set(starts)) == 8, starts


TALK = "\n".join(
    [
        "Narrator: The lighthouse, at night.",
        "Mara: [dry] Ninety steps.",
        "Alex: Only ninety?",
        "Mara: Count them yourself.",
        "Narrator: They climb.",
    ]
)
SAID = [line.split(": ", 1)[1] for line in TALK.splitlines()]


async def hear(browser: Browser, conversation: str, scene: dict) -> list[tuple]:
    """What is said in a scene's audio as the page plays it, and with which takes."""
    response = await browser.call(
        "GET", f"/api/story/{conversation}/scene/{scene['id']}/audio"
    )
    assert response.status_code == 200, response.text
    heard = base.speech.heard(response.content)
    # Every line begins where the page says it does: after the one before and before its first sound
    starts = [line["start"] for line in scene["lines"]]
    if len(heard) == len(starts) and None not in starts:
        for number, (start, (*_, begins, _)) in enumerate(zip(starts, heard)):
            before = heard[number - 1][4] if number else 0
            assert before - 0.06 <= start <= begins + 0.06, (number, starts, heard)
    return heard


async def test_takes():
    """One line is spoken again and takes its place in the audio, and every take can be picked."""
    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        scene = story["scenes"][0]["id"]

        async def now() -> dict:
            story = await browser.settled(conversation)
            return next(s for s in story["scenes"] if s["id"] == scene)

        async def again(line: int, **more):
            base.speech.requests.clear()
            return await browser.call(
                "POST",
                f"/api/story/{conversation}/scene/{scene}/again",
                json={
                    "line": line,
                    "base": (await now())["scriptVersion"],
                    **more,
                },
            )

        def takes(heard: list[tuple]) -> list[tuple[str, int]]:
            return [(text, take) for text, _, take, _, _ in heard]

        first = [(text, 1) for text in SAID]
        base.speech.acts = True
        await browser.change(conversation, {"id": scene}, script=TALK)
        assert (await again(1)).json()["detail"] == "no_voice"
        await browser.voiced(conversation, scenes=[scene])
        before = await now()
        assert len(base.speech.requests) == 1 and parts(before) == ["ready"], before
        assert before["parts"][0]["cuttable"], before
        heard = await hear(browser, conversation, before)
        assert takes(heard) == first, heard

        # Only the line is sent, and it says what is around it
        response = await again(1)
        assert response.status_code == 200, response.text
        asked = next(s for s in response.json()["scenes"] if s["id"] == scene)
        assert asked["status"] == "voiced" and asked["audio"], asked
        assert [p["again"] for p in asked["parts"]] == [False, True, False], asked
        after = await now()
        assert len(base.speech.requests) == 1 and spoken(0) == [SAID[1]]
        body = base.speech.requests[0][1]
        assert body["previous_request_ids"] and body["next_request_ids"], body
        assert parts(after) == ["ready"] * 3 and after["audio"] != before["audio"]
        changed = await hear(browser, conversation, after)
        assert takes(changed) == [first[0], (SAID[1], 2), *first[2:]], changed
        # The pauses around it are as long as they were
        for one, other in zip(heard, changed):
            assert abs(one[3] - other[3]) < 0.04, (heard, changed)
        assert abs(before["duration"] - after["duration"]) < 0.11, (before, after)
        line = after["parts"][1]
        assert [t["key"] for t in line["takes"]].index(line["key"]) == 1, line

        # The one before again, at no cost, and one that isn't there
        base.speech.requests.clear()
        pick = {"part": line["key"], "take": line["takes"][0]["key"]}
        await browser.change(conversation, {"id": scene}, take=pick)
        assert takes(await hear(browser, conversation, await now())) == first
        response = await browser.call(
            "PATCH", f"/api/story/{conversation}/scene/{scene}", json={"take": pick}
        )
        assert response.status_code == 409, response.text
        assert not base.speech.requests
        assert (await again(1)).status_code == 200
        assert len((await now())["parts"][1]["takes"]) == 3

        # An edit costs only the line it changes, and Undo nothing
        base.speech.requests.clear()
        other = TALK.replace(SAID[3], "Count them.")
        await browser.change(conversation, {"id": scene}, script=other)
        edited = await now()
        assert parts(edited).count("none") == 1, edited
        await browser.voiced(conversation, scenes=[scene])
        assert [spoken(n) for n in range(len(base.speech.requests))] == [
            ["Count them."]
        ]
        third = [first[0], (SAID[1], 3), first[2]]
        said = takes(await hear(browser, conversation, await now()))
        assert said == [*third, ("Count them.", 1), first[4]], said
        await browser.change(conversation, {"id": scene}, undo=True)
        assert set(parts(await now())) == {"ready"}
        assert takes(await hear(browser, conversation, await now())) == [
            *third,
            *first[3:],
        ]
        assert len(base.speech.requests) == 1

        # Stop: what plays stays, nothing is made later. A second request for the same line is one
        base.speech.hold.clear()
        await again(2)
        await browser.story(conversation, "POST", "/stop")
        base.speech.hold.set()
        stopped = await now()
        assert not any(p["again"] for p in stopped["parts"]), stopped
        said = takes(await hear(browser, conversation, stopped))
        assert said == [*third, *first[3:]], said
        base.speech.requests.clear()
        await browser.voiced(conversation, scenes=[scene])
        assert not base.speech.requests

        # Every file is one that can be picked
        known = {t["key"] for p in stopped["parts"] for t in p["takes"]}
        known |= {
            p["key"]
            for row in base.db.get_story_scenes(conversation)
            for p in (row["earlier"] or {}).get("parts") or []
        }
        names = {name.split("_")[-1].split(".")[0] for name in files(conversation)}
        assert {t["key"] for p in (await now())["parts"] for t in p["takes"]} <= names
        rows = base.db.get_story_takes(conversation)
        assert names == {row["key"] for row in rows}, (names, rows)

        # One line edited by itself, and spoken at once
        async def line_edit(line: int, text: str, code=200, base=None, speak=True):
            base = base or (await now())["scriptVersion"]
            response = await browser.call(
                "PATCH",
                f"/api/story/{conversation}/scene/{scene}",
                json={
                    "edit": {"line": line, "text": text, "speak": speak},
                    "base": base,
                },
            )
            assert response.status_code == code, response.text
            return await now()

        base_speech = len(base.speech.requests)
        before = await now()
        edited = await line_edit(3, " [dry] Count\nthem now. ")
        assert edited["script"] == TALK.replace(SAID[3], "[dry] Count them now.")
        assert set(parts(edited)) == {"ready"}, edited
        assert len(base.speech.requests) == base_speech + 1
        assert spoken(-1) == ["[dry] Count them now."]
        edited = await line_edit(3, "Count.", speak=False)
        assert parts(edited).count("none") == 1, edited
        assert len(base.speech.requests) == base_speech + 1
        await line_edit(3, "Late", 409, base=before["scriptVersion"])
        await line_edit(3, "  ", 400)
        await line_edit(9, "No such line", 400)
        assert (await now())["script"] == edited["script"]


async def test_takes_that_fail():
    """What can't be cut, is refused, fails, or speaks with another voice by now."""
    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        scene = story["scenes"][0]["id"]
        base.speech.acts = True
        base.speech.pauses[SAID[3]] = 0  # Right after the line before
        await browser.change(conversation, {"id": scene}, script=TALK)
        await browser.voiced(conversation, scenes=[scene])

        async def now() -> dict:
            story = await browser.settled(conversation)
            return next(s for s in story["scenes"] if s["id"] == scene)

        async def again(line: int, **more):
            base.speech.requests.clear()
            body = {"line": line, "base": (await now())["scriptVersion"], **more}
            return await browser.call(
                "POST", f"/api/story/{conversation}/scene/{scene}/again", json=body
            )

        # Two lines run into each other: neither is cut out, and nothing is sent unasked
        before = await now()
        for line in (2, 3):
            response = await again(line)
            assert response.status_code == 409, response.text
            assert response.json()["detail"] == "whole", response.text
        assert (await now())["parts"] == before["parts"] and not base.speech.requests
        assert len(files(conversation)) == 1
        response = await again(3, whole=True)
        assert response.status_code == 200, response.text
        after = await now()
        assert spoken(0) == SAID and len(after["parts"][0]["takes"]) == 2, after
        heard = await hear(browser, conversation, after)
        assert [take for *_, take, _, _ in heard] == [2] * 5, heard
        stale = await again(1, base="another")
        assert stale.json()["detail"] == "changed", stale.text

        # Refused: the take before plays on, and the text is never sent again, in no way
        base.speech.failures.append(
            (400, {"status": "content_refused", "message": "no"})
        )
        refused = base.speech.failures[0]
        assert (await again(1)).status_code == 200
        after = await now()
        assert parts(after) == ["ready"] * 3 and after["status"] == "voiced", after
        assert after["parts"][1]["error"] == "refused", after["parts"]
        assert len(base.speech.requests) == 1 and refused not in base.speech.failures
        assert (await again(1)).json()["detail"] == "refused"
        other = TALK.replace(SAID[1], "Many steps.")
        await browser.change(conversation, {"id": scene}, script=other)
        await browser.change(conversation, {"id": scene}, script=TALK)
        await browser.voiced(conversation, scenes=[scene])
        assert not base.speech.requests and set(parts(await now())) == {"ready"}

        # With another voice it is another text. The other lines keep the voice they had
        row = base.db.get_conversation_by_id(conversation)
        speech = {**CAST, "cast": [{**CAST["cast"][0], "voice": "v-iris"}]}
        revoice(row["persona_id"], speech)
        try:
            response = await again(1)
            assert response.status_code == 200, response.text
            after = await now()
            assert [i["voice_id"] for i in base.speech.requests[0][1]["inputs"]] == [
                "v-iris"
            ]
            voices = [
                voice for _, voice, *_ in await hear(browser, conversation, after)
            ]
            assert voices == ["v-narrator", "v-iris", "v-alex", "v-mara", "v-narrator"]
            assert after["parts"][1]["error"] is None, after["parts"]
        finally:
            revoice(row["persona_id"], CAST)

        # Another failure keeps the take as well, and may be tried again
        base.speech.failures.append((422, {"message": "odd"}))
        assert (await again(4)).status_code in (200, 409)


async def test_what_is_odd():
    """Silences and lines far too long for their words are found without a model."""
    from backend.services.story.voices import odd_brackets

    assert odd_brackets("(whispering) Come in.") and odd_brackets("[laughs Come in.")
    assert odd_brackets(f"[{'very ' * 20}slowly] Come in.")
    assert not odd_brackets("[whispering] Come in.")
    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        scene = story["scenes"][0]["id"]
        base.speech.acts = True
        base.speech.pauses[SAID[2]] = 3.5
        base.speech.long[SAID[4]] = 9
        await browser.change(conversation, {"id": scene}, script=TALK)
        await browser.voiced(conversation, scenes=[scene])
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        results, _ = await asker(browser, builder)(
            "How is it?", calls("story_read", {"scenes": [1]})
        )
        assert "Line 3: a silence of 3.5 seconds." in results[0], results
        assert re.search(r"Line 5: takes 9\.\d seconds", results[0]), results
        assert results[0].count("Line ") == 2, results


def listened(body: dict) -> list[list[tuple[str, int]]]:
    """What is said in the recordings of a request to listen, each line with its take."""
    return [
        [
            (text, take)
            for text, _, take, begins, ends in base.speech.heard(
                base64.b64decode(part["input_audio"]["data"])
            )
            if ends - begins > 0.15  # Where a tone begins it can be taken for another
        ]
        for part in content_of(body)
        if part["type"] == "input_audio"
    ]


def hears(answer: Callable[[dict], str] | str, finish_reason="stop"):
    """The model that listens says this."""
    from backend.llm.tests.fake_openai_server import completion

    def respond(body):
        assert not body.get("stream") and "tools" not in body, body
        result = completion(answer(body) if callable(answer) else answer)
        result["choices"][0]["finish_reason"] = finish_reason
        return result

    return respond


def row(number: int, words="ok", voice="ok", mood="neutral", sound="ok") -> str:
    return f"{number} | {words} | {voice} | {mood} | {sound}"


def test_what_was_heard():
    """What a listener wrote, and whether it fits the tags."""
    from backend.services.story import listen

    rows = listen.read_rows(
        "\n".join(
            [
                "line | words | voice | mood | sound",
                row(1, mood="Dry, ?"),
                "| 2 | missing | ? | ? | ? |",
                f"**{row(3, words='?', voice='Mara.')}**",
                row(9, words="not one of the lines asked for"),
                "4 | ok | ok",
            ]
        ),
        [0, 1, 2, 3],
    )
    assert rows == {
        0: {"words": None, "voice": None, "mood": ["dry"], "sound": None},
        1: {"words": "missing", "voice": None, "mood": [], "sound": None},
        2: {"words": None, "voice": "Mara", "mood": ["neutral"], "sound": None},
    }, rows

    wishes = listen.tags_of("[low, amused] So. [Long pause] [laughs softly] Well?")
    assert wishes == ["low", "amused", "laughs softly"], wishes
    for tags, moods, fits in (
        (["dry"], ["dry"], True),
        (["dry"], ["angry"], False),
        (["laughs softly"], ["laughing"], True),
        (["amused", "teasing"], ["teasing", "happy"], True),
        # A whisper isn't there because the fear is
        (["whispering", "frightened"], ["frightened"], False),
        (["whispering", "frightened"], ["whispering"], True),
        (["sobbing"], ["crying", "sad"], True),
    ):
        assert listen.as_directed(tags, moods) is fits, (tags, moods)


def test_heard_twice():
    """Only what both hearings have is wrong."""
    from backend.services.story import listen

    def one(line: str) -> dict:
        return listen.read_rows(line, [0])[0]

    whisper = ["whispering"]
    fine, loud = one(row(1, mood="whispering")), one(row(1, mood="angry"))
    noise = one(row(1, mood="whispering", sound="noise"))
    assert listen.is_as_written(fine, whisper)
    assert not listen.is_as_written(loud, whisper)
    assert not listen.is_as_written(noise, whisper)
    assert listen.is_as_written(loud, [])  # Nothing was asked for
    assert listen.in_both(noise, fine, whisper) == fine
    assert listen.in_both(noise, noise, whisper) == noise
    assert listen.in_both(loud, fine, whisper) == fine
    assert listen.in_both(loud, loud, whisper) == loud
    missing = one(row(1, words="missing"))
    assert listen.in_both(missing, missing, whisper) == missing


async def test_listening():
    """The builder has a model listen: to the right piece, without a hint what it should hear."""
    from backend.catalog import service
    from backend.models.catalog import ModelUpdate
    from backend.services.story import listen

    def switch(name: str, on: bool) -> None:
        service.update_model(writer(name), ModelUpdate(supportsAudio=on))

    async with Browser(ADMIN) as browser, may_spend(1000):
        conversation, _, story = await browser.written()
        scene = story["scenes"][0]["id"]
        base.speech.acts = True
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)
        to_all = calls("story_listen", {"scene": 1})

        def prompt() -> tuple[str, set[str]]:
            request = base.model.requests[0]
            return (
                request["messages"][0]["content"],
                {tool["function"]["name"] for tool in request["tools"]},
            )

        # A model that hears nothing has no way to: no tool, and it knows who could
        await browser.change(conversation, {"id": scene}, script=TALK)
        await browser.voiced(conversation, scenes=[scene])
        switch("Small", True)
        await ask("Listen to it")
        said, tools = prompt()
        assert "can't hear the audio" in said and "Small" in said, said[:3000]
        assert "story_listen" not in tools and "{{" not in said, tools
        results, _ = await ask("Listen to it", to_all)
        assert "input_audio" not in str(base.model.requests), results

        # One that does gets the recording and the lines, but not how they should sound
        switch("Writer", True)
        found = [
            row(1, sound="a click"),
            row(2, mood="angry"),
            row(3, words='"nineteen" instead of "ninety"', voice="Mara"),
            row(4, words="missing", voice="?", mood="?", sound="?"),
            row(5, sound="the last word is cut off"),
        ]
        # What is wrong is heard twice, and what is only heard once is let go
        again = [row(1), *found[1:4], row(5, voice="Alex", sound="cut off")]
        results, _ = await ask(
            "Listen to it", to_all, *(hears("\n".join(rows)) for rows in (found, again))
        )
        said, tools = prompt()
        assert "can listen to the audio" in said and "story_listen" in tools, tools
        assert len(base.model.requests) == 4, base.model.requests
        request = base.model.requests[1]
        assert content_of(request) == content_of(base.model.requests[2])
        assert listened(request) == [[(text, 1) for text in SAID]], listened(request)
        text = content_of(request)[0]["text"]
        assert "2. Mara: Ninety steps." in text and "[dry]" not in text, text
        assert "lines 1 to 5" in text and "Only for context" not in text, text
        assert re.search(r"commas: angry, crying, dry, happy,", text), text
        assert results[-1].splitlines() == [
            "Line 2: directed as dry, sounds angry.",
            'Line 3: other words, "nineteen" instead of "ninety"; not in Alex\'s voice: Mara.',
            "Line 4: it isn't spoken.",
            "Line 5: the recording: the last word is cut off.",
            results[-1].splitlines()[-1],
        ], results
        assert results[-1].endswith("or a cut word: line 1."), results
        assert not base.speech.requests

        # The same audio isn't listened to twice; one that was changed is, with its lines around it
        only = calls("story_listen", {"scene": 1, "lines": [2]})
        results, _ = await ask("And line 2?", only)
        assert len(base.model.requests) == 2, base.model.requests
        assert results[-1] == "Line 2: directed as dry, sounds angry.", results
        await ask("Again", calls("story_voice", {"again": [{"scene": 1, "line": 2}]}))
        fine = "\n".join(row(n, mood="dry") for n in range(1, 6))
        results, _ = await ask("Better?", only, hears(fine))
        takes = [take for _, take in listened(base.model.requests[1])[0]]
        assert takes == [1, 2, 1, 1, 1], takes
        assert results[-1].startswith("As in the script, in words"), results
        # What was heard belongs to the take: the first one is as it was
        await ask(
            "Back", calls("story_edit", {"scene": 1, "takes": [{"line": 2, "take": 1}]})
        )
        results, _ = await ask("And now?", only)
        assert "sounds angry" in results[-1], results
        assert len(base.model.requests) == 2, base.model.requests

        # A question, and a listener that refuses: that is an answer, and it isn't asked again
        question = {"scene": 1, "lines": [3], "question": "How is line 3 spoken?"}
        results, _ = await ask(
            "Hm", calls("story_listen", question), hears("Line 3 is out of breath.")
        )
        assert results[-1] == "Lines 1 to 5: Line 3 is out of breath.", results
        assert "How is line 3 spoken?" in content_of(base.model.requests[1])[0]["text"]
        results, _ = await ask(
            "Hm", calls("story_listen", question), hears("", "content_filter")
        )
        assert "not heard, the model refused to listen" in results[-1], results
        assert len(base.model.requests) == 3, base.model.requests

        # Two takes, in both orders: a winner has to win both
        def louder(clear: str, honest=True):
            def answer(body):
                first, second = (piece[0][1] for piece in listened(body))
                assert {first, second} == {1, 2}, (first, second)
                which = 1 if first == 2 or not honest else 2
                return f"{which} | {clear} | it is louder"

            return [hears(answer)] * 2

        compare = {"line": 2, "takes": [1, 2], "quality": "louder"}
        both = calls("story_listen", {"scene": 1, "compare": compare})
        for script, says in (
            (louder("clear"), "Take 2 of line 2 is clearly louder than take 1"),
            (louder("slight"), "Take 2 of line 2 may be slightly louder than take 1"),
            (louder("clear", honest=False), "No difference between take 1 and take 2"),
            ([hears("same | clear | equal")] * 2, "No difference between"),
            ([hears("", "content_filter")] * 2, "Not compared: the model refused"),
        ):
            results, _ = await ask("Which is louder?", both, *script)
            assert results[-1].startswith(says), (says, results)
            assert len(base.model.requests) == 4, base.model.requests
        for wrong in ({**compare, "takes": [1, 3]}, {**compare, "takes": [1]}):
            results, _ = await ask(
                "Wrong", calls("story_listen", {"scene": 1, "compare": wrong})
            )
            assert "takes" in results[-1], results
            assert len(base.model.requests) == 2, base.model.requests
        results, _ = await ask("Two?", calls("story_listen", {"scene": 2}))
        assert "no voice yet" in results[-1], results

        # A long scene is heard in pieces, each with the lines beside it. One that fails leaves a gap
        for take in base.db.get_story_takes(conversation):
            base.db.set_story_take_heard(conversation, take["key"], {})
        before, listen.PIECE_SECONDS = listen.PIECE_SECONDS, 1.6
        try:
            pieces = {}

            def answer(body):
                text = content_of(body)[0]["text"]
                asked = re.search(r"of the lines (\d+)(?: to (\d+))?", text)
                first, last = int(asked[1]), int(asked[2] or asked[1])
                pieces[first, last] = [said for said, _ in listened(body)[0]]
                if first > 1:
                    return "I can't help with that."
                return "\n".join(row(n, mood="dry") for n in range(first, last + 1))

            results, _ = await ask("Listen to it", to_all, *[hears(answer)] * 3)
        finally:
            listen.PIECE_SECONDS = before
        assert pieces == {
            (1, 2): SAID[:3],
            (3, 4): SAID[1:],
            (5, 5): SAID[3:],
        }, pieces
        assert "or a cut word: lines 1, 2." in results[-1], results
        assert "refused to listen: lines 3, 4, 5." in results[-1], results


async def test_marks():
    """A marked line keeps its mark through cuts and edits, until it is another one."""
    async with Browser(ADMIN) as browser, Browser(OTHER) as other:
        conversation, _, story = await browser.written()
        first, second = story["scenes"]
        assert story["marks"] == []
        await browser.change(conversation, first, script=TALK)
        base.speech.acts = True
        story = await browser.voiced(conversation)

        async def mark(line: int, reason=None, code=200, by=browser, **more) -> list:
            scene = more.pop("of", first)
            said = f"{story['scenes'][0]['lines'][line]['speaker']}: {story['scenes'][0]['lines'][line]['text']}"
            body = {"scene": scene["id"], "line": line, "text": said, "reason": reason}
            response = await by.call(
                "POST", f"/api/story/{conversation}/mark", json={**body, **more}
            )
            assert response.status_code == code, response.text
            return response.json()["marks"] if code == 200 else []

        async def marked() -> list[tuple]:
            """The marks: number of the scene, line, reason, what changed."""
            story = await browser.settled(conversation)
            numbers = {s["id"]: s["number"] for s in story["scenes"]}
            return [
                (numbers[m["scene"]], m["line"], m["reason"], m["changed"])
                for m in story["marks"]
            ]

        async def again(line: int) -> None:
            now = (await browser.story(conversation))["scenes"][0]
            await browser.story(
                conversation,
                "POST",
                f"/scene/{first['id']}/again",
                json={"line": line, "base": now["scriptVersion"]},
            )
            await browser.settled(conversation)

        # One per line; it gets a word, and goes to another line, where it takes the place of one
        [one] = await mark(1)
        assert await mark(1, "loud", id=one["id"]) == [{**one, "reason": "loud"}]
        [_, two] = await mark(3, "tone")
        assert await mark(3, "loud", id=one["id"]) == [
            {**one, "line": 3, "reason": "loud"}
        ]
        assert two["id"] != one["id"]
        await mark(1, "quiet")
        await mark(1, "voice")
        assert await marked() == [(1, 3, "loud", None), (1, 1, "voice", None)]
        # Its words count, not only its number
        await mark(1, text="Mara: Nobody says that.", code=409)
        await mark(1, of={"id": 987654}, code=409)
        await mark(1, "shrill", code=422)
        await mark(1, by=other, code=403)
        [moved, _] = await mark(0, text=f"Mara: {SAID[3]}", id=one["id"])
        assert moved["line"] == 3, moved

        # Another line is spoken again: this one was only cut out, and is as it was heard
        await again(2)
        assert await marked() == [(1, 3, None, None), (1, 1, "voice", None)]
        await again(1)
        assert await marked() == [(1, 3, None, None), (1, 1, "voice", "take")]
        part = (await browser.story(conversation))["scenes"][0]["parts"][1]
        assert len(part["takes"]) == 2, part
        pick = {"part": part["key"], "take": part["takes"][0]["key"]}
        await browser.change(conversation, first, take=pick)
        assert (await marked())[1] == (1, 1, "voice", None)

        # Lines before it, a word of it, all of it, and back
        await browser.change(conversation, first, script=f"Narrator: Before.\n{TALK}")
        assert await marked() == [(1, 4, None, None), (1, 2, "voice", None)]
        await browser.change(
            conversation, first, script=TALK.replace(SAID[3], SAID[3] + " Now.")
        )
        assert await marked() == [(1, 3, None, "text"), (1, 1, "voice", None)]
        await browser.change(conversation, first, script="Narrator: Nothing is left.")
        assert await marked() == []
        await browser.change(conversation, first, script=TALK)
        assert await marked() == [(1, 3, None, None), (1, 1, "voice", None)]

        # The builder reads those there is something to do about
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)
        results, _ = await ask("What is there?", calls("story_read", {}))
        listed = [
            "Lines the user marked while listening:",
            f'- Scene 1, line 2, the wrong voice: "Mara: {SAID[1]}"',
            f'- Scene 1, line 4: "Mara: {SAID[3]}"',
            "",
        ]
        assert "\n".join(listed) in results[-1], results[-1]
        results, _ = await ask("Read it", calls("story_read", {"scenes": [1]}))
        assert f"\n2 (marked: the wrong voice)| Mara: {SAID[1]}" in results[-1]
        assert f"\n4 (marked: no reason said)| Mara: {SAID[3]}" in results[-1]
        again_ = {"again": [{"scene": 1, "line": 2}]}
        results, _ = await ask(
            "Again", calls("story_voice", again_), calls("story_read", {})
        )
        assert "line 2, the wrong voice" not in results[-1], results[-1]
        assert "- Scene 1, line 4:" in results[-1], results[-1]

        # They go when the user says so, or with their scene
        story = await browser.story(conversation)
        for left in (1, 1):  # The second time it is gone already
            response = await browser.call(
                "DELETE", f"/api/story/{conversation}/mark/{story['marks'][0]['id']}"
            )
            assert len(response.json()["marks"]) == left, response.text
        merge = [
            {"first": "1.1", "last": "4.1", "title": "A", "place": "", "happens": ""}
        ]
        await ask(
            "Merge",
            calls("story_change", {"scenes": merge, "remove": [1, 2]}),
            ONE + "\n" + TWO,
        )
        assert base.db.get_story_marks(conversation) == []


async def test_what_it_is_told():
    """The place a message is about, the marks, and what the user did since the last answer."""
    async with Browser(ADMIN) as browser:
        conversation, _, _ = await browser.written()
        story = await browser.voiced(conversation)
        first, second = story["scenes"]
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)

        async def told(text: str, *script, place=None) -> str:
            """What the model gets for a message: the note, if there is one, and the text."""
            await said(browser, builder, text, storyPlace=place)
            await ask("", *script)
            got = content_of(base.model.requests[0])
            assert got.endswith(text), got
            assert (text == got) != got.startswith("<story-update>\n"), got
            return got.removesuffix(text).strip()

        async def shown() -> list:
            """What the messages of the chat point at."""
            response = await browser.call(
                "GET", f"/api/conversation/{builder}/messages"
            )
            return [message["story"] for message in response.json()]

        # Nothing to tell before its first answer, and nothing when nothing happened
        await browser.change(conversation, first, script=ONE.replace("dry", "amused"))
        assert await told("Hello") == ""
        assert await told("Hello again") == ""

        # The place: heard, stopped at, asked about, a scene, and one that isn't there any more
        here = {
            "scene": second["id"],
            "line": 1,
            "text": "Mara: [startled] It went out.",
        }
        for how, words in (
            ("playing", "While writing this message, the user is listening and at"),
            ("paused", "The user listened and stopped at"),
            ("asked", "The user asks about"),
        ):
            note = await told("This one is too loud", place={**here, "how": how})
            assert note == (
                f'<story-update>\n{words} line 2 of scene 2 (The Lamp): "Mara: [startled] It went out."'
                "\n</story-update>"
            ), note
        assert (await shown())[-2:] == [
            {
                "place": {
                    "scene": second["id"],
                    "number": 2,
                    "title": "The Lamp",
                    "line": 1,
                    "text": here["text"],
                    "how": "asked",
                }
            },
            None,
        ]
        moved = {"scene": second["id"], "line": 0, "text": here["text"]}
        assert "line 2 of scene 2" in await told("And this", place=moved)
        gone = {"scene": second["id"], "line": 0, "text": "Mara: Gone."}
        note = await told("And this", place=gone)
        assert "The user asks about scene 2 (The Lamp).\n" in note, note
        assert await told("And this", place={"scene": 987654, "line": 0}) == ""
        # The notes stay with their messages
        history = [m["content"] for m in base.model.requests[0]["messages"]]
        assert sum("listened and stopped at line 2" in one for one in history) == 1

        # The marks go with the message that gives them
        await browser.story(
            conversation, "POST", "/mark", json={**here, "reason": "loud"}
        )
        assert await told("Something else") == ""
        note = await told("Go through my marks", place={"marks": True})
        assert note.split("\n")[1:-1] == [
            "The lines the user marked while listening:",
            '- Scene 2, line 2, too loud: "Mara: [startled] It went out."',
        ], note
        assert (await shown())[-2] == {"place": {"marks": 1}}

        # What the user did since, each time once
        await browser.change(conversation, first, script=ONE)
        await browser.story(
            conversation, "PATCH", json={"title": "Dark", "notes": "Tone: dark"}
        )
        await browser.story(
            conversation,
            "POST",
            f"/scene/{second['id']}/again",
            json={"line": 1, "base": second["scriptVersion"], "whole": True},
        )
        await browser.settled(conversation)
        note = await told("And now?")
        assert note.split("\n")[1:-1] == [
            "Since your last answer this became another one, by the user or the app, not by you:",
            "- Another text: scene 1 (On the Stairs; line 2)",
            "- Another take plays now: line 1, 2, 3 of scene 2 (The Lamp)",
            "- Another text: the notes",
            '- Another title: "Dark"',
        ], note
        assert await told("Good") == ""

        # What it did itself is nothing new, also what it took back
        def edit(old: str, new: str):
            return calls(
                "story_edit", {"scene": 1, "edits": [{"old": old, "new": new}]}
            )

        await told(
            "Do it",
            edit("[dry]", "[loud]"),
            calls("story_change", {"title": "Night", "notes": "Tone: calm"}),
            calls("story_voice", {}),
        )
        assert await told("Good") == ""
        change = (await browser.story(conversation))["changes"][-1]["id"]
        await told("Back", calls("story_change", {"back": change}))
        assert await told("Good") == ""
        # Taken back by the user it is said once, and not as another text too
        await browser.story(conversation, "POST", "/back", json={"change": change})
        note = await told("Hm")
        assert "- Brought back: scene 1 (On the Stairs); the title; the notes" in note
        assert "Since your last answer" not in note, note

        # What the user edits while it answers isn't its own
        done, asked_it = threading.Event(), threading.Event()

        def slowly(body):
            from backend.llm.tests.fake_openai_server import chunk, usage_chunk

            asked_it.set()
            done.wait(10)
            return iter(
                [chunk(content="Done."), chunk(finish_reason="stop"), usage_chunk(5, 5)]
            )

        await said(browser, builder, "Slow")
        rewrites(slowly)
        answering = asyncio.create_task(
            browser.call(
                "POST",
                "/api/message/stream-generate",
                json={"conversationId": builder, "modelId": writer()},
            )
        )
        await asyncio.to_thread(asked_it.wait, 10)
        await browser.change(conversation, second, script=TWO + "\nMara: Dark.")
        done.set()
        await answering
        assert "- Another text: scene 2 (The Lamp; line " in await told("And?")
        assert await told("Good") == ""

        # Another chat has no such notes, and no place
        await said(browser, conversation, "Hi", storyPlace=here)
        response = await browser.call(
            "GET", f"/api/conversation/{conversation}/messages"
        )
        assert response.json()[-1]["story"] is None, response.text


async def test_links():
    """The links of an answer are kept with what they led to when it was written."""
    from backend.services.story import marks

    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        first, second = story["scenes"]
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)

        async def links(message_id: int) -> list:
            response = await browser.call(
                "GET", f"/api/conversation/{builder}/messages"
            )
            [message] = [m for m in response.json() if m["id"] == message_id]
            return (message["story"] or {}).get("links")

        text = (
            "[Scene 1, line 2](#story:1:2) and [the end](#story:2:3), [scene 2](#story:2), "
            "[none](#story:9:1), [too far](#story:1:99), [web](https://example.org)"
        )
        await said(browser, builder, "Where?")
        rewrites(text)
        response = await browser.call(
            "POST",
            "/api/message/stream-generate",
            json={"conversationId": builder, "modelId": writer()},
        )
        answered = int(re.search(r'"messageId": (\d+)', response.text)[1])
        kept = [
            {
                "link": "1:2",
                "scene": first["id"],
                "line": 1,
                "text": "Mara: [dry] Ninety steps.",
            },
            {
                "link": "2:3",
                "scene": second["id"],
                "line": 2,
                "text": "Alex: [calm] I have matches.",
            },
            {"link": "2", "scene": second["id"]},
            {"link": "1:99", "scene": first["id"]},
        ]
        assert await links(answered) == kept, await links(answered)
        # An edit changes nothing about where it led; another version adds its own
        await browser.change(conversation, first, script=f"Narrator: Before.\n{ONE}")
        assert await links(answered) == kept
        rewrites("[Here](#story:1:3)")
        await browser.call(
            "POST",
            "/api/message/stream-generate",
            json={
                "conversationId": builder,
                "modelId": writer(),
                "regenerateId": answered,
            },
        )
        assert await links(answered) == [
            *kept,
            {
                "link": "1:3",
                "scene": first["id"],
                "line": 2,
                "text": "Mara: [dry] Ninety steps.",
            },
        ]
        # Any other answer has none
        _, sent = await ask("Nothing?")
        assert await links(int(re.search(r'"messageId": (\d+)', sent)[1])) is None
        assert marks.links_in("", story) == []


async def test_what_it_may_spend():
    """The builder makes small jobs at once; for a larger one the user is asked, once."""
    from backend.services.story import budget

    async with Browser(ADMIN) as browser, may_spend(25):
        conversation, _, story = await browser.written()
        base.speech.acts = True
        scenes = story["scenes"]
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)

        async def reply(yes: bool, number: int):
            return await browser.call(
                "POST",
                f"/api/story/{conversation}/proposal",
                json={"id": number, "yes": yes},
            )

        # All voices are too many: nothing is sent, and the user sees what it takes
        results, _ = await ask("Speak it", calls("story_voice", {}))
        assert results[0].startswith("Nothing was made yet."), results
        assert not base.speech.requests
        story = await browser.settled(conversation)
        proposal = story["proposal"]
        assert proposal["scenes"] == [1, 2] and proposal["lines"] == [], proposal
        assert proposal["credits"] == story["missing"]["credits"] > 25, story
        assert statuses(story) == ["written"] * 2, story

        # No, which the builder hears with the next message, once
        assert (await reply(False, proposal["id"] + 1)).status_code == 409
        response = await reply(False, proposal["id"])
        assert response.status_code == 200, response.text
        assert response.json()["proposal"] is None, response.text
        assert (await reply(True, proposal["id"])).status_code == 409
        results, _ = await ask("Only the first", calls("story_voice", {"scenes": [1]}))
        note = base.model.requests[0]["messages"][-1]["content"]
        assert "scene 1, scene 2) the user said no" in note, note
        assert not base.speech.requests, base.speech.requests
        proposal = (await browser.story(conversation))["proposal"]
        assert proposal["scenes"] == [1], proposal

        # Yes: made without the builder, which may spend its amount anew
        base.db.update_story(conversation, agent_spent=24)
        response = await reply(True, proposal["id"])
        assert response.status_code == 200, response.text
        story = await browser.settled(conversation)
        assert statuses(story) == ["voiced", "written"], story
        assert len(base.speech.requests) == 1 and story["proposal"] is None, story
        assert budget.left(conversation) == 25

        # A line is within it. What it took is counted, and the take before is there
        line = {"scene": 1, "line": 2}
        results, _ = await ask("Line 2 again", calls("story_voice", {"again": [line]}))
        note = base.model.requests[0]["messages"][-3]["content"]
        assert "(scene 1) the user said yes" in str(base.model.requests[0]), note
        assert "Line 2 of scene 1: spoken again. Take 2 plays now" in results[-1], (
            results
        )
        assert spoken(0) == ["[dry] Ninety steps."]
        left = budget.left(conversation)
        assert left == 25 - round(len("[dry] Ninety steps.") * 0.4), left
        results, _ = await ask(
            "The one before",
            calls("story_edit", {"scene": 1, "takes": [{"line": 2, "take": 1}]}),
        )
        assert "Line 2: 2 takes, take 1 plays." in results[-1], results
        assert not base.speech.requests and budget.left(conversation) == left
        results, _ = await ask(
            "Take 5",
            calls("story_edit", {"scene": 1, "takes": [{"line": 2, "take": 5}]}),
        )
        assert "takes 1 to 2" in results[-1], results

        # What the service doesn't make costs nothing, a refusal is told and not tried again
        base.speech.failures.append((422, {"message": "odd"}))
        results, _ = await ask("Again", calls("story_voice", {"again": [line]}))
        assert "not spoken again" in results[-1], results
        assert budget.left(conversation) == left, budget.left(conversation)

        # Small jobs add up until the user is asked, and lines that were changed aren't made
        count = 0
        while (await browser.story(conversation))["proposal"] is None:
            results, _ = await ask("Again", calls("story_voice", {"again": [line]}))
            count += 1
            assert count < 6
        assert count > 1 and results[-1].startswith("Nothing was made yet."), results
        story = await browser.settled(conversation)
        proposal = story["proposal"]
        assert proposal["lines"] == [
            {"scene": 1, "line": 1, "text": "[dry] Ninety steps."}
        ], proposal
        changed = scenes[0]["script"].replace("Ninety steps.", "Many steps.")
        await browser.change(conversation, scenes[0], script=changed)
        base.speech.requests.clear()
        story = await browser.settled(conversation)
        assert story["proposal"] is None, story["proposal"]
        assert (await reply(True, proposal["id"])).status_code == 409
        assert not base.speech.requests

        # Only the scenes that need voices are named: not the one that is all there
        await ask("Then that one", calls("story_voice", {"scenes": [1]}))
        await browser.voiced(conversation, scenes=[scenes[0]["id"]])
        async with may_spend(0):
            await ask("And the rest", calls("story_voice", {}))
        assert (await browser.story(conversation))["proposal"]["scenes"] == [2]

        # The page's own button asks nothing
        story = await browser.voiced(conversation)
        assert statuses(story) == ["voiced"] * 2 and story["proposal"] is None, story


def revoice(persona_id: int, speech: dict) -> None:
    from backend.database.tables import personas

    with base.db.connection() as conn:
        conn.execute(
            personas.update().where(personas.c.id == persona_id).values(speech=speech)
        )


# Two that the agent has no voice for, and Alex by a longer name
TOM = "\nOld Tom: [gruff] Who is there?\nWidow Hale: [tired] Nobody.\nAlex Reed: [low] Only me."


def voices_of(cast: dict) -> dict[str, str]:
    return {who["name"]: who["voice"] for who in cast["characters"]}


async def test_cast():
    """Another voice for one of the story: only what that one says is spoken anew."""
    from backend.services.story import versions

    async with Browser(ADMIN) as browser:
        conversation, _, story = await browser.written()
        base.speech.acts = True
        two = story["scenes"][1]
        await browser.change(conversation, two, script=two["script"] + TOM)
        before = await browser.voiced(conversation)
        assert statuses(before) == ["voiced"] * 2, before
        had = files(conversation)

        # Who speaks, with the agent's voices and those that were picked; looking changes nothing
        cast = await browser.story(conversation, path="/cast")
        names = ["Narrator", "Mara", "Alex", "Old Tom", "Widow Hale"]
        assert {w["name"] for w in cast["characters"]} == {*names}, cast
        assert cast["characters"][0]["name"] == "Narrator" and not cast["own"], cast
        by_name = {who["name"]: who for who in cast["characters"]}
        assert by_name["Alex"]["role"] == "player" and by_name["Alex"]["lines"] == 3
        assert by_name["Mara"]["manner"] == "slow and dry", cast
        assert by_name["Mara"]["scenes"] == [1, 2], cast
        assert by_name["Old Tom"]["trial"] == {
            "scene": two["id"],
            "line": 3,
            "text": "[gruff] Who is there?",
        }, cast
        speaks = voices_of(cast)
        assert (speaks["Narrator"], speaks["Mara"]) == ("v-narrator", "v-mara"), speaks
        assert {speaks["Old Tom"], speaks["Widow Hale"]} <= {"v-f1", "v-m1"}, speaks
        assert [v["name"] for v in cast["voices"]] == ["Nora", "Iris", "Otto", "Emil"]
        assert await browser.story(conversation) == before

        # What it takes, before anything is changed
        base.speech.requests.clear()
        price = await browser.story(
            conversation, path="/cast/price?name=Mara&voice=v-iris"
        )
        hers = len("[dry] Ninety steps.") + len("[startled] It went out.")
        assert price["characters"] == hers and price["scenes"] == 2, price
        assert price["credits"] == round(hers * 0.4), price
        assert await browser.story(conversation) == before
        assert files(conversation) == had
        for body, code in (
            ({"name": "Mara", "voice": "v-nobody"}, "unknown_voice"),
            ({"name": "Theo", "voice": "v-iris"}, "unknown_name"),
        ):
            response = await browser.call(
                "PATCH", f"/api/story/{conversation}/cast", json=body
            )
            assert response.status_code == 404, response.text
            assert response.json()["detail"] == code, response.text
        assert await browser.story(conversation) == before

        # Her lines have no voice then, all others keep theirs, and nothing is made by itself
        body = {"name": "Mara", "voice": "v-iris"}
        story = await browser.story(conversation, "PATCH", "/cast", json=body)
        assert not story["running"] and not base.speech.requests, story
        assert story["missing"]["characters"] == hers, story["missing"]
        for scene in story["scenes"]:
            missing = [p for p in scene["parts"] if p["status"] != "ready"]
            assert [(p["first"], p["last"]) for p in missing] == [(1, 1)], scene
        assert story["castVersion"] != before["castVersion"], story
        cast = await browser.story(conversation, path="/cast")
        assert voices_of(cast) == {**speaks, "Mara": "v-iris"}, cast
        assert cast["own"] and [
            w["name"] for w in cast["characters"] if w["chosen"]
        ] == ["Mara"], cast
        story = await browser.voiced(conversation)
        sent = [line for r in base.speech.requests for line in r[1]["inputs"]]
        assert {line["voice_id"] for line in sent} == {"v-iris"}, sent
        assert len(sent) == 2 and story["missing"]["characters"] == 0, sent

        # The agent gets other voices: a finished story keeps its own
        persona_id = base.db.get_conversation_by_id(conversation)["persona_id"]
        revoice(persona_id, {**CAST, "voice": "v-otto", "otherVoices": {}})
        base.speech.requests.clear()
        assert (await browser.voiced(conversation))["missing"]["characters"] == 0
        assert not base.speech.requests, base.speech.requests

        # Back and forth costs nothing
        change = story["changes"][-1]
        assert change["voices"] == ["Mara"] and change["messageId"] is None, change
        for voice in ("v-mara", "v-iris"):
            story = await browser.story(
                conversation, "POST", "/back", json={"change": change["id"]}
            )
            assert story["missing"]["characters"] == 0, (voice, story["missing"])
            cast = await browser.story(conversation, path="/cast")
            assert voices_of(cast) == {**speaks, "Mara": voice}, cast
            sound = await browser.call(
                "GET",
                f"/api/story/{conversation}/scene/{two['id']}/audio",
            )
            heard = {t: v for t, v, *_ in base.speech.heard(sound.content)}
            assert heard["[startled] It went out."] == voice, heard
        assert not base.speech.requests

        # Somebody who has two names has one voice. How they speak is for the writers
        body = {"name": "Alex", "voice": "v-emil", "manner": " in  short words "}
        story = await browser.story(conversation, "PATCH", "/cast", json=body)
        his = sum(
            len(line["text"])
            for scene in story["scenes"]
            for line in scene["lines"]
            if line["speaker"].startswith("Alex")
        )
        assert story["missing"]["characters"] == his, story["missing"]
        cast = await browser.story(conversation, path="/cast")
        alex = next(w for w in cast["characters"] if w["name"] == "Alex")
        assert alex["manner"] == "in short words" and alex["voice"] == "v-emil", cast
        story = await browser.voiced(conversation)
        body = {"name": "Alex", "manner": ""}
        story = await browser.story(conversation, "PATCH", "/cast", json=body)
        assert story["missing"]["characters"] == 0, story["missing"]

        # All of the agent's again, as they are by now: said before, too
        price = await browser.story(conversation, path="/cast/price")
        story = await browser.story(conversation, "DELETE", "/cast")
        assert story["missing"]["characters"] == price["characters"] > 0, price
        cast = await browser.story(conversation, path="/cast")
        assert not cast["own"] and voices_of(cast)["Narrator"] == "v-otto", cast
        story = await browser.story(
            conversation, "POST", "/back", json={"change": story["changes"][-1]["id"]}
        )
        assert story["missing"]["characters"] == 0, story["missing"]

        # A voice with one of their lines: it isn't kept, and a refused one isn't sent again
        base.speech.requests.clear()
        trial = {"scene": two["id"], "line": 3, "voice": "v-emil"}
        path, had = f"/api/story/{conversation}/cast/trial", files(conversation)
        response = await browser.call("POST", path, json=trial)
        assert response.status_code == 200 and response.content, response.text
        assert len(base.speech.requests) == 1 and files(conversation) == had
        base.speech.failures.append(REFUSED)
        trial["voice"] = "v-nora"
        for _ in range(2):
            response = await browser.call("POST", path, json=trial)
            assert response.status_code == 502, response.text
            assert response.json()["detail"] == "refused", response.text
        assert len(base.speech.requests) == 2, base.speech.requests
        response = await browser.call("POST", path, json={**trial, "line": 99})
        assert response.status_code == 404, response.text
        response = await browser.call(
            "GET", f"/api/story/{conversation}/voice/v-nobody/sample"
        )
        assert response.status_code == 404, response.text

        # What the user changes while an answer is written isn't the answer's
        version = versions.begin(conversation, None)
        await browser.story(conversation, "PATCH", json={"title": "By hand"})
        body = {"name": "Old Tom", "voice": "v-otto"}
        await browser.story(conversation, "PATCH", "/cast", json=body)
        versions.end(conversation, version)
        assert base.db.get_story_version(conversation, version) is None


async def test_cast_while_it_speaks():
    """Another voice while the voices are made: what is being asked for goes on, with that one."""
    async with Browser(ADMIN) as browser:
        conversation, _, _ = await browser.written()
        base.speech.hold.clear()
        await browser.story(conversation, "POST", "/run", json={"what": "voices"})
        for _ in range(200):
            if base.speech.requests:
                break
            await asyncio.sleep(0.02)
        body = {"name": "Mara", "voice": "v-iris"}
        await browser.story(conversation, "PATCH", "/cast", json=body)
        base.speech.hold.set()
        story = await browser.settled(conversation)
        assert statuses(story) == ["voiced"] * 2, story
        said = {
            line["voice_id"]
            for r in base.speech.requests[-2:]
            for line in r[1]["inputs"]
        }
        assert "v-iris" in said and "v-mara" not in said, base.speech.requests


LONG_NAMES = ("Lily - Velvety Actress", "Jessica - Playful, Bright", "Jessica - Warm")


async def test_the_builder_casts():
    """The builder looks through the voices and gives somebody another one."""
    from backend.services.speech.providers import Voice
    from backend.services.story import cast

    async with Browser(ADMIN) as browser:
        conversation, _, _ = await browser.written()
        base.speech.acts = True
        await browser.voiced(conversation)
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        ask = asker(browser, builder)
        base.speech.requests.clear()

        results, _ = await ask("Who speaks?", calls("story_cast", {}))
        assert "Narrator (tells the story): " in results[-1], results
        assert "Speaks: slow and dry. 2 lines in scenes 1 to 2" in results[-1], results
        told = re.search(r"Mara.*about (\d+) credits with another", results[-1])
        assert told, results
        results, _ = await ask("Look", calls("story_cast", {"find": "young FEM"}))
        assert results[-1].splitlines() == [
            "- Nora: female, young",
            "- Iris: female, young",
        ], results
        results, _ = await ask("Look", calls("story_cast", {"find": "whale"}))
        assert "None of the 4 voices" in results[-1] and "female" in results[-1]
        before = await browser.story(conversation)
        for wrong, said in (
            ({"name": "Mara", "voice": "Moby"}, 'There is no voice "Moby"'),
            ({"name": "Theo", "voice": "Iris"}, "Nobody in the scripts is called Theo"),
            ({"name": "Mara"}, "a name with a voice or a manner"),
            ({"name": "Narrator", "manner": "slow"}, "belongs into the notes"),
        ):
            results, _ = await ask("Change", calls("story_cast", {"changes": [wrong]}))
            assert said in results[-1], results
            assert await browser.story(conversation) == before, wrong

        # The first word of a name does, unless two voices have it
        long = [Voice(str(n), name, "") for n, name in enumerate(LONG_NAMES)]
        there = SimpleNamespace(voices=lambda: asyncio.sleep(0, long))
        assert (await cast.voice_named(there, " lily")).id == "0"
        assert (await cast.voice_named(there, "Jessica - Warm")).id == "2"
        for unclear in ("Jessica", "Velvety Actress", ""):
            try:
                raise AssertionError(await cast.voice_named(there, unclear))
            except cast.UnknownVoice:
                pass

        change = {"changes": [{"name": "mara", "voice": "iris"}]}
        results, message = await ask("Iris for Mara", calls("story_cast", change))
        assert "Changed for the whole story: Mara." in results[-1], results
        assert "Voices are missing in scenes 1 to 2" in results[-1], results
        assert f"about {told[1]} credits more" in results[-1], (told, results)
        assert not base.speech.requests, base.speech.requests
        story = await browser.story(conversation)
        assert story["changes"][-1]["voices"] == ["Mara"], story["changes"]
        assert story["changes"][-1]["messageId"], story["changes"]
        results, _ = await ask("Make them", calls("story_voice", {}))
        assert "with its voices" in results[-1], results
        assert "Another voice" not in str(base.model.requests[0]), "its own change"
        sent = {i["voice_id"] for r in base.speech.requests for i in r[1]["inputs"]}
        assert sent == {"v-iris"}, sent

        # It takes that back; what the user does on the page it is told, once
        number = story["changes"][-1]["id"]
        results, _ = await ask("As it was", calls("story_change", {"back": number}))
        assert "Taken back: the voice of Mara." in results[-1], results
        assert "is missing" not in results[-1], results
        body = {"name": "Mara", "voice": "v-nora"}
        await browser.story(conversation, "PATCH", "/cast", json=body)
        await ask("Go on", calls("story_read", {}))
        note = base.model.requests[0]["messages"][-1]["content"]
        assert "Another voice, or how they speak: Mara" in note, note
        await ask("And on", calls("story_read", {}))
        note = base.model.requests[0]["messages"][-1]["content"]
        assert "Another voice" not in note, note


async def test_stop_restart_delete():
    from backend.services.story import runs

    async with Browser(ADMIN) as browser:
        conversation, _, _ = await browser.written()
        # Stopped while the voices are made: nothing goes on by itself
        base.speech.hold.clear()
        await browser.story(conversation, "POST", "/run", json={"what": "voices"})
        for _ in range(200):
            story = await browser.story(conversation)
            if base.speech.requests:
                break
            await asyncio.sleep(0.02)
        assert story["step"] == "voices" and "voicing" in statuses(story), story
        story = await browser.story(conversation, "POST", "/stop")
        base.speech.hold.set()
        assert not story["running"] and statuses(story) == ["written"] * 2, story
        assert story["error"] is None and runs.current(conversation) is None

        # The server went away in the middle: the story says so, and goes on when asked
        base.db.update_story(conversation, running=True)
        for scene in story["scenes"]:
            base.db.update_story_scene(conversation, scene["id"], voice=True)
        story = await browser.story(conversation)
        assert story["error"] == "interrupted" and not story["running"], story
        await browser.story(conversation, "POST", "/run", json={})
        story = await browser.settled(conversation)
        assert statuses(story) == ["voiced"] * 2 and not story["error"], story

        # Without a voice service there is still a text
        from backend import config

        key, config.ELEVENLABS_API_KEY = config.ELEVENLABS_API_KEY, ""
        openai = os.environ.pop("OPENAI_API_KEY")
        try:
            other, _, story = await browser.written()
            assert statuses(story) == ["written"] * 2 and not story["hasVoices"], story
            response = await browser.call(
                "POST", f"/api/story/{other}/run", json={"what": "voices"}
            )
            assert response.status_code == 400, response.text
            assert response.json()["detail"] == "unavailable", response.text
        finally:
            config.ELEVENLABS_API_KEY = key
            os.environ["OPENAI_API_KEY"] = openai
        # Now there is one: the parts are found out when the voices are made
        story = await browser.voiced(other)
        assert statuses(story) == ["voiced"] * 2, story

        # A message in the middle of a scene goes, then all of them
        assert len(files(conversation)) == 2
        builder = (await browser.story(conversation, "POST", "/builder"))[
            "conversationId"
        ]
        response = await browser.call("DELETE", f"/api/conversation/{conversation}")
        assert response.status_code == 200, response.text
        assert files(conversation) == [] and base.db.get_story(conversation) is None
        assert base.db.get_conversation_by_id(builder) is None


async def test_who():
    async with Browser(ADMIN) as browser, Browser(OTHER) as other, Browser("") as guest:
        conversation, _, story = await browser.written()
        scene = story["scenes"][0]["id"]
        for method, path, body in [
            ("GET", "", None),
            ("POST", "", {}),
            ("PATCH", "", {"title": "x"}),
            ("DELETE", "", None),
            ("POST", "/run", {}),
            ("POST", "/stop", None),
            ("POST", "/builder", None),
            ("POST", "/back", {"change": 1}),
            ("GET", "/credits", None),
            ("GET", "/cast", None),
            ("PATCH", "/cast", {"name": "Mara", "voice": "v-iris"}),
            ("DELETE", "/cast", None),
            ("GET", "/cast/price", None),
            ("POST", "/cast/trial", {"scene": scene, "line": 0, "voice": "v-iris"}),
            ("GET", "/voice/v-iris/sample", None),
            ("GET", f"/scene/{scene}/source", None),
            ("GET", f"/scene/{scene}/audio", None),
            ("PATCH", f"/scene/{scene}", {"script": "Mara: x"}),
        ]:
            for who in (other, guest):
                response = await who.call(
                    method, f"/api/story/{conversation}{path}", json=body
                )
                assert response.status_code == 403, (method, path, response.text)
        own = await guest.conversation()
        response = await guest.call("POST", f"/api/story/{own}", json={})
        assert response.status_code == 403, response.text

        # A scene of somebody else's story
        mine = await other.conversation()
        question(mine, "Hello there")
        rewrites(
            "Title: T\nPlayer: -\n1.1 | 1.1 | A | B | C",
            NOTES,
            "Narrator: Hello there.",
        )
        await other.story(mine, "POST", json={"modelId": writer()})
        await other.settled(mine)
        response = await other.call(
            "PATCH", f"/api/story/{mine}/scene/{scene}", json={"script": "Mara: x"}
        )
        assert response.status_code == 404, response.text
        assert (await browser.story(conversation, path="/credits"))["left"] == 8500
        assert (await other.story(mine, path="/credits"))["left"] is None


TESTS = [
    test_cut,
    test_parts,
    test_story,
    test_edits,
    test_join,
    test_goes_on,
    test_model_refuses,
    test_voices_refuse,
    test_new_messages,
    test_builder,
    test_stop_in_the_chat,
    test_long_work,
    test_versions,
    test_versions_and_the_task,
    test_conflicts,
    test_refused_for_good,
    test_takes,
    test_takes_that_fail,
    test_what_is_odd,
    test_what_was_heard,
    test_heard_twice,
    test_listening,
    test_marks,
    test_what_it_is_told,
    test_links,
    test_what_it_may_spend,
    test_cast,
    test_cast_while_it_speaks,
    test_the_builder_casts,
    test_stop_restart_delete,
    test_who,
]


def main() -> int:
    env_file = base.dotenv_values(base.find_dotenv())
    name = os.environ.get("POSTGRES_DB") or env_file.get("POSTGRES_DB") or "llm_chat"
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--database",
        default=f"{name}_story_test",
        help="Test database, created if needed (default: <POSTGRES_DB>_story_test)",
    )
    parser.add_argument("only", nargs="*", help="Only the tests with these names")
    args = parser.parse_args()
    if "test" not in args.database:
        print(
            f"Refusing to run against '{args.database}': the name must contain 'test'"
        )
        return 2
    base.configure(args.database)

    from backend import config

    logging.disable(logging.CRITICAL)
    from backend.database.db_init import create_database_if_not_exists, migrate_schema

    log = logging.getLogger("story-test")
    create_database_if_not_exists(
        config.POSTGRES_HOST,
        config.POSTGRES_PORT,
        config.POSTGRES_USER,
        config.POSTGRES_PASSWORD,
        args.database,
        log,
    )
    from backend.catalog import service
    from backend.database import db
    from backend.llm.tests.fake_openai_server import FakeOpenAIServer
    from backend.main import app
    from backend.models.catalog import ModelCreate, ProviderBase
    from backend.services.speech import providers
    from backend.services.tools import story_tools

    base.app, base.db = app, db
    migrate_schema(db.engine, log)
    db.init_tables()
    with db.connection() as conn:  # The guest's logins of earlier runs count for hours
        conn.execute(text("DELETE FROM guest_usage"))

    base.MP3 = subprocess.run(
        "ffmpeg -loglevel error -f lavfi -i sine=440:duration=1 -b:a 128k -f mp3 -".split(),
        capture_output=True,
        check=True,
    ).stdout
    base.speech = base.FakeSpeechServer()
    config.ELEVENLABS_BASE_URL = base.speech.url
    providers.ElevenLabs.RETRY_DELAYS = (0.01, 0.01)
    story_tools.POLL_SECONDS = 0.02

    failures = 0
    tests = [t for t in TESTS if not args.only or t.__name__ in args.only]
    with FakeOpenAIServer() as fake:
        base.model = fake
        for test in tests:
            base.clean()
            service.upsert_provider(
                ProviderBase(
                    name=base.PROVIDER,
                    kind="openai_compatible",
                    baseUrl=fake.base_url,
                    privacyTier="local",
                )
            )
            provider = next(
                p for p in service.list_providers() if p.name == base.PROVIDER
            )
            for number, (shown, window) in enumerate(
                {"Writer": 200000, "Small": 16000}.items()
            ):
                service.create_model(
                    ModelCreate(
                        providerId=provider.id,
                        displayName=shown,
                        modelId=shown.lower(),
                        contextWindow=window,
                        sortOrder=1000 - number,
                    )
                )
            fake.reset()
            base.speech.reset()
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
                base.speech.hold.set()
    base.clean()
    db.close_all()
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
