#!/usr/bin/env python3
"""
Test of the knowledge base against a real Postgres: the kb_* tools as the model calls them
(through the tool registry), the store underneath and its SQL (search, links, revisions).

Covers: slugs and link parsing; write and read back at once; a second note with the same slug
refused (also when archived); links and backlinks; update (replace, append, title, tags, nothing
to change, content and append together); search by words (German prefixes, title first), exact
text (LIKE wildcards are literal) and tags; archive and restore; two users who can't see each
other's notes and a model that can't choose the user; revisions with the conversation and agent;
parallel tool calls (the same title twice, two appends); deleting a user deletes their notes.
The Knowledge base page: tool results that link the step to their note; edits with a version
check, restoring a version or an archived note, deleting for good; the Obsidian export; the API
(backend/api/knowledge_base.py) through FastAPI's test client, also for guests and other users.
The memory: memory_add (dates, sections, duplicates), memory_replace and memory_remove (a part of
the line, ambiguous or missing parts), the size limits, the note kb_write, kb_update and kb_archive
leave alone and lists and searches leave out, its links. Agents with their own knowledge base
(vaults): the same slug in two vaults, searches and memories that stay in theirs, list_vaults, the
export, the API's vault parameter, /vaults and /memory. The memory review
(backend/services/memory_review.py) against the fake OpenAI server of backend/llm/tests: what it
sends, what it saves (author 'review'), reading every message once, a failure, and which
conversations are due; for an agent that doesn't save on its own, no model: its messages only join its
memory (also through the API), and the consolidation leaves its chats out. The nightly consolidation (backend/services/memory_dream.py) the same way:
the period, the days and their journal notes, the transcript and the changes it is given, the
journal it writes (author 'dream'), memory_dreams, nothing to do, and a failure. Family mode
: notes and #hidden lines hidden from the store, the tools and the API for a device
that hides them, the hidden lines kept on a save, what a hidden chat writes marked, the own
knowledge bases of hidden agents, and the consolidation's rule for hidden chats; agents hiding
content themselves (hide_chat, the hidden parameter) and never changing what the user decided.
The files notes keep (images): kb_write and kb_update with files of the conversation (their names
in the knowledge base, where the text places them, a file kept already, refusals), search, list
and read naming them, read_file from another conversation, vaults and users apart, a deleted
conversation and a deleted note, a file taken away, hidden ones, the export and the API.

It creates the database <POSTGRES_DB>_kb_test if needed (or --database, whose name must contain
"test") and deletes its own test users, so it never touches the real database:

    python backend/services/tests/knowledge_base_test.py

Exit code 0 if every check passed.
"""

import argparse
import asyncio
import io
import json
import logging
import sys
import tempfile
import traceback
import zipfile
from datetime import datetime, timezone
from pathlib import Path

# Make the backend package importable when run as a script
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import delete, func, insert, select  # noqa: E402

from backend import config  # noqa: E402
from backend.catalog import resolver  # noqa: E402
from backend.database.db import Database  # noqa: E402
from backend.database.tables import (
    conversations,
    kb_files,
    kb_note_revisions,
    kb_notes,
    memory_dreams,  # noqa: E402
    messages,
    personas,
    uploaded_files,
    user_settings,
    users,
)
from backend.llm.tools import TOOL_GROUPS, ToolInputError, tools_for_groups  # noqa: E402
from backend.services import knowledge_base  # noqa: E402
from backend.services import knowledge_base_export  # noqa: E402
from backend.services import file_store, file_utils, hidden_content  # noqa: E402
from backend.services.knowledge_base import (
    KBConflict,
    KBNotFound,
    Writer,
    link_targets,
    note_slug,
    slugify,
)  # noqa: E402

TEST_EMAILS = ("kb-test-1@example.com", "kb-test-2@example.com")
CONVERSATION = {"id": "kb-test-conversation", "persona_id": 42}
TEST_PERSONA_PREFIX = "KB test agent"

db: Database = None  # The test database, set in main()
user_ids: list[int] = []


def tools(user_index: int = 0, vault: int = 0):
    return tools_for_groups(
        ["knowledge_base"],
        user_id=user_ids[user_index],
        conversation=CONVERSATION,
        vault=vault,
    )


async def refused(registry, name: str, arguments: dict) -> str:
    """The message of a call the tool must refuse."""
    try:
        result = await registry.call(name, arguments)
    except ToolInputError as e:
        return str(e)
    raise AssertionError(f"{name}({arguments}) should have been refused, got: {result}")


def note_count(user_index: int = 0) -> int:
    with db.connection() as conn:
        return conn.execute(
            select(func.count())
            .select_from(kb_notes)
            .where(kb_notes.c.user_id == user_ids[user_index])
        ).scalar_one()


def cleanup(conn) -> None:
    """Delete the test users with their conversations (deleting a user deletes its notes) and the test agents."""
    test_users = select(users.c.id).where(users.c.email.in_(TEST_EMAILS))
    test_conversations = select(conversations.c.id).where(
        conversations.c.userId.in_(test_users)
    )
    conn.execute(
        delete(messages).where(messages.c.conversationId.in_(test_conversations))
    )
    conn.execute(delete(uploaded_files).where(uploaded_files.c.user_id.in_(test_users)))
    conn.execute(delete(conversations).where(conversations.c.userId.in_(test_users)))
    conn.execute(delete(users).where(users.c.email.in_(TEST_EMAILS)))
    conn.execute(
        delete(personas).where(personas.c.name.startswith(TEST_PERSONA_PREFIX))
    )


def reset() -> None:
    """Fresh test users (deleting a user deletes its notes, revisions and links)."""
    with db.connection() as conn:
        cleanup(conn)
        user_ids[:] = [
            conn.execute(
                insert(users).values(email=email, name="KB test").returning(users.c.id)
            ).scalar_one()
            for email in TEST_EMAILS
        ]


# =========================================================================
# Tests
# =========================================================================


async def test_slugs_and_links():
    assert slugify("Größe & Gewicht") == "groesse-gewicht"
    assert slugify("Café Münster_2026") == "cafe-muenster-2026"
    assert slugify("  --Project   Apollo!-- ") == "project-apollo"
    assert slugify("日本語") == "" and note_slug("日本語").startswith("note-")
    assert len(slugify("x" * 200)) == knowledge_base.MAX_SLUG_CHARS
    content = (
        "See [[Project Apollo]], [[budget|the budget]], [[plan#step 2]] and [[Budget]] again. "
        "[x](other-note.md) [y](https://example.org/a.md) [z](#heading) [w](folder/Some%20Note.md#part) "
        "[v](mailto:a@b.c)"
    )
    assert link_targets(content) == [
        "project-apollo",
        "budget",
        "plan",
        "other-note",
        "some-note",
    ], link_targets(content)
    # [[...]] in code is text, also in a code block that isn't closed
    assert link_targets("A `[[x]]` b\n```\n[[y]]\n```\n[[z]] ~~~\n[[w]]") == ["z"]
    # A file a note places is no link to a note
    assert link_targets(
        "![[red-fox.png]] ![a fox](red-fox-2.JPG) [[report.pdf|the report]] ![[Some note]] "
        "[[v1.2 plan]] [n](other.md)"
    ) == ["some-note", "v1-2-plan", "other"]


async def test_write_and_read_back():
    kb = tools()
    result = await kb.call(
        "kb_write",
        {
            "title": "Project Apollo",
            "content": "# Project Apollo\nGoal: the moon. Costs are in [[Budget]].",
            "description": "The user's space project.",
            "tags": ["Work", "#space", "work"],
        },
    )
    assert "**project-apollo**" in result and "[[project-apollo]]" in result, result
    read = await kb.call("kb_read", {"note": "project-apollo"})
    assert read.startswith("# Project Apollo\n"), read
    assert read.count("# Project Apollo") == 1, (
        "the repeated title heading is dropped from the content"
    )
    assert (
        "tags: work, space" in read and "Description: The user's space project." in read
    ), read
    assert (
        "Goal: the moon." in read and "Links to: [[budget]] (no such note yet)" in read
    ), read
    # By title, by a slug-like form and as a [[link]]
    for ref in ("Project Apollo", "project apollo", "[[project-apollo]]"):
        assert (await kb.call("kb_read", {"note": ref})).startswith(
            "# Project Apollo"
        ), ref


async def test_same_slug_is_refused():
    kb = tools()
    await kb.call("kb_write", {"title": "Project Apollo", "content": "First."})
    message = await refused(
        kb, "kb_write", {"title": "project apollo!", "content": "Second."}
    )
    assert "exists already" in message and "kb_update" in message, message
    assert note_count() == 1
    await kb.call("kb_archive", {"note": "project-apollo"})
    message = await refused(
        kb, "kb_write", {"title": "Project Apollo", "content": "Third."}
    )
    assert "(archived)" in message, message
    for arguments in (
        {"title": " ", "content": "x"},
        {"title": "T", "content": "  "},
        {"title": "T", "content": "x", "tags": [f"t{i}" for i in range(21)]},
        {"title": "T", "content": "x" * (knowledge_base.MAX_CONTENT_CHARS + 1)},
    ):
        await refused(kb, "kb_write", arguments)
    assert note_count() == 1


async def test_links_and_backlinks():
    kb = tools()
    await kb.call(
        "kb_write", {"title": "Project Apollo", "content": "Costs: [[budget]]."}
    )
    await kb.call(
        "kb_write",
        {"title": "Budget", "content": "Money for [[Project Apollo|Apollo]]."},
    )
    apollo = await kb.call("kb_read", {"note": "project-apollo"})
    assert (
        "Links to: [[budget]] Budget" in apollo
        and "Linked from: [[budget]] Budget" in apollo
    ), apollo
    # Replacing the content rebuilds the links; an archived note no longer counts as a backlink
    await kb.call("kb_update", {"note": "budget", "content": "No links any more."})
    assert "Linked from" not in await kb.call("kb_read", {"note": "project-apollo"})
    await kb.call(
        "kb_update", {"note": "budget", "append": "Back to [[project-apollo]]."}
    )
    assert "Linked from: [[budget]]" in await kb.call(
        "kb_read", {"note": "project-apollo"}
    )
    await kb.call("kb_archive", {"note": "budget"})
    apollo = await kb.call("kb_read", {"note": "project-apollo"})
    assert "Linked from" not in apollo and "[[budget]] Budget (archived)" in apollo, (
        apollo
    )


async def test_update():
    kb = tools()
    await kb.call(
        "kb_write", {"title": "Groceries", "content": "- milk", "tags": ["home"]}
    )
    result = await kb.call("kb_update", {"note": "groceries", "append": "- bread"})
    assert "appended 7 characters" in result, result
    assert "- milk\n\n- bread" in await kb.call("kb_read", {"note": "groceries"})
    result = await kb.call(
        "kb_update",
        {
            "note": "groceries",
            "title": "Shopping list",
            "tags": [],
            "description": "What to buy.",
        },
    )
    assert (
        'title → "Shopping list"' in result
        and "tags → []" in result
        and "description changed" in result
    ), result
    read = await kb.call("kb_read", {"note": "groceries"})
    assert read.startswith("# Shopping list\nslug: groceries | tags: none"), read
    assert "nothing was changed" in await kb.call(
        "kb_update", {"note": "groceries", "title": "Shopping list"}
    )
    assert "either content" in await refused(
        kb, "kb_update", {"note": "groceries", "content": "a", "append": "b"}
    )
    assert "Nothing to change" in await refused(kb, "kb_update", {"note": "groceries"})
    assert "There is no note" in await refused(
        kb, "kb_update", {"note": "nope", "append": "x"}
    )


async def test_search():
    kb = tools()
    await kb.call(
        "kb_write",
        {
            "title": "Katzenfutter",
            "content": "Die Katzen mögen Thunfisch, 100% sicher.",
            "tags": ["haustiere"],
        },
    )
    await kb.call(
        "kb_write",
        {
            "title": "Holiday plans",
            "content": "Rome in May; the cat stays with the neighbours.",
            "tags": ["travel"],
        },
    )
    await kb.call(
        "kb_write",
        {"title": "Cat vet", "content": "Dr. Weber, Tuesdays.", "tags": ["haustiere"]},
    )

    result = await kb.call("kb_search", {"query": "katze"})
    assert "**katzenfutter**" in result and "[matched: words]" in result, result
    result = await kb.call("kb_search", {"query": "cat"})
    assert result.index("**cat-vet**") < result.index("**holiday-plans**"), (
        "a title match ranks first: " + result
    )
    result = await kb.call("kb_search", {"exact": ["thunfisch"]})
    assert "**katzenfutter**" in result and "> Die Katzen mögen Thunfisch" in result, (
        result
    )
    assert "**katzenfutter**" in await kb.call("kb_search", {"exact": ["100%"]})
    # LIKE wildcards are literal: "1_0" must not match "100", "%" alone matches no note without one
    assert (await kb.call("kb_search", {"exact": ["1_0"]})).startswith("No notes found")
    assert "**holiday-plans**" not in await kb.call("kb_search", {"exact": ["%"]})
    result = await kb.call("kb_search", {"tags": ["haustiere"]})
    assert (
        "**katzenfutter**" in result
        and "**cat-vet**" in result
        and "holiday" not in result
    ), result
    result = await kb.call(
        "kb_search", {"query": "rome", "exact": ["neighbours"], "tags": ["travel"]}
    )
    assert "[matched: words+exact+tags]" in result, result
    assert "at least one" in await refused(kb, "kb_search", {"query": "!?"})
    assert (await kb.call("kb_search", {"query": "zebra"})).startswith("No notes found")


async def test_list():
    kb = tools()
    assert "empty" in await kb.call("kb_list", {})
    for i in range(3):
        await kb.call(
            "kb_write",
            {
                "title": f"Note {i}",
                "content": "x",
                "tags": ["a"] + (["b"] if i else []),
            },
        )
    result = await kb.call("kb_list", {})
    assert result.startswith("3 note(s)") and result.index("note-2") < result.index(
        "note-0"
    ), result
    assert "Tags in use: a (3), b (2)" in result, result
    result = await kb.call("kb_list", {"tag": "b", "max_results": 1})
    assert result.startswith(
        "2 note(s) with the tag 'b', the 1 most recently updated:"
    ), result


