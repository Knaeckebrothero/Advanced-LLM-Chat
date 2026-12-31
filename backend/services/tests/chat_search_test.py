#!/usr/bin/env python3
"""
Test of the sidebar's search over the user's own chats (docs/chat_search.md), through the real app
and a real Postgres.

Covers: words anywhere in a message, all of them, regardless of case (umlauts too); quoted text;
%, _ and backslashes as they are; answers, system messages and messages with attachments (their
text, not the JSON around it); the order (newest match first), three matches per chat with their
number, all of one chat; more chats than one search shows; the snippets (around the match, the part
with the most words, one line); side chats found, chats with the builders of stories not; hidden
chats left out in family mode; queries too short or too long; that the trigram index serves it; a
search that takes too long; only the owner's chats, never for guests or without a session.

It creates the database <POSTGRES_DB>_search_test if needed (or --database, whose name must contain
"test") and deletes its own test users, so it never touches the real database:

    python backend/services/tests/chat_search_test.py

Exit code 0 if every check passed.
"""

import argparse
import json
import logging
import os
import sys
import tempfile
import traceback
from pathlib import Path

# Make the backend package importable when run as a script
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import dotenv_values, find_dotenv  # noqa: E402

ORIGIN = "https://localhost:4200"
EMAILS = ("search-test-1@example.com", "search-test-2@example.com")
FIRST_ID = 1_790_000_000_000  # A message id: the server's clock in milliseconds

# Set by main(), once the backend is imported
app = None
db = None
_last_id = [FIRST_ID]


def configure(database: str) -> None:
    """The backend's settings for this test, set before it reads its configuration."""
    os.environ.update(
        {
            "POSTGRES_DB": database,
            "DATABASE_URL": "",
            "AUTH_MODE": "mock",
            "CORS_ORIGINS": ORIGIN,
            "FRONTEND_URL": ORIGIN,
            "USE_DEV_CERTS": "False",
            "FILES_DIR": tempfile.mkdtemp(prefix="search-test-files-"),
            "FILESYSTEM_PATH": tempfile.mkdtemp(prefix="search-test-filesystem-"),
            "MODEL_CATALOG_FILE": "",
            "MEMORY_REVIEW_ENABLED": "false",
        }
    )


def execute(sql: str, **params):
    from sqlalchemy import text

    with db.connection() as conn:
        result = conn.execute(text(sql), params)
        return result.mappings().all() if result.returns_rows else []


def delete_test_users() -> None:
    """The test users with their conversations (and so their messages) and sessions."""
    ids = "(SELECT id FROM users WHERE email = ANY(:emails))"
    for table in (
        f'conversations WHERE "userId" IN {ids}',
        f"sessions WHERE user_id IN {ids}",
        "users WHERE email = ANY(:emails)",
    ):
        execute(f"DELETE FROM {table}", emails=list(EMAILS))


class Browser:
    """A signed-in browser: a test client with its own cookies and CSRF header."""

    def __init__(self, email: str | None = None):
        from fastapi.testclient import TestClient

        self.client = TestClient(app, base_url="https://testserver")
        if email:
            response = self.client.post(
                "/api/auth/mock-login",
                json={"email": email},
                headers={"Origin": ORIGIN},
            )
            assert response.status_code == 200, response.text

    def chat(self, name: str, *texts: str, **columns) -> str:
        """A chat with these messages, the user's and the answers in turn; returns its id."""
        response = self.client.post(
            "/api/conversation/create",
            json={"name": name, "participants": ["user", "Assistant"]},
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": self.client.cookies.get("csrf_token") or "",
            },
        )
        assert response.status_code == 201, response.text
        conversation_id = response.json()["id"]
        for column, value in columns.items():
            execute(
                f"UPDATE conversations SET {column} = :value WHERE id = :id",
                value=value,
                id=conversation_id,
            )
        for i, content in enumerate(texts):
            add_message(conversation_id, "Assistant" if i % 2 else "user", content)
        return conversation_id

    def search(self, query: str, family_mode: bool = False, **params) -> dict:
        response = self.client.get(
            "/api/conversations/search",
            params={"q": query, **params},
            headers={"X-Family-Mode": "1"} if family_mode else {},
        )
        assert response.status_code == 200, f"{response.status_code} {response.text}"
        return response.json()

    def found(self, query: str, **kwargs) -> list[str]:
        """The names of the chats a search finds."""
        return [chat["name"] for chat in self.search(query, **kwargs)["conversations"]]


