#!/usr/bin/env python3
"""
Test of Generate for either side and of Regenerate with instructions (docs/generate.md), through
the real app (FastAPI's test client), a real Postgres and the fake OpenAI server as the model.

Covers: a message written in the user's place (a message of theirs with the model and the
instruction, no steps, no answer to it, the request beginning as an answer's), after an answer and
after a message of the user; an answer with an instruction, to a message and after an answer; the
first message of an empty conversation, for both sides; a message written again with an instruction
(the model sees it and nothing after it, the messages after it stay, an answer keeps its tool calls
and their steps, a user message its attachments), an older one, one a summary covers, one after a
message regenerated later, and without an instruction; guided editing's fork; a model that calls a
tool instead of writing the user's message, one that refuses, fails or writes nothing; stopping;
what an edit does to the mark; the conversation file; what the memory review and the agent's past
chats say about such a message; the length of an instruction; and that only the owner can.

It creates the database <POSTGRES_DB>_generate_test if needed (or --database, whose name must
contain "test") and deletes its own test users, so it never touches the real database:

    .venv/bin/python backend/services/tests/generate_test.py

Exit code 0 if every check passed.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import dotenv_values, find_dotenv  # noqa: E402

from backend.services.tests import answer_versions_test as base  # noqa: E402
from backend.services.tests.answer_versions_test import (  # noqa: E402
    A1,
    A2,
    A3,
    ANSWER,
    Q2,
    QUESTION,
    RECORD,
    SECOND,
    TEST_EMAILS,
    Browser,
    HeldAnswer,
    answer,
    chat,
    row,
    seed,
)

# Set by main(), once the backend is imported
db = None
server = None
model = None  # The conversations' model; a test can set another


def sent(index: int = -1) -> list[tuple[str, str]]:
    """The messages of a request to the model without the system prompt: [(role, text)]."""
    return [
        (message["role"], message.get("content"))
        for message in server.requests[index]["messages"]
        if message["role"] != "system"
    ]


def written(browser: Browser, conversation_id: str, text: str, **body) -> dict:
    """stream-generate with this text as the model's; its events by kind."""
    server.reset()
    server.script(answer(text))
    events = browser.stream(conversation_id, **body)
    assert not server.errors, server.errors
    assert "done" in events, events
    return events


def new_chat(browser: Browser) -> str:
    """A conversation with the messages Q1, A1, Q2, A2, Q3, A3."""
    conversation_id = browser.conversation()
    chat(conversation_id)
    return conversation_id


def test_the_users_next_message():
    """After an answer: a message of the user, with its model, that nothing answers."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)
    events = written(
        browser,
        conversation_id,
        "`and what about Q4?`",
        asUser=True,
        instruction=" ask on ",
    )
    start, done = events["message_start"], events["done"]
    assert (start["roleName"], start["type"], start["instruction"]) == (
        "user",
        "text",
        "ask on",
    ), start
    assert "step" not in events and "step_delta" not in events, events
    # The text without the backticks the model put around it
    assert done["content"] == "and what about Q4?", done

    stored = browser.messages(conversation_id)
    assert len(stored) == 7, stored
    mine = stored[-1]
    assert mine["id"] == done["messageId"] > A3
    assert (
        mine["roleName"],
        mine["type"],
        mine["content"],
        mine["modelName"],
        mine["instruction"],
        mine["steps"],
    ) == ("user", "text", "and what about Q4?", "Fake Kimi", "ask on", None), mine
    assert mine["usage"]["inputTokens"] == 10, mine
    assert len(server.requests) == 1

    # Everything before the note is what an answer is sent with
    note = sent()[-1]
    assert note[0] == "user" and "Write the user's next message" in note[1], note
    assert note[1].endswith("What the message should say or do: ask on]"), note
    assert sent()[:-1] == [
        ("user", "Q1"),
        ("assistant", "A1"),
        ("user", "Q2"),
        ("assistant", "A2"),
        ("user", "Q3"),
        ("assistant", "A3"),
    ], sent()
    written_with = server.requests[-1]

    # The answer to it: an ordinary one, which sees it as the user's
    events = written(browser, conversation_id, "A4")
    assert events["message_start"]["type"] == "agent" and "step" not in events, events
    assert sent()[-1] == ("user", "and what about Q4?"), sent()
    assert server.requests[-1]["messages"][:-1] == written_with["messages"][
        :-1
    ] and server.requests[-1].get("tools") == written_with.get("tools")


def test_a_second_message_of_the_user():
    """After a message of the user, as the user again; without an instruction."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = browser.conversation()
    db.create_message(QUESTION, conversation_id, "user", "Hi", SECOND)
    events = written(browser, conversation_id, "are you there?", asUser=True)
    assert events["message_start"]["instruction"] is None
    assert [m["roleName"] for m in browser.messages(conversation_id)] == ["user"] * 2
    assert "should say or do" not in sent()[-1][1], sent()