async def test_archive_and_restore():
    kb = tools()
    await kb.call("kb_write", {"title": "Old idea", "content": "Something outdated."})
    assert "Archived note **old-idea**" in await kb.call(
        "kb_archive", {"note": "old-idea", "reason": "Outdated"}
    )
    assert "was archived already" in await kb.call("kb_archive", {"note": "old-idea"})
    assert "empty" in await kb.call("kb_list", {})
    assert (await kb.call("kb_search", {"query": "outdated"})).startswith(
        "No notes found"
    )
    assert "Archived:" in await kb.call("kb_read", {"note": "old-idea"})
    assert "restored from the archive" in await kb.call(
        "kb_update", {"note": "old-idea", "append": "Still useful."}
    )
    assert "**old-idea**" in await kb.call("kb_list", {})


async def test_users_are_separate():
    mine, theirs = tools(0), tools(1)
    await mine.call("kb_write", {"title": "Secret plan", "content": "Only mine."})
    assert "There is no note" in await refused(
        theirs, "kb_read", {"note": "secret-plan"}
    )
    assert "empty" in await theirs.call("kb_list", {})
    assert (await theirs.call("kb_search", {"query": "secret"})).startswith(
        "No notes found"
    )
    # The other user may use the same title; the model can't pick the user
    await theirs.call("kb_write", {"title": "Secret plan", "content": "Mine too."})
    for tool in mine:
        assert (
            "user_id" not in tool.parameters["properties"]
            and "writer" not in tool.parameters["properties"]
        )
    await theirs.call(
        "kb_update",
        {"note": "secret-plan", "append": "Hacked?", "user_id": user_ids[0]},
    )
    assert "Hacked?" not in await mine.call("kb_read", {"note": "secret-plan"})
    assert note_count(0) == 1 and note_count(1) == 1
    # Guests and requests without a user get no knowledge base
    assert (
        len(tools_for_groups(["knowledge_base"], user_id=user_ids[0], guest=True)) == 0
    )
    assert len(tools_for_groups(["knowledge_base"])) == 0


async def test_revisions():
    kb = tools()
    await kb.call("kb_write", {"title": "Diary", "content": "Day 1."})
    await kb.call("kb_update", {"note": "diary", "append": "Day 2."})
    await kb.call("kb_update", {"note": "diary", "append": "Day 3."})
    await kb.call("kb_archive", {"note": "diary", "reason": "  Done   with it "})
    await kb.call(
        "kb_update", {"note": "diary", "title": "Diary"}
    )  # no change, but restores it
    with db.connection() as conn:
        rows = (
            conn.execute(
                select(kb_note_revisions)
                .join(kb_notes, kb_notes.c.id == kb_note_revisions.c.note_id)
                .where(kb_notes.c.user_id == user_ids[0])
                .order_by(kb_note_revisions.c.id)
            )
            .mappings()
            .all()
        )
    assert [row["action"] for row in rows] == [
        "create",
        "update",
        "update",
        "archive",
        "update",
    ], rows
    assert (
        rows[0]["content"] == "Day 1."
        and rows[2]["content"] == "Day 1.\n\nDay 2.\n\nDay 3."
    )
    assert [row["status"] for row in rows][-2:] == ["archived", "active"]
    assert rows[3]["reason"] == "Done with it"
    assert all(
        row["author"] == "agent"
        and row["conversation_id"] == CONVERSATION["id"]
        and row["persona_id"] == CONVERSATION["persona_id"]
        for row in rows
    )