def add_message(conversation_id: str, role: str, content: str) -> int:
    _last_id[0] += 1000
    db.create_message(_last_id[0], conversation_id, role, content, _last_id[0] // 1000)
    return _last_id[0]


def test_words():
    browser = Browser(EMAILS[0])
    browser.chat("Trip", "Where can I eat in Lisbon?", "Try the *Time Out* market.")
    browser.chat(
        "Food", "Ein Frühstück in LISBON, bitte", "Gern: ÜBERALL gibt es Pastéis."
    )
    assert browser.found("lisbon") == ["Food", "Trip"], "newest match first"
    assert browser.found("eat LISBON") == ["Trip"], "every word, in any order"
    assert browser.found("lisbon market") == [], "in one message, not in two"
    assert browser.found("sbo") == ["Food", "Trip"], "parts of words"
    assert browser.found("überall") == ["Food"], "umlauts, regardless of case"
    assert browser.found('"in lisbon"') == ["Food", "Trip"]
    assert browser.found('"eat lisbon"') == [], "quoted text as it is"
    assert browser.found('"in lisbon" frühstück') == ["Food"]
    assert browser.found('"in lisbon') == ["Food", "Trip"], "a quote still being typed"


def test_special_characters():
    browser = Browser(EMAILS[0])
    browser.chat("Percent", "It is 100% done")
    browser.chat("Number", "It is 1000 done")
    browser.chat("Snake", "call read_file now")
    browser.chat("Camel", "call readXfile now")
    browser.chat("Path", r"in C:\temp (the old one)")
    assert browser.found("100%") == ["Percent"]
    assert browser.found("read_file") == ["Snake"]
    assert browser.found(r"c:\temp") == ["Path"]
    assert browser.found("(the") == ["Path"]
    assert browser.found("'; DROP TABLE messages; --") == []


def test_kinds_of_messages():
    browser = Browser(EMAILS[0])
    chat = browser.chat("Kinds", "a question", "an answer about herons")
    system = add_message(chat, "system", "Speak like a heron")
    stored = json.dumps(
        {"content": "my heron photo", "attachments": [{"id": "1", "name": "bird.png"}]}
    )
    photo = add_message(chat, "user", stored)
    hits = browser.search("heron")["conversations"][0]["hits"]
    assert [(hit["messageId"], hit["role"]) for hit in hits] == [
        (photo, "user"),
        (system, "system"),
        (system - 1000, "assistant"),
    ], hits
    assert hits[0]["snippet"] == "my heron photo", hits[0]
    assert browser.found("attachments") == [], "not the JSON around the text"


def test_order_and_numbers():
    browser = Browser(EMAILS[0])
    long = browser.chat("Long", *[f"owl number {i}" for i in range(10)])
    browser.chat("Short", "one owl")
    add_message(long, "user", "nothing here")
    result = browser.search("owl")
    assert [c["name"] for c in result["conversations"]] == ["Short", "Long"], (
        "by the newest match, not the newest message"
    )
    found = result["conversations"][1]
    assert found["matches"] == 10 and [h["snippet"] for h in found["hits"]] == [
        "owl number 9",
        "owl number 8",
        "owl number 7",
    ], found
    alone = browser.search("owl", conversation=long)["conversations"]
    assert len(alone) == 1 and len(alone[0]["hits"]) == 10, alone


def test_more_chats_than_shown():
    from backend.services import chat_search

    browser = Browser(EMAILS[0])
    for i in range(chat_search.CONVERSATIONS):
        browser.chat(f"Chat {i}", "a wren")
    assert browser.search("wren")["more"] is False
    browser.chat("One more", "a wren")
    result = browser.search("wren")
    assert result["more"] is True
    names = [chat["name"] for chat in result["conversations"]]
    assert len(names) == chat_search.CONVERSATIONS and names[0] == "One more", names


def test_snippets():
    from backend.services.chat_search import SNIPPET_CHARS, snippet

    assert snippet("short\n\n text", ["text"]) == "short text"
    filler = "word " * 100
    part = snippet(f"{filler}the needle is here {filler}", ["needle"])
    assert part.startswith("…word ") and part.endswith("…"), part
    assert "the needle is here" in part and len(part) <= SNIPPET_CHARS + 2, part
    part = snippet(f"red {filler} the red fox {filler}", ["red", "fox"])
    assert "red fox" in part, part
    assert snippet(f"{filler}the end", ["END"]).endswith("the end")
    # A long text without spaces
    part = snippet("x" * 500 + "needle" + "x" * 500, ["needle"])
    assert "needle" in part and len(part) <= SNIPPET_CHARS + 2, part


def test_messages_that_are_not_shown():
    """Other versions and the messages that follow them are found, each message once."""
    browser = Browser(EMAILS[0])
    chat = browser.chat("Birds", "a plover", "an avocet", "a dunlin", "a curlew")
    first = _last_id[0] - 3000

    def hits(query: str) -> list[tuple]:
        found = browser.search(query, conversation=chat)["conversations"]
        return [
            (hit["messageId"], hit["snippet"], hit["version"], hit["position"])
            for hit in (found[0]["hits"] if found else [])
        ]

    db.update_message(first + 1000, chat, "a godwit", 1, new_version=True)
    assert hits("avocet") == [(first + 1000, "an avocet", 1, 1)]
    assert hits("godwit") == [(first + 1000, "a godwit", None, None)]

    db.update_message(first, chat, "a plover and a ruff", 1, new_version=True, fork=True)
    assert hits("plover") == [(first, "a plover and a ruff", None, None)], (
        "one hit for a message, the version that is shown if it matches"
    )
    assert hits("curlew") == [(first + 3000, "a curlew", 1, None)]
    assert hits("avocet") == [(first + 1000, "an avocet", 1, 1)]
    found = browser.search("ov")["conversations"][0]  # Both versions have it
    assert found["matches"] == 1 and len(found["hits"]) == 1, found

    # Behind two versions: the one that has to be switched first is named
    db.switch_alternative(first, chat, 1)
    db.update_message(first + 2000, chat, "a knot", 1, new_version=True, fork=True)
    assert hits("curlew") == [(first + 3000, "a curlew", 1, None)]
    db.switch_alternative(first, chat, 2)
    assert hits("curlew") == [(first + 3000, "a curlew", 1, None)]
    assert hits("knot") == [(first + 2000, "a knot", 1, None)]
    execute("UPDATE conversations SET hidden = true WHERE id = :id", id=chat)
    assert browser.found("curlew", family_mode=True) == []
    assert Browser(EMAILS[1]).found("curlew") == []


def test_side_chats_and_builders():
    browser = Browser(EMAILS[0])
    main_chat = browser.chat("Main", "a story about storks")
    browser.chat("Side", "what is a stork", parent_id=main_chat, side_chat=True)
    browser.chat("Builder", "make the stork louder", story_of=main_chat)
    assert browser.found("stork") == ["Side", "Main"]


def test_family_mode():
    browser = Browser(EMAILS[0])
    browser.chat("Open", "the party is on Friday")
    hidden = browser.chat("Hidden", "a surprise party", hidden=True)
    assert browser.found("party") == ["Hidden", "Open"]
    assert browser.found("party", family_mode=True) == ["Open"]
    assert browser.found("party", family_mode=True, conversation=hidden) == []


def test_limits():
    browser = Browser(EMAILS[0])
    browser.chat("Letters", "a b c")
    for query in ("", " ", "a", "a b", '"', '""'):
        assert browser.found(query) == [], query
    response = browser.client.get("/api/conversations/search", params={"q": "x" * 201})
    assert response.status_code == 422, response.text


def test_index():
    from sqlalchemy import text

    with db.connection() as conn:
        conn.execute(text("SET LOCAL enable_seqscan = off"))
        plan = "\n".join(
            conn.execute(
                text(
                    "EXPLAIN SELECT id FROM messages m "
                    "WHERE message_search_text(m.content) ILIKE '%lisbon%'"
                )
            ).scalars()
        )
    assert "idx_messages_search_trgm" in plan, plan


def test_too_slow():
    from sqlalchemy.exc import DBAPIError
    from backend.services import chat_search

    class Canceled(Exception):
        sqlstate = "57014"

    class SlowDatabase:
        def connection(self):
            raise DBAPIError("SELECT", {}, Canceled())

    browser = Browser(EMAILS[0])
    chat_search.db = SlowDatabase()
    try:
        response = browser.client.get("/api/conversations/search", params={"q": "owl"})
    finally:
        chat_search.db = db
    assert response.status_code == 503 and "too long" in response.text, response.text


def test_only_the_owner():
    browser, other = Browser(EMAILS[0]), Browser(EMAILS[1])
    chat = browser.chat("Mine", "a kingfisher")
    assert other.found("kingfisher") == []
    assert other.found("kingfisher", conversation=chat) == []

    path, params = "/api/conversations/search", {"q": "kingfisher"}
    assert Browser().client.get(path, params=params).status_code == 401
    guest = Browser()
    response = guest.client.post("/api/auth/guest-login", headers={"Origin": ORIGIN})
    assert response.status_code == 200, response.text
    assert guest.client.get(path, params=params).status_code == 403


TESTS = [
    test_words,
    test_special_characters,
    test_kinds_of_messages,
    test_order_and_numbers,
    test_more_chats_than_shown,
    test_snippets,
    test_messages_that_are_not_shown,
    test_side_chats_and_builders,
    test_family_mode,
    test_limits,
    test_index,
    test_too_slow,
    test_only_the_owner,
]


def main() -> int:
    global app, db
    env_file = dotenv_values(find_dotenv())
    base = os.environ.get("POSTGRES_DB") or env_file.get("POSTGRES_DB") or "llm_chat"
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--database",
        default=f"{base}_search_test",
        help="Test database, created if needed (default: <POSTGRES_DB>_search_test)",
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
        logging.getLogger("search-test"),
    )
    from backend.database import db as database
    from backend.main import app as backend_app

    app, db = backend_app, database
    migrate_schema(db.engine, logging.getLogger("search-test"))
    db.init_tables()

    failures = 0
    for test in TESTS:
        delete_test_users()
        try:
            test()
            print(f"PASS  {test.__name__}")
        except Exception:
            failures += 1
            print(f"FAIL  {test.__name__}")
            traceback.print_exc()
    delete_test_users()
    db.close_all()
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