def test_answers_with_an_instruction():
    """An answer that gets an instruction, to a message and after an answer; a step shows its note."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = browser.conversation()
    db.create_message(QUESTION, conversation_id, "user", "Hi", SECOND)
    events = written(browser, conversation_id, "Hello!", instruction="be friendly")
    assert sent() == [
        ("user", "Hi"),
        (
            "user",
            "[Answer the user's last message, without mentioning this note.\n\n"
            "What the message should say or do: be friendly]",
        ),
    ], sent()
    first = browser.messages(conversation_id)[-1]
    assert (first["type"], first["instruction"]) == ("agent", "be friendly"), first
    assert [step["title"] for step in first["steps"]] == ["Got your instruction"], first
    assert events["step"]["id"] == first["steps"][0]["id"]

    written(browser, conversation_id, "How are you?", instruction="ask how they are")
    assert "follows your last one" in sent()[-1][1] and "ask how" in sent()[-1][1]
    written(browser, conversation_id, "Fine")
    assert "Continue from where" in sent()[-1][1], sent()
    assert browser.messages(conversation_id)[-1]["instruction"] is None


def test_an_empty_conversation():
    """Both sides can begin; the first message regenerated begins again."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = browser.conversation()
    written(browser, conversation_id, "hey, i need a bike", asUser=True)
    assert len(sent()) == 1 and "no messages yet" in sent()[0][1], sent()
    mine = browser.messages(conversation_id)[0]
    assert mine["roleName"] == "user" and mine["modelName"] == "Fake Kimi", mine
    written(browser, conversation_id, "hello, bikes?", regenerateId=mine["id"])
    assert len(sent()) == 1 and "no messages yet" in sent()[0][1], sent()
    assert browser.shown(conversation_id) == ["hello, bikes? 2/2"]

    conversation_id = browser.conversation()
    written(browser, conversation_id, "Welcome!", instruction="greet them")
    assert "Write the first message" in sent()[0][1] and "greet them" in sent()[0][1]
    # Nothing else shows the language then
    assert "in the language of this instruction" in sent()[0][1], sent()
    begun = browser.messages(conversation_id)
    assert [(m["type"], m["content"]) for m in begun] == [("agent", "Welcome!")], begun
    # The user answers it: the history has no message of theirs before
    written(browser, conversation_id, "hi!", asUser=True)
    assert [role for role, _ in sent()] == ["assistant", "user"], sent()