async def test_parallel_tool_calls():
    kb = tools()
    results = await asyncio.gather(
        *(
            kb.call("kb_write", {"title": "Race", "content": f"Writer {i}"})
            for i in range(2)
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(result, str) for result in results) == 1, results
    assert all(
        isinstance(result, str) or "exists already" in str(result) for result in results
    ), results
    await asyncio.gather(
        *(
            kb.call("kb_update", {"note": "race", "append": f"Line {i}"})
            for i in range(5)
        )
    )
    read = await kb.call("kb_read", {"note": "race"})
    assert all(f"Line {i}" in read for i in range(5)), read


async def test_deleting_a_user_deletes_the_notes():
    kb = tools()
    await kb.call("kb_write", {"title": "A", "content": "[[b]]"})
    with db.connection() as conn:
        conn.execute(delete(users).where(users.c.id == user_ids[0]))
    assert note_count(0) == 0


async def test_tool_results_link_to_their_note():
    from backend.llm.agent_loop import _step_metadata
    from backend.llm.tools import format_tool_output

    kb = tools()
    result = await kb.call(
        "kb_write", {"title": "Project Apollo", "content": "Goal: the moon."}
    )
    assert result.metadata == {"kbNote": "project-apollo"} and _step_metadata(
        result
    ) == {"kbNote": "project-apollo"}
    assert type(format_tool_output(result)) is str, "the model gets a plain string"
    for name, arguments in (
        ("kb_read", {"note": "Project Apollo"}),
        ("kb_update", {"note": "project-apollo", "append": "x"}),
        ("kb_archive", {"note": "project-apollo"}),
    ):
        assert (await kb.call(name, arguments)).metadata == {
            "kbNote": "project-apollo"
        }, name
    assert _step_metadata(await kb.call("kb_list", {})) is None


async def test_page_edits_and_versions():
    kb = tools()
    page = Writer(user_ids[0], author="user")
    await kb.call(
        "kb_write", {"title": "Boat", "content": "Length 6 m.", "tags": ["boat"]}
    )
    version = knowledge_base.get_note(user_ids[0], "boat")["version"]
    # The agent appends while the user edits: the user's save is refused, then saved on the new version
    await kb.call("kb_update", {"note": "boat", "append": "Made of oak."})
    try:
        knowledge_base.update_note(
            page, "boat", content="Length 7 m.", title="Boat", base_version=version
        )
        raise AssertionError("an edit on an old version must be refused")
    except KBConflict as e:
        assert e.version > version
        version = e.version
    note, changes = knowledge_base.update_note(
        page,
        "boat",
        content="Length 7 m.",
        title="Boat",
        description="",
        tags=["boat", "project"],
        base_version=version,
    )
    assert changes and note["version"] > version and note["content"] == "Length 7 m."
    revisions = knowledge_base.list_revisions(user_ids[0], "boat")
    assert [r["action"] for r in revisions] == ["update", "update", "create"], revisions
    assert [r["author"] for r in revisions] == ["user", "agent", "agent"]
    assert (
        revisions[1]["persona_id"] == CONVERSATION["persona_id"]
        and revisions[0]["conversation_id"] is None
    )
    assert revisions[1]["conversation_name"] is None, (
        "the test conversation doesn't exist"
    )
    # Restoring the first version adds a new one with a reason; the history keeps everything
    first = knowledge_base.get_revision(user_ids[0], "boat", revisions[-1]["id"])
    assert first["content"] == "Length 6 m." and first["tags"] == ["boat"]
    note, changes = knowledge_base.restore_revision(
        page, "boat", first["id"], base_version=note["version"]
    )
    assert note["content"] == "Length 6 m." and note["tags"] == ["boat"] and changes
    latest = knowledge_base.list_revisions(user_ids[0], "boat")[0]
    assert (
        latest["reason"].startswith("Restored the version of ")
        and latest["author"] == "user"
    ), latest
    try:
        knowledge_base.get_revision(user_ids[1], "boat", first["id"])
        raise AssertionError("another user's note must not be found")
    except KBNotFound:
        pass
    # Archive and restore unchanged; deleting for good removes the note and its versions
    knowledge_base.archive_note(page, "boat")
    assert knowledge_base.list_notes(user_ids[0], status="archived")["total"] == 1
    assert knowledge_base.count_notes(user_ids[0]) == {"active": 0, "archived": 1}
    note, restored = knowledge_base.restore_note(page, "boat")
    assert restored and note["status"] == "active" and note["content"] == "Length 6 m."
    assert knowledge_base.list_revisions(user_ids[0], "boat")[0]["action"] == "restore"
    assert knowledge_base.restore_note(page, "boat")[1] is False
    assert knowledge_base.delete_note(user_ids[0], "boat") == "boat"
    with db.connection() as conn:
        assert (
            conn.execute(
                select(func.count()).select_from(kb_note_revisions)
            ).scalar_one()
            == 0
        )
    assert note_count() == 0


async def test_obsidian_export():
    kb = tools()
    page = Writer(user_ids[0], author="user")
    await kb.call(
        "kb_write",
        {
            "title": "Project Apollo",
            "description": 'The "moon" plan: yes',
            "content": "# Project Apollo\nSee [[Budget Plan]], [[budget-plan#costs|costs]], "
            "[[budget-plan]], [old](Old%20Idea.md#top), [web](https://x.org/a.md) and ![i](pic.png).\n"
            "```\n[[Budget Plan]]\n```",
            "tags": ["space", "2026", "a.b c"],
        },
    )
    await kb.call("kb_write", {"title": "Old idea", "content": "Outdated."})
    await kb.call("kb_archive", {"note": "old-idea"})
    data, count = knowledge_base_export.export_vault(user_ids[0])
    assert count == 2
    archive = zipfile.ZipFile(io.BytesIO(data))
    assert sorted(archive.namelist()) == [
        "knowledge-base/",
        "knowledge-base/archive/old-idea.md",
        "knowledge-base/project-apollo.md",
    ], archive.namelist()
    apollo = archive.read("knowledge-base/project-apollo.md").decode("utf-8")
    header, body = apollo.split("\n---\n", 1)
    assert header.startswith(
        '---\ntitle: "Project Apollo"\naliases:\n  - "Project Apollo"\n'
    ), header
    assert 'description: "The \\"moon\\" plan: yes"' in header, header
    assert 'tags:\n  - "space"\n  - "tag-2026"\n  - "a-b-c"' in header, header
    assert "\ncreated: 20" in header and "\nupdated: 20" in header, header
    assert body.startswith("\n# Project Apollo\n\nSee "), body
    assert body.count("# Project Apollo") == 1, body
    assert (
        "[[budget-plan|Budget Plan]], [[budget-plan#costs|costs]], [[budget-plan]], [old](old-idea.md#top), "
        "[web](https://x.org/a.md) and ![i](pic.png).\n```\n[[Budget Plan]]\n```"
    ) in body, body
    assert (
        knowledge_base_export.obsidian_tag("1984") == "tag-1984"
        and knowledge_base_export.obsidian_tag("#!") is None
    )
    assert knowledge_base_export.obsidian_tag("projekt/größe") == "projekt/größe"
    # Times in the user's time zone (Obsidian reads them as local time), UTC for an unknown zone
    berlin = knowledge_base_export.time_zone("Europe/Berlin")
    assert (
        knowledge_base_export.time_zone("Mars/Olympus") is None
        and knowledge_base_export.time_zone("../etc") is None
    )
    note = {
        "slug": "t",
        "title": "T",
        "content": "x",
        "status": "active",
        "tags": [],
        "created_at": datetime(2026, 1, 15, 12, 0, 5, 123),
        "updated_at": datetime(2026, 7, 1, 23, 30),
    }
    assert (
        "created: 2026-01-15T13:00:05\nupdated: 2026-07-02T01:30:00"
        in knowledge_base_export.note_markdown(note, berlin)
    )
    assert "created: 2026-01-15T12:00:05\n" in knowledge_base_export.note_markdown(note)
    # Another user's export has none of these notes, and an empty knowledge base is an empty vault
    data, count = knowledge_base_export.export_vault(user_ids[1])
    assert count == 0 and zipfile.ZipFile(io.BytesIO(data)).namelist() == [
        "knowledge-base/"
    ]
    knowledge_base.delete_note(page.user_id, "old-idea")


async def test_api():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.api import knowledge_base as kb_api
    from backend.security.auth import get_current_user

    current = {"user": {"user_id": user_ids[0], "is_guest": False}}
    app = FastAPI()
    app.include_router(kb_api.router)
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    client = TestClient(app)

    assert client.get("/api/kb/notes").json() == {
        "notes": [],
        "total": 0,
        "tags": [],
        "counts": {"active": 0, "archived": 0},
    }
    response = client.post(
        "/api/kb/notes",
        json={
            "title": "Seeschwalbe",
            "content": "A boat. See [[sail]].",
            "description": "The boat",
            "tags": ["Boat"],
        },
    )
    assert response.status_code == 201, response.text
    note = response.json()
    assert (
        note["slug"] == "seeschwalbe"
        and note["tags"] == ["boat"]
        and note["version"] > 0
    )
    assert note["links"] == [{"slug": "sail", "title": None, "status": None}]
    assert (
        note["revisions"][0]["author"] == "user"
        and note["revisions"][0]["action"] == "create"
    )
    response = client.post(
        "/api/kb/notes", json={"title": "seeschwalbe!", "content": "x"}
    )
    assert (
        response.status_code == 409 and response.json()["detail"]["code"] == "exists"
    ), response.text
    assert response.json()["detail"]["slug"] == "seeschwalbe"
    assert (
        client.post("/api/kb/notes", json={"title": " ", "content": "x"}).json()[
            "detail"
        ]["code"]
        == "invalid"
    )

    # An edit on an old version: 409 conflict with the version now, then saved on it
    await tools().call(
        "kb_update", {"note": "seeschwalbe", "append": "Agent was here."}
    )
    edit = {
        "title": "Seeschwalbe",
        "content": "A boat, 6 m.",
        "description": None,
        "tags": ["boat"],
        "baseVersion": note["version"],
    }
    response = client.put("/api/kb/notes/seeschwalbe", json=edit)
    assert (
        response.status_code == 409 and response.json()["detail"]["code"] == "conflict"
    ), response.text
    edit["baseVersion"] = response.json()["detail"]["version"]
    note = client.put("/api/kb/notes/seeschwalbe", json=edit).json()
    assert (
        note["content"] == "A boat, 6 m."
        and note["description"] is None
        and note["links"] == []
    )
    assert [r["author"] for r in note["revisions"]] == ["user", "agent", "user"]

    hits = client.get("/api/kb/search", params={"q": "boa"}).json()
    assert [hit["slug"] for hit in hits] == ["seeschwalbe"] and hits[0]["matched"], hits
    assert client.get("/api/kb/search", params={"q": "?!"}).json() == []

    first = note["revisions"][-1]
    revision = client.get(f"/api/kb/notes/seeschwalbe/revisions/{first['id']}").json()
    assert (
        revision["content"] == "A boat. See [[sail]]."
        and revision["description"] == "The boat"
    )
    note = client.post(
        f"/api/kb/notes/seeschwalbe/revisions/{first['id']}/restore",
        json={"baseVersion": note["version"]},
    ).json()
    assert (
        note["content"] == "A boat. See [[sail]]." and note["description"] == "The boat"
    )
    assert note["revisions"][0]["reason"].startswith("Restored the version of ")

    note = client.post(
        "/api/kb/notes/seeschwalbe/archive", json={"reason": "Sold"}
    ).json()
    assert note["status"] == "archived" and note["revisions"][0]["reason"] == "Sold"
    listing = client.get("/api/kb/notes", params={"status": "archived"}).json()
    assert [n["slug"] for n in listing["notes"]] == ["seeschwalbe"] and listing[
        "counts"
    ] == {"active": 0, "archived": 1}
    assert client.get("/api/kb/search", params={"q": "boat"}).json() == []
    assert (
        len(
            client.get(
                "/api/kb/search", params={"q": "boat", "status": "archived"}
            ).json()
        )
        == 1
    )
    assert client.post("/api/kb/notes/seeschwalbe/restore").json()["status"] == "active"

    response = client.get("/api/kb/export", params={"tz": "Europe/Berlin"})
    assert (
        response.status_code == 200
        and response.headers["content-type"] == "application/zip"
    )
    assert 'filename="knowledge-base-' in response.headers["content-disposition"]
    assert (
        "knowledge-base/seeschwalbe.md"
        in zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    )

    # Another user and a guest don't reach the note
    current["user"] = {"user_id": user_ids[1], "is_guest": False}
    assert client.get("/api/kb/notes/seeschwalbe").status_code == 404
    assert client.delete("/api/kb/notes/seeschwalbe").status_code == 404
    current["user"] = {"user_id": user_ids[1], "is_guest": True}
    assert client.get("/api/kb/notes").status_code == 403
    current["user"] = {"user_id": user_ids[0], "is_guest": False}
    assert client.delete("/api/kb/notes/seeschwalbe").status_code == 204
    assert (
        client.get("/api/kb/notes/seeschwalbe").json()["detail"]["code"] == "not_found"
    )


def memory_text(user_index: int = 0, vault: int = 0) -> str:
    memory = knowledge_base.get_memory(user_ids[user_index], vault)
    return memory["content"] if memory else ""


async def test_memory():
    kb = tools()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    assert knowledge_base.get_memory(user_ids[0]) is None
    result = await kb.call("memory_add", {"text": "Likes tea"})
    assert result.startswith("Added the line.") and "1 of 200 lines" in result, result
    assert result.metadata == {"kbNote": "memory"}
    assert memory_text() == f"- Likes tea ({today})"
    # The same line again (also with a bullet and a date of its own) changes nothing
    assert "already" in await kb.call(
        "memory_add", {"text": "- likes tea (2025-01-01)"}
    )
    # Sections: made once, lines go under them, without a section at the end
    await kb.call("memory_add", {"text": "Name: Alex", "section": "About the user"})
    await kb.call(
        "memory_add", {"text": "Has a cat, Mila", "section": "## about the user"}
    )
    await kb.call("memory_add", {"text": "Answers in German", "section": "Preferences"})
    await kb.call("memory_add", {"text": "Works on [[project-apollo]]"})
    assert memory_text() == (
        f"- Likes tea ({today})\n- Works on [[project-apollo]] ({today})\n\n"
        f"## About the user\n- Name: Alex ({today})\n- Has a cat, Mila ({today})\n\n"
        f"## Preferences\n- Answers in German ({today})"
    ), memory_text()
    # Replace and remove by a part of the line; ambiguous and missing parts are refused
    await kb.call(
        "memory_replace", {"line": "likes TEA", "text": "Likes green tea, no sugar"}
    )
    assert (
        f"- Likes green tea, no sugar ({today})" in memory_text()
        and "- Likes tea" not in memory_text()
    )
    assert "5 lines of the memory contain" in await refused(
        kb, "memory_replace", {"line": "(" + today, "text": "x"}
    )
    assert "No line" in await refused(kb, "memory_remove", {"line": "coffee"})
    assert "No line" in await refused(kb, "memory_remove", {"line": "Preferences"}), (
        "headings are not lines"
    )
    result = await kb.call("memory_remove", {"line": "German"})
    assert "Answers in German" in result and "## Preferences" not in memory_text(), (
        "an empty section goes too"
    )
    await refused(kb, "memory_add", {"text": " "})
    assert "note" in await refused(
        kb, "memory_add", {"text": "x" * (knowledge_base.MEMORY_LINE_CHARS + 1)}
    )
    # Lists and searches leave the memory out; the other tools leave it alone; kb_read shows it
    await kb.call("kb_write", {"title": "Project Apollo", "content": "The moon."})
    assert "memory" not in await kb.call("kb_list", {})
    assert "memory" not in (await kb.call("kb_search", {"query": "cat"})).lower()
    assert knowledge_base.count_notes(user_ids[0]) == {"active": 1, "archived": 0}
    assert "reserved" in await refused(
        kb, "kb_write", {"title": "Memory", "content": "x"}
    )
    assert "line by line" in await refused(
        kb, "kb_update", {"note": "memory", "append": "x"}
    )
    assert "line by line" in await refused(kb, "kb_archive", {"note": "Memory"})
    assert "Has a cat, Mila" in await kb.call("kb_read", {"note": "memory"})
    assert "Linked from: [[memory]] Memory" in await kb.call(
        "kb_read", {"note": "project-apollo"}
    )
    # The user may edit it on the page (not archive it); every change is a revision
    page = Writer(user_ids[0], author="user")
    note, _ = knowledge_base.update_note(
        page, "memory", content="- Edited by hand", title="Memory"
    )
    assert note["content"] == "- Edited by hand"
    try:
        knowledge_base.archive_note(page, "memory")
        raise AssertionError("the memory must not be archived")
    except knowledge_base.KBError as e:
        assert "delete" in str(e)
    authors = [
        r["author"] for r in knowledge_base.list_revisions(user_ids[0], "memory")
    ]
    assert authors[0] == "user" and set(authors[1:]) == {"agent"}, authors


async def test_memory_limits():
    kb = tools()
    saved = knowledge_base.MEMORY_MAX_LINES, knowledge_base.MEMORY_MAX_CHARS
    knowledge_base.MEMORY_MAX_LINES, knowledge_base.MEMORY_MAX_CHARS = 3, 10_000
    try:
        await kb.call("memory_add", {"text": "One"})
        await kb.call("memory_add", {"text": "Two", "section": "S"})
        result = await kb.call("memory_add", {"text": "Three"})
        assert "3 of 3 lines" in result and "nearly full" in result, result
        message = await refused(kb, "memory_add", {"text": "Four"})
        assert "full" in message and "nothing was changed" in message, message
        assert (
            "Four" not in memory_text()
            and knowledge_base.memory_usage(memory_text())[0] == 3
        )
        # Replacing a line keeps the count; characters count too
        await kb.call("memory_replace", {"line": "Three", "text": "Three and four"})
        knowledge_base.MEMORY_MAX_CHARS = len(memory_text()) + 5
        assert "full" in await refused(
            kb, "memory_replace", {"line": "One", "text": "One" * 10}
        )
    finally:
        knowledge_base.MEMORY_MAX_LINES, knowledge_base.MEMORY_MAX_CHARS = saved


async def test_vaults():
    shared, own = tools(vault=0), tools(vault=7)
    await shared.call(
        "kb_write", {"title": "Project Apollo", "content": "Shared: the moon."}
    )
    result = await own.call(
        "kb_write", {"title": "Project Apollo", "content": "Own: therapy goals."}
    )
    assert result.metadata == {"kbNote": "project-apollo", "kbVault": 7}, (
        "the same slug in another vault"
    )
    assert "Shared" in await shared.call("kb_read", {"note": "project-apollo"})
    assert "Own" in await own.call("kb_read", {"note": "project-apollo"})
    assert "No notes" in await shared.call("kb_search", {"query": "therapy"})
    assert "therapy" in await own.call("kb_search", {"query": "therapy"})
    await own.call("memory_add", {"text": "Own memory line"})
    assert memory_text(vault=0) == "" and "Own memory line" in memory_text(vault=7)
    assert (await own.call("memory_remove", {"line": "Own memory"})).metadata == {
        "kbNote": "memory",
        "kbVault": 7,
    }
    await own.call("memory_add", {"text": "Again"})
    vaults = knowledge_base.list_vaults(user_ids[0])
    assert vaults == [
        {"vault": 0, "active": 1, "archived": 0, "memory_lines": 0},
        {"vault": 7, "active": 1, "archived": 0, "memory_lines": 1},
    ], vaults
    data, count = knowledge_base_export.export_vault(user_ids[0], vault=7)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert count == 2 and sorted(names) == [
        "knowledge-base/",
        "knowledge-base/memory.md",
        "knowledge-base/project-apollo.md",
    ], names
    assert (
        "Own:"
        in zipfile.ZipFile(io.BytesIO(data))
        .read("knowledge-base/project-apollo.md")
        .decode()
    )
    assert knowledge_base_export.file_name(None, "Gesprächsbegleiter").startswith(
        "knowledge-base-gespraechsbegleiter-"
    )
    # Another user's vault 7 is empty
    assert knowledge_base.list_vaults(user_ids[1]) == []


def add_persona(
    name: str,
    tools_: list,
    own_memory: bool = False,
    enabled: bool = True,
    auto_memory: bool = True,
) -> int:
    with db.connection() as conn:
        return conn.execute(
            insert(personas)
            .values(
                name=f"{TEST_PERSONA_PREFIX} {name}",
                system_prompt="You help.",
                tools=tools_,
                own_memory=own_memory,
                enabled=enabled,
                auto_memory=auto_memory,
            )
            .returning(personas.c.id)
        ).scalar_one()


async def test_api_vaults_and_memory():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.api import knowledge_base as kb_api
    from backend.catalog import resolver
    from backend.security.auth import get_current_user

    saved = kb_api.db, resolver.db
    kb_api.db = resolver.db = db
    try:
        current = {"user": {"user_id": user_ids[0], "is_guest": False}}
        app = FastAPI()
        app.include_router(kb_api.router)
        app.dependency_overrides[get_current_user] = lambda: current["user"]
        client = TestClient(app)

        therapist = add_persona("Companion", ["knowledge_base"], own_memory=True)
        add_persona("Shared", ["knowledge_base"])
        gone = add_persona("Gone", ["knowledge_base"], own_memory=True, enabled=False)
        await tools(vault=gone).call("kb_write", {"title": "Left over", "content": "x"})
        vaults = client.get("/api/kb/vaults").json()
        by_id = {vault["id"]: vault for vault in vaults}
        assert vaults[0]["id"] == 0 and vaults[0]["personaId"] is None, vaults
        assert (
            by_id[therapist]["personaName"] == f"{TEST_PERSONA_PREFIX} Companion"
            and by_id[therapist]["available"]
        )
        assert by_id[gone]["available"] is False and by_id[gone]["active"] == 1, (
            "a disabled agent's notes stay"
        )
        assert len(vaults) == 3, "the agent without own memory has no vault"

        assert client.get("/api/kb/memory").json() == {
            "note": None,
            "lines": 0,
            "chars": 0,
            "maxLines": 200,
            "maxChars": 20000,
        }
        await tools(vault=therapist).call(
            "memory_add", {"text": "Goal: sleep better", "section": "Goals"}
        )
        memory = client.get("/api/kb/memory", params={"vault": therapist}).json()
        assert memory["lines"] == 1 and memory["note"]["slug"] == "memory", memory
        assert memory["note"]["revisions"][0]["author"] == "agent"
        assert client.get("/api/kb/memory").json()["note"] is None, (
            "the shared memory is still empty"
        )
        # Notes of a vault; an unknown vault is 404
        response = client.post(
            "/api/kb/notes",
            params={"vault": therapist},
            json={"title": "Sleep", "content": "x"},
        )
        assert response.status_code == 201, response.text
        assert client.get("/api/kb/notes/sleep").status_code == 404
        assert (
            client.get("/api/kb/notes/sleep", params={"vault": therapist}).status_code
            == 200
        )
        assert client.get("/api/kb/notes", params={"vault": 999999}).status_code == 404
        listing = client.get("/api/kb/notes", params={"vault": therapist}).json()
        assert [n["slug"] for n in listing["notes"]] == ["sleep"], (
            "the memory is not in the list"
        )
        # The page edits the memory like a note, but can't archive it or make a second one
        edit = {
            "title": "Memory",
            "content": "## Goals\n- Sleep 8 hours",
            "tags": [],
            "baseVersion": memory["note"]["version"],
        }
        response = client.put(
            "/api/kb/notes/memory", params={"vault": therapist}, json=edit
        )
        assert (
            response.status_code == 200
            and response.json()["content"] == edit["content"]
        ), response.text
        assert (
            client.post(
                "/api/kb/notes/memory/archive", params={"vault": therapist}
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/kb/notes", json={"title": "memory", "content": "x"}
            ).status_code
            == 400
        )
        response = client.get("/api/kb/export", params={"vault": therapist})
        assert (
            'filename="knowledge-base-kb-test-agent-companion-'
            in response.headers["content-disposition"]
        )
        assert (
            client.delete(
                "/api/kb/notes/memory", params={"vault": therapist}
            ).status_code
            == 204
        )
        assert (
            client.get("/api/kb/memory", params={"vault": therapist}).json()["note"]
            is None
        )
        # Another user has the agent's vault, but empty
        current["user"] = {"user_id": user_ids[1], "is_guest": False}
        assert (
            client.get("/api/kb/notes/sleep", params={"vault": therapist}).status_code
            == 404
        )
    finally:
        kb_api.db, resolver.db = saved


async def test_memory_review():
    import time
    from datetime import timedelta
    from backend.catalog import resolver
    from backend.llm.tests.fake_openai_server import (
        FakeOpenAIServer,
        chunk,
        tool_call_delta,
        usage_chunk,
    )
    from backend.llm.tests.test_openai_loop import make_config
    from backend.services import memory_review

    persona_id = add_persona("Coach", ["knowledge_base"])
    conversation_id = "kb-test-review"
    base = int(time.time() * 1000) - 3_600_000
    with db.connection() as conn:
        conn.execute(
            insert(conversations).values(
                id=conversation_id,
                userId=user_ids[0],
                name="Review test",
                persona_id=persona_id,
                lastMessageAt=datetime.now(timezone.utc).replace(tzinfo=None)
                - timedelta(minutes=30),
            )
        )
        for offset, role, text in (
            (0, "user", "Hi, I'm Alex. My cat Mila is sick."),
            (1000, "Assistant", "I'm sorry to hear that, Alex."),
            (2000, "system", "Be kind."),
        ):
            conn.execute(
                insert(messages).values(
                    id=base + offset,
                    conversationId=conversation_id,
                    roleName=role,
                    content=text,
                    time=(base + offset) // 1000,
                )
            )
    saved = memory_review.db, memory_review.resolve_memory_model, resolver.db
    memory_review.db = resolver.db = db
    with FakeOpenAIServer() as server:
        memory_review.resolve_memory_model = lambda user, conversation: make_config(
            server.base_url, reasoning="never"
        )
        try:

            def save(body):
                system = body["messages"][0]["content"]
                request = body["messages"][-1]["content"]
                assert (
                    "You keep the memory and the knowledge base" in system
                    and "Coach" in system
                ), system
                assert (
                    "Your memory of this user is still empty." in system
                    and "You help." in system
                )
                assert (
                    "[User]: Hi, I'm Alex. My cat Mila is sick." in request
                    and "Be kind" not in request
                ), request
                assert "<earlier>" not in request
                assert {tool["function"]["name"] for tool in body["tools"]} >= {
                    "memory_add",
                    "kb_write",
                }
                return [
                    chunk(
                        tool_calls=[
                            tool_call_delta(
                                0,
                                id="c1",
                                name="memory_add",
                                arguments='{"text": "Name: Alex; cat Mila (sick)", '
                                '"section": "About the user"}',
                            )
                        ]
                    ),
                    chunk(
                        tool_calls=[
                            tool_call_delta(
                                1,
                                id="c2",
                                name="memory_remove",
                                arguments='{"line": "dog"}',
                            )
                        ]
                    ),
                    chunk(finish_reason="tool_calls"),
                    usage_chunk(100, 20),
                ]

            def done(body):
                assert "Added the line" in body["messages"][-2]["content"] or any(
                    "Added the line" in (m.get("content") or "")
                    for m in body["messages"]
                    if m["role"] == "tool"
                )
                return [
                    chunk(content="Saved the name and the cat."),
                    chunk(finish_reason="stop"),
                    usage_chunk(150, 8),
                ]

            server.script(save, done)
            result = await memory_review.review_conversation(conversation_id)
            assert not server.errors, server.errors
            assert result.status == "done" and result.reviewed_until == base + 1000, (
                result
            )
            assert [change["tool"] for change in result.changes] == ["memory_add"], (
                "the refused call is no change"
            )
            assert (
                result.detail == "Saved the name and the cat."
                and result.usage.input_tokens == 250
            )
            assert "Name: Alex; cat Mila (sick)" in memory_text()
            revision = knowledge_base.list_revisions(user_ids[0], "memory")[0]
            assert (
                revision["author"],
                revision["conversation_id"],
                revision["persona_id"],
            ) == ("review", conversation_id, persona_id), revision
            # Nothing new: no model call
            assert (
                await memory_review.review_conversation(conversation_id)
            ).status == "nothing_new"
            assert len(server.requests) == 2
            # A new message: only it is reviewed, the ones before are context
            with db.connection() as conn:
                conn.execute(
                    insert(messages).values(
                        id=base + 5000,
                        conversationId=conversation_id,
                        roleName="user",
                        content='{"content": "Mila is better now.", "attachments": '
                        '[{"name": "vet.pdf"}]}',
                        time=(base + 5000) // 1000,
                    )
                )

            def later(body):
                request = body["messages"][-1]["content"]
                conversation = request.split("<conversation>")[1].split(
                    "</conversation>"
                )[0]
                assert (
                    conversation.strip()
                    == "[User]: Mila is better now.\n[Attachment: vet.pdf]"
                ), conversation
                assert (
                    "<earlier>" in request
                    and "My cat Mila is sick" in request.split("<earlier>")[1]
                )
                assert (
                    "Name: Alex; cat Mila (sick)" in body["messages"][0]["content"]
                ), "the memory as it is now"
                return [
                    chunk(content="Nothing to save"),
                    chunk(finish_reason="stop"),
                    usage_chunk(50, 3),
                ]

            server.script(later)
            result = await memory_review.review_conversation(conversation_id)
            assert (
                result.status == "done"
                and result.changes == []
                and result.reviewed_until == base + 5000
            ), result
            # A failed review keeps its place and waits before the next try
            with db.connection() as conn:
                conn.execute(
                    insert(messages).values(
                        id=base + 9000,
                        conversationId=conversation_id,
                        roleName="user",
                        content="One more thing.",
                        time=(base + 9000) // 1000,
                    )
                )

            def fail(body):
                raise AssertionError("boom")  # The fake server answers 400

            server.script(fail)
            result = await memory_review.review_conversation(conversation_id)
            assert result.status == "failed" and "boom" in result.detail, result
            server.errors.clear()
            row = db.get_conversation_by_id(conversation_id)
            assert (
                row["memory_reviewed_until"] == base + 5000
                and row["memory_review_failed_at"] is not None
            ), row
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            due = lambda retry_before: [
                r["id"]
                for r in db.get_conversations_for_memory_review(  # noqa: E731
                    idle_before=now - timedelta(minutes=15),
                    active_after=now - timedelta(days=7),
                    retry_before=retry_before,
                )
            ]
            assert conversation_id not in due(now - timedelta(minutes=60)), (
                "it failed just now"
            )
            assert conversation_id in due(now + timedelta(minutes=1))
            db.set_memory_review(conversation_id, reviewed_until=base + 9000)
            assert conversation_id not in due(now + timedelta(minutes=1)), "nothing new"
            assert (
                db.get_conversation_by_id(conversation_id)["memory_review_failed_at"]
                is None
            )
            # A guest's conversation or an agent without the knowledge base is not reviewed
            other = add_persona("No KB", ["files"])
            with db.connection() as conn:
                conn.execute(
                    conversations.update()
                    .where(conversations.c.id == conversation_id)
                    .values(persona_id=other)
                )
            assert (
                await memory_review.review_conversation(conversation_id)
            ).status == "not_available"
        finally:
            memory_review.db, memory_review.resolve_memory_model, resolver.db = saved


async def test_saves_only_when_told():
    """
    An agent that doesn't save on its own (personas.auto_memory off): no memory review, its messages only
    join its memory (also on request, through the API), and the nightly consolidation leaves its chats out.
    """
    import time
    from datetime import timedelta
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.api import knowledge_base as kb_api
    from backend.llm.tests.fake_openai_server import FakeOpenAIServer
    from backend.llm.tests.test_openai_loop import make_config
    from backend.security import auth
    from backend.security.auth import get_current_user
    from backend.services import memory_dream, memory_review

    storyteller = add_persona(
        "Storyteller",
        ["knowledge_base", "past_chats"],
        own_memory=True,
        auto_memory=False,
    )
    narrator = add_persona(
        "Narrator", ["knowledge_base", "past_chats"], auto_memory=False
    )  # The shared memory
    keeper = add_persona("Keeper", ["knowledge_base"])
    user = {"user_id": user_ids[0], "is_guest": False}
    conversation_id, shared_id = "kb-test-told", "kb-test-told-shared"
    base = int(time.time() * 1000) - 3_600_000
    quiet = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=30)
    with db.connection() as conn:
        # Stored without an agent, as an imported conversation: its messages belong to no memory
        conn.execute(
            insert(conversations).values(
                id=conversation_id,
                userId=user_ids[0],
                name="Told test",
                lastMessageAt=quiet,
            )
        )
        for offset, role, text in (
            (0, "user", "Once upon a time"),
            (1000, "Assistant", "there was a bridge."),
            (2000, "system", "Slowly."),
        ):
            conn.execute(
                insert(messages).values(
                    id=base + offset,
                    conversationId=conversation_id,
                    roleName=role,
                    content=text,
                    time=(base + offset) // 1000,
                )
            )
        # One that an earlier agent's review gave the shared memory
        conn.execute(
            insert(messages).values(
                id=base + 3000,
                conversationId=conversation_id,
                roleName="user",
                content="Told before",
                time=(base + 3000) // 1000,
                memory_vault=0,
            )
        )
        conn.execute(
            conversations.update()
            .where(conversations.c.id == conversation_id)
            .values(persona_id=storyteller)
        )
        conn.execute(
            insert(conversations).values(
                id=shared_id,
                userId=user_ids[0],
                name="Told shared",
                persona_id=narrator,
                lastMessageAt=quiet,
            )
        )
        conn.execute(
            insert(messages).values(
                id=base + 500,
                conversationId=shared_id,
                roleName="user",
                content="A shared tale",
                time=(base + 500) // 1000,
            )
        )

    def vaults() -> dict:
        with db.connection() as conn:
            return dict(
                conn.execute(
                    select(messages.c.id, messages.c.memory_vault).where(
                        messages.c.conversationId == conversation_id
                    )
                ).fetchall()
            )

    assert (
        resolver.persona_auto_memory(user, db.get_conversation_by_id(conversation_id))
        is False
    )
    assert resolver.persona_auto_memory(user, {"persona_id": keeper}) is True
    assert resolver.persona_auto_memory(user, {"persona_id": None}) is True
    saved = (
        memory_review.db,
        memory_review.resolve_memory_model,
        memory_dream.db,
        memory_dream.resolve_memory_model,
        kb_api.db,
        auth.db,
    )
    memory_review.db = memory_dream.db = kb_api.db = auth.db = db
    with FakeOpenAIServer() as server:
        memory_review.resolve_memory_model = memory_dream.resolve_memory_model = (
            lambda user_, conversation: make_config(server.base_url, reasoning="never")
        )
        try:
            result = await memory_review.review_conversation(conversation_id)
            assert (
                result.status,
                result.joined,
                result.elsewhere,
                result.reviewed_until,
            ) == ("joined", 3, 1, base + 3000), result
            assert (
                result.changes == []
                and result.model_name is None
                and not server.requests
            ), "no model call"
            assert vaults() == {
                base: storyteller,
                base + 1000: storyteller,
                base + 2000: storyteller,
                base + 3000: 0,
            }, "the shared memory's message stays there"
            assert knowledge_base.get_memory(user_ids[0], storyteller) is None, (
                "nothing saved"
            )
            # Not due any more; once more, nothing joins
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            due = lambda: [
                r["id"]
                for r in db.get_conversations_for_memory_review(  # noqa: E731
                    idle_before=now - timedelta(minutes=15),
                    active_after=now - timedelta(days=7),
                    retry_before=now - timedelta(minutes=60),
                )
            ]
            assert conversation_id not in due() and shared_id in due()
            result = await memory_review.review_conversation(conversation_id)
            assert (result.status, result.joined, result.elsewhere) == (
                "joined",
                0,
                1,
            ), result
            # The agent with the shared memory: its messages are in it already, the loop runs no model either
            result = await memory_review.review_conversation(shared_id)
            assert (
                result.status,
                result.joined,
                result.elsewhere,
                result.reviewed_until,
            ) == ("joined", 0, 0, base + 500), result
            assert shared_id not in due() and not server.requests
            # On request, through the API
            app = FastAPI()
            app.include_router(kb_api.router)
            app.dependency_overrides[get_current_user] = lambda: user
            response = TestClient(app).post(
                "/api/kb/review", json={"conversationId": conversation_id}
            )
            assert response.status_code == 200, response.text
            body = response.json()
            assert (
                body["status"],
                body["joined"],
                body["elsewhere"],
                body["changes"],
            ) == ("joined", 0, 1, []), body
            # The nightly consolidation leaves both out: in the agent's own knowledge base and in the shared one
            now_ms = int(time.time() * 1000) + 1000
            activity = {
                row["conversation_id"]
                for row in db.get_memory_dream_activity(base - 1, now_ms)
            }
            assert not activity & {conversation_id, shared_id}, activity
            assert (
                await memory_dream.dream_due(now_ms=now_ms, user_id=user_ids[0]) == []
            )
            assert not server.requests
            # Switched on, the agent's chats are consolidated again
            with db.connection() as conn:
                conn.execute(
                    personas.update()
                    .where(personas.c.id == narrator)
                    .values(auto_memory=True)
                )
            assert shared_id in {
                row["conversation_id"]
                for row in db.get_memory_dream_activity(base - 1, now_ms)
            }
        finally:
            (
                memory_review.db,
                memory_review.resolve_memory_model,
                memory_dream.db,
                memory_dream.resolve_memory_model,
                kb_api.db,
                auth.db,
            ) = saved


async def test_memory_dream():
    import time
    from backend.catalog import resolver
    from backend.llm.tests.fake_openai_server import (
        FakeOpenAIServer,
        chunk,
        tool_call_delta,
        usage_chunk,
    )
    from backend.llm.tests.test_openai_loop import make_config
    from backend.services import memory_dream, memory_review

    persona_id = add_persona("Dreamer", ["knowledge_base"])
    await tools().call(
        "kb_write", {"title": "Boat", "content": "The boat, launched."}
    )  # A change in the period
    now_ms = int(time.time() * 1000) + 1000
    base = now_ms - 2 * 3_600_000
    day = memory_dream._local(base).date()
    title = memory_dream.journal_title(day)
    slug = knowledge_base.note_slug(title)
    with db.connection() as conn:
        conn.execute(
            insert(conversations).values(
                id="kb-test-dream",
                userId=user_ids[0],
                name="Sailing plans",
                persona_id=persona_id,
            )
        )
        for offset, role, text in (
            (0, "user", "We launched the boat today!"),
            (1000, "Assistant", "Congratulations!"),
            (2000, "system", "Be kind."),
        ):
            conn.execute(
                insert(messages).values(
                    id=base + offset,
                    conversationId="kb-test-dream",
                    roleName=role,
                    content=text,
                    time=(base + offset) // 1000,
                )
            )
    saved = (
        memory_dream.db,
        memory_dream.resolve_memory_model,
        memory_review.db,
        resolver.db,
    )
    memory_dream.db = memory_review.db = resolver.db = db
    with FakeOpenAIServer() as server:
        memory_dream.resolve_memory_model = lambda user, conversation: make_config(
            server.base_url, reasoning="never"
        )
        try:

            def consolidate(body):
                system, request = (
                    body["messages"][0]["content"],
                    body["messages"][-1]["content"],
                )
                assert (
                    "once a day" in system
                    and "Journal." in system
                    and "Patterns." in system
                ), system
                assert (
                    "Your memory of this user is still empty." in system
                    and "Dreamer" in system
                )
                assert f'"{title}" ([[{slug}]], new)' in request, request
                assert (
                    "### Sailing plans" in request
                    and "We launched the boat today!" in request
                )
                assert "Be kind" not in request, (
                    "system messages are not part of the transcript"
                )
                assert (
                    '[[boat]] "Boat"' in request
                    and "create by the assistant" in request
                ), request
                return [
                    chunk(
                        tool_calls=[
                            tool_call_delta(
                                0,
                                id="d1",
                                name="kb_write",
                                arguments=json.dumps(
                                    {
                                        "title": title,
                                        "content": f"## {day:%A}, {day.isoformat()}\n- Launched the boat → [[boat]]",
                                        "tags": ["journal"],
                                    }
                                ),
                            )
                        ]
                    ),
                    chunk(
                        tool_calls=[
                            tool_call_delta(
                                1,
                                id="d2",
                                name="memory_add",
                                arguments=json.dumps(
                                    {
                                        "text": f"Journal, week by week → [[{slug}]]",
                                        "section": "Where things are",
                                    }
                                ),
                            )
                        ]
                    ),
                    chunk(finish_reason="tool_calls"),
                    usage_chunk(300, 60),
                ]

            server.script(
                consolidate,
                lambda body: [
                    chunk(content="Wrote the journal and a pointer."),
                    chunk(finish_reason="stop"),
                    usage_chunk(400, 10),
                ],
            )
            results = await memory_dream.dream_due(now_ms=now_ms, user_id=user_ids[0])
            assert not server.errors, server.errors
            assert len(results) == 1, results
            result = results[0]
            assert (result.status, result.vault, result.conversations, result.days) == (
                "done",
                0,
                1,
                [day.isoformat()],
            ), result
            # Both calls come in one turn and run side by side: either may finish first
            assert sorted(change["tool"] for change in result.changes) == [
                "kb_write",
                "memory_add",
            ], result.changes
            assert (
                "Launched the boat"
                in knowledge_base.get_note(user_ids[0], slug)["content"]
            )
            assert (
                knowledge_base.list_revisions(user_ids[0], slug)[0]["author"] == "dream"
            )
            assert f"[[{slug}]]" in memory_text()
            assert db.get_memory_dreams()[(user_ids[0], 0)]["dreamed_until"] == now_ms
            # Nothing new since: no run, no model call
            assert (
                await memory_dream.dream_due(
                    now_ms=now_ms + 60_000, user_id=user_ids[0]
                )
                == []
            )
            assert len(server.requests) == 2
            # A new message: the next run covers only it, and knows the journal exists
            with db.connection() as conn:
                conn.execute(
                    insert(messages).values(
                        id=now_ms + 1000,
                        conversationId="kb-test-dream",
                        roleName="user",
                        content="The mast is up too.",
                        time=(now_ms + 1000) // 1000,
                    )
                )

            def later(body):
                request = body["messages"][-1]["content"]
                assert (
                    "The mast is up too." in request and "We launched" not in request
                ), request
                assert f"[[{slug}]]" in request.split("Earlier journal notes")[1], (
                    "the journal is listed"
                )
                raise AssertionError(
                    "boom"
                )  # The fake server answers 400: the run fails

            server.script(later)
            results = await memory_dream.dream_due(
                now_ms=now_ms + 120_000, user_id=user_ids[0]
            )
            assert [r.status for r in results] == ["failed"], results
            assert server.errors and "boom" in server.errors[0]
            state = db.get_memory_dreams()[(user_ids[0], 0)]
            assert (
                state["dreamed_until"] == now_ms and state["failed_at"] is not None
            ), state
            server.errors.clear()
            # The command line
            assert memory_dream.main.__doc__
        finally:
            (
                memory_dream.db,
                memory_dream.resolve_memory_model,
                memory_review.db,
                resolver.db,
            ) = saved