def test_rewriting_an_answer():
    """The model sees its message; the calls of its tools and their steps stay with the new version."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = browser.conversation()
    seed(conversation_id)
    events = written(
        browser,
        conversation_id,
        "A shorter story",
        regenerateId=ANSWER,
        instruction="shorter",
    )
    roles = [role for role, _ in sent()]
    assert roles == ["user", "assistant", "tool", "assistant", "user"], sent()
    assert sent()[-2][1] == "The first story" and sent()[-1][1].endswith(
        "What to change: shorter]"
    ), sent()
    assert (
        events["done"]["alternativePosition"],
        events["done"]["alternativeCount"],
        events["message_start"]["messageId"],
    ) == (2, 2, ANSWER), events

    stored = browser.messages(conversation_id)[1]
    assert (stored["content"], stored["instruction"]) == ("A shorter story", "shorter")
    assert [(step["type"], step["title"]) for step in stored["steps"]] == [
        ("tool_call", "Looking up"),
        ("observation", "Asked to write it again"),
    ], stored["steps"]
    # Its record: the calls and results of before, then the new text
    record = db.get_tool_record(ANSWER)
    assert [message["role"] for message in record] == ["assistant", "tool", "assistant"]
    assert record[1]["content"] == "a fact" and record[2] == {
        "role": "assistant",
        "content": "A shorter story",
    }, record
    # The version before has everything it had
    kept = browser.switch(conversation_id, ANSWER, 1).json()
    assert (
        kept["content"],
        kept["instruction"],
        kept["modelName"],
        kept["rating"],
    ) == (
        "The first story",
        None,
        "Old model",
        1,
    ), kept
    assert db.get_tool_record(ANSWER) == RECORD
    back = browser.switch(conversation_id, ANSWER, 2).json()
    assert back["instruction"] == "shorter", back

    # A failed answer has no text to write again: it is answered anew, with the instruction
    server.reset()
    server.script(base.failure)
    assert "error" in browser.stream(conversation_id, regenerateId=ANSWER)
    assert row(ANSWER)["content"] == ""
    written(browser, conversation_id, "New", regenerateId=ANSWER, instruction="brief")
    assert [role for role, _ in sent()] == ["user", "user"], sent()
    assert "Answer the user's last message" in sent()[-1][1], sent()


def test_regenerating_older_messages():
    """Any message, of both sides; the ones after it stay, and the model doesn't see them."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)
    written(browser, conversation_id, "A1 b", regenerateId=A1, instruction="longer")
    assert [text for _, text in sent()][:2] == ["Q1", "A1"] and len(sent()) == 3, sent()
    assert browser.shown(conversation_id) == ["Q1", "A1 b 2/2", "Q2", "A2", "Q3", "A3"]
    assert browser.tails(conversation_id, A1) is None

    # A1 b was written after Q2 (its time is later): it still stands before it
    written(browser, conversation_id, "q2 b", regenerateId=Q2, instruction="lowercase")
    assert [text for _, text in sent()][:3] == ["Q1", "A1 b", "Q2"], sent()
    assert "Write the user's last message again" in sent()[-1][1], sent()
    mine = next(m for m in browser.messages(conversation_id) if m["id"] == Q2)
    assert (
        mine["roleName"],
        mine["type"],
        mine["content"],
        mine["instruction"],
        mine["modelName"],
        mine["steps"],
    ) == ("user", "text", "q2 b", "lowercase", "Fake Kimi", None), mine
    first = browser.switch(conversation_id, Q2, 1).json()
    assert (first["content"], first["modelName"]) == ("Q2", None), first
    browser.switch(conversation_id, Q2, 2)

    # Without an instruction the model doesn't see the old text
    written(browser, conversation_id, "q2 c", regenerateId=Q2)
    assert [text for _, text in sent()][:2] == ["Q1", "A1 b"] and len(sent()) == 3
    assert "Write the user's next message" in sent()[-1][1], sent()
    assert browser.shown(conversation_id) == [
        "Q1",
        "A1 b 2/2",
        "q2 c 3/3",
        "A2",
        "Q3",
        "A3",
    ]
    # The whole conversation as the next answer gets it
    written(browser, conversation_id, "A4")
    assert [text for _, text in sent()][:-1] == ["Q1", "A1 b", "q2 c", "A2", "Q3", "A3"]

    # A summary that covers the message is left out, and gone afterwards
    db.save_conversation_summary(
        conversation_id, covers_until=A2, message_count=4, content="Summary"
    )
    written(browser, conversation_id, "A2 b", regenerateId=A2, instruction="again")
    assert [text for _, text in sent()][:4] == ["Q1", "A1 b", "q2 c", "A2"], sent()
    assert db.get_conversation_summary(conversation_id) is None


def test_a_rewrite_as_a_fork():
    """Guided editing: the messages after the newest answer's version stay with the one before."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)
    written(
        browser, conversation_id, "A2 b", regenerateId=A2, instruction="x", fork=True
    )
    assert browser.shown(conversation_id) == ["Q1", "A1", "Q2", "A2 b 2/2"]
    assert browser.tails(conversation_id, A2) == [2, None]


def test_a_users_message_keeps_its_attachments():
    """Written again, with and without an instruction."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = browser.conversation()
    attachments = [
        {"fileId": "file_1_a", "fileName": "a.txt", "mimeType": "text/plain"}
    ]
    db.create_message(
        QUESTION,
        conversation_id,
        "user",
        json.dumps({"content": "Read this", "attachments": attachments}),
        SECOND,
    )
    for body in ({"instruction": "politely"}, {}):
        written(browser, conversation_id, "Please read", regenerateId=QUESTION, **body)
        mine = browser.messages(conversation_id)[0]
        assert (mine["content"], mine["attachments"]) == ("Please read", attachments)