async def test_hidden_lines():
    content = "## About\n- Sam (2026-11-01)\n- Plans a surprise (2026-11-02) #hidden\n\n## Gifts #HIDDEN\n- a\n### Sub\n- b\n\n## Ongoing\n- c #hidden-art"
    shown = hidden_content.visible(content)
    assert shown == "## About\n- Sam (2026-11-01)\n\n## Ongoing\n- c #hidden-art", shown
    assert hidden_content.restore_hidden(content, shown) == content, (
        "unchanged text gets back exactly what was hidden"
    )
    # A hidden block goes after the line it followed; if that line was changed, where the change is
    restored = hidden_content.restore_hidden(
        content, shown.replace("- Sam (2026-11-01)", "- Sam, 34") + "\n- d"
    )
    assert restored.split("\n")[:3] == [
        "## About",
        "- Sam, 34",
        "- Plans a surprise (2026-11-02) #hidden",
    ], restored
    assert "## Gifts #HIDDEN\n- a\n### Sub\n- b" in restored and restored.endswith(
        "- d"
    )
    assert hidden_content.restore_hidden("x #hidden\ny", "y") == "x #hidden\ny", (
        "a block at the start stays at the start"
    )
    assert hidden_content.restore_hidden("y\nx #hidden", "") == "\nx #hidden"
    # Tags: whole, case-insensitive; not headings, rules, table delimiters, code or lines that have it
    assert (
        hidden_content.has_tag("a #HIDDEN")
        and not hidden_content.has_tag("a#hidden")
        and not hidden_content.has_tag("#hiddenx a")
    )
    assert (
        hidden_content.tag_lines("# H\n- a\n\n---\n|---|\n```\nb\n```\nc #hidden")
        == "# H\n- a #hidden\n\n---\n|---|\n```\nb\n```\nc #hidden"
    )
    assert (
        hidden_content.tag_new_lines("- a\n- b", "- a\n- c\n- b")
        == "- a\n- c #hidden\n- b"
    )


async def test_hidden_store_and_tools():
    user_id = user_ids[0]
    writer = Writer(user_id=user_id, author="user")
    hiding = Writer(user_id=user_id, author="user", family_mode=True)
    knowledge_base.create_note(
        writer, "Surprise", "The party plan.", tags=["story"], hidden_note=True
    )
    knowledge_base.create_note(
        writer,
        "Day",
        "Breakfast.\nThe gift list #hidden\nLunch. See [[surprise]].",
        tags=["story"],
    )
    # Without the switch everything is there, with it the hidden note and line are gone
    assert {n["slug"] for n in knowledge_base.list_notes(user_id)["notes"]} == {
        "surprise",
        "day",
    }
    listing = knowledge_base.list_notes(user_id, family_mode=True)
    assert [n["slug"] for n in listing["notes"]] == ["day"] and listing["total"] == 1
    assert listing["tags"] == [("story", 1)]
    assert knowledge_base.count_notes(user_id, family_mode=True) == {
        "active": 1,
        "archived": 0,
    }
    day = knowledge_base.get_note(user_id, "day", family_mode=True)
    assert (
        day["content"] == "Breakfast.\nLunch. See [[surprise]]." and day["links"] == []
    ), day
    assert knowledge_base.get_note(user_id, "day")["links"][0]["title"] == "Surprise"
    try:
        knowledge_base.get_note(user_id, "surprise", family_mode=True)
        raise AssertionError("a hidden note is not found while hidden")
    except KBNotFound:
        pass
    assert [
        h["slug"] for h in knowledge_base.search_notes(user_id, exact=["gift"])
    ] == ["day"]
    assert (
        knowledge_base.search_notes(user_id, exact=["gift"], family_mode=True) == []
    ), "a hidden line doesn't match"
    assert knowledge_base.search_notes(user_id, query="party", family_mode=True) == []
    assert [
        h["slug"]
        for h in knowledge_base.search_notes(user_id, query="lunch", family_mode=True)
    ] == ["day"]
    assert {n["slug"] for n in knowledge_base.all_notes(user_id, family_mode=True)} == {
        "day"
    }
    # A save from a device that hides keeps what it didn't see; a revision shows only what is visible
    day = knowledge_base.get_note(user_id, "day", family_mode=True)
    knowledge_base.update_note(
        hiding,
        "day",
        content=day["content"].replace("Lunch.", "Lunch at noon."),
        base_version=day["version"],
    )
    assert (
        knowledge_base.get_note(user_id, "day")["content"]
        == "Breakfast.\nThe gift list #hidden\nLunch at noon. See [[surprise]]."
    )
    revision = knowledge_base.list_revisions(user_id, "day")[0]["id"]
    assert (
        "gift list"
        not in knowledge_base.get_revision(user_id, "day", revision, family_mode=True)[
            "content"
        ]
    )
    # The page marks and unmarks a note; the memory can't be marked as a whole
    _, changes = knowledge_base.update_note(writer, "surprise", hidden_note=False)
    assert (
        changes == ["no longer hidden"]
        and not knowledge_base.get_note(user_id, "surprise", family_mode=True)["hidden"]
    )
    knowledge_base.update_note(writer, "surprise", hidden_note=True)
    knowledge_base.memory_add(writer, "Likes tea")
    try:
        knowledge_base.update_note(writer, "memory", hidden_note=True)
        raise AssertionError("the memory can't be hidden")
    except knowledge_base.KBError as e:
        assert "#hidden" in str(e)

    # The tools of a device that hides: no hidden note, no tagged line, and a change can't reach one
    plain = {"id": "kb-test-plain", "persona_id": None}
    hidden_tools = tools_for_groups(
        ["knowledge_base"], user_id=user_id, conversation=plain, family_mode=True
    )
    assert "gift list" not in str(await hidden_tools.call("kb_read", {"note": "day"}))
    assert "surprise" not in str(await hidden_tools.call("kb_list", {}))
    assert "There is no note 'surprise'" in await refused(
        hidden_tools, "kb_read", {"note": "surprise"}
    )
    knowledge_base.memory_add(writer, "Wants a watch #hidden")
    assert memory_text().splitlines()[-1].endswith(") #hidden"), (
        "the tag goes after the date"
    )
    assert "No line of the memory" in await refused(
        hidden_tools, "memory_remove", {"line": "watch"}
    )
    await hidden_tools.call(
        "memory_replace", {"line": "tea", "text": "Likes green tea"}
    )
    assert "Wants a watch" in memory_text() and "green tea" in memory_text()
    assert (
        knowledge_base.get_memory(user_id, family_mode=True)["content"].count("\n") == 0
    )
    # A device that hides can't create a note over a hidden one, and doesn't learn its title
    message = await refused(
        hidden_tools, "kb_write", {"title": "Surprise", "content": "x"}
    )
    assert "Surprise" not in message and "exists already" in message, message

    # What a hidden chat writes is marked, whatever the device shows
    hidden_chat = {"id": "kb-test-hidden", "persona_id": None, "hidden": True}
    marked = tools_for_groups(
        ["knowledge_base"], user_id=user_id, conversation=hidden_chat
    )
    await marked.call("kb_write", {"title": "Party", "content": "What happened."})
    assert knowledge_base.get_note(user_id, "party")["hidden"], "a new note is hidden"
    await marked.call("kb_update", {"note": "day", "append": "- dinner\n- dessert"})
    assert knowledge_base.get_note(user_id, "day")["content"].endswith(
        "- dinner #hidden\n- dessert #hidden"
    )
    old = knowledge_base.get_note(user_id, "day")["content"]
    await marked.call("kb_update", {"note": "day", "content": old + "\n- coffee"})
    assert (
        knowledge_base.get_note(user_id, "day")["content"] == old + "\n- coffee #hidden"
    ), "only new lines"
    assert not knowledge_base.get_note(user_id, "day")["hidden"], (
        "the note itself stays as it was"
    )
    await marked.call("memory_add", {"text": "Wants more parties"})
    assert memory_text().splitlines()[-1].endswith(" #hidden")
    await marked.call(
        "memory_replace", {"line": "green tea", "text": "Likes green tea a lot"}
    )
    assert "Likes green tea a lot" in memory_text() and hidden_content.has_tag(
        next(line for line in memory_text().splitlines() if "green tea" in line)
    )
    # A line replaced from an ordinary chat keeps its tag
    plain_tools = tools_for_groups(
        ["knowledge_base"], user_id=user_id, conversation=plain
    )
    await plain_tools.call(
        "memory_replace", {"line": "watch", "text": "Wants a watch and a strap"}
    )
    assert next(
        line for line in memory_text().splitlines() if "strap" in line
    ).endswith("#hidden")


async def test_hidden_api_and_agents():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.api import knowledge_base as kb_api
    from backend.catalog import resolver
    from backend.security.auth import get_current_user
    from backend.services import memory_dream

    saved = kb_api.db, resolver.db, memory_dream.db
    kb_api.db = resolver.db = memory_dream.db = db
    try:
        app = FastAPI()
        app.include_router(kb_api.router)
        app.dependency_overrides[get_current_user] = lambda: {
            "user_id": user_ids[0],
            "is_guest": False,
        }
        client = TestClient(app)
        hide = {"X-Family-Mode": "1"}

        created = client.post(
            "/api/kb/notes",
            headers=hide,
            json={"title": "Gift", "content": "x", "hidden": True},
        )
        assert created.status_code == 201 and created.json()["hidden"], (
            "the new note comes back once, marked"
        )
        client.post("/api/kb/notes", json={"title": "Open", "content": "a\nb #hidden"})
        assert [
            n["slug"] for n in client.get("/api/kb/notes", headers=hide).json()["notes"]
        ] == ["open"]
        assert {n["slug"] for n in client.get("/api/kb/notes").json()["notes"]} == {
            "open",
            "gift",
        }
        assert client.get("/api/kb/notes/gift", headers=hide).status_code == 404
        assert client.get("/api/kb/notes/open", headers=hide).json()["content"] == "a"
        assert (
            client.get("/api/kb/search", headers=hide, params={"q": "gift"}).json()
            == []
        )
        # An edit from the page keeps the hidden line and can mark the note
        note = client.get("/api/kb/notes/open", headers=hide).json()
        edit = {
            "title": "Open",
            "content": "a2",
            "tags": [],
            "baseVersion": note["version"],
        }
        assert (
            client.put("/api/kb/notes/open", headers=hide, json=edit).json()["content"]
            == "a2"
        )
        assert client.get("/api/kb/notes/open").json()["content"] == "a2\nb #hidden"
        # The own knowledge base of a hidden agent is hidden with it
        companion = add_persona("Party planner", ["knowledge_base"], own_memory=True)
        with db.connection() as conn:
            conn.execute(
                personas.update().where(personas.c.id == companion).values(hidden=True)
            )
        await tools(vault=companion).call("kb_write", {"title": "Ours", "content": "x"})
        assert companion in {v["id"] for v in client.get("/api/kb/vaults").json()}
        assert companion not in {
            v["id"] for v in client.get("/api/kb/vaults", headers=hide).json()
        }
        assert (
            client.get(
                "/api/kb/notes", headers=hide, params={"vault": companion}
            ).status_code
            == 404
        )
        assert (
            client.get("/api/kb/notes", params={"vault": companion}).status_code == 200
        )
        # A version written in a hidden chat doesn't name it while hidden
        with db.connection() as conn:
            conn.execute(
                insert(conversations).values(
                    id="kb-test-party",
                    userId=user_ids[0],
                    name="Party talk",
                    hidden=True,
                )
            )
        party = tools_for_groups(
            ["knowledge_base"],
            user_id=user_ids[0],
            conversation={"id": "kb-test-party", "persona_id": None, "hidden": True},
        )
        await party.call("kb_update", {"note": "open", "append": "c"})
        revision = client.get("/api/kb/notes/open", headers=hide).json()["revisions"][0]
        assert (
            revision["conversationId"] is None and revision["conversationName"] is None
        ), revision
        assert (
            client.get("/api/kb/notes/open").json()["revisions"][0]["conversationName"]
            == "Party talk"
        )
        assert hidden_content.hidden_conversations(user_ids[0]) == {"kb-test-party"}
        assert hidden_content.conversation_is_hidden(
            "kb-test-party"
        ) and not hidden_content.conversation_is_hidden(None)

        # The nightly consolidation: hidden chats are labeled, and the rule is there unless the knowledge
        # base is a hidden agent's own one
        user = {"user_id": user_ids[0], "email": TEST_EMAILS[0], "is_guest": False}
        assert memory_dream.HIDE_RULE in memory_dream._system_prompt(
            user, 0, [{"hidden": True}]
        )
        assert memory_dream.HIDE_RULE not in memory_dream._system_prompt(
            user, 0, [{"hidden": False}]
        )
        assert memory_dream.HIDE_RULE not in memory_dream._system_prompt(
            user, companion, [{"hidden": True}]
        )
        from backend.services.conversation_history import ConversationHistoryBuilder

        transcript = memory_dream._transcript(
            [({"name": "Party talk", "hidden": True}, [])],
            1000,
            ConversationHistoryBuilder(db),
        )
        assert transcript.startswith("### Party talk [hidden]"), transcript
    finally:
        kb_api.db, resolver.db, memory_dream.db = saved


async def test_agents_hide_content():
    from backend.services import memory_review

    user_id = user_ids[0]
    with db.connection() as conn:
        conn.execute(
            insert(conversations).values(
                id="kb-test-mark", userId=user_id, name="Story"
            )
        )
    chat = {"id": "kb-test-mark", "persona_id": None}

    def mark_of(table, where):
        with db.connection() as conn:
            row = conn.execute(
                select(table.c.hidden, table.c.hidden_by).where(where)
            ).one()
        return tuple(row)

    # The chat: the agent marks it, takes its own mark back, and leaves the user's decision alone
    what = "Surprise parties and the gifts for them"
    agent = tools_for_groups(
        ["knowledge_base", "auto_hide"],
        user_id=user_id,
        conversation=chat,
        hide_definition=what,
    )
    result = await agent.call("hide_chat", {})
    assert (
        result.metadata == {"hiddenChat": True} and "Hid the conversation" in result
    ), result
    assert mark_of(conversations, conversations.c.id == "kb-test-mark") == (
        True,
        "agent",
    )
    assert "already" in await agent.call("hide_chat", {"hidden": True})
    assert (await agent.call("hide_chat", {"hidden": False})).metadata == {
        "hiddenChat": False
    }
    db.update_conversation(
        "kb-test-mark", hidden=False, hidden_by="user"
    )  # The user said: not hidden
    assert "user decided" in await agent.call("hide_chat", {})
    assert mark_of(conversations, conversations.c.id == "kb-test-mark") == (
        False,
        "user",
    )
    db.update_conversation(
        "kb-test-mark", hidden=True, hidden_by=None
    )  # E.g. imported: not the agent's
    assert "stays" in await agent.call("hide_chat", {"hidden": False})
    assert hidden_content.mark_conversation("kb-test-missing")[0] is False

    # Notes: the agent's mark, the user's undo, and the agent leaving it alone afterwards
    plain = {"id": "kb-test-plain", "persona_id": None}
    agent = tools_for_groups(
        ["knowledge_base", "auto_hide"],
        user_id=user_id,
        conversation=plain,
        hide_definition=what,
    )
    await agent.call("kb_write", {"title": "Party two", "content": "x", "hidden": True})
    assert mark_of(kb_notes, kb_notes.c.slug == "party-two") == (True, "agent")
    assert "no longer hidden" in await agent.call(
        "kb_update", {"note": "party-two", "hidden": False}
    )
    await agent.call("kb_update", {"note": "party-two", "hidden": True})
    page = Writer(user_id=user_id, author="user")
    knowledge_base.update_note(page, "party-two", hidden_note=False)  # The user's undo
    assert mark_of(kb_notes, kb_notes.c.slug == "party-two") == (False, "user")
    assert "user decided" in await refused(
        agent, "kb_update", {"note": "party-two", "hidden": True}
    )
    result = await agent.call(
        "kb_update", {"note": "party-two", "append": "more", "hidden": True}
    )
    assert "the hidden mark stays as the user set it" in result, result
    assert mark_of(kb_notes, kb_notes.c.slug == "party-two") == (False, "user")
    knowledge_base.create_note(page, "Mine", "x", hidden_note=True)
    assert mark_of(kb_notes, kb_notes.c.slug == "mine") == (True, "user")
    await refused(agent, "kb_update", {"note": "mine", "hidden": False})
    assert knowledge_base.get_note(user_id, "mine")["hidden"], (
        "the agent can't take the user's mark back"
    )

    # Memory lines: hidden true tags, false keeps a line unmarked even in a hidden chat, replace decides
    await agent.call("memory_add", {"text": "Likes the party", "hidden": True})
    assert memory_text().splitlines()[-1].endswith("#hidden")
    in_hidden_chat = tools_for_groups(
        ["knowledge_base", "auto_hide"],
        user_id=user_id,
        hide_definition=what,
        conversation={"id": "kb-test-mark", "persona_id": None, "hidden": True},
    )
    await in_hidden_chat.call("memory_add", {"text": "Name is Sam", "hidden": False})
    assert not hidden_content.has_tag(
        next(line for line in memory_text().splitlines() if "Sam" in line)
    )
    await in_hidden_chat.call(
        "memory_replace",
        {"line": "the party", "text": "Likes the second party", "hidden": False},
    )
    assert not hidden_content.has_tag(
        next(line for line in memory_text().splitlines() if "second party" in line)
    )

    # The memory review marks in the agent's name: its prompt says what to hide
    user = {"user_id": user_id, "email": TEST_EMAILS[0], "is_guest": False}
    prompt = memory_review._system_prompt(user, plain, 0, what)
    assert (
        f"<what-to-hide>\n{what}\n</what-to-hide>" in prompt and "hide_chat" in prompt
    )
    assert "hide_chat" not in memory_review._system_prompt(user, plain, 0)

    # What agents hide: the user's text from the settings, else the server's; "" hides nothing
    saved = hidden_content.AUTO_HIDE_DEFINITION
    hidden_content.AUTO_HIDE_DEFINITION = "The server's text"
    try:
        assert hidden_content.auto_hide_definition(user_id) == "The server's text", (
            "no settings yet"
        )
        db.upsert_user_settings(user_id, "auto", "en")
        assert hidden_content.auto_hide_definition(user_id) == "The server's text", (
            "settings without own text"
        )
        db.upsert_user_settings(
            user_id, "auto", "en", auto_hide_prompt="  My own words  "
        )
        assert hidden_content.auto_hide_definition(user_id) == "My own words"
        db.upsert_user_settings(user_id, "auto", "en", auto_hide_prompt="")
        assert hidden_content.auto_hide_definition(user_id) == "", (
            "the user turned it off"
        )
        db.upsert_user_settings(user_id, "auto", "en", auto_hide_prompt=None)
        assert hidden_content.auto_hide_definition(user_id) == "The server's text", (
            "back to the server's"
        )
    finally:
        hidden_content.AUTO_HIDE_DEFINITION = saved
        with db.connection() as conn:
            conn.execute(
                delete(user_settings).where(user_settings.c.user_id == user_id)
            )


async def test_memory_snapshot():
    """The memory a conversation's prompt shows (backend/services/memory_snapshot.py), on the real tables."""
    import time
    from datetime import date
    from backend.services import memory_snapshot

    conversation_id = "kb-test-snapshot"
    with db.connection() as conn:
        conn.execute(
            insert(conversations).values(
                id=conversation_id, userId=user_ids[0], name="Snapshot test"
            )
        )
    saved = memory_snapshot.db
    memory_snapshot.db = db
    try:
        # The store: none, then one, replaced in place
        assert (
            db.get_memory_snapshot(conversation_id) is None
            and db.last_answer_time(conversation_id) is None
        )
        db.save_memory_snapshot(
            conversation_id, 0, False, "- Old line.", date(2026, 11, 16)
        )
        db.save_memory_snapshot(
            conversation_id, 3, True, "- New line.", date(2026, 11, 17)
        )
        row = db.get_memory_snapshot(conversation_id)
        assert (row["vault"], row["family_mode"], row["content"], row["day"]) == (
            3,
            True,
            "- New line.",
            date(2026, 11, 17),
        ), row

        # The newest answer began at its time (seconds: a new version of an answer keeps the answer's id,
        # docs/answer_versions.md); the user's messages don't count
        now_ms = int(time.time() * 1000)
        with db.connection() as conn:
            for offset, role, kind in (
                (-5000, "user", "text"),
                (-4000, "Assistant", "agent"),
                (-1000, "user", "text"),
            ):
                conn.execute(
                    insert(messages).values(
                        id=now_ms + offset,
                        conversationId=conversation_id,
                        roleName=role,
                        content="x",
                        time=(now_ms + offset) // 1000,
                        type=kind,
                    )
                )
        assert db.last_answer_time(conversation_id) == (now_ms - 4000) // 1000 * 1000

        # The real memory: the prompt keeps the snapshot while the agent saves, the note has the new line
        registry = tools()
        await registry.call(
            "memory_add", {"text": "Likes foxes", "section": "About the user"}
        )
        first = memory_snapshot.prompt_memory(
            conversation_id, memory_text(), 0, False
        )  # Another vault: taken anew
        assert "Likes foxes" in first.content and first.note is None, first
        await registry.call(
            "memory_add", {"text": "Has a cat", "section": "About the user"}
        )
        kept = memory_snapshot.prompt_memory(conversation_id, memory_text(), 0, False)
        assert (
            "Has a cat" not in kept.content
            and "Has a cat" in kept.note
            and "Likes foxes" not in kept.note
        ), kept
        assert db.get_memory_snapshot(conversation_id)["content"] == first.content

        # Deleting the conversation deletes its snapshot
        with db.connection() as conn:
            conn.execute(
                delete(messages).where(messages.c.conversationId == conversation_id)
            )
            conn.execute(
                delete(conversations).where(conversations.c.id == conversation_id)
            )
        assert db.get_memory_snapshot(conversation_id) is None
    finally:
        memory_snapshot.db = saved