def test_the_model_does_something_else():
    """A tool call instead of the user's message, a refusal, an error, no text: nothing of it is kept."""
    from backend.llm.tests.fake_openai_server import (
        chunk,
        tool_call_delta,
        usage_chunk,
    )

    global model
    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)

    def calls(body):
        return [
            chunk(reasoning_content="Let me look"),
            chunk(tool_calls=[tool_call_delta(0, id="c1", name="web", arguments="{}")]),
            chunk(finish_reason="tool_calls"),
            usage_chunk(10, 3),
        ]

    plain, model = model, base.make_config_with_tools()
    try:
        # Asked once more, with the tools off; what it called isn't run
        server.reset()
        server.script(calls, answer("my message"))
        events = browser.stream(conversation_id, asUser=True)
        assert events["done"]["content"] == "my message", events
        assert "Don't call any tools for it." in sent(0)[-1][1], sent(0)
        first, second = server.requests
        assert (
            first["tools"] == second["tools"]
            and first["messages"] == second["messages"]
        )
        assert first.get("tool_choice") != "none" and second["tool_choice"] == "none"
        mine = browser.messages(conversation_id)[-1]
        assert mine["steps"] is None and mine["usage"]["inputTokens"] == 20, mine

        # Never a text
        before = browser.shown(conversation_id)
        server.reset()
        server.script(calls, calls)
        events = browser.stream(conversation_id, asUser=True)
        assert events["error"] == {"error": "The model wrote nothing"}, events
    finally:
        model = plain
    for responder in (
        lambda body: [chunk(finish_reason="content_filter"), usage_chunk(1, 1)],
        base.failure,
        answer("  "),
    ):
        for body in ({"asUser": True}, {"regenerateId": Q2, "instruction": "x"}):
            server.reset()
            server.script(responder)
            events = browser.stream(conversation_id, **body)
            assert "messageId" not in events["error"] and "done" not in events, events
    assert browser.shown(conversation_id) == before


def test_stopping():
    """What was written stays; stopped before that, everything is as it was."""
    from backend.api import messages as messages_api
    from backend.models.message import StopAnswerRequest, StreamGenerateRequest

    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)

    async def stop(first, **body):
        held = HeldAnswer(first)
        server.reset()
        server.script(held)
        response = await messages_api.stream_generate(
            StreamGenerateRequest(conversationId=conversation_id, **body),
            current_user=browser.user(),
            hide=False,
        )
        last = None
        try:
            async for event in response.body_iterator:
                last = event
                if event["event"] == "token" or first is None:
                    break
            await asyncio.sleep(0.3)
            await messages_api.stop_answer(
                StopAnswerRequest(conversationId=conversation_id),
                current_user=browser.user(),
            )
        finally:
            held.release.set()
        return last

    before = browser.shown(conversation_id)
    asyncio.run(stop(None, asUser=True))
    asyncio.run(stop(None, regenerateId=Q2, instruction="x"))
    asyncio.run(stop("  ", asUser=True))
    assert browser.shown(conversation_id) == before
    asyncio.run(stop("and th", asUser=True))
    asyncio.run(stop("q2", regenerateId=Q2, instruction="x"))
    assert browser.shown(conversation_id) == [
        *before[:2],
        "q2 2/2",
        *before[3:],
        "and th",
    ]


def test_an_edit_makes_it_the_users():
    """The mark goes with the user's own text; an answer keeps its model and instruction."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)
    done = written(browser, conversation_id, "typo", asUser=True, instruction="x")
    mine = done["done"]["messageId"]
    edited = browser.edit(conversation_id, mine, "no typo", newVersion=True)
    assert (edited["modelName"], edited["instruction"]) == (None, None), edited
    stored = browser.messages(conversation_id)[-1]
    assert (stored["modelName"], stored["instruction"], stored["usage"]) == (
        None,
        None,
        None,
    ), stored
    before = browser.switch(conversation_id, mine, 1).json()
    assert (before["modelName"], before["instruction"]) == ("Fake Kimi", "x"), before

    written(browser, conversation_id, "A3 b", regenerateId=A3, instruction="y")
    edited = browser.edit(conversation_id, A3, "A3 c", newVersion=True)
    assert (edited["modelName"], edited["instruction"]) == ("Fake Kimi", "y"), edited


def test_the_conversation_file():
    """The model and the instruction of both sides, in all versions, survive an export and import."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)
    written(browser, conversation_id, "q2 b", regenerateId=Q2, instruction="x")
    browser.switch(conversation_id, Q2, 1)
    written(browser, conversation_id, "A3 b", regenerateId=A3, instruction="y")
    written(browser, conversation_id, "Q4", asUser=True)
    exported = browser.client.get(f"/api/conversation/{conversation_id}/export").json()
    entries = exported["messages"]
    assert "modelName" not in entries[2], entries[2]
    assert (
        entries[2]["alternatives"][0]["modelName"],
        entries[2]["alternatives"][0]["instruction"],
    ) == ("Fake Kimi", "x"), entries[2]
    response = browser.post("/api/conversation/import", json=exported)
    assert response.status_code == 201, response.text
    copy = response.json()["id"]
    copied = browser.messages(copy)
    assert copied[5]["instruction"] == "y" and copied[6]["modelName"] == "Fake Kimi"
    assert (copied[6]["roleName"], copied[6]["type"]) == ("user", "text"), copied[6]
    other = browser.switch(copy, copied[2]["id"], 2).json()
    assert (other["content"], other["modelName"], other["instruction"]) == (
        "q2 b",
        "Fake Kimi",
        "x",
    ), other