def picture(
    width: int = 60, height: int = 40, color: str = "orange", kind: str = "PNG"
) -> bytes:
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (width, height), color).save(data, kind)
    return data.getvalue()


def add_conversation(conversation_id: str, user_index: int = 0, **values) -> dict:
    with db.connection() as conn:
        conn.execute(
            insert(conversations).values(
                id=conversation_id,
                userId=user_ids[user_index],
                name="Pictures",
                **values,
            )
        )
    return {"id": conversation_id, "persona_id": values.get("persona_id")}


def tool_image(conversation_id: str, user_index: int = 0, **arguments) -> dict:
    """An image a tool made in a conversation (civitai-1.png, civitai-2.png, ...)."""
    return file_store.save_tool_file(
        picture(),
        user_id=user_ids[user_index],
        conversation_id=conversation_id,
        mime_type="image/png",
        stem="civitai",
        origin="Civitai: Run step",
        arguments=arguments or None,
    )


def kept_names(
    user_index: int = 0, vault: int = 0, family_mode: bool = False
) -> list[str]:
    return [
        row["name"]
        for row in knowledge_base.vault_files(
            user_ids[user_index], vault, family_mode=family_mode
        )
    ]


async def test_notes_keep_files():
    user_id = user_ids[0]
    chat = add_conversation("kb-test-pictures")
    both = tools_for_groups(
        ["files", "knowledge_base"], user_id=user_id, conversation=chat, vision=True
    )
    fox = tool_image("kb-test-pictures", prompt="a red fox in the snow")
    photo = file_store.store(
        picture(kind="JPEG"),
        user_id,
        name="IMG_2041.jpg",
        mime_type="image/jpeg",
        conversation_id="kb-test-pictures",
    )
    assert fox["name"] == "civitai-1.png"

    # A note keeps a file of the conversation: named after the note, placed at the top of its text
    result = await both.call(
        "kb_write",
        {
            "title": "Red fox in the snow",
            "tags": ["image"],
            "files": ["civitai-1.png"],
            "content": "A red fox stands in deep snow, looking at the viewer.",
        },
    )
    assert (
        "The note keeps red-fox-in-the-snow.png" in result
        and "![what it shows](red-fox-in-the-snow.png)" in result
    )
    assert result.metadata["kbNote"] == "red-fox-in-the-snow"
    assert result.metadata["kbFiles"] == [
        {
            "fileId": fox["file_id"],
            "name": "red-fox-in-the-snow.png",
            "mimeType": "image/png",
            "size": fox["size_bytes"],
            "width": 60,
            "height": 40,
        }
    ], result.metadata
    note = knowledge_base.get_note(user_id, "red-fox-in-the-snow")
    assert (
        note["content"]
        == "![[red-fox-in-the-snow.png]]\n\nA red fox stands in deep snow, looking at the viewer."
    )
    assert [
        (row["name"], row["original_name"], row["file_id"]) for row in note["files"]
    ] == [("red-fox-in-the-snow.png", "civitai-1.png", fox["file_id"])]

    # Where the text places the file by its name in the conversation (whatever its case), it stays there
    result = await both.call(
        "kb_write",
        {
            "title": "Luna",
            "files": ["img_2041.JPG"],
            "content": "Luna on the sofa.\n\n![Luna](IMG_2041.jpg)\n\nShe is a tabby. "
            "`![x](IMG_2041.jpg)` stays code.",
        },
    )
    assert "keeps luna.jpg" in result, result
    assert (
        knowledge_base.get_note(user_id, "luna")["content"]
        == "Luna on the sofa.\n\n![Luna](luna.jpg)\n\nShe is a tabby. `![x](IMG_2041.jpg)` stays code."
    )

    # More files of a note are numbered. An update places them at the note's end, or where the new text names
    # them, also by file ID
    second, third = tool_image("kb-test-pictures"), tool_image("kb-test-pictures")
    result = await both.call("kb_update", {"note": "luna", "files": [second["name"]]})
    assert (
        "keeps luna-2.png" in result
        and result.metadata["kbFiles"][0]["name"] == "luna-2.png"
    ), result
    assert knowledge_base.get_note(user_id, "luna")["content"].endswith(
        "stays code.\n\n![[luna-2.png]]"
    )
    result = await both.call(
        "kb_update",
        {
            "note": "luna",
            "files": [third["file_id"]],
            "append": f"Asleep: ![[{third['file_id']}|300]]",
        },
    )
    assert knowledge_base.get_note(user_id, "luna")["content"].endswith(
        "![[luna-2.png]]\n\nAsleep: ![[luna-3.png|300]]"
    )
    assert kept_names() == [
        "red-fox-in-the-snow.png",
        "luna.jpg",
        "luna-2.png",
        "luna-3.png",
    ]

    # A file a note keeps already is not kept twice: the other note shows it by its name
    result = await both.call(
        "kb_write",
        {"title": "Fox again", "content": "The same fox.", "files": ["civitai-1.png"]},
    )
    assert (
        "red-fox-in-the-snow.png is kept already by the note [[red-fox-in-the-snow]]; this note shows it"
        in result
    )
    again = knowledge_base.get_note(user_id, "fox-again")
    assert (
        again["content"] == "![[red-fox-in-the-snow.png]]\n\nThe same fox."
        and again["files"] == []
    )
    assert [row["name"] for row in again["placed_files"]] == ["red-fox-in-the-snow.png"]
    assert len(kept_names()) == 4
    result = await both.call(
        "kb_update", {"note": "red-fox-in-the-snow", "files": ["civitai-1.png"]}
    )
    assert (
        "nothing was changed" in result
        and "is kept already; this note shows it" in result
    ), result
    # A name another note's file has is not taken
    fourth = tool_image("kb-test-pictures")
    await both.call(
        "kb_write",
        {"title": "Luna 2", "content": "Another one.", "files": [fourth["name"]]},
    )
    assert kept_names()[-1] == "luna-2-2.png"

    # Only files of the conversation (or kept ones) can be kept, and a refused call writes nothing
    add_conversation("kb-test-theirs", user_index=1)
    theirs = tool_image("kb-test-theirs", user_index=1)
    for missing in ("nope.png", theirs["file_id"]):
        message = await refused(
            both, "kb_write", {"title": "Nothing", "content": "x", "files": [missing]}
        )
        assert "in this conversation" in message and "nothing was written" in message, (
            message
        )
    try:
        knowledge_base.get_note(user_id, "nothing")
        raise AssertionError("a refused write creates no note")
    except KBNotFound:
        pass
    try:
        knowledge_base.create_note(Writer(user_id), "Theirs", "x", files=[theirs])
        raise AssertionError("another user's file is not kept")
    except knowledge_base.KBError as e:
        assert "isn't the user's" in str(e)

    # Search, list and read name the files, and their steps know them
    found = await both.call("kb_search", {"query": "fox snow"})
    assert "   Keeps: red-fox-in-the-snow.png (image/png, 60×40 px)" in found, found
    assert "![what it shows](red-fox-in-the-snow.png)" in found
    assert found.metadata["kbFiles"][0]["fileId"] == fox["file_id"]
    listing = await both.call("kb_list", {})
    assert (
        "; keeps luna.jpg, luna-2.png, luna-3.png)" in listing
        and "kbFiles" in listing.metadata
    ), listing
    read = await both.call("kb_read", {"note": "red-fox-in-the-snow"})
    assert (
        "Files this note keeps:\n- red-fox-in-the-snow.png (image/png, 60×40 px, "
        in read
    ), read
    assert (
        "created by Civitai: Run step" in read
        and 'Made with these arguments: {"prompt": "a red fox in the snow"}' in read
    )
    assert 'read_file(file="red-fox-in-the-snow.png")' in read
    read = await both.call("kb_read", {"note": "fox-again"})
    assert (
        "It also shows: red-fox-in-the-snow.png (image/png, 60×40 px), kept by [[red-fox-in-the-snow]]"
        in read
    )
    assert read.metadata["kbFiles"][0]["name"] == "red-fox-in-the-snow.png"
    # A result that names no file is plain text, as before
    assert type(await both.call("kb_search", {"query": "same"})) is str, (
        "fox-again keeps no file itself"
    )
    notes_only = tools_for_groups(
        ["knowledge_base"], user_id=user_id, conversation=chat
    )
    assert "read_file" not in await notes_only.call(
        "kb_read", {"note": "red-fox-in-the-snow"}
    )

    # In another conversation the agent reads a kept file by its name, and only an agent with that knowledge base
    elsewhere = add_conversation("kb-test-elsewhere")
    later = tools_for_groups(
        ["files", "knowledge_base"],
        user_id=user_id,
        conversation=elsewhere,
        vision=True,
    )
    assert await later.call("list_files", {}) == "This conversation has no files."
    seen = await later.call("read_file", {"file": "Red-Fox-in-the-snow.png"})
    assert (
        "red-fox-in-the-snow.png (image/png, 60×40 px" in seen and len(seen.images) == 1
    ), seen
    assert (
        "created by Civitai: Run step, kept in the knowledge base by the note [[red-fox-in-the-snow]]"
        in seen
    )
    assert 'Made with these arguments: {"prompt": "a red fox in the snow"}' in seen
    files_only = tools_for_groups(
        ["files"], user_id=user_id, conversation=elsewhere, vision=True
    )
    assert "No file" in await refused(
        files_only, "read_file", {"file": "red-fox-in-the-snow.png"}
    )
    own = tools_for_groups(
        ["files", "knowledge_base"],
        user_id=user_id,
        conversation=elsewhere,
        vault=7,
        vision=True,
    )
    assert "No file" in await refused(
        own, "read_file", {"file": "red-fox-in-the-snow.png"}
    )
    assert knowledge_base.find_file(user_ids[1], 0, "red-fox-in-the-snow.png") is None
    # A file of the conversation with that name comes first
    file_store.store(
        picture(8, 8),
        user_id,
        name="luna.jpg",
        mime_type="image/jpeg",
        conversation_id="kb-test-elsewhere",
    )
    assert "8×8 px" in await later.call("read_file", {"file": "luna.jpg"})

    # An agent with its own knowledge base keeps its files apart, under names of its own
    mine = tools_for_groups(
        ["files", "knowledge_base"],
        user_id=user_id,
        conversation=chat,
        vault=7,
        vision=True,
    )
    await mine.call(
        "kb_write", {"title": "Luna", "content": "Mine.", "files": ["IMG_2041.jpg"]}
    )
    assert kept_names(vault=7) == ["luna.jpg"] and len(kept_names()) == 5

    # Kept files outlast their conversation
    with db.connection() as conn:
        conn.execute(
            delete(conversations).where(conversations.c.id == "kb-test-pictures")
        )
    assert (await later.call("read_file", {"file": "red-fox-in-the-snow.png"})).images
    assert db.get_file(fox["file_id"])["conversation_id"] is None

    # A file is taken away from its note (the page): the text no longer places it, and it is deleted with
    # nothing else having it
    page = Writer(user_id, author="user")
    note, removed = knowledge_base.remove_file(page, "luna", "LUNA-3.png")
    assert removed == "luna-3.png" and note["content"].endswith(
        "![[luna-2.png]]\n\nAsleep:"
    ), note["content"]
    assert (
        knowledge_base.list_revisions(user_id, "luna")[0]["reason"]
        == "Removed the file luna-3.png"
    )
    assert (
        db.get_file(third["file_id"]) is None
        and file_utils.get_file_path(third["file_id"]) is None
    )
    try:
        knowledge_base.remove_file(page, "luna", "luna-3.png")
        raise AssertionError("the note no longer keeps it")
    except KBNotFound:
        pass

    # A deleted note takes its files with it; a file that another note keeps, or a conversation has, stays
    assert knowledge_base.delete_note(user_id, "luna") == "luna"
    assert db.get_file(second["file_id"]) is None, (
        "kept by nothing else, in no conversation"
    )
    assert db.get_file(photo["file_id"]) is not None, (
        "the other knowledge base still keeps it"
    )
    assert kept_names() == ["red-fox-in-the-snow.png", "luna-2-2.png"] and kept_names(
        vault=7
    ) == ["luna.jpg"]
    knowledge_base.delete_note(user_id, "luna", vault=7)
    assert (
        db.get_file(photo["file_id"]) is None
        and file_utils.get_file_path(photo["file_id"]) is None
    )
    knowledge_base.delete_note(user_id, "red-fox-in-the-snow")
    assert knowledge_base.find_file(user_id, 0, "red-fox-in-the-snow.png") is None
    assert knowledge_base.get_note(user_id, "fox-again")["placed_files"] == []
    with db.connection() as conn:
        assert (
            conn.execute(
                select(func.count())
                .select_from(kb_files)
                .where(kb_files.c.user_id == user_id)
            ).scalar_one()
            == 1
        )

    # A note keeps a limited number of files, and the memory none
    saved = knowledge_base.MAX_NOTE_FILES
    knowledge_base.MAX_NOTE_FILES = 2
    try:
        more = [tool_image("kb-test-elsewhere") for _ in range(3)]
        await later.call(
            "kb_write",
            {
                "title": "Many",
                "content": "x",
                "files": [more[0]["name"], more[1]["name"]],
            },
        )
        message = await refused(
            later, "kb_update", {"note": "many", "files": [more[2]["name"]]}
        )
        assert "keeps at most 2 files" in message, message
    finally:
        knowledge_base.MAX_NOTE_FILES = saved
    knowledge_base.memory_add(Writer(user_id), "Likes foxes")
    try:
        knowledge_base.update_note(page, "memory", files=[more[2]])
        raise AssertionError("the memory keeps no files")
    except knowledge_base.KBError as e:
        assert "memory keeps no files" in str(e)

    # Two notes written at the same moment get names of their own
    pair = [tool_image("kb-test-elsewhere") for _ in range(2)]
    add_conversation("kb-test-twin")
    await asyncio.gather(
        *(
            later.call(
                "kb_update",
                {"note": "many", "content": f"y{i}", "files": [row["name"]]},
            )
            for i, row in enumerate(pair)
        ),
        return_exceptions=True,
    )
    assert len(set(kept_names())) == len(kept_names())


async def test_hidden_files():
    user_id = user_ids[0]
    add_conversation("kb-test-gifts")
    gift, plan, cake, open_ = (tool_image("kb-test-gifts") for _ in range(4))
    knowledge_base.create_note(
        Writer(user_id, from_hidden=True), "Gift", "The gift.", files=[gift]
    )
    knowledge_base.create_note(Writer(user_id), "Day", "Breakfast.", files=[open_])
    # What a hidden chat adds to a note that isn't hidden is tagged, and so is the line that places its file
    knowledge_base.update_note(Writer(user_id, from_hidden=True), "day", files=[plan])
    day = knowledge_base.get_note(user_id, "day")
    assert day["content"] == "![[day.png]]\n\nBreakfast.\n\n![[day-2.png]] #hidden", (
        day["content"]
    )
    assert kept_names() == ["gift.png", "day.png", "day-2.png"]
    # A device in family mode gets neither the files of hidden notes nor the ones only hidden lines place
    assert kept_names(family_mode=True) == ["day.png"]
    assert knowledge_base.find_file(user_id, 0, "gift.png", family_mode=True) is None
    assert knowledge_base.find_file(user_id, 0, "day-2.png", family_mode=True) is None
    assert (
        knowledge_base.find_file(user_id, 0, "day-2.png")["file_id"] == plan["file_id"]
    )
    seen = knowledge_base.get_note(user_id, "day", family_mode=True)
    assert seen["content"].rstrip() == "![[day.png]]\n\nBreakfast." and [
        row["name"] for row in seen["files"]
    ] == ["day.png"]
    assert [
        row["name"]
        for row in knowledge_base.list_notes(user_id, family_mode=True)["notes"][0][
            "files"
        ]
    ] == ["day.png"]
    hiding = tools_for_groups(
        ["files", "knowledge_base"],
        user_id=user_id,
        conversation={"id": "kb-test-gifts"},
        vision=True,
        family_mode=True,
    )
    assert (
        "Keeps: day.png (image/png, 60×40 px)\n"
        in await hiding.call("kb_search", {"query": "breakfast"}) + "\n"
    )
    # Its agent reads the files of the conversation it is in, but no hidden one of the knowledge base elsewhere
    add_conversation("kb-test-open")
    elsewhere = tools_for_groups(
        ["files", "knowledge_base"],
        user_id=user_id,
        conversation={"id": "kb-test-open"},
        vision=True,
        family_mode=True,
    )
    assert "No file" in await refused(elsewhere, "read_file", {"file": "gift.png"})
    assert "No file" in await refused(elsewhere, "read_file", {"file": "day-2.png"})
    assert (await elsewhere.call("read_file", {"file": "day.png"})).images
    # A file the text doesn't place at all is not hidden: nothing says so
    knowledge_base.update_note(
        Writer(user_id, author="user"), "day", content="Breakfast only."
    )
    assert kept_names(family_mode=True) == ["day.png", "day-2.png"]
    # From a device in family mode a hidden file is kept once more, under a name of the new note, not named
    result = await hiding.call(
        "kb_write", {"title": "Present", "content": "A box.", "files": [gift["name"]]}
    )
    assert "keeps present.png" in result and "gift" not in result, result
    assert kept_names(family_mode=True) == ["day.png", "day-2.png", "present.png"]
    # The file stays while one of the notes keeps it
    knowledge_base.delete_note(user_id, "gift")
    with db.connection() as conn:
        conn.execute(delete(conversations).where(conversations.c.id == "kb-test-gifts"))
    knowledge_base.delete_note(user_id, "day")
    assert (
        db.get_file(gift["file_id"]) is not None
        and db.get_file(plan["file_id"]) is None
    )
    assert cake["file_id"] and db.get_file(cake["file_id"]) is not None, (
        "a file no note keeps is left alone"
    )


async def test_files_api_and_export():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.api import knowledge_base as kb_api
    from backend.catalog import resolver
    from backend.security.auth import get_current_user

    saved = kb_api.db, resolver.db
    kb_api.db = resolver.db = db
    try:
        current = {"user": {"user_id": user_ids[0], "is_guest": False}}
        app = FastAPI()
        app.include_router(kb_api.router)
        app.dependency_overrides[get_current_user] = lambda: current["user"]
        client = TestClient(app)
        hide = {"X-Family-Mode": "1"}
        user_id = user_ids[0]

        keeper = add_persona("Keeper", ["files", "knowledge_base"])
        companion = add_persona("Companion", ["knowledge_base"], own_memory=True)
        plain = add_persona("Plain", ["files"])
        chat = add_conversation("kb-test-album", persona_id=keeper)
        fox, gift, owl = (tool_image("kb-test-album") for _ in range(3))
        agent = tools_for_groups(
            ["files", "knowledge_base"], user_id=user_id, conversation=chat
        )
        await agent.call(
            "kb_write", {"title": "Fox", "content": "A fox.", "files": [fox["name"]]}
        )
        await agent.call(
            "kb_write",
            {"title": "Den", "content": "Where it lives: ![the fox](fox.png)"},
        )
        knowledge_base.create_note(
            Writer(user_id), "Gift", "A gift.", files=[gift], hidden_note=True
        )
        knowledge_base.create_note(
            Writer(user_id, vault=companion), "Owl", "An owl.", files=[owl]
        )

        # A note comes with the files it keeps and the ones of other notes that its text places
        note = client.get("/api/kb/notes/fox").json()
        assert note["files"] == [
            {
                "fileId": fox["file_id"],
                "name": "fox.png",
                "mimeType": "image/png",
                "size": fox["size_bytes"],
                "width": 60,
                "height": 40,
                "note": "fox",
                "origin": "Civitai: Run step",
            }
        ], note["files"]
        assert note["placedFiles"] == []
        den = client.get("/api/kb/notes/den").json()
        assert den["files"] == [] and [file["name"] for file in den["placedFiles"]] == [
            "fox.png"
        ]
        listed = {
            item["slug"]: item["files"]
            for item in client.get("/api/kb/notes").json()["notes"]
        }
        assert [file["name"] for file in listed["fox"]] == ["fox.png"] and listed[
            "den"
        ] == []
        assert (
            client.get("/api/kb/search", params={"q": "fox"}).json()[0]["files"][0][
                "fileId"
            ]
            == fox["file_id"]
        )

        # The files of a knowledge base, and the ones a conversation's answers can place: those of the knowledge
        # base its agent uses, and of the ones its earlier messages were written with
        assert [file["name"] for file in client.get("/api/kb/files").json()] == [
            "fox.png",
            "gift.png",
        ]
        assert [
            file["name"] for file in client.get("/api/kb/files", headers=hide).json()
        ] == ["fox.png"]
        assert [
            file["name"]
            for file in client.get("/api/kb/files", params={"vault": companion}).json()
        ] == ["owl.png"]
        album = {"conversationId": "kb-test-album"}
        assert [
            file["name"] for file in client.get("/api/kb/files", params=album).json()
        ] == ["fox.png", "gift.png"]
        assert [
            file["name"]
            for file in client.get("/api/kb/files", params=album, headers=hide).json()
        ] == ["fox.png"]
        add_conversation("kb-test-plain", persona_id=plain)
        assert (
            client.get(
                "/api/kb/files", params={"conversationId": "kb-test-plain"}
            ).json()
            == []
        )
        with db.connection() as conn:
            conn.execute(
                insert(messages).values(
                    id=1763000000001,
                    conversationId="kb-test-plain",
                    roleName="Assistant",
                    content="[]",
                    time=1763000000001,
                    memory_vault=companion,
                )
            )
        assert [
            file["name"]
            for file in client.get(
                "/api/kb/files", params={"conversationId": "kb-test-plain"}
            ).json()
        ] == ["owl.png"]
        with db.connection() as conn:
            conn.execute(
                conversations.update()
                .where(conversations.c.id == "kb-test-plain")
                .values(persona_id=keeper)
            )
        assert [
            file["name"]
            for file in client.get(
                "/api/kb/files", params={"conversationId": "kb-test-plain"}
            ).json()
        ] == ["fox.png", "gift.png", "owl.png"]
        assert (
            client.get(
                "/api/kb/files", params={"conversationId": "no-such-chat"}
            ).json()
            == []
        )
        current["user"] = {"user_id": user_ids[1], "is_guest": False}
        assert (
            client.get("/api/kb/files", params=album).json() == []
            and client.get("/api/kb/files").json() == []
        )
        current["user"] = {"user_id": user_ids[1], "is_guest": True}
        assert client.get("/api/kb/files", params=album).status_code == 403
        current["user"] = {"user_id": user_id, "is_guest": False}

        # The export has the kept files in files/, under their names; in family mode not the hidden ones
        response = client.get("/api/kb/export")
        assert (
            response.status_code == 200
            and response.headers["content-type"] == "application/zip"
        )
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        assert sorted(archive.namelist()) == [
            "knowledge-base/",
            "knowledge-base/den.md",
            "knowledge-base/files/fox.png",
            "knowledge-base/files/gift.png",
            "knowledge-base/fox.md",
            "knowledge-base/gift.md",
        ], archive.namelist()
        assert (
            archive.read("knowledge-base/files/fox.png")
            == file_utils.get_file_path(fox["file_id"]).read_bytes()
        )
        assert "\n![[fox.png]]\n\nA fox.\n" in archive.read(
            "knowledge-base/fox.md"
        ).decode("utf-8")
        assert "![the fox](fox.png)" in archive.read("knowledge-base/den.md").decode(
            "utf-8"
        )
        data, _ = knowledge_base_export.export_vault(user_id, family_mode=True)
        assert sorted(zipfile.ZipFile(io.BytesIO(data)).namelist()) == [
            "knowledge-base/",
            "knowledge-base/den.md",
            "knowledge-base/files/fox.png",
            "knowledge-base/fox.md",
        ]
        # A kept file that is gone from the disk is left out
        file_utils.get_file_path(gift["file_id"]).unlink()
        data, _ = knowledge_base_export.export_vault(user_id)
        assert (
            "knowledge-base/files/gift.png"
            not in zipfile.ZipFile(io.BytesIO(data)).namelist()
        )

        # A file is taken away from its note; the note comes back as it is now
        assert client.delete("/api/kb/notes/fox/files/nope.png").status_code == 404
        assert (
            client.delete("/api/kb/notes/gift/files/gift.png", headers=hide).status_code
            == 404
        )
        response = client.delete("/api/kb/notes/fox/files/fox.png")
        assert response.status_code == 200 and response.json()["files"] == [], (
            response.text
        )
        assert (
            response.json()["content"] == "A fox."
            and response.json()["revisions"][0]["author"] == "user"
        )
        assert client.get("/api/kb/notes/den").json()["placedFiles"] == []
        assert db.get_file(fox["file_id"]) is not None, "the conversation still has it"
        assert client.delete("/api/kb/notes/gift").status_code == 204
    finally:
        kb_api.db, resolver.db = saved


TESTS = [
    test_slugs_and_links,
    test_write_and_read_back,
    test_same_slug_is_refused,
    test_links_and_backlinks,
    test_update,
    test_search,
    test_list,
    test_archive_and_restore,
    test_users_are_separate,
    test_revisions,
    test_parallel_tool_calls,
    test_deleting_a_user_deletes_the_notes,
    test_tool_results_link_to_their_note,
    test_page_edits_and_versions,
    test_obsidian_export,
    test_api,
    test_memory,
    test_memory_limits,
    test_vaults,
    test_api_vaults_and_memory,
    test_memory_review,
    test_saves_only_when_told,
    test_memory_dream,
    test_hidden_lines,
    test_hidden_store_and_tools,
    test_hidden_api_and_agents,
    test_agents_hide_content,
    test_memory_snapshot,
    test_notes_keep_files,
    test_hidden_files,
    test_files_api_and_export,
]


async def run() -> int:
    failures = 0
    for test in TESTS:
        reset()
        try:
            await test()
            print(f"PASS  {test.__name__}")
        except Exception:
            failures += 1
            print(f"FAIL  {test.__name__}")
            traceback.print_exc()
    with db.connection() as conn:
        cleanup(conn)
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


def main() -> int:
    global db
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--database",
        default=f"{config.POSTGRES_DB}_kb_test",
        help="Test database, created if needed (default: <POSTGRES_DB>_kb_test)",
    )
    args = parser.parse_args()
    if "test" not in args.database:
        print(
            f"Refusing to run against '{args.database}': the name must contain 'test'"
        )
        return 2

    logging.basicConfig(level=logging.WARNING)
    for name in ("backend", "crud", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)
    from backend.database.db_init import create_database_if_not_exists, migrate_schema

    create_database_if_not_exists(
        config.POSTGRES_HOST,
        config.POSTGRES_PORT,
        config.POSTGRES_USER,
        config.POSTGRES_PASSWORD,
        args.database,
        logging.getLogger("kb-test"),
    )
    db = Database(database=args.database)
    # As app_init --prod does: add the columns a test database from an older version lacks, then the schema
    migrate_schema(db.engine, logging.getLogger("kb-test"))
    db.init_tables()
    # The store's database (the tools call the store), and the agents' (whether one is hidden)
    knowledge_base.db = hidden_content.db = file_store.db = resolver.db = db
    file_utils.FILES_DIR = tempfile.mkdtemp(
        prefix="kb-test-files-"
    )  # The files notes keep
    assert TOOL_GROUPS["knowledge_base"]
    try:
        return asyncio.run(run())
    finally:
        db.close_all()


if __name__ == "__main__":
    sys.exit(main())