def test_what_others_read():
    """The memory review and the agent's past chats say that the user didn't write it."""
    from sqlalchemy import update
    from backend.database.tables import messages
    from backend.services import past_chats
    from backend.services.conversation_history import ConversationHistoryBuilder
    from backend.services.memory_review import MADE_UP_TAG, message_text

    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)
    written(browser, conversation_id, "im 1.83 tall", asUser=True)
    _, rows = db.get_messages_for_review(conversation_id, 0)
    texts = [message_text(ConversationHistoryBuilder(db), message) for message in rows]
    assert texts[-1] == f"{MADE_UP_TAG}: im 1.83 tall" and ":" not in MADE_UP_TAG, texts
    assert texts[:2] == ["[User]: Q1", "[Assistant]: A1"], texts

    with db.connection() as conn:
        conn.execute(
            update(messages)
            .where(messages.c.conversationId == conversation_id)
            .values(memory_vault=0)
        )
    scope = past_chats.Scope(browser.user()["user_id"], 0)
    made_up = "user, made up by a model in their place"
    read = past_chats.read_chat(scope, conversation_id)["messages"]
    assert [m["role"] for m in read][-2:] == ["assistant", made_up], read
    hit = past_chats.search(scope, "1.83", literal=True)["conversations"][0]["hits"][0]
    assert hit["role"] == made_up, hit


def test_limits_and_the_owner():
    """Too long an instruction is refused; a stranger can do nothing."""
    browser = Browser(TEST_EMAILS[0])
    conversation_id = new_chat(browser)

    def asked(who: Browser, **body) -> int:
        return who.post(
            "/api/message/stream-generate",
            json={"conversationId": conversation_id, **body},
        ).status_code

    assert asked(browser, instruction="x" * 4001) == 422
    stranger = Browser(TEST_EMAILS[1])
    assert asked(stranger, asUser=True) == 403
    assert asked(stranger, regenerateId=Q2, instruction="x") == 403
    assert not server.requests


TESTS = [
    test_the_users_next_message,
    test_a_second_message_of_the_user,
    test_answers_with_an_instruction,
    test_an_empty_conversation,
    test_rewriting_an_answer,
    test_regenerating_older_messages,
    test_a_rewrite_as_a_fork,
    test_a_users_message_keeps_its_attachments,
    test_the_model_does_something_else,
    test_stopping,
    test_an_edit_makes_it_the_users,
    test_the_conversation_file,
    test_what_others_read,
    test_limits_and_the_owner,
]


def main() -> int:
    global db, server, model
    env_file = dotenv_values(find_dotenv())
    name = os.environ.get("POSTGRES_DB") or env_file.get("POSTGRES_DB") or "llm_chat"
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--database",
        default=f"{name}_generate_test",
        help="Test database, created if needed (default: <POSTGRES_DB>_generate_test)",
    )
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

    create_database_if_not_exists(
        config.POSTGRES_HOST,
        config.POSTGRES_PORT,
        config.POSTGRES_USER,
        config.POSTGRES_PASSWORD,
        args.database,
        logging.getLogger("generate-test"),
    )
    from backend.database import db as database
    from backend.main import app
    from backend.api import messages as messages_api
    from backend.llm.tests.fake_openai_server import FakeOpenAIServer
    from backend.llm.tests.test_openai_loop import make_config

    base.app, base.db, db = app, database, database
    migrate_schema(db.engine, logging.getLogger("generate-test"))
    db.init_tables()

    failures = 0
    with FakeOpenAIServer() as fake:
        server = base.server = fake
        fake._httpd.handle_error = (
            lambda request, address: None
        )  # A stopped answer closes the connection
        model = make_config(fake.base_url, supports_tools=False)
        base.make_config_with_tools = lambda: make_config(fake.base_url)
        messages_api._resolve_model = lambda user, conversation_id, model_id=None: model
        for test in TESTS:
            base.delete_test_users()
            fake.reset()
            try:
                test()
                print(f"PASS  {test.__name__}")
            except Exception:
                failures += 1
                print(f"FAIL  {test.__name__}")
                traceback.print_exc()
    base.delete_test_users()
    db.close_all()
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
