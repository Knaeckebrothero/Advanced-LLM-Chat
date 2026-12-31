"""
PostgreSQL Database Manager.

This module provides a Database class for managing PostgreSQL connections and
performing CRUD operations on all database entities. It uses SQLAlchemy Core
for simple operations and loads complex queries from external .sql files.

Example usage:
    from backend.database import db

    # Get a user
    user = db.get_user_by_email("user@example.com")

    # Create a message
    message = db.create_message(
        message_id=1234567890,
        conversation_id="conv-uuid",
        role_name="user",
        content="Hello!",
        time=1234567890
    )
"""

import json
import logging
import os
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Generator

from sqlalchemy import (
    create_engine,
    inspect,
    text,
    select,
    insert,
    update,
    delete,
    null,
    func,
    or_,
    case,
)
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from sqlalchemy.engine import Engine, Connection
from sqlalchemy.pool import QueuePool

from backend.config import (
    POSTGRES_HOST,
    POSTGRES_PORT,
    POSTGRES_DB,
    POSTGRES_USER,
    POSTGRES_PASSWORD,
    POSTGRES_MIN_CONNECTIONS,
    POSTGRES_MAX_CONNECTIONS,
    DATABASE_URL,
)
from backend.database.tables import (
    metadata,
    users,
    conversations,
    messages,
    conversation_summaries,
    conversation_memory_snapshots,
    message_memory_notes,
    message_story_notes,
    message_story_places,
    message_tool_records,
    message_alternatives,
    message_speech,
    stories,
    story_marks,
    story_scenes,
    story_takes,
    story_versions,
    sessions,
    guest_usage,
    user_settings,
    file_description_cache,
    uploaded_files,
    llm_providers,
    llm_models,
    personas,
    memory_dreams,
)

log = logging.getLogger(__name__)

# Path to SQL query files
QUERIES_DIR = Path(__file__).parent / "queries"

# Columns of the catalog tables that are never written directly
_CATALOG_READ_ONLY_COLUMNS = {"id", "created_at", "updated_at"}


class _Unset:
    """
    Marker for "leave this column unchanged" in update methods where None
    means "set the column to NULL" (e.g. clearing a conversation's model).
    """

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()


def _jsonb(value):
    """
    Prepare a value for a JSONB column: None becomes SQL NULL.

    SQLAlchemy would otherwise store None as the JSON value 'null'.
    """
    return null() if value is None else value


def _with_file_ids(value, file_ids: dict):
    """
    A copied message's column (text, or JSON data) with the ids of copied files replaced by those of
    their copies (file ids are unique words, file_<ms>_<hex>). A side chat made a conversation.
    """
    if not file_ids or value is None:
        return value
    if isinstance(value, str):
        for original, copy in file_ids.items():
            value = value.replace(original, copy)
        return value
    if isinstance(value, (list, dict)):
        text_value = json.dumps(value)
        replaced = _with_file_ids(text_value, file_ids)
        return json.loads(replaced) if replaced != text_value else value
    return value


def _message_attachments(content: str) -> list[dict]:
    """The attachments of a stored message content ({"content", "attachments"} JSON), else []."""
    if not content or not content.startswith("{"):
        return []
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return []
    attachments = parsed.get("attachments") if isinstance(parsed, dict) else None
    return (
        [att for att in attachments if isinstance(att, dict)]
        if isinstance(attachments, list)
        else []
    )


# The columns of a message that are one version of it: in messages for the version shown, in
# message_alternatives for the others (docs/answer_versions.md)
ANSWER_VERSION_COLUMNS = (
    "type",
    "content",
    "time",
    "rating",
    "agent_status",
    "agent_steps",
    "agent_error",
    "model_id",
    "model_name",
    "usage",
    "instruction",
)


def _version_values(row) -> dict:
    """The columns of one version of a message, from a messages or a message_alternatives row."""
    return {
        column: _jsonb(row[column])
        if column in ("agent_steps", "usage")
        else row[column]
        for column in ANSWER_VERSION_COLUMNS
    }


def _failed_without_text(row) -> bool:
    """An answer that failed before it wrote any text: not kept as a version when another replaces it."""
    return row["agent_status"] == "error" and not (row["content"] or "").strip()


def _renumber_alternatives(conn: Connection, message_id: int) -> list[int]:
    """
    Close the gaps in the positions of a message's other versions (1, 2, ... in their order).

    Returns:
        The positions they had, in their order: the new position of each is its index + 1.
    """
    old_positions = [
        row.position
        for row in conn.execute(
            select(message_alternatives.c.position)
            .where(message_alternatives.c.message_id == message_id)
            .order_by(message_alternatives.c.position)
        )
    ]
    # In ascending order a version only moves down into a place that is free by then
    for index, position in enumerate(old_positions):
        if position != index + 1:
            conn.execute(
                update(message_alternatives)
                .where(
                    (message_alternatives.c.message_id == message_id)
                    & (message_alternatives.c.position == position)
                )
                .values(position=index + 1)
            )
    return old_positions


# ----- Branches (docs/answer_versions.md, "Versions with messages of their own") -----
#
# Versions of a message with the same branch share the messages after it; a version of another branch
# has its own. The messages after a version that isn't shown are parked: they stay in messages, with
# their ids and all that belongs to them, but in no conversation ("conversationId" NULL), at the
# message and branch they follow. Nothing is ever parked at the branch that is shown.


def _park_following(
    conn: Connection, conversation_id: str, message_id: int, branch: int
) -> int:
    """Hide the messages after this one: they stay with this branch of its versions."""
    following = (messages.c.conversationId == conversation_id) & (
        messages.c.id > message_id
    )
    # A side chat forked from a message that was deleted since goes on at the one before it: later
    # its place could be among the messages of another branch
    conn.execute(
        text("""
            UPDATE conversations side
            SET fork_message_id = (SELECT max(m.id) FROM messages m
                                   WHERE m."conversationId" = :conversation_id AND m.id <= side.fork_message_id),
                "updatedAt" = side."updatedAt"
            WHERE side.parent_id = :conversation_id AND side.side_chat AND side.fork_message_id > :message_id
              AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.id = side.fork_message_id)
        """),
        {"conversation_id": conversation_id, "message_id": message_id},
    )
    reviewed_until = (
        conn.execute(
            select(conversations.c.memory_reviewed_until).where(
                conversations.c.id == conversation_id
            )
        ).scalar()
        or 0
    )
    return conn.execute(
        update(messages)
        .where(following)
        .values(
            conversationId=None,
            parked_in=conversation_id,
            parked_message_id=message_id,
            parked_branch=branch,
            parked_reviewed=messages.c.id <= reviewed_until,
            updated_at=messages.c.updated_at,
        )
    ).rowcount


def _show_parked(
    conn: Connection, conversation_id: str, message_id: int, branch: int
) -> int:
    """Show the messages of this branch again, after their message."""
    parked = (messages.c.parked_message_id == message_id) & (
        messages.c.parked_branch == branch
    )
    unread = conn.execute(
        select(func.min(messages.c.id)).where(
            parked & messages.c.parked_reviewed.is_not(True)
        )
    ).scalar()
    shown = conn.execute(
        update(messages)
        .where(parked)
        .values(
            conversationId=conversation_id,
            parked_in=None,
            parked_message_id=None,
            parked_branch=None,
            parked_reviewed=None,
            updated_at=messages.c.updated_at,
        )
    ).rowcount
    if unread is not None:
        _review_again_from(conn, conversation_id, unread)
    return shown


def _review_again_from(
    conn: Connection, conversation_id: str, message_id: int
) -> None:
    """The memory review reads the conversation again from this message on, if it had read it."""
    conn.execute(
        update(conversations)
        .where(
            (conversations.c.id == conversation_id)
            & (conversations.c.memory_reviewed_until >= message_id)
        )
        .values(
            memory_reviewed_until=message_id - 1, updatedAt=conversations.c.updatedAt
        )
    )


def _with_parked(conn: Connection, message_ids: Iterable[int]) -> list[int]:
    """These messages and all that are parked at them, also at further ones in between."""
    ids = list(message_ids)
    if not ids:
        return []
    return [
        row.id
        for row in conn.execute(
            text("""
                WITH RECURSIVE gone AS (
                    SELECT id FROM messages WHERE id = ANY(:ids)
                    UNION
                    SELECT m.id FROM messages m JOIN gone ON m.parked_message_id = gone.id
                )
                SELECT id FROM gone ORDER BY id
            """),
            {"ids": ids},
        )
    ]


def _delete_messages(
    conn: Connection,
    conversation_id: str,
    message_ids: Iterable[int],
    side_chats_go_to: Optional[int] = None,
) -> list[int]:
    """
    Delete messages of a conversation with everything that is parked at them. Their files leave the
    conversation. With side_chats_go_to (a message before them), their side chats go on from there.

    Returns:
        The ids of all messages that are gone, for their speech.
    """
    gone = _with_parked(conn, message_ids)
    if not gone:
        return []
    if side_chats_go_to is not None:
        conn.execute(
            update(conversations)
            .where(
                conversations.c.parent_id == conversation_id,
                conversations.c.side_chat.is_(True),
                conversations.c.fork_message_id.in_(gone),
            )
            .values(
                fork_message_id=side_chats_go_to,
                updatedAt=conversations.c.updatedAt,
            )
        )
    _unlink_message_files(conn, conversation_id, uploaded_files.c.message_id.in_(gone))
    conn.execute(delete(messages).where(messages.c.id.in_(gone)))
    return gone


def _path_to(conn: Connection, conversation_id: str, message_id: int) -> list[tuple]:
    """
    The way to a message that isn't shown: the messages with versions on it and the branch it takes
    at each, from the one that is shown: [(message id, branch), ...]. [] for a message that is shown,
    or gone.
    """
    return [
        (row.message_id, row.branch)
        for row in conn.execute(
            text("""
                WITH RECURSIVE way AS (
                    SELECT parked_message_id AS message_id, parked_branch AS branch, 1 AS step
                    FROM messages WHERE id = :message_id AND parked_in = :conversation_id
                    UNION ALL
                    SELECT m.parked_message_id, m.parked_branch, way.step + 1
                    FROM messages m JOIN way ON m.id = way.message_id
                    WHERE m.parked_message_id IS NOT NULL
                )
                SELECT message_id, branch FROM way ORDER BY step DESC
            """),
            {"message_id": message_id, "conversation_id": conversation_id},
        )
    ]


def _on_path(conversation_id: str, until_id: int, path: list[tuple]):
    """The condition for the messages up to until_id on the way path (_path_to()) to it."""
    shown = messages.c.conversationId == conversation_id
    if not path:
        return shown & (messages.c.id <= until_id)
    parts = [shown & (messages.c.id <= path[0][0])]
    for index, (message_id, branch) in enumerate(path):
        last = path[index + 1][0] if index + 1 < len(path) else until_id
        parts.append(
            (messages.c.parked_message_id == message_id)
            & (messages.c.parked_branch == branch)
            & (messages.c.id <= last)
        )
    return or_(*parts)


def _note_new_message(conn: Connection, conversation_id: str, message_id: int) -> None:
    """
    A new message was stored: its conversation's lastMessageAt (the sidebar's order) becomes
    the message's time, unless it is already later. Message ids are the server's clock in
    milliseconds. updatedAt stays: the trigger skips updates that move lastMessageAt.
    """
    stored_at = datetime.fromtimestamp(message_id / 1000, timezone.utc).replace(
        tzinfo=None
    )
    last = conversations.c.lastMessageAt
    conn.execute(
        update(conversations)
        .where(
            conversations.c.id == conversation_id, or_(last.is_(None), last < stored_at)
        )
        .values(
            lastMessageAt=stored_at, updatedAt=conversations.c.updatedAt
        )  # No onupdate now()
    )


def backfill_uploaded_files(conn: Connection) -> tuple[int, int]:
    """
    Give the files uploaded before uploaded_files existed their owner.

    A file that the attachments of a message reference belongs to the owner of
    that message's conversation (the oldest reference wins). Files nobody
    references keep no owner, so nobody can read them any more. Runs once, in
    the transaction that creates the table (init_tables() or db_init); rows
    that already exist are kept.

    Args:
        conn: The connection of that transaction.

    Returns:
        (files that got an owner, uploads in FILES_DIR that have none)
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from backend.services.file_utils import is_file_id, stored_file_ids

    referencing = (
        select(messages.c.content, conversations.c.userId)
        .select_from(
            messages.join(
                conversations, messages.c.conversationId == conversations.c.id
            )
        )
        .where(messages.c.content.like("%attachments%"))
        .order_by(messages.c.id)
    )
    owners: dict[str, int] = {}
    for content, user_id in conn.execute(referencing):
        for attachment in _message_attachments(content):
            file_id = attachment.get("fileId", attachment.get("id"))
            if is_file_id(file_id):
                owners.setdefault(file_id, user_id)

    added = 0
    if owners:
        stmt = (
            pg_insert(uploaded_files)
            .values(
                [
                    {"file_id": file_id, "user_id": user_id}
                    for file_id, user_id in owners.items()
                ]
            )
            .on_conflict_do_nothing(index_elements=["file_id"])
        )
        added = conn.execute(stmt).rowcount

    owned = {row[0] for row in conn.execute(select(uploaded_files.c.file_id))}
    return added, len(stored_file_ids() - owned)


def _link_message_files(
    conn: Connection, conversation_id: str, message_id: int, content: str
) -> int:
    """
    The files a stored message attaches now belong to its conversation (docs/files.md).

    Only files of the conversation's owner that are in no conversation yet: a file belongs to
    one conversation, the first whose message attaches it. The attachment's name, type and size
    fill what the file's row doesn't have.

    Returns:
        Number of files linked.
    """
    from backend.services.file_utils import is_file_id

    owner = (
        select(conversations.c.userId)
        .where(conversations.c.id == conversation_id)
        .scalar_subquery()
    )
    linked = 0
    for attachment in _message_attachments(content):
        file_id = attachment.get("fileId", attachment.get("id"))
        if not is_file_id(file_id):
            continue
        name = attachment.get("name") or attachment.get("fileName")
        mime_type = attachment.get("mimeType")
        size = attachment.get("fileSize", attachment.get("size"))
        linked += conn.execute(
            update(uploaded_files)
            .where(
                uploaded_files.c.file_id == file_id,
                uploaded_files.c.conversation_id.is_(None),
                uploaded_files.c.user_id == owner,
            )
            .values(
                conversation_id=conversation_id,
                message_id=message_id,
                name=func.coalesce(
                    uploaded_files.c.name, name if isinstance(name, str) else None
                ),
                mime_type=func.coalesce(
                    uploaded_files.c.mime_type,
                    mime_type if isinstance(mime_type, str) else None,
                ),
                size_bytes=func.coalesce(
                    uploaded_files.c.size_bytes,
                    size
                    if isinstance(size, int) and not isinstance(size, bool)
                    else None,
                ),
            )
        ).rowcount
    return linked


def _unlink_message_files(
    conn: Connection, conversation_id: str, condition=None
) -> int:
    """
    Files of deleted messages leave the conversation: its agent no longer sees them. The files
    themselves stay (their owner can still open them).

    Args:
        condition: Which of the conversation's files (on uploaded_files.c.message_id); None for all.
    """
    stmt = update(uploaded_files).where(
        uploaded_files.c.conversation_id == conversation_id
    )
    if condition is not None:
        stmt = stmt.where(condition)
    return conn.execute(stmt.values(conversation_id=None)).rowcount


def files_lack_conversations(engine: Engine) -> bool:
    """Whether uploaded_files has no conversation_id yet: this run of the schema adds it (or the table)."""
    inspector = inspect(engine)
    if not inspector.has_table("uploaded_files"):
        return True
    return "conversation_id" not in {
        column["name"] for column in inspector.get_columns("uploaded_files")
    }


def backfill_file_conversations(conn: Connection) -> int:
    """
    Give the files uploaded before files belonged to a conversation theirs: the conversation
    of the oldest message that attaches them, with the name, type and size that message has.
    Files no message attaches stay in no conversation. Runs once, in the transaction that adds
    uploaded_files.conversation_id (init_tables() or db_init).

    Returns:
        Number of files that got a conversation.
    """
    referencing = (
        select(messages.c.id, messages.c.conversationId, messages.c.content)
        .where(messages.c.content.like("%attachments%"))
        .order_by(messages.c.id)
    )
    return sum(
        _link_message_files(conn, conversation_id, message_id, content)
        for message_id, conversation_id, content in conn.execute(referencing).fetchall()
    )


def messages_lack_memory(engine: Engine) -> bool:
    """Whether messages has no memory_vault yet: this run of the schema adds it (docs/past_chats.md)."""
    inspector = inspect(engine)
    if not inspector.has_table("messages"):
        return False  # A new database: no messages to fill in
    return "memory_vault" not in {
        column["name"] for column in inspector.get_columns("messages")
    }


def backfill_message_memory(conn: Connection) -> int:
    """
    Give the messages stored before messages belonged to a memory (docs/past_chats.md) the one their
    conversation's agent has now, the best there is. For an agent that was deleted already: its own
    knowledge base if the user has notes in it, else the shared one if a note was written to it from
    the conversation, else none. Runs once, in the transaction that adds messages.memory_vault
    (init_tables() or db_init), after the schema created conversation_memory_vault().

    Returns:
        Number of messages that got a memory.
    """
    return conn.execute(
        text("""
        UPDATE messages m
        SET memory_vault = found.vault
        FROM (
            SELECT c.id, CASE
                WHEN p.id IS NOT NULL THEN conversation_memory_vault(c.id)
                WHEN EXISTS (SELECT 1 FROM kb_notes n WHERE n.user_id = c."userId" AND n.vault = c.persona_id)
                    THEN c.persona_id
                WHEN EXISTS (SELECT 1 FROM kb_note_revisions r JOIN kb_notes n ON n.id = r.note_id
                             WHERE r.conversation_id = c.id AND n.vault = 0)
                    THEN 0
            END AS vault
            FROM conversations c
            LEFT JOIN personas p ON p.id = c.persona_id
            WHERE c.persona_id IS NOT NULL
        ) AS found
        WHERE found.id = m."conversationId" AND found.vault IS NOT NULL AND m.memory_vault IS NULL
    """)
    ).rowcount


def personas_lack_creator(engine: Engine) -> bool:
    """Whether personas has no created_by yet: this run of the schema adds it (and turns the sort orders around)."""
    inspector = inspect(engine)
    if not inspector.has_table("personas"):
        return False  # A new database: nothing to fill in or turn around
    return "created_by" not in {
        column["name"] for column in inspector.get_columns("personas")
    }


def backfill_persona_creators(conn: Connection) -> int:
    """
    Give the hidden agents from before agents had a creator one: the signed-in user with the most
    conversations with it (on a tie the lower id). A hidden agent nobody has talked to keeps none.
    Runs once, in the transaction that adds personas.created_by (init_tables() or db_init).

    Returns:
        Number of agents that got a creator.
    """
    return conn.execute(
        text("""
        UPDATE personas p
        SET created_by = top.user_id
        FROM (
            SELECT DISTINCT ON (c.persona_id) c.persona_id, c."userId" AS user_id
            FROM conversations c
            JOIN users u ON u.id = c."userId"
            WHERE c.persona_id IS NOT NULL AND NOT COALESCE(u.is_guest, FALSE)
            GROUP BY c.persona_id, c."userId"
            ORDER BY c.persona_id, COUNT(*) DESC, c."userId"
        ) AS top
        WHERE p.id = top.persona_id AND p.hidden AND p.created_by IS NULL
    """)
    ).rowcount


def personas_lack_public(engine: Engine) -> bool:
    """Whether personas has no public yet: this run of the schema adds it (backfill_persona_public())."""
    inspector = inspect(engine)
    if not inspector.has_table("personas"):
        return False  # A new database: no agents to keep public
    return "public" not in {
        column["name"] for column in inspector.get_columns("personas")
    }


def backfill_persona_public(conn: Connection) -> int:
    """
    Keep the agents from before agents were only their creator's until made public as they were: every
    one public, except a hidden one with a creator, which only its creator saw. Runs once, in the
    transaction that adds personas.public (init_tables() or db_init), after backfill_persona_creators().

    Returns:
        Number of agents that are public.
    """
    conn.execute(
        text("UPDATE personas SET public = NOT (hidden AND created_by IS NOT NULL)")
    )
    return (
        conn.execute(text("SELECT COUNT(*) FROM personas WHERE public")).scalar() or 0
    )


def reverse_sort_orders(conn: Connection) -> None:
    """
    Turn the sort orders of models, agents and MCP servers around, as higher numbers come first now:
    each number becomes lowest + highest - itself, so every list keeps its order and its range. Runs
    once, in the transaction that adds personas.created_by (init_tables() or db_init).
    """
    for table in ("llm_models", "personas", "mcp_servers"):
        conn.execute(
            text(f"""
            UPDATE {table}
            SET sort_order = bounds.lowest + bounds.highest - COALESCE(sort_order, 0)
            FROM (SELECT MIN(COALESCE(sort_order, 0)) AS lowest, MAX(COALESCE(sort_order, 0)) AS highest
                  FROM {table}) AS bounds
        """)
        )


def prepare_database(engine: Engine) -> None:
    """
    Get the database ready for the schema: enable pgvector, and on the first start on the pgvector
    image rebuild the indexes of a database that was created under Alpine; enable pg_trgm.

    The bundled Postgres moved from postgres:16-alpine (musl) to pgvector/pgvector:pg16 (Debian,
    glibc). glibc sorts text differently, so the indexes on text columns of a database created under
    Alpine may be in the wrong order for it. Such a database has no recorded collation version while
    glibc reports one, and Postgres can't record one for it later (REFRESH COLLATION VERSION refuses).
    So the vector extension marks the switch: the first start on a server that has pgvector but whose
    database doesn't have the extension yet rebuilds the indexes if the database has no collation
    version, then creates the extension. If that fails (e.g. without the rights of the database's
    owner), it is logged and tried again on the next start.

    Nothing uses the vector extension yet (embeddings for the knowledge base are planned,
    docs/knowledge_base.md); a server without pgvector is only logged. pg_trgm is the index of the
    search over past chats (docs/past_chats.md); without it the search scans the messages.
    """
    with engine.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
        _prepare_vector(conn)
        _create_trigram_extension(conn)


def _prepare_vector(conn: Connection) -> None:
    """The vector extension, with the index rebuild after the switch from Alpine (prepare_database())."""
    try:
        if conn.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        ).first():
            return
        if not conn.execute(
            text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        ).first():
            log.info(
                "This Postgres server has no pgvector (image pgvector/pgvector:pg16 has it); "
                "nothing needs it yet"
            )
            return
        name, recorded, actual = conn.execute(
            text(
                "SELECT datname, datcollversion, pg_database_collation_actual_version(oid) "
                "FROM pg_database WHERE datname = current_database()"
            )
        ).one()
        if recorded is None and actual is not None:
            log.warning(
                f"Database {name} has no collation version but the server reports {actual}, as after "
                f"the switch from postgres:16-alpine: rebuilding its indexes"
            )
            conn.execute(
                text(f"REINDEX DATABASE {conn.dialect.identifier_preparer.quote(name)}")
            )
            log.info(f"Rebuilt the indexes of database {name}")
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        log.info(f"Created the vector extension in database {name}")
    except Exception as e:
        log.error(
            f"Could not prepare the database (index rebuild after the switch from postgres:16-alpine, "
            f"vector extension); trying again on the next start: {e}"
        )


def _create_trigram_extension(conn: Connection) -> None:
    """pg_trgm for the index of the search over past chats (prepare_database())."""
    try:
        if conn.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")
        ).first():
            return
        if not conn.execute(
            text("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")
        ).first():
            log.info(
                "This Postgres server has no pg_trgm: the search over past chats scans the messages"
            )
            return
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        log.info(
            "Created the pg_trgm extension (the index of the search over past chats)"
        )
    except Exception as e:
        log.error(
            f"Could not create the pg_trgm extension, the search over past chats scans the messages; "
            f"trying again on the next start: {e}"
        )


class Database:
    """
    PostgreSQL database manager with connection pooling and CRUD operations.

    This class provides a clean interface for database operations using SQLAlchemy
    Core for simple CRUD and external .sql files for complex queries. Connection
    pooling is handled automatically via SQLAlchemy's engine.

    Attributes:
        engine: SQLAlchemy engine with connection pooling.
        _queries: Cache of loaded SQL queries from .sql files.

    Example:
        db = Database()
        db.init_tables()
        user = db.create_user("user@example.com", "John Doe")
    """

    def __init__(
        self,
        host: str = None,
        port: int = None,
        database: str = None,
        user: str = None,
        password: str = None,
        min_connections: int = None,
        max_connections: int = None,
        database_url: str = None,
    ):
        """
        Initialize the database connection pool.

        Args:
            host: PostgreSQL host (default from config).
            port: PostgreSQL port (default from config).
            database: Database name (default from config).
            user: Database user (default from config).
            password: Database password (default from config).
            min_connections: Minimum pool size (default from config).
            max_connections: Maximum pool size (default from config).
            database_url: Full connection URL (overrides individual settings).
        """
        # Use provided values or fall back to config
        self._host = host or POSTGRES_HOST
        self._port = port or POSTGRES_PORT
        self._database = database or POSTGRES_DB
        self._user = user or POSTGRES_USER
        self._password = password or POSTGRES_PASSWORD
        self._min_connections = min_connections or POSTGRES_MIN_CONNECTIONS
        self._max_connections = max_connections or POSTGRES_MAX_CONNECTIONS

        # Build connection URL. The driver is psycopg2 (requirements.txt): from SQLAlchemy 2.1 on,
        # a plain postgresql:// URL means psycopg 3, which isn't installed
        if database_url or DATABASE_URL:
            url = re.sub(
                r"^postgres(ql)?://",
                "postgresql+psycopg2://",
                database_url or DATABASE_URL,
            )
        else:
            url = f"postgresql+psycopg2://{self._user}:{self._password}@{self._host}:{self._port}/{self._database}"

        log.debug(
            f"Initializing database connection to {self._host}:{self._port}/{self._database}"
        )

        # Create engine with connection pooling
        self.engine: Engine = create_engine(
            url,
            poolclass=QueuePool,
            pool_size=self._min_connections,
            max_overflow=self._max_connections - self._min_connections,
            pool_pre_ping=True,  # Verify connections before use
            echo=False,  # Set to True for SQL debugging
        )

        # Cache for loaded queries
        self._queries: dict[str, str] = {}

        log.info("Database connection pool initialized")

    @contextmanager
    def connection(self) -> Generator[Connection, None, None]:
        """
        Context manager for database connections.

        Yields a connection from the pool that is automatically returned
        when the context exits. Transactions are automatically committed
        on success or rolled back on exception.

        Yields:
            SQLAlchemy Connection object.

        Example:
            with db.connection() as conn:
                result = conn.execute(select(users))
        """
        conn = self.engine.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def close_all(self) -> None:
        """
        Close all connections in the pool.

        Should be called when shutting down the application.
        """
        self.engine.dispose()
        log.info("Database connection pool closed")

    def _load_query(self, filename: str, query_name: str) -> str:
        """
        Load a named query from a .sql file.

        SQL files use '-- name: query_name' comments to separate queries.

        Args:
            filename: Name of the .sql file (e.g., 'complex.sql').
            query_name: Name of the query to load.

        Returns:
            The SQL query string.

        Raises:
            ValueError: If the query is not found.
        """
        cache_key = f"{filename}:{query_name}"
        if cache_key in self._queries:
            return self._queries[cache_key]

        file_path = QUERIES_DIR / filename
        if not file_path.exists():
            raise ValueError(f"Query file not found: {file_path}")

        content = file_path.read_text()

        # Parse named queries using regex
        pattern = r"--\s*name:\s*(\w+)\s*\n(.*?)(?=--\s*name:|\Z)"
        matches = re.findall(pattern, content, re.DOTALL)

        for name, sql in matches:
            self._queries[f"{filename}:{name}"] = sql.strip()

        if cache_key not in self._queries:
            raise ValueError(f"Query '{query_name}' not found in {filename}")

        return self._queries[cache_key]

    def _row_to_dict(self, row) -> Optional[dict]:
        """
        Convert a SQLAlchemy row to a dictionary.

        Args:
            row: SQLAlchemy Row object or None.

        Returns:
            Dictionary with column names as keys, or None if row is None.
        """
        if row is None:
            return None
        return dict(row._mapping)

    def _split_sql_statements(self, sql: str) -> list[str]:
        """
        Split SQL text into individual statements, respecting dollar-quoted strings.

        PostgreSQL uses $$ or $tag$ for quoting function bodies. This method
        correctly handles semicolons inside those quoted sections.

        Args:
            sql: SQL text containing one or more statements.

        Returns:
            List of individual SQL statements.
        """
        statements = []
        current = []
        in_dollar_quote = False
        dollar_tag = ""
        i = 0

        while i < len(sql):
            char = sql[i]

            # Check for dollar quote start/end
            if char == "$":
                # Look for dollar quote tag (e.g., $$ or $tag$)
                j = i + 1
                while j < len(sql) and (sql[j].isalnum() or sql[j] == "_"):
                    j += 1
                if j < len(sql) and sql[j] == "$":
                    tag = sql[i : j + 1]
                    if not in_dollar_quote:
                        in_dollar_quote = True
                        dollar_tag = tag
                    elif tag == dollar_tag:
                        in_dollar_quote = False
                        dollar_tag = ""
                    current.append(tag)
                    i = j + 1
                    continue

            # Handle semicolons (statement separator) only outside quotes
            if char == ";" and not in_dollar_quote:
                stmt = "".join(current).strip()
                if stmt:
                    statements.append(stmt)
                current = []
            else:
                current.append(char)
            i += 1

        # Add final statement if any
        stmt = "".join(current).strip()
        if stmt:
            statements.append(stmt)

        return statements

    def init_tables(self) -> None:
        """
        Create all database tables if they don't exist.

        This method reads the schema.sql file and executes all DDL statements
        to create tables, indexes, and triggers.
        """
        log.info("Initializing database tables...")
        prepare_database(self.engine)

        schema_file = QUERIES_DIR / "schema.sql"
        if not schema_file.exists():
            raise ValueError(f"Schema file not found: {schema_file}")

        # Read and execute schema SQL
        schema_sql = schema_file.read_text()

        # Split by -- name: comments and execute each block
        pattern = r"--\s*name:\s*\w+\s*\n"
        blocks = re.split(pattern, schema_sql)

        # The run that creates uploaded_files gives the existing files their owner; the one
        # that adds its conversation_id links them to their conversations
        backfill_file_owners = not inspect(self.engine).has_table("uploaded_files")
        link_files = files_lack_conversations(self.engine)
        fill_memory = messages_lack_memory(self.engine)
        add_creators = personas_lack_creator(self.engine)
        add_public = personas_lack_public(self.engine)

        with self.connection() as conn:
            for block in blocks:
                block = block.strip()
                if block:
                    # Split statements carefully, respecting dollar-quoted strings
                    statements = self._split_sql_statements(block)
                    for stmt in statements:
                        try:
                            conn.execute(text(stmt))
                        except Exception as e:
                            log.warning(f"Statement warning (may be expected): {e}")

            if backfill_file_owners:
                added, unowned = backfill_uploaded_files(conn)
                log.info(
                    f"Created uploaded_files: {added} existing file(s) got the owner of the conversation "
                    f"that references them, {unowned} without owner can't be read any more"
                )
            if link_files:
                linked = backfill_file_conversations(conn)
                log.info(
                    f"Files belong to conversations now: {linked} existing file(s) got the conversation "
                    f"whose message attaches them"
                )
            if fill_memory:
                filled = backfill_message_memory(conn)
                log.info(
                    f"Messages belong to a memory now: {filled} existing message(s) got the one of their "
                    f"conversation's agent"
                )
            if add_creators:
                reverse_sort_orders(conn)
                creators = backfill_persona_creators(conn)
                log.info(
                    f"Higher sort orders come first now: turned the existing ones around; {creators} hidden "
                    f"agent(s) got the user who talks to them as creator"
                )
            if add_public:
                public = backfill_persona_public(conn)
                log.info(
                    f"Agents are their creator's until made public now: {public} existing agent(s) are "
                    f"public, hidden ones with a creator stay their creator's"
                )

        log.info("Database tables initialized successfully")

    # =========================================================================
    # User CRUD Operations
    # =========================================================================

    def get_user_by_id(self, user_id: int) -> Optional[dict]:
        """
        Get a user by their ID.

        Args:
            user_id: The user's ID.

        Returns:
            User dictionary or None if not found.
        """
        log.debug(f"Getting user by id: {user_id}")
        with self.connection() as conn:
            stmt = select(users).where(users.c.id == user_id)
            result = conn.execute(stmt).fetchone()
            user = self._row_to_dict(result)
            if user:
                log.debug(f"Found user: {user.get('email')}")
            else:
                log.debug(f"User not found: {user_id}")
            return user

    def get_user_by_email(self, email: str) -> Optional[dict]:
        """
        Get a user by their email address (case-insensitive).

        Args:
            email: The user's email address.

        Returns:
            User dictionary or None if not found.
        """
        log.debug(f"Getting user by email: {email}")
        with self.connection() as conn:
            stmt = select(users).where(users.c.email.ilike(email))
            result = conn.execute(stmt).fetchone()
            user = self._row_to_dict(result)
            if user:
                log.debug(f"Found user id: {user.get('id')}")
            else:
                log.debug(f"User not found: {email}")
            return user

    def get_user_by_oidc_sub(self, oidc_sub: str) -> Optional[dict]:
        """
        Get the user an OIDC login belongs to.

        Args:
            oidc_sub: The provider's subject id (the ID token's sub claim).

        Returns:
            User dictionary or None if no user has this subject id.
        """
        with self.connection() as conn:
            stmt = select(users).where(users.c.oidc_sub == oidc_sub)
            return self._row_to_dict(conn.execute(stmt).fetchone())

    def link_oidc_user(self, user_id: int, oidc_sub: str) -> Optional[dict]:
        """
        Link an existing user to an OIDC subject id, so later logins find it by that id.

        Args:
            user_id: The user's ID.
            oidc_sub: The provider's subject id.

        Returns:
            Updated user dictionary or None if not found.
        """
        with self.connection() as conn:
            stmt = (
                update(users)
                .where(users.c.id == user_id)
                .values(oidc_sub=oidc_sub)
                .returning(users)
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.info(f"Linked user {user_id} to an OIDC login")
            return self._row_to_dict(result)

    def create_user(
        self, email: str, name: str = None, is_guest: bool = False, oidc_sub: str = None
    ) -> dict:
        """
        Create a new user.

        Args:
            email: The user's email address.
            name: The user's name (optional).
            is_guest: A user for one guest login; deleted by delete_stale_guest_users().
            oidc_sub: The OIDC provider's subject id, for users who log in through it.

        Returns:
            The created user dictionary.
        """
        with self.connection() as conn:
            stmt = (
                insert(users)
                .values(email=email, name=name, is_guest=is_guest, oidc_sub=oidc_sub)
                .returning(users)
            )
            result = conn.execute(stmt).fetchone()
            log.info(f"Created user: {email}")
            return self._row_to_dict(result)

    def update_user(
        self, user_id: int, name: str = None, email: str = None
    ) -> Optional[dict]:
        """
        Update a user's information.

        Args:
            user_id: The user's ID.
            name: New name (optional).
            email: New email (optional).

        Returns:
            Updated user dictionary or None if not found.
        """
        log.debug(f"Updating user {user_id}: name={name}, email={email}")
        values = {}
        if name is not None:
            values["name"] = name
        if email is not None:
            values["email"] = email

        if not values:
            log.debug("No values to update")
            return self.get_user_by_id(user_id)

        with self.connection() as conn:
            stmt = (
                update(users)
                .where(users.c.id == user_id)
                .values(**values)
                .returning(users)
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.info(f"Updated user: {user_id}")
            return self._row_to_dict(result)

    def delete_user(self, user_id: int) -> bool:
        """
        Delete a user.

        Args:
            user_id: The user's ID.

        Returns:
            True if deleted, False if not found.
        """
        log.debug(f"Deleting user: {user_id}")
        with self.connection() as conn:
            stmt = delete(users).where(users.c.id == user_id)
            result = conn.execute(stmt)
            deleted = result.rowcount > 0
            if deleted:
                log.info(f"Deleted user: {user_id}")
            else:
                log.debug(f"User not found for deletion: {user_id}")
            return deleted

    # =========================================================================
    # Conversation CRUD Operations
    # =========================================================================

    def get_conversation_by_id(
        self,
        conversation_id: str,
        user_id: int = None,
        include_message_count: bool = False,
    ) -> Optional[dict]:
        """
        Get a conversation by its ID.

        Args:
            conversation_id: The conversation's UUID.
            user_id: Optional user ID for ownership check (None allows any).
            include_message_count: If True, include message count in result.

        Returns:
            Conversation dictionary or None if not found.
        """
        log.debug(f"Getting conversation: {conversation_id}, user_id: {user_id}")
        with self.connection() as conn:
            if include_message_count:
                if user_id is not None:
                    query = self._load_query(
                        "complex.sql", "get_conversation_with_message_count"
                    )
                    result = conn.execute(
                        text(query),
                        {"conversation_id": conversation_id, "user_id": user_id},
                    ).fetchone()
                else:
                    query = self._load_query(
                        "complex.sql", "get_conversation_with_message_count_guest"
                    )
                    result = conn.execute(
                        text(query), {"conversation_id": conversation_id}
                    ).fetchone()
            else:
                stmt = select(conversations).where(
                    conversations.c.id == conversation_id
                )
                if user_id is not None:
                    stmt = stmt.where(conversations.c.userId == user_id)
                result = conn.execute(stmt).fetchone()

            conv = self._row_to_dict(result)
            if conv:
                log.debug(f"Found conversation: {conversation_id}")
            else:
                log.debug(f"Conversation not found: {conversation_id}")
            return conv

    def get_conversations_by_user(self, user_id: int) -> list[dict]:
        """
        Get all conversations for a user.

        Args:
            user_id: The user's ID.

        Returns:
            List of conversation dictionaries.
        """
        log.debug(f"Getting conversations for user: {user_id}")
        with self.connection() as conn:
            stmt = (
                select(conversations)
                .where(
                    conversations.c.userId == user_id,
                    # The chats with the builders of stories are only shown there (docs/stories.md)
                    conversations.c.story_of.is_(None),
                )
                .order_by(
                    func.coalesce(
                        conversations.c.lastMessageAt, conversations.c.createdAt
                    ).desc()
                )
            )
            results = conn.execute(stmt).fetchall()
            conv_list = [self._row_to_dict(row) for row in results]
            log.debug(f"Found {len(conv_list)} conversations for user {user_id}")
            return conv_list

    def create_conversation(
        self,
        conversation_id: str,
        user_id: int,
        name: str,
        participants: str = None,
        last_modified: int = None,
        model_id: int = None,
        persona_id: int = None,
        persona_values: dict = None,
        hidden: bool = False,
        hidden_by: Optional[str] = None,
        system_prompt: Optional[str] = None,
        parent_id: Optional[str] = None,
        fork_message_id: Optional[int] = None,
        side_chat: bool = False,
        story_of: Optional[str] = None,
    ) -> dict:
        """
        Create a new conversation.

        Args:
            conversation_id: UUID for the conversation.
            user_id: Owner's user ID.
            name: Conversation name.
            participants: JSON-encoded participant list (optional).
            last_modified: Unix timestamp (optional).
            model_id: Catalog model (llm_models.id); None = the user's default model.
            persona_id: Persona (personas.id); None = no persona.
            persona_values: Values for the persona's variables, stored as JSONB.
            hidden: Hidden.
            hidden_by: Who set hidden ('user' or 'agent'), None = nobody.
            system_prompt: The conversation's own system prompt (manual editing), None = built from its agent.
            parent_id: A side chat: the conversation it was forked from (docs/side_chats.md).
            fork_message_id: A side chat: the message of the parent it was forked from.
            side_chat: A side chat.
            story_of: The chat with a story's builder: the conversation the story is from (docs/stories.md).

        Returns:
            The created conversation dictionary.
        """
        with self.connection() as conn:
            stmt = (
                insert(conversations)
                .values(
                    id=conversation_id,
                    userId=user_id,
                    name=name,
                    participants=participants,
                    lastModified=last_modified,
                    model_id=model_id,
                    persona_id=persona_id,
                    persona_values=_jsonb(persona_values),
                    hidden=bool(hidden),
                    hidden_by=hidden_by,
                    system_prompt=system_prompt,
                    parent_id=parent_id,
                    fork_message_id=fork_message_id,
                    side_chat=bool(side_chat),
                    story_of=story_of,
                )
                .returning(conversations)
            )
            result = conn.execute(stmt).fetchone()
            log.info(f"Created conversation: {conversation_id}")
            return self._row_to_dict(result)

    def import_conversation(
        self,
        conversation_id: str,
        user_id: int,
        name: str,
        created_at: datetime,
        updated_at: datetime,
        message_rows: list[dict],
        hidden: bool = False,
    ) -> dict:
        """
        Create a conversation with its messages in one transaction (conversation import).

        Message ids are unique across all conversations, so an id that is taken
        (e.g. by the same file imported before) moves to the next free millisecond.
        The ids keep the order of message_rows, and each message's time is its id
        in seconds, like the messages the server stores itself.

        Args:
            conversation_id: UUID for the conversation.
            user_id: Owner's user ID.
            name: Conversation name.
            created_at: When the conversation was created (naive UTC).
            updated_at: When the conversation was last changed (naive UTC).
            message_rows: Column values of the messages in conversation order; 'id' is
                the wanted id (the message's time in milliseconds). A message's other versions
                are in 'alternatives' (message_alternatives columns with their position and branch),
                the place of the one shown in 'alternative_position', its branch in
                'alternative_branch'. 'branches' has the messages after the versions of other
                branches: {branch: message rows}.
            hidden: Hidden.

        Returns:
            The created conversation dictionary.
        """
        with self.connection() as conn:
            result = conn.execute(
                insert(conversations)
                .values(
                    id=conversation_id,
                    userId=user_id,
                    name=name,
                    participants=json.dumps(["user", "Assistant"]),
                    createdAt=created_at,
                    updatedAt=updated_at,
                    lastModified=int(
                        updated_at.replace(tzinfo=timezone.utc).timestamp()
                    ),
                    hidden=bool(hidden),
                )
                .returning(conversations)
            ).fetchone()

            previous_id = self._import_messages(conn, conversation_id, message_rows)
            if previous_id:
                _note_new_message(conn, conversation_id, previous_id)
                result = conn.execute(
                    select(conversations).where(conversations.c.id == conversation_id)
                ).fetchone()

            log.info(
                f"Imported conversation {conversation_id} with {len(message_rows)} messages"
            )
            return self._row_to_dict(result)

    @staticmethod
    def _import_messages(
        conn: Connection,
        conversation_id: str,
        message_rows: list[dict],
        previous_id: int = 0,
    ) -> int:
        """
        Store messages after previous_id, see import_conversation(), and what follows the versions
        that aren't shown.

        Returns:
            The id of the last one (previous_id without any).
        """
        for row in message_rows:
            values = {
                key: _jsonb(value) if key in ("agent_steps", "usage") else value
                for key, value in row.items()
                if key not in ("alternatives", "branches")
            }
            alternatives = row.get("alternatives") or []
            if not alternatives:
                values.pop("alternative_position", None)
                values.pop("alternative_branch", None)
            message_id = max(values.pop("id"), previous_id + 1)
            while True:
                stmt = (
                    pg_insert(messages)
                    .values(
                        **values,
                        id=message_id,
                        conversationId=conversation_id,
                        time=message_id // 1000,
                        version=1,
                        lastModified=message_id // 1000,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )
                if conn.execute(stmt).rowcount:
                    break
                message_id += 1
            previous_id = message_id
            for alternative in alternatives:
                conn.execute(
                    insert(message_alternatives).values(
                        message_id=message_id,
                        conversation_id=conversation_id,
                        position=alternative["position"],
                        branch=alternative.get("branch"),
                        tool_record=null(),
                        **_version_values(
                            {
                                column: alternative.get(column)
                                for column in ANSWER_VERSION_COLUMNS
                            }
                        ),
                    )
                )
            # Attachments in no conversation yet (the file's first conversation keeps it)
            _link_message_files(
                conn, conversation_id, message_id, row.get("content") or ""
            )
            # Nothing follows this message yet: a branch's messages are stored after it, then parked
            for branch, rows in (
                (row.get("branches") or {}).items() if alternatives else ()
            ):
                Database._import_messages(
                    conn, conversation_id, rows, message_id
                )
                _park_following(conn, conversation_id, message_id, branch)
        return previous_id

    # ==================== Side chats (docs/side_chats.md) ====================

    def get_side_chats(self, parent_id: str) -> list[dict]:
        """The side chats of a conversation (not the ones made conversations of their own), oldest first."""
        with self.connection() as conn:
            rows = conn.execute(
                select(conversations)
                .where(
                    conversations.c.parent_id == parent_id,
                    conversations.c.side_chat.is_(True),
                )
                .order_by(conversations.c.createdAt, conversations.c.id)
            ).fetchall()
            return [self._row_to_dict(row) for row in rows]

    def get_fork(self, conversation_id: str) -> Optional[dict]:
        """
        Where a side chat was forked from: {'parent_id', 'fork_message_id', 'path'}, or None for a
        conversation that isn't a side chat (any more), or whose conversation is gone. path is the way
        to that message if it isn't shown now (_path_to()): the side chat keeps the messages it had.
        """
        with self.connection() as conn:
            row = conn.execute(
                select(
                    conversations.c.parent_id, conversations.c.fork_message_id
                ).where(
                    conversations.c.id == conversation_id,
                    conversations.c.side_chat.is_(True),
                    conversations.c.parent_id.is_not(None),
                    conversations.c.fork_message_id.is_not(None),
                )
            ).fetchone()
            if row is None:
                return None
            return {
                "parent_id": row.parent_id,
                "fork_message_id": row.fork_message_id,
                "path": _path_to(conn, row.parent_id, row.fork_message_id),
            }

    @staticmethod
    def _files_of_fork(fork: dict):
        """The condition for the files a side chat has from its conversation, up to where it was forked."""
        files = uploaded_files.c
        if fork["path"]:
            at = files.message_id.in_(
                select(messages.c.id).where(
                    _on_path(fork["parent_id"], fork["fork_message_id"], fork["path"])
                )
            )
        else:
            at = (files.message_id <= fork["fork_message_id"]) & ~Database._parked_file()
        return (files.conversation_id == fork["parent_id"]) & at

    @staticmethod
    def _parked_file():
        """The condition for a file of a message that isn't shown now."""
        return (
            select(messages.c.id)
            .where(
                messages.c.id == uploaded_files.c.message_id,
                messages.c.parked_in.is_not(None),
            )
            .exists()
        )

    def get_files_of_fork(self, fork: dict, user_id: int) -> list[dict]:
        """The files that came with the messages a side chat has from its conversation, oldest first."""
        with self.connection() as conn:
            stmt = (
                select(uploaded_files)
                .where(self._files_of_fork(fork), uploaded_files.c.user_id == user_id)
                .order_by(uploaded_files.c.created_at, uploaded_files.c.file_id)
            )
            return [self._row_to_dict(row) for row in conn.execute(stmt)]

    def get_messages_of_fork(
        self, fork: dict, limit: Optional[int] = None, role: Optional[str] = None
    ) -> list[dict]:
        """
        The messages a side chat has from its conversation (get_fork()): up to the one it was forked
        from, oldest first, with limit only the last ones. A message whose version on the way there
        isn't the one shown has that version's columns, and its tool record in 'tool_record'. With
        role only the messages of that roleName.
        """
        with self.connection() as conn:
            return [
                message
                for message, _ in self._fork_messages(
                    conn, fork, limit, role, versions=False
                )
            ]

    def get_fork_with_versions(self, fork: dict) -> list[tuple[dict, list[dict]]]:
        """
        The messages of get_messages_of_fork(), each with its other versions (message_alternatives
        columns). They all share the messages after them: what followed the other ones isn't part
        of the side chat.
        """
        with self.connection() as conn:
            return self._fork_messages(conn, fork)

    def _fork_messages(
        self,
        conn: Connection,
        fork: dict,
        limit: Optional[int] = None,
        role: Optional[str] = None,
        versions: bool = True,
    ) -> list[tuple[dict, list[dict]]]:
        """See get_messages_of_fork() and get_fork_with_versions()."""
        path = dict(fork["path"])
        condition = _on_path(fork["parent_id"], fork["fork_message_id"], fork["path"])
        if role is not None:
            condition &= messages.c.roleName == role
        rows = [
            self._row_to_dict(row)
            for row in conn.execute(
                select(messages)
                .where(condition)
                .order_by(messages.c.id.desc())
                .limit(limit)
            )
        ]
        rows.reverse()
        wanted = [
            row["id"]
            for row in rows
            if row["id"] in path or (versions and row["alternative_position"])
        ]
        others: dict = {}
        for row in conn.execute(
            select(message_alternatives)
            .where(message_alternatives.c.message_id.in_(wanted))
            .order_by(message_alternatives.c.message_id, message_alternatives.c.position)
        ):
            others.setdefault(row.message_id, []).append(self._row_to_dict(row))

        found = []
        for row in rows:
            alternatives = others.get(row["id"], [])
            branch = path.get(row["id"])
            taken = [
                version for version in alternatives if (version["branch"] or 0) == branch
            ]
            if taken:
                # The version that is shown now is one of the others here
                shown = {
                    **{column: row[column] for column in ANSWER_VERSION_COLUMNS},
                    "position": row["alternative_position"],
                    "tool_record": conn.execute(
                        select(message_tool_records.c.record).where(
                            message_tool_records.c.message_id == row["id"]
                        )
                    ).scalar(),
                }
                alternatives = sorted(
                    [version for version in alternatives if version is not taken[-1]]
                    + [shown],
                    key=lambda version: version["position"],
                )
                row = {
                    **row,
                    **{column: taken[-1][column] for column in ANSWER_VERSION_COLUMNS},
                    "alternative_position": taken[-1]["position"],
                    "tool_record": taken[-1]["tool_record"],
                }
            found.append(
                (
                    {**row, "alternative_branch": None},
                    [{**version, "branch": None} for version in alternatives],
                )
            )
        return found

    def promote_side_chat(
        self, conversation_id: str, file_ids: Optional[dict] = None
    ) -> Optional[dict]:
        """
        Make a side chat a conversation of its own: copy the messages of its parent up to the one
        it was forked from into it, with their tool records and their other versions, and
        the files of those messages (file_ids: {the parent's file id: the id of its copy}, whose
        stored bytes the caller has copied already; the copies' rows are made here, and the copied
        messages refer to them). The copies get ids as import_conversation() picks them: the
        original's, else the next free millisecond, in order, so they stay before the side chat's
        own messages. A summary isn't copied: the next answer writes one when the history needs it.
        Its fork_message_id then is the copy of the message it was forked from.

        Returns:
            The conversation's row, or None if it doesn't exist. A conversation that isn't a side
            chat is returned unchanged.
        """
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        file_ids = file_ids or {}
        with self.connection() as conn:
            conv = conn.execute(
                select(conversations)
                .where(conversations.c.id == conversation_id)
                .with_for_update()
            ).fetchone()
            if conv is None or not conv.side_chat:
                return self._row_to_dict(conv)
            parent_id, fork = conv.parent_id, conv.fork_message_id
            copied = {}  # The parent's message id: the copy's
            if parent_id is not None and fork is not None:
                rows = self._fork_messages(
                    conn,
                    {
                        "parent_id": parent_id,
                        "fork_message_id": fork,
                        "path": _path_to(conn, parent_id, fork),
                    },
                )
                records = {
                    row.message_id: row.record
                    for row in conn.execute(
                        select(message_tool_records).where(
                            message_tool_records.c.message_id.in_(
                                [row["id"] for row, _ in rows]
                            )
                        )
                    )
                }

                previous_id = 0
                for row, versions in rows:
                    values = dict(row)
                    original_id = values.pop("id")
                    if "tool_record" in values:  # Of the version the side chat has
                        records[original_id] = values.pop("tool_record")
                    for column in (
                        "conversationId",
                        "updated_at",
                        "memory_vault",
                        "parked_in",
                        "parked_message_id",
                        "parked_branch",
                        "parked_reviewed",
                    ):
                        values.pop(column, None)
                    values = {
                        key: _jsonb(_with_file_ids(value, file_ids))
                        if key in ("agent_steps", "usage")
                        else _with_file_ids(value, file_ids)
                        for key, value in values.items()
                    }
                    message_id = max(original_id, previous_id + 1)
                    while not conn.execute(
                        pg_insert(messages)
                        .values(**values, id=message_id, conversationId=conversation_id)
                        .on_conflict_do_nothing(index_elements=["id"])
                    ).rowcount:
                        message_id += 1
                    previous_id = message_id
                    copied[original_id] = message_id
                    if records.get(original_id):
                        conn.execute(
                            insert(message_tool_records).values(
                                message_id=message_id,
                                conversation_id=conversation_id,
                                record=_with_file_ids(records[original_id], file_ids),
                            )
                        )
                    for version in versions:
                        conn.execute(
                            insert(message_alternatives).values(
                                message_id=message_id,
                                conversation_id=conversation_id,
                                position=version["position"],
                                tool_record=_jsonb(
                                    _with_file_ids(version.get("tool_record"), file_ids)
                                ),
                                **{
                                    column: _jsonb(_with_file_ids(value, file_ids))
                                    if column in ("agent_steps", "usage")
                                    else value
                                    for column, value in _version_values(
                                        version
                                    ).items()
                                },
                            )
                        )

            # The copies of the files: rows of their own in this conversation, at the copied messages
            for original, copy in file_ids.items():
                row = conn.execute(
                    select(uploaded_files).where(uploaded_files.c.file_id == original)
                ).fetchone()
                if row is None:
                    continue
                values = self._row_to_dict(row)
                values.update(
                    file_id=copy,
                    conversation_id=conversation_id,
                    message_id=copied.get(values.get("message_id")),
                )
                conn.execute(insert(uploaded_files).values(**values))

            # fork_message_id now names the copy of the message it was forked from: the chat shows
            # "Forked from" after it (the last copy, if that message was deleted from the parent)
            result = conn.execute(
                update(conversations)
                .where(conversations.c.id == conversation_id)
                .values(
                    side_chat=False,
                    fork_message_id=copied.get(
                        fork, max(copied.values(), default=None)
                    ),
                )
                .returning(conversations)
            ).fetchone()
            log.info(
                f"Side chat {conversation_id} made a conversation: {len(copied)} messages and "
                f"{len(file_ids)} files of {parent_id} copied"
            )
            return self._row_to_dict(result)

    def update_conversation(
        self,
        conversation_id: str,
        user_id: int = None,
        name: str = None,
        version: int = None,
        last_modified: int = None,
        model_id=UNSET,
        persona_id=UNSET,
        persona_values=UNSET,
        hidden=UNSET,
        hidden_by=UNSET,
        system_prompt=UNSET,
    ) -> Optional[dict]:
        """
        Update a conversation.

        Args:
            conversation_id: The conversation's UUID.
            user_id: Optional user ID for ownership check.
            name: New name (optional).
            version: New version for optimistic locking (optional).
            last_modified: Unix timestamp (optional).
            model_id: New catalog model; None clears it, UNSET keeps it.
            persona_id: New persona; None clears it, UNSET keeps it.
            persona_values: New persona variable values; None clears them, UNSET keeps them.
            hidden: Hidden or not; UNSET keeps it.
            hidden_by: Who set it ('user' or 'agent'); UNSET keeps it.
            system_prompt: The conversation's own system prompt; None goes back to the one built
                from its agent, '' sends none, UNSET keeps it.

        Returns:
            Updated conversation dictionary or None if not found.
        """
        log.debug(
            f"Updating conversation {conversation_id}: name={name and name[:100]}, version={version}, "
            f"model_id={model_id}, persona_id={persona_id}"
        )
        values = {}
        if name is not None:
            values["name"] = name
        if version is not None:
            values["version"] = version
        if last_modified is not None:
            values["lastModified"] = last_modified
        if model_id is not UNSET:
            values["model_id"] = model_id
        if persona_id is not UNSET:
            values["persona_id"] = persona_id
        if persona_values is not UNSET:
            values["persona_values"] = _jsonb(persona_values)
        if hidden is not UNSET:
            values["hidden"] = bool(hidden)
        if hidden_by is not UNSET:
            values["hidden_by"] = hidden_by
        if system_prompt is not UNSET:
            values["system_prompt"] = system_prompt

        if not values:
            log.debug("No values to update")
            return self.get_conversation_by_id(conversation_id, user_id)

        with self.connection() as conn:
            stmt = update(conversations).where(conversations.c.id == conversation_id)
            if user_id is not None:
                stmt = stmt.where(conversations.c.userId == user_id)
            stmt = stmt.values(**values).returning(conversations)
            result = conn.execute(stmt).fetchone()
            if result:
                log.info(f"Updated conversation: {conversation_id}")
            return self._row_to_dict(result)

    def delete_conversation(self, conversation_id: str, user_id: int = None) -> bool:
        """
        Delete a conversation and all its messages.

        Messages are automatically deleted via ON DELETE CASCADE.

        Args:
            conversation_id: The conversation's UUID.
            user_id: Optional user ID for ownership check.

        Returns:
            True if deleted, False if not found.
        """
        with self.connection() as conn:
            stmt = delete(conversations).where(conversations.c.id == conversation_id)
            if user_id is not None:
                stmt = stmt.where(conversations.c.userId == user_id)
            result = conn.execute(stmt)
            if result.rowcount > 0:
                log.info(f"Deleted conversation: {conversation_id}")
            return result.rowcount > 0

    def get_conversation_owner(self, conversation_id: str) -> Optional[int]:
        """
        Get the owner's user ID for a conversation.

        Args:
            conversation_id: The conversation's UUID.

        Returns:
            User ID or None if conversation not found.
        """
        log.debug(f"Getting owner for conversation: {conversation_id}")
        with self.connection() as conn:
            stmt = select(conversations.c.userId).where(
                conversations.c.id == conversation_id
            )
            result = conn.execute(stmt).fetchone()
            owner_id = result[0] if result else None
            log.debug(f"Conversation {conversation_id} owner: {owner_id}")
            return owner_id

    # =========================================================================
    # Message CRUD Operations
    # =========================================================================

    def get_message_by_id(
        self, message_id: int, conversation_id: str
    ) -> Optional[dict]:
        """
        Get a message by its ID.

        Args:
            message_id: The message's ID.
            conversation_id: The conversation's UUID.

        Returns:
            Message dictionary or None if not found.
        """
        log.debug(f"Getting message: {message_id} from conversation {conversation_id}")
        with self.connection() as conn:
            stmt = select(messages).where(
                (messages.c.id == message_id)
                & (messages.c.conversationId == conversation_id)
            )
            result = conn.execute(stmt).fetchone()
            msg = self._row_to_dict(result)
            if msg:
                log.debug(f"Found message: {message_id}")
            else:
                log.debug(f"Message not found: {message_id}")
            return msg

    def get_messages_by_conversation(
        self,
        conversation_id: str,
        before_timestamp: int = None,
        after_timestamp: int = None,
        limit: int = 30,
    ) -> list[dict]:
        """
        Get messages from a conversation.

        Args:
            conversation_id: The conversation's UUID.
            before_timestamp: Get messages before this timestamp (pagination).
            after_timestamp: Get messages after this timestamp (incremental sync).
            limit: Maximum number of messages to return (None: all of them).

        Returns:
            List of message dictionaries.
        """
        log.debug(
            f"Getting messages for {conversation_id}: before={before_timestamp}, after={after_timestamp}, limit={limit}"
        )
        with self.connection() as conn:
            if before_timestamp is not None:
                query = self._load_query("complex.sql", "get_messages_before_timestamp")
                results = conn.execute(
                    text(query),
                    {
                        "conversation_id": conversation_id,
                        "before_timestamp": before_timestamp,
                        "limit": limit,
                    },
                ).fetchall()
            elif after_timestamp is not None:
                query = self._load_query("complex.sql", "get_messages_after_timestamp")
                results = conn.execute(
                    text(query),
                    {
                        "conversation_id": conversation_id,
                        "after_timestamp": after_timestamp,
                    },
                ).fetchall()
            else:
                stmt = (
                    select(messages)
                    .where(messages.c.conversationId == conversation_id)
                    .order_by(messages.c.time.desc())
                    .limit(limit)
                )
                results = conn.execute(stmt).fetchall()

            msg_list = [self._row_to_dict(row) for row in results]
            log.debug(
                f"Retrieved {len(msg_list)} messages for conversation {conversation_id}"
            )
            return msg_list

    def get_newest_messages(
        self, conversation_id: str, limit: int = 20, before_id: int = None
    ) -> list[dict]:
        """
        A conversation's newest messages, oldest first, for the browsers' sync.

        The order is the message id (the server's clock in milliseconds, unique), not the
        time: that is in seconds, and a message and the answer to it share theirs, so a page
        cut by time could end between the two.

        Args:
            conversation_id: The conversation's UUID.
            limit: How many messages at most.
            before_id: Only the messages before this one (the page before it).

        Returns:
            List of message dictionaries, oldest first.
        """
        with self.connection() as conn:
            condition = messages.c.conversationId == conversation_id
            if before_id is not None:
                condition &= messages.c.id < before_id
            results = conn.execute(
                select(messages)
                .where(condition)
                .order_by(messages.c.id.desc())
                .limit(limit)
            ).fetchall()
            return [self._row_to_dict(row) for row in reversed(results)]

    def get_messages_from(self, conversation_id: str, first_id: int = 0) -> list[dict]:
        """
        A conversation's messages from one on (id, roleName, content), oldest first, without the
        system messages: what is read when somebody listens to the chat.
        """
        with self.connection() as conn:
            rows = conn.execute(
                select(messages.c.id, messages.c.roleName, messages.c.content)
                .where(
                    messages.c.conversationId == conversation_id,
                    messages.c.id >= first_id,
                    messages.c.roleName != "system",
                )
                .order_by(messages.c.id)
            )
            return [self._row_to_dict(row) for row in rows]

    def get_system_messages(
        self, conversation_id: str, before_id: int = None
    ) -> list[dict]:
        """
        Get a conversation's system messages, oldest first.

        Args:
            conversation_id: The conversation's UUID.
            before_id: Only the ones before this message id.

        Returns:
            List of message dictionaries.
        """
        with self.connection() as conn:
            condition = (messages.c.conversationId == conversation_id) & (
                messages.c.roleName == "system"
            )
            if before_id is not None:
                condition &= messages.c.id < before_id
            results = conn.execute(
                select(messages).where(condition).order_by(messages.c.id)
            ).fetchall()
            return [self._row_to_dict(row) for row in results]

    # ==================== Memory review ====================

    def get_messages_for_review(
        self, conversation_id: str, after_id: int, context: int = 4
    ) -> tuple[list[dict], list[dict]]:
        """
        A conversation's messages for the memory review, oldest first, without system messages.

        Args:
            conversation_id: The conversation's UUID.
            after_id: The newest message id the last review read (0: none).
            context: How many of the messages up to after_id to return as context.

        Returns:
            (the last `context` messages up to after_id, the messages after it)
        """
        with self.connection() as conn:
            base = select(messages).where(
                messages.c.conversationId == conversation_id,
                messages.c.roleName != "system",
            )
            new = conn.execute(
                base.where(messages.c.id > after_id).order_by(messages.c.id)
            ).fetchall()
            earlier = (
                conn.execute(
                    base.where(messages.c.id <= after_id)
                    .order_by(messages.c.id.desc())
                    .limit(context)
                ).fetchall()
                if context
                else []
            )
        return [self._row_to_dict(row) for row in reversed(earlier)], [
            self._row_to_dict(row) for row in new
        ]

    def get_conversations_for_memory_review(
        self,
        idle_before: datetime,
        active_after: datetime,
        retry_before: datetime,
        limit: int = 20,
    ) -> list[dict]:
        """
        Conversations the memory review should read: of a signed-in user, with an enabled persona
        that selects the knowledge base, a message newer than the last review, no new message since
        idle_before but one after active_after, and no failed review after retry_before. Quiet
        for longest first. Not the chats with a story's builder, which are about the story. The caller
        still checks that the user may use the persona.

        Returns:
            Rows with id, userId, persona_id, memory_reviewed_until and last_message_id.
        """
        with self.connection() as conn:
            rows = conn.execute(
                text("""
                SELECT c.id, c."userId", c.persona_id, c.memory_reviewed_until, max(m.id) AS last_message_id
                FROM conversations c
                JOIN users u ON u.id = c."userId" AND NOT coalesce(u.is_guest, false)
                JOIN personas p ON p.id = c.persona_id AND coalesce(p.enabled, true)
                                   AND p.tools @> '["knowledge_base"]'::jsonb
                JOIN messages m ON m."conversationId" = c.id AND m."roleName" <> 'system'
                WHERE c."lastMessageAt" < :idle_before AND c."lastMessageAt" > :active_after
                  AND c.story_of IS NULL
                  AND (c.memory_review_failed_at IS NULL OR c.memory_review_failed_at < :retry_before)
                GROUP BY c.id
                HAVING max(m.id) > coalesce(c.memory_reviewed_until, 0)
                ORDER BY max(c."lastMessageAt")
                LIMIT :limit
            """),
                {
                    "idle_before": idle_before,
                    "active_after": active_after,
                    "retry_before": retry_before,
                    "limit": limit,
                },
            ).fetchall()
        return [dict(row._mapping) for row in rows]

    def get_memory_dream_activity(self, after_id: int, until_id: int) -> list[dict]:
        """
        The conversations with new messages for the nightly consolidation: of signed-in users, with
        an enabled persona that selects the knowledge base and saves on its own (auto_memory: the
        others are left out, in the shared knowledge base too), with a message (not a system message)
        in (after_id, until_id]. Each row: user_id, vault (the persona's id with own_memory, else 0),
        conversation_id, name, persona_id, hidden (marked, or of a hidden agent: ),
        first_message_id and last_message_id in that range.
        """
        with self.connection() as conn:
            rows = conn.execute(
                text("""
                SELECT c."userId" AS user_id,
                       CASE WHEN coalesce(p.own_memory, false) THEN p.id ELSE 0 END AS vault,
                       c.id AS conversation_id, c.name, c.persona_id, (c.hidden OR p.hidden) AS hidden,
                       min(m.id) AS first_message_id, max(m.id) AS last_message_id
                FROM conversations c
                JOIN users u ON u.id = c."userId" AND NOT coalesce(u.is_guest, false)
                JOIN personas p ON p.id = c.persona_id AND coalesce(p.enabled, true)
                                   AND p.tools @> '["knowledge_base"]'::jsonb AND p.auto_memory IS NOT FALSE
                JOIN messages m ON m."conversationId" = c.id AND m."roleName" <> 'system'
                                   AND m.id > :after_id AND m.id <= :until_id
                WHERE c.story_of IS NULL
                GROUP BY c."userId", p.own_memory, p.id, c.id
                ORDER BY min(m.id)
            """),
                {"after_id": after_id, "until_id": until_id},
            ).fetchall()
        return [dict(row._mapping) for row in rows]

    def get_memory_dreams(self) -> dict[tuple[int, int], dict]:
        """How far the nightly consolidation got, by (user_id, vault)."""
        with self.connection() as conn:
            rows = conn.execute(select(memory_dreams)).fetchall()
        return {(row.user_id, row.vault): self._row_to_dict(row) for row in rows}

    def set_memory_dream(
        self,
        user_id: int,
        vault: int,
        dreamed_until: Optional[int] = None,
        failed: bool = False,
    ) -> None:
        """Record a run of the nightly consolidation: how far it got (None keeps it) and whether it failed."""
        values = {
            "failed_at": datetime.now(timezone.utc).replace(tzinfo=None)
            if failed
            else None
        }
        if dreamed_until is not None:
            values["dreamed_until"] = dreamed_until
        statement = pg_insert(memory_dreams).values(
            user_id=user_id, vault=vault, **values
        )
        with self.connection() as conn:
            conn.execute(
                statement.on_conflict_do_update(
                    index_elements=[memory_dreams.c.user_id, memory_dreams.c.vault],
                    set_={**values, "updated_at": func.now()},
                )
            )

    def set_memory_review(
        self,
        conversation_id: str,
        reviewed_until: Optional[int] = None,
        failed: bool = False,
        vault: Optional[int] = None,
    ) -> None:
        """
        Record a memory review: the newest message id it read (None keeps the stored one), and
        whether it failed (the time, so the next try waits) or not (clears a failure).

        Args:
            vault: The memory the review saved to. After a review that read up to reviewed_until,
                the messages up to there that belong to no memory join this one, so its agents can
                search them (docs/past_chats.md); messages with a memory keep theirs.
        """
        values = {
            "memory_review_failed_at": datetime.now(timezone.utc).replace(tzinfo=None)
            if failed
            else None,
            "updatedAt": conversations.c.updatedAt,
        }  # No onupdate now(); the trigger skips these columns
        if reviewed_until is not None:
            values["memory_reviewed_until"] = reviewed_until
        with self.connection() as conn:
            conn.execute(
                update(conversations)
                .where(conversations.c.id == conversation_id)
                .values(**values)
            )
            if vault is not None and reviewed_until is not None and not failed:
                claimed = conn.execute(
                    update(messages)
                    .where(
                        messages.c.conversationId == conversation_id,
                        messages.c.id <= reviewed_until,
                        messages.c.memory_vault.is_(None),
                    )
                    .values(memory_vault=vault, updated_at=messages.c.updated_at)
                ).rowcount  # Not a change of the message
                if claimed:
                    log.info(
                        f"Memory review of conversation {conversation_id}: {claimed} message(s) joined "
                        f"memory {vault}"
                    )

    def join_memory(
        self, conversation_id: str, vault: int
    ) -> tuple[int, int, Optional[int]]:
        """
        The memory review of an agent that doesn't save on its own (personas.auto_memory off): the
        conversation's messages that belong to no memory join this one, as after a review, and the
        review's mark moves to its newest message; nothing is read or saved (docs/past_chats.md).

        Returns:
            (the messages that joined, the messages that belong to another memory and stay there,
            the newest message's id: the mark; None for a conversation without messages)
        """
        with self.connection() as conn:
            newest = conn.execute(
                select(func.max(messages.c.id)).where(
                    messages.c.conversationId == conversation_id
                )
            ).scalar()
            if newest is None:
                return 0, 0, None
            conn.execute(
                update(conversations)
                .where(conversations.c.id == conversation_id)
                .values(
                    memory_reviewed_until=newest,
                    memory_review_failed_at=None,
                    updatedAt=conversations.c.updatedAt,
                )
            )  # No change of the conversation, as in set_memory_review()
            joined = conn.execute(
                update(messages)
                .where(
                    messages.c.conversationId == conversation_id,
                    messages.c.id <= newest,
                    messages.c.memory_vault.is_(None),
                )
                .values(memory_vault=vault, updated_at=messages.c.updated_at)
            ).rowcount  # Not a change of the message
            elsewhere = (
                conn.execute(
                    select(func.count())
                    .select_from(messages)
                    .where(
                        messages.c.conversationId == conversation_id,
                        messages.c.memory_vault.is_not(None),
                        messages.c.memory_vault != vault,
                    )
                ).scalar()
                or 0
            )
        if joined:
            log.info(
                f"Memory of conversation {conversation_id}: {joined} message(s) joined memory {vault}, "
                f"nothing saved (the agent doesn't save on its own)"
            )
        return joined, elsewhere, newest

    def get_message_count(self, conversation_id: str) -> int:
        """
        Get the number of messages in a conversation.

        Args:
            conversation_id: The conversation's UUID.

        Returns:
            Number of messages.
        """
        log.debug(f"Getting message count for conversation: {conversation_id}")
        with self.connection() as conn:
            stmt = select(func.count(messages.c.id)).where(
                messages.c.conversationId == conversation_id
            )
            result = conn.execute(stmt).scalar()
            count = result or 0
            log.debug(f"Message count for {conversation_id}: {count}")
            return count

    def get_conversation_summary(self, conversation_id: str) -> Optional[dict]:
        """
        Get the summary of a conversation's oldest messages (see backend/services/conversation_summary.py).

        Args:
            conversation_id: The conversation's UUID.

        Returns:
            The summary row (conversation_id, covers_until, message_count, content,
            model_name, created_at), or None if the conversation has none.
        """
        with self.connection() as conn:
            row = conn.execute(
                select(conversation_summaries).where(
                    conversation_summaries.c.conversation_id == conversation_id
                )
            ).fetchone()
            return self._row_to_dict(row)

    def save_conversation_summary(
        self,
        conversation_id: str,
        covers_until: int,
        message_count: int,
        content: str,
        model_name: Optional[str] = None,
    ) -> dict:
        """
        Store a conversation's summary, replacing the one it had.

        Args:
            conversation_id: The conversation's UUID.
            covers_until: Id of the newest message it covers; it covers every message up to it.
            message_count: How many messages it covers.
            content: The summary text.
            model_name: The model that wrote it.

        Returns:
            The stored summary row.
        """
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        import time as time_module

        values = {
            "covers_until": covers_until,
            "message_count": message_count,
            "content": content,
            "model_name": model_name,
            "created_at": int(time_module.time()),
        }
        with self.connection() as conn:
            stmt = pg_insert(conversation_summaries).values(
                conversation_id=conversation_id, **values
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["conversation_id"], set_=values
            )
            row = conn.execute(stmt.returning(conversation_summaries)).fetchone()
            log.info(
                f"Stored the summary of {conversation_id}: {message_count} messages up to {covers_until}"
            )
            return self._row_to_dict(row)

    def get_memory_snapshot(self, conversation_id: str) -> Optional[dict]:
        """
        The memory as the conversation's system prompt shows it (backend/services/memory_snapshot.py).

        Returns:
            The row (conversation_id, vault, family_mode, content, day, taken_at), or None.
        """
        with self.connection() as conn:
            row = conn.execute(
                select(conversation_memory_snapshots).where(
                    conversation_memory_snapshots.c.conversation_id == conversation_id
                )
            ).fetchone()
            return self._row_to_dict(row)

    def save_memory_snapshot(
        self, conversation_id: str, vault: int, family_mode: bool, content: str, day
    ) -> None:
        """Store the memory a conversation's system prompt shows from now on, replacing the one it had."""
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        values = {
            "vault": vault,
            "family_mode": family_mode,
            "content": content,
            "day": day,
            "taken_at": datetime.now(timezone.utc).replace(tzinfo=None),
        }
        with self.connection() as conn:
            stmt = pg_insert(conversation_memory_snapshots).values(
                conversation_id=conversation_id, **values
            )
            conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=["conversation_id"], set_=values
                )
            )

    def get_memory_notes(self, message_ids: List[int]) -> Dict[int, dict]:
        """The memory notes the model got with these user messages (memory_snapshot.py), by message id."""
        if not message_ids:
            return {}
        with self.connection() as conn:
            rows = conn.execute(
                select(message_memory_notes).where(
                    message_memory_notes.c.message_id.in_(list(message_ids))
                )
            ).fetchall()
            return {row.message_id: self._row_to_dict(row) for row in rows}

    def save_memory_note(
        self, message_id: int, conversation_id: str, note: str, memory: str, day
    ) -> None:
        """Keep the memory note the model got with a user message; a message keeps its first one."""
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        with self.connection() as conn:
            conn.execute(
                pg_insert(message_memory_notes)
                .values(
                    message_id=message_id,
                    conversation_id=conversation_id,
                    note=note,
                    memory=memory,
                    day=day,
                )
                .on_conflict_do_nothing(index_elements=["message_id"])
            )

    def last_answer_time(self, conversation_id: str) -> Optional[int]:
        """
        When the newest answer of a conversation began, in milliseconds, None without one.

        Its time, not its id: a new version of an answer keeps the answer's id (docs/answer_versions.md).
        """
        with self.connection() as conn:
            newest = conn.execute(
                select(func.max(messages.c.time)).where(
                    (messages.c.conversationId == conversation_id)
                    & (messages.c.type == "agent")
                )
            ).scalar()
            return newest * 1000 if newest is not None else None

    @staticmethod
    def _drop_summary_covering(conn, conversation_id: str, message_id: int) -> None:
        """
        Delete the conversation's summary if it covers this (changed) message: it no longer matches.

        Not for system messages: they go into the system prompt, never into the summary.
        """
        dropped = conn.execute(
            delete(conversation_summaries).where(
                (conversation_summaries.c.conversation_id == conversation_id)
                & (conversation_summaries.c.covers_until >= message_id)
            )
        ).rowcount
        if dropped:
            log.info(
                f"Dropped the summary of {conversation_id}: message {message_id} it covers changed"
            )

    def create_message(
        self,
        message_id: int,
        conversation_id: str,
        role_name: str,
        content: str,
        time: int,
        msg_type: str = "text",
        version: int = 1,
        last_modified: int = None,
        model_id: int = None,
        model_name: str = None,
        usage: dict = None,
        instruction: str = None,
    ) -> dict:
        """
        Create a new message.

        Args:
            message_id: The message's ID (usually timestamp-based).
            conversation_id: The conversation's UUID.
            role_name: Message sender role ('user', 'assistant', etc.).
            content: Message content (text or JSON for complex types).
            time: Unix timestamp when sent.
            msg_type: Message type ('text' or 'voice').
            version: Version for optimistic locking.
            last_modified: Unix timestamp (optional).
            model_id, model_name, usage: The model that wrote it in the user's place (Generate,
                docs/generate.md), as for create_agent_message(); None for one the user wrote.
            instruction: What the user asked for when they had it written.

        Returns:
            The created message dictionary.
        """
        with self.connection() as conn:
            stmt = (
                insert(messages)
                .values(
                    id=message_id,
                    conversationId=conversation_id,
                    roleName=role_name,
                    content=content,
                    time=time,
                    type=msg_type,
                    version=version,
                    lastModified=last_modified,
                    model_id=model_id,
                    model_name=model_name,
                    usage=_jsonb(usage),
                    instruction=instruction,
                )
                .returning(messages)
            )
            result = conn.execute(stmt).fetchone()
            _note_new_message(conn, conversation_id, message_id)
            _link_message_files(conn, conversation_id, message_id, content)
            log.debug(
                f"Created message: {message_id} in conversation {conversation_id}"
            )
            return self._row_to_dict(result)

    def update_message(
        self,
        message_id: int,
        conversation_id: str,
        content: str,
        version: int,
        last_modified: int = None,
        delete_following: bool = False,
        tool_record: list = None,
        new_version: bool = False,
        fork: bool = False,
    ) -> tuple[Optional[dict], list[int]]:
        """
        Update a message's content with optimistic locking.

        A message a model wrote in the user's place (Generate, docs/generate.md) is the user's own
        with the new text: the model and the instruction stay only with the version before.

        Args:
            message_id: The message's ID.
            conversation_id: The conversation's UUID.
            content: New message content.
            version: Expected current version (for optimistic locking).
            last_modified: Unix timestamp (optional).
            delete_following: Also delete the conversation's later messages (higher ids),
                in the same transaction.
            tool_record: An answer's tool record for the new text (tool_record.with_text()).
                Without it the answer's record is deleted: it belongs to the text it had.
            new_version: Keep the text it had as another version (docs/answer_versions.md).
            fork: With new_version: the messages after it stay with the version they followed, and
                nothing follows the new one.

        Returns:
            (the updated message, None on a version mismatch or if it isn't found; the ids of the
            messages that were deleted)
        """
        log.debug(f"Updating message {message_id}: version={version}")
        with self.connection() as conn:
            row = conn.execute(
                select(messages)
                .where(
                    (messages.c.id == message_id)
                    & (messages.c.conversationId == conversation_id)
                    & (messages.c.version == version)
                )
                .with_for_update()
            ).fetchone()
            if row is None:
                log.warning(
                    f"Message update failed (version mismatch or not found): {message_id}"
                )
                return None, []
            values = {"content": content, "version": version + 1}
            if last_modified is not None:
                values["lastModified"] = last_modified
            if new_version:
                values.update(self._keep_version(conn, row._mapping, fork), rating=None)
            if row.type != "agent" and row.model_name is not None:
                values.update(
                    model_id=None, model_name=None, usage=null(), instruction=None
                )

            result = conn.execute(
                update(messages)
                .where(messages.c.id == message_id)
                .values(**values)
                .returning(messages)
            ).fetchone()
            log.debug(f"Updated message: {message_id}")
            if result.roleName != "system" or fork:
                self._drop_summary_covering(conn, conversation_id, message_id)
            if tool_record:
                conn.execute(
                    update(message_tool_records)
                    .where(message_tool_records.c.message_id == message_id)
                    .values(record=tool_record)
                )
            else:
                conn.execute(
                    delete(message_tool_records).where(
                        message_tool_records.c.message_id == message_id
                    )
                )
            deleted = []
            if delete_following:
                deleted = self._delete_following(conn, conversation_id, message_id)
                log.info(
                    f"Deleted {len(deleted)} message(s) after edited message {message_id}"
                )
            return self._row_to_dict(result), deleted

    @staticmethod
    def _delete_following(
        conn: Connection, conversation_id: str, message_id: int
    ) -> list[int]:
        """Delete the messages after this one, and what is parked at them. Returns the ids of all."""
        following = conn.execute(
            select(messages.c.id).where(
                (messages.c.conversationId == conversation_id)
                & (messages.c.id > message_id)
            )
        ).scalars()
        deleted = _delete_messages(conn, conversation_id, list(following), message_id)
        # Also the files of answers after it that were never stored
        stored = (
            select(messages.c.id)
            .where(messages.c.id == uploaded_files.c.message_id)
            .exists()
        )
        _unlink_message_files(
            conn, conversation_id, (uploaded_files.c.message_id > message_id) & ~stored
        )
        return deleted

    def insert_message_next_to(
        self,
        conversation_id: str,
        message_id: int,
        before: bool,
        role_name: str,
        content: str,
    ) -> Optional[dict]:
        """
        Insert a text message right before or after another message of the conversation.

        The id is the order of a conversation, so the new message gets a free id
        between the message and its neighbour (and that time): the middle of the
        gap, or the next free one. Before the first message it goes a second
        earlier; after the last one it gets the server's clock, like a sent message.

        Args:
            conversation_id: The conversation's UUID.
            message_id: The message it goes next to.
            before: Insert before the message instead of after it.
            role_name: 'user', 'Assistant' or 'system'.
            content: The message's text.

        Returns:
            The created message dictionary, or None if no id is free there
            (the neighbours are a millisecond apart).
        """
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        import time as time_module

        now_ms = int(time_module.time() * 1000)
        with self.connection() as conn:
            same_conversation = messages.c.conversationId == conversation_id
            if before:
                upper = message_id
                lower = conn.execute(
                    select(func.max(messages.c.id)).where(
                        same_conversation & (messages.c.id < message_id)
                    )
                ).scalar()
                if lower is None:
                    lower = upper - 2000
            else:
                lower = message_id
                upper = conn.execute(
                    select(func.min(messages.c.id)).where(
                        same_conversation & (messages.c.id > message_id)
                    )
                ).scalar()

            if upper is None:
                # After the last message: now, or later ids if they are taken
                candidates = range(max(now_ms, lower + 1), max(now_ms, lower + 1) + 100)
            else:
                # Ids are unique across conversations: from the middle up, then down
                middle = (lower + upper) // 2
                candidates = [*range(middle, upper), *range(middle - 1, lower, -1)][
                    :100
                ]

            for candidate in candidates:
                stmt = (
                    pg_insert(messages)
                    .values(
                        id=candidate,
                        conversationId=conversation_id,
                        roleName=role_name,
                        content=content,
                        time=candidate // 1000,
                        type="text",
                        version=1,
                        lastModified=now_ms // 1000,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                    .returning(messages)
                )
                result = conn.execute(stmt).fetchone()
                if result:
                    log.info(
                        f"Inserted message {candidate} {'before' if before else 'after'} {message_id} "
                        f"in conversation {conversation_id}"
                    )
                    if role_name != "system":
                        self._drop_summary_covering(conn, conversation_id, candidate)
                    return self._row_to_dict(result)

            log.warning(
                f"No free id {'before' if before else 'after'} message {message_id} "
                f"in conversation {conversation_id}"
            )
            return None

    def update_message_rating(
        self, message_id: int, conversation_id: str, rating: Optional[int]
    ) -> Optional[dict]:
        """
        Update a message's rating.

        Args:
            message_id: The message's ID.
            conversation_id: The conversation's UUID.
            rating: Rating value (0, 1, or None to clear).

        Returns:
            Updated message dictionary or None if not found.
        """
        log.debug(f"Updating message rating: {message_id}, rating={rating}")
        with self.connection() as conn:
            stmt = (
                update(messages)
                .where(
                    (messages.c.id == message_id)
                    & (messages.c.conversationId == conversation_id)
                )
                .values(rating=rating)
                .returning(messages)
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.info(f"Updated message rating: {message_id} -> {rating}")
            return self._row_to_dict(result)

    def delete_message(self, message_id: int, conversation_id: str) -> list[int]:
        """
        Delete a message with all its versions, and the messages that only follow the ones that
        aren't shown (docs/answer_versions.md).

        Args:
            message_id: The message's ID.
            conversation_id: The conversation's UUID.

        Returns:
            The ids of the messages deleted, [] if it isn't found.
        """
        log.debug(f"Deleting message: {message_id}")
        with self.connection() as conn:
            row = conn.execute(
                select(messages.c.roleName).where(
                    (messages.c.id == message_id)
                    & (messages.c.conversationId == conversation_id)
                )
            ).fetchone()
            if row is None:
                log.debug(f"Message not found for deletion: {message_id}")
                return []
            deleted = _delete_messages(conn, conversation_id, [message_id])
            log.info(f"Deleted message: {message_id}")
            if row.roleName != "system":
                self._drop_summary_covering(conn, conversation_id, message_id)
            return deleted

    # The speech of messages (docs/read_aloud.md, backend/services/speech/runs.py)

    def get_message_speech(self, message_id: int) -> Optional[dict]:
        """The speech of a message: status, script, provider, duration, error; None without one."""
        with self.connection() as conn:
            return self._row_to_dict(
                conn.execute(
                    select(message_speech).where(
                        message_speech.c.message_id == message_id
                    )
                ).fetchone()
            )

    def get_conversation_speech(self, conversation_id: str) -> List[dict]:
        """The speech of every message of a conversation that has one, without the scripts."""
        columns = [c for c in message_speech.c if c.name != "script"]
        with self.connection() as conn:
            rows = conn.execute(
                select(*columns)
                .where(message_speech.c.conversation_id == conversation_id)
                .order_by(message_speech.c.message_id)
            )
            return [self._row_to_dict(row) for row in rows]

    def save_message_speech(
        self,
        message_id: int,
        conversation_id: str,
        status: str,
        provider: str,
        script: dict = None,
    ) -> None:
        """Begin the speech of a message, in place of an earlier one."""
        values = dict(
            conversation_id=conversation_id,
            status=status,
            provider=provider,
            script=_jsonb(script),
            duration=None,
            error=None,
            updated_at=func.now(),
        )
        with self.connection() as conn:
            conn.execute(
                pg_insert(message_speech)
                .values(message_id=message_id, **values)
                .on_conflict_do_update(index_elements=["message_id"], set_=values)
            )

    def update_message_speech(self, message_id: int, **values) -> bool:
        """
        Change columns of a message's speech.

        Returns:
            False if it is gone (the message was deleted).
        """
        with self.connection() as conn:
            result = conn.execute(
                update(message_speech)
                .where(message_speech.c.message_id == message_id)
                .values(**values)
            )
            return result.rowcount > 0

    def delete_message_speech(
        self, conversation_id: str, message_ids: Iterable[int] = ()
    ) -> None:
        """Delete the speech of these messages; without any, of the whole conversation."""
        stmt = delete(message_speech).where(
            message_speech.c.conversation_id == conversation_id
        )
        if message_ids:
            stmt = stmt.where(message_speech.c.message_id.in_(list(message_ids)))
        with self.connection() as conn:
            conn.execute(stmt)

    # The stories of conversations (docs/stories.md, backend/services/story/)

    def get_story(self, conversation_id: str) -> Optional[dict]:
        """The story of a conversation, without its scenes; None without one."""
        with self.connection() as conn:
            return self._row_to_dict(
                conn.execute(
                    select(stories).where(stories.c.conversation_id == conversation_id)
                ).fetchone()
            )

    def create_story(self, conversation_id: str, **values) -> bool:
        """Begin the story of a conversation; False if it has one."""
        with self.connection() as conn:
            result = conn.execute(
                pg_insert(stories)
                .values(conversation_id=conversation_id, **values)
                .on_conflict_do_nothing(index_elements=["conversation_id"])
            )
            return result.rowcount > 0

    @staticmethod
    def _update_story(conn, conversation_id: str, values: dict) -> bool:
        """Every change of a story or its scenes goes through here."""
        result = conn.execute(
            update(stories)
            .where(stories.c.conversation_id == conversation_id)
            .values(updated_at=func.now(), **values)
        )
        return result.rowcount > 0

    def update_story(self, conversation_id: str, **values) -> bool:
        """Change columns of a story; False if it is gone."""
        with self.connection() as conn:
            return self._update_story(conn, conversation_id, values)

    def delete_story(self, conversation_id: str) -> None:
        """Delete a story with its scenes and the chat with its builder."""
        with self.connection() as conn:
            conn.execute(
                delete(conversations).where(conversations.c.story_of == conversation_id)
            )
            conn.execute(
                delete(stories).where(stories.c.conversation_id == conversation_id)
            )

    def get_story_builder(self, conversation_id: str) -> Optional[dict]:
        """The chat with the builder of a conversation's story, a conversations row."""
        with self.connection() as conn:
            return self._row_to_dict(
                conn.execute(
                    select(conversations).where(
                        conversations.c.story_of == conversation_id
                    )
                ).fetchone()
            )

    def get_story_scenes(self, conversation_id: str) -> List[dict]:
        """The scenes of a conversation's story, in order."""
        with self.connection() as conn:
            rows = conn.execute(
                select(story_scenes)
                .where(story_scenes.c.conversation_id == conversation_id)
                .order_by(story_scenes.c.position, story_scenes.c.id)
            )
            return [self._row_to_dict(row) for row in rows]

    def update_story_scene(
        self, conversation_id: str, scene_id: int, expected: dict = None, **values
    ) -> bool:
        """
        Change columns of a scene.

        Args:
            conversation_id: The conversation the story is from.
            scene_id: The scene.
            expected: Only if these columns still have these values: what a model wrote doesn't
                replace what the user changed meanwhile.

        Returns:
            False if it is gone, or isn't as expected any more.
        """
        for column in ("parts", "earlier"):
            if column in values:
                values[column] = _jsonb(values[column])
        stmt = update(story_scenes).where(
            story_scenes.c.id == scene_id,
            story_scenes.c.conversation_id == conversation_id,
        )
        for column, value in (expected or {}).items():
            stmt = stmt.where(story_scenes.c[column].is_not_distinct_from(value))
        with self.connection() as conn:
            if conn.execute(stmt.values(**values)).rowcount == 0:
                return False
            return self._update_story(conn, conversation_id, {})

    def set_story_scenes(
        self, conversation_id: str, scenes: List[dict], **story_values
    ) -> bool:
        """
        Replace the list of a story's scenes.

        Args:
            conversation_id: The conversation the story is from.
            scenes: The scenes in order, as columns; one with an 'id' is kept and gets these
                columns (one that was deleted comes back under its id, with all of its columns),
                the others are new. Scenes that aren't in the list are deleted.
            story_values: Columns of the story that change with it.

        Returns:
            False if the story is gone.
        """
        kept = [scene["id"] for scene in scenes if scene.get("id")]
        with self.connection() as conn:
            if not self._update_story(conn, conversation_id, story_values):
                return False
            conn.execute(
                delete(story_scenes).where(
                    story_scenes.c.conversation_id == conversation_id,
                    story_scenes.c.id.not_in(kept),
                )
            )
            for position, scene in enumerate(scenes):
                values = {
                    k: _jsonb(v) if k in ("parts", "earlier") else v
                    for k, v in scene.items()
                    if k != "id"
                }
                values["position"] = position
                if scene.get("id"):
                    found = conn.execute(
                        update(story_scenes)
                        .where(
                            story_scenes.c.id == scene["id"],
                            story_scenes.c.conversation_id == conversation_id,
                        )
                        .values(**values)
                    )
                    if found.rowcount:
                        continue
                    values["id"] = scene["id"]
                conn.execute(
                    insert(story_scenes).values(
                        conversation_id=conversation_id, **values
                    )
                )
            return True

    def next_story_change(self) -> int:
        """A number for a change of a story's scenes by hand, larger than those of all before it."""
        with self.connection() as conn:
            return conn.execute(
                text("SELECT nextval('story_versions_id_seq')")
            ).scalar_one()

    def add_story_version(self, conversation_id: str, keep: int, **values) -> int:
        """Keep what a story was before a change (versions.py), and only the newest `keep` of them."""
        with self.connection() as conn:
            version_id = conn.execute(
                insert(story_versions)
                .values(conversation_id=conversation_id, **values)
                .returning(story_versions.c.id)
            ).scalar_one()
            newest = (
                select(story_versions.c.id)
                .where(story_versions.c.conversation_id == conversation_id)
                .order_by(story_versions.c.id.desc())
                .limit(keep)
            )
            conn.execute(
                delete(story_versions).where(
                    story_versions.c.conversation_id == conversation_id,
                    story_versions.c.id.not_in(newest),
                )
            )
            return version_id

    def get_story_versions(self, conversation_id: str) -> List[dict]:
        """The versions of a story, oldest first, without the stories they hold (`other`, `files`)."""
        columns = [c for c in story_versions.c if c.name not in ("other", "files")]
        with self.connection() as conn:
            rows = conn.execute(
                select(*columns)
                .where(story_versions.c.conversation_id == conversation_id)
                .order_by(story_versions.c.id)
            )
            return [self._row_to_dict(row) for row in rows]

    def get_story_version(
        self, conversation_id: str, version_id: int
    ) -> Optional[dict]:
        """A version with the story it holds."""
        with self.connection() as conn:
            return self._row_to_dict(
                conn.execute(
                    select(story_versions).where(
                        story_versions.c.id == version_id,
                        story_versions.c.conversation_id == conversation_id,
                    )
                ).fetchone()
            )

    def get_open_story_versions(self, message_id: int) -> List[dict]:
        """The versions of an answer that is still being written."""
        with self.connection() as conn:
            rows = conn.execute(
                select(story_versions).where(
                    story_versions.c.message_id == message_id,
                    story_versions.c.left_as.is_(None),
                )
            )
            return [self._row_to_dict(row) for row in rows]

    def update_story_version(self, version_id: int, **values) -> None:
        with self.connection() as conn:
            conn.execute(
                update(story_versions)
                .where(story_versions.c.id == version_id)
                .values(**values)
            )

    def release_story_versions(self, message_id: int) -> None:
        """The answer that made these changes is replaced: no answer shows them any more."""
        with self.connection() as conn:
            conn.execute(
                update(story_versions)
                .where(story_versions.c.message_id == message_id)
                .values(message_id=None, untold=False)
            )

    def delete_story_version(self, version_id: int) -> None:
        with self.connection() as conn:
            conn.execute(
                delete(story_versions).where(story_versions.c.id == version_id)
            )

    def get_story_version_files(self, conversation_id: str) -> set:
        """The parts whose audio a version of the story needs."""
        with self.connection() as conn:
            rows = conn.execute(
                select(story_versions.c.files).where(
                    story_versions.c.conversation_id == conversation_id
                )
            )
            return {key for row in rows for key in row.files}

    def get_refused_takes(self, conversation_id: str) -> List[dict]:
        """The texts of a story the voice service refused."""
        with self.connection() as conn:
            rows = conn.execute(
                select(story_takes)
                .where(
                    story_takes.c.conversation_id == conversation_id,
                    story_takes.c.status == "refused",
                )
                .order_by(story_takes.c.id)
            )
            return [self._row_to_dict(row) for row in rows]

    def add_refused_take(
        self, conversation_id: str, text_key: str, lines: list, characters: int
    ) -> None:
        """The voice service refused this text (once is enough)."""
        with self.connection() as conn:
            conn.execute(
                pg_insert(story_takes)
                .values(
                    conversation_id=conversation_id,
                    text_key=text_key,
                    lines=lines,
                    characters=characters,
                    status="refused",
                )
                .on_conflict_do_nothing()
            )

    def add_story_take(self, conversation_id: str, **values) -> None:
        """What the voice service made of a text: a file that can be picked for it."""
        with self.connection() as conn:
            # Its file was lost and is made again
            conn.execute(
                delete(story_takes).where(
                    story_takes.c.conversation_id == conversation_id,
                    story_takes.c.key == values["key"],
                )
            )
            conn.execute(
                insert(story_takes).values(
                    conversation_id=conversation_id, status="ready", **values
                )
            )

    def get_story_takes(self, conversation_id: str) -> List[dict]:
        """The takes with a file, oldest first, each with its age in seconds."""
        age = func.extract("epoch", func.localtimestamp() - story_takes.c.made_at)
        with self.connection() as conn:
            rows = conn.execute(
                select(story_takes, age.label("age"))
                .where(
                    story_takes.c.conversation_id == conversation_id,
                    story_takes.c.status == "ready",
                )
                .order_by(story_takes.c.id)
            )
            return [self._row_to_dict(row) for row in rows]

    def set_story_take_heard(self, conversation_id: str, key: str, heard: dict) -> None:
        """What a model heard in a take (backend/services/story/listen.py)."""
        with self.connection() as conn:
            conn.execute(
                update(story_takes)
                .where(
                    story_takes.c.conversation_id == conversation_id,
                    story_takes.c.key == key,
                )
                .values(heard=heard)
            )

    def keep_story_takes(self, conversation_id: str, keys: Iterable[str]) -> None:
        """Forget the takes whose files aren't among these."""
        with self.connection() as conn:
            conn.execute(
                delete(story_takes).where(
                    story_takes.c.conversation_id == conversation_id,
                    story_takes.c.status == "ready",
                    story_takes.c.key.not_in(list(keys)),
                )
            )

    def get_story_notes(self, message_ids: List[int]) -> Dict[int, str]:
        """What the builder was told with these messages of the user (versions.py), by message id."""
        if not message_ids:
            return {}
        with self.connection() as conn:
            rows = conn.execute(
                select(message_story_notes).where(
                    message_story_notes.c.message_id.in_(list(message_ids))
                )
            )
            return {row.message_id: row.note for row in rows}

    def save_story_note(self, message_id: int, conversation_id: str, note: str) -> None:
        """Keep what the builder is told with a message; a message keeps its first note."""
        with self.connection() as conn:
            conn.execute(
                pg_insert(message_story_notes)
                .values(
                    message_id=message_id, conversation_id=conversation_id, note=note
                )
                .on_conflict_do_nothing(index_elements=["message_id"])
            )

    def get_story_marks(self, conversation_id: str) -> List[dict]:
        """The lines of a story the user marked, oldest first."""
        with self.connection() as conn:
            rows = conn.execute(
                select(story_marks)
                .where(story_marks.c.conversation_id == conversation_id)
                .order_by(story_marks.c.id)
            )
            return [self._row_to_dict(row) for row in rows]

    def set_story_mark(
        self,
        conversation_id: str,
        mark_id: Optional[int],
        replaced: Iterable[int],
        **values,
    ) -> int:
        """
        Mark a line, or change a mark (mark_id); a new one if it is gone.

        :param replaced: The marks that go for it, those the line had.
        :return: The mark's id.
        """
        with self.connection() as conn:
            conn.execute(
                delete(story_marks).where(
                    story_marks.c.conversation_id == conversation_id,
                    story_marks.c.id.in_(list(replaced)),
                )
            )
            if mark_id is not None:
                changed = conn.execute(
                    update(story_marks)
                    .where(
                        story_marks.c.conversation_id == conversation_id,
                        story_marks.c.id == mark_id,
                    )
                    .values(**values)
                )
                if changed.rowcount:
                    return mark_id
            return conn.execute(
                insert(story_marks)
                .values(conversation_id=conversation_id, **values)
                .returning(story_marks.c.id)
            ).scalar_one()

    def delete_story_mark(self, conversation_id: str, mark_id: int) -> None:
        with self.connection() as conn:
            conn.execute(
                delete(story_marks).where(
                    story_marks.c.conversation_id == conversation_id,
                    story_marks.c.id == mark_id,
                )
            )

    def get_story_places(self, message_ids: List[int]) -> Dict[int, dict]:
        """What these messages of a builder's chat point at (story/marks.py), by message id."""
        if not message_ids:
            return {}
        with self.connection() as conn:
            rows = conn.execute(
                select(message_story_places).where(
                    message_story_places.c.message_id.in_(list(message_ids))
                )
            )
            return {row.message_id: row.place for row in rows}

    def save_story_place(
        self, message_id: int, conversation_id: str, place: dict
    ) -> None:
        """Keep what a message of a builder's chat points at, in place of what it had."""
        with self.connection() as conn:
            conn.execute(
                pg_insert(message_story_places)
                .values(
                    message_id=message_id, conversation_id=conversation_id, place=place
                )
                .on_conflict_do_update(
                    index_elements=["message_id"], set_={"place": place}
                )
            )

    def delete_messages_by_conversation(self, conversation_id: str) -> int:
        """
        Delete all messages in a conversation.

        Args:
            conversation_id: The conversation's UUID.

        Returns:
            Number of messages deleted.
        """
        log.debug(f"Deleting all messages for conversation: {conversation_id}")
        with self.connection() as conn:
            stmt = delete(messages).where(
                or_(
                    messages.c.conversationId == conversation_id,
                    messages.c.parked_in == conversation_id,
                )
            )
            result = conn.execute(stmt)
            count = result.rowcount
            conn.execute(
                delete(conversation_summaries).where(
                    conversation_summaries.c.conversation_id == conversation_id
                )
            )
            _unlink_message_files(conn, conversation_id)
            if count > 0:
                log.info(
                    f"Deleted {count} messages from conversation {conversation_id}"
                )
            return count

    def get_message_version(
        self, message_id: int, conversation_id: str
    ) -> Optional[int]:
        """
        Get the current version of a message.

        Args:
            message_id: The message's ID.
            conversation_id: The conversation's UUID.

        Returns:
            Version number or None if not found.
        """
        log.debug(f"Getting version for message: {message_id}")
        with self.connection() as conn:
            stmt = select(messages.c.version).where(
                (messages.c.id == message_id)
                & (messages.c.conversationId == conversation_id)
            )
            result = conn.execute(stmt).fetchone()
            version = result[0] if result else None
            log.debug(f"Message {message_id} version: {version}")
            return version

    def get_recent_messages_for_context(
        self, conversation_id: str, limit: int = 20
    ) -> list[dict]:
        """
        Get recent messages for LLM context building.

        Args:
            conversation_id: The conversation's UUID.
            limit: Maximum number of messages.

        Returns:
            List of message dictionaries (id, roleName, content, time, type).
        """
        log.debug(
            f"Getting recent messages for context: {conversation_id}, limit={limit}"
        )
        with self.connection() as conn:
            query = self._load_query("complex.sql", "get_recent_messages_for_context")
            results = conn.execute(
                text(query), {"conversation_id": conversation_id, "limit": limit}
            ).fetchall()
            msg_list = [self._row_to_dict(row) for row in results]
            log.debug(f"Retrieved {len(msg_list)} messages for LLM context")
            return msg_list

    # =========================================================================
    # Agent Message Operations
    # =========================================================================

    def create_agent_message(
        self,
        message_id: int,
        conversation_id: str,
        role_name: str,
        time: int,
        content: str,
        status: str = "complete",
        error: str = None,
        steps: list = None,
        model_id: int = None,
        model_name: str = None,
        usage: dict = None,
        tool_record: list = None,
        instruction: str = None,
    ) -> dict:
        """
        Create an agent message with steps stored as JSONB.

        Args:
            message_id: The message's ID (usually timestamp-based).
            conversation_id: The conversation's UUID.
            role_name: Message sender role (e.g., 'Assistant').
            time: Unix timestamp when created.
            content: The response text (unified with text messages).
            status: Agent status ('thinking', 'responding', 'complete', 'error').
            error: Error message if status is 'error'.
            steps: List of AgentStep dictionaries.
            model_id: Catalog model that wrote the message (None for the environment model).
            model_name: Copy of the model's display name, kept if the model is deleted.
            usage: Token usage as built by Usage.to_api() (camelCase dict, stored as JSONB).
            tool_record: The answer's tool calls and their results as the model got them
                (backend/llm/tool_record.py); stored with it when not empty.
            instruction: What the user asked for when they had it written (docs/generate.md).

        Returns:
            The created message dictionary.
        """
        with self.connection() as conn:
            stmt = (
                insert(messages)
                .values(
                    id=message_id,
                    conversationId=conversation_id,
                    roleName=role_name,
                    content=content,  # Response text (unified with text messages)
                    time=time,
                    type="agent",
                    version=1,
                    lastModified=time,
                    agent_status=status,
                    agent_steps=steps,  # Stored directly as JSONB
                    agent_error=error,
                    model_id=model_id,
                    model_name=model_name,
                    usage=_jsonb(usage),
                    instruction=instruction,
                )
                .returning(messages)
            )
            result = conn.execute(stmt).fetchone()
            if tool_record:
                conn.execute(
                    insert(message_tool_records).values(
                        message_id=message_id,
                        conversation_id=conversation_id,
                        record=tool_record,
                    )
                )
            _note_new_message(conn, conversation_id, message_id)
            log.debug(
                f"Created agent message: {message_id} in conversation {conversation_id}"
            )
            return self._row_to_dict(result)

    def get_tool_records(self, conversation_id: str) -> dict:
        """
        The tool records of a conversation's answers (backend/llm/tool_record.py).

        Args:
            conversation_id: The conversation's UUID.

        Returns:
            {message id: record} for the answers that called tools.
        """
        with self.connection() as conn:
            rows = conn.execute(
                select(
                    message_tool_records.c.message_id, message_tool_records.c.record
                ).where(message_tool_records.c.conversation_id == conversation_id)
            ).fetchall()
            return {row.message_id: row.record for row in rows}

    def get_tool_record(self, message_id: int) -> Optional[list]:
        """The tool record of one answer, or None if it called no tools."""
        with self.connection() as conn:
            row = conn.execute(
                select(message_tool_records.c.record).where(
                    message_tool_records.c.message_id == message_id
                )
            ).fetchone()
            return row.record if row else None

    # ==================== The versions of a message (docs/answer_versions.md) ====================

    @staticmethod
    def _keep_version(conn: Connection, row, fork: bool) -> dict:
        """
        A new version takes the place of the one a message shows (row): keep that one among the
        others, unless it failed without any text. With fork the messages after it stay with it,
        and the new version begins without any.

        Returns:
            The new version's alternative_position and alternative_branch.
        """
        message_id, conversation_id = row["id"], row["conversationId"]
        branch = row["alternative_branch"]
        if not _failed_without_text(row):
            conn.execute(
                insert(message_alternatives).values(
                    message_id=message_id,
                    position=row["alternative_position"] or 1,
                    conversation_id=conversation_id,
                    tool_record=select(message_tool_records.c.record)
                    .where(message_tool_records.c.message_id == message_id)
                    .scalar_subquery(),
                    branch=branch,
                    **_version_values(row),
                )
            )
        others = len(_renumber_alternatives(conn, message_id))
        if fork:
            branches = {
                other or 0
                for other in conn.execute(
                    select(message_alternatives.c.branch).where(
                        message_alternatives.c.message_id == message_id
                    )
                ).scalars()
            }
            if (branch or 0) in branches:
                _park_following(conn, conversation_id, message_id, branch or 0)
                branch = max(branches) + 1
                _review_again_from(conn, conversation_id, message_id)
            # Otherwise the version it replaces wasn't kept: the new one has its messages
        return {
            "alternative_position": others + 1 if others else None,
            "alternative_branch": branch if others else None,
        }

    def store_answer_version(
        self,
        message_id: int,
        conversation_id: str,
        time: int,
        content: str,
        status: str = "complete",
        error: str = None,
        steps: list = None,
        model_id: int = None,
        model_name: str = None,
        usage: dict = None,
        tool_record: list = None,
        instruction: str = None,
        fork: bool = False,
        msg_type: str = "agent",
    ) -> Optional[dict]:
        """
        Store a new version of a message (Regenerate): it becomes the version shown, the one shown
        so far is kept as another version, unless it failed without any text.

        The message keeps its id, so its place in the conversation. The new version is the last
        (position: the highest + 1), unrated, and the message's version counter goes up, so an
        edit of the old text is refused. A summary that covers the message is dropped, and a
        memory review that has read it reads it again, if it is the conversation's last answer.

        Args:
            message_id: The message's id.
            conversation_id: The conversation's UUID.
            time: When the new version began (unix seconds).
            content, status, error, steps, model_id, model_name, usage, tool_record, instruction:
                As for create_agent_message(); a message of the user has no status, steps, or
                tool record.
            fork: The messages after it stay with the version they followed (guided editing).
            msg_type: 'agent', or 'text' for a message of the user (docs/generate.md).

        Returns:
            The stored message, None if the conversation has no such message.
        """
        with self.connection() as conn:
            row = conn.execute(
                select(messages)
                .where(
                    (messages.c.id == message_id)
                    & (messages.c.conversationId == conversation_id)
                )
                .with_for_update()
            ).fetchone()
            if row is None:
                return None
            place = self._keep_version(conn, row._mapping, fork)
            result = conn.execute(
                update(messages)
                .where(messages.c.id == message_id)
                .values(
                    type=msg_type,
                    content=content,
                    time=time,
                    rating=None,
                    agent_status=status,
                    agent_steps=_jsonb(steps),
                    agent_error=error,
                    model_id=model_id,
                    model_name=model_name,
                    usage=_jsonb(usage),
                    instruction=instruction,
                    version=messages.c.version + 1,
                    lastModified=int(datetime.now(timezone.utc).timestamp()),
                    **place,
                )
                .returning(messages)
            ).fetchone()
            conn.execute(
                delete(message_tool_records).where(
                    message_tool_records.c.message_id == message_id
                )
            )
            if tool_record:
                conn.execute(
                    insert(message_tool_records).values(
                        message_id=message_id,
                        conversation_id=conversation_id,
                        record=tool_record,
                    )
                )
            _note_new_message(
                conn,
                conversation_id,
                int(datetime.now(timezone.utc).timestamp() * 1000),
            )
            self._drop_summary_covering(conn, conversation_id, message_id)
            # The review has read the old text: it reads the new one too, if it is an answer that ends
            # the conversation. One further up is a correction, like an edit in place
            later = conn.execute(
                select(messages.c.id)
                .where(
                    (messages.c.conversationId == conversation_id)
                    & (messages.c.id > message_id)
                    & (messages.c.roleName != "system")
                )
                .limit(1)
            ).first()
            if msg_type == "agent" and later is None:
                _review_again_from(conn, conversation_id, message_id)
            log.info(
                f"Stored version {place['alternative_position'] or 1} of message {message_id} in "
                f"conversation {conversation_id}"
            )
            return self._row_to_dict(result)

    def switch_alternative(
        self, message_id: int, conversation_id: str, position: int
    ) -> Optional[dict]:
        """
        Show another version of a message: it takes the place of the one shown, which is kept
        as another version. The message's version counter goes up (an edit of the text shown
        before is refused), and a summary that covers it is dropped. If the version has messages
        of its own after it, they are shown instead of the ones that are shown now, which stay
        with the version they follow.

        Args:
            message_id: The message's id.
            conversation_id: The conversation's UUID.
            position: The version to show.

        Returns:
            The stored message, None if there is no such message or version.
        """
        with self.connection() as conn:
            return self._switch_alternative(conn, message_id, conversation_id, position)

    def _switch_alternative(
        self, conn: Connection, message_id: int, conversation_id: str, position: int
    ) -> Optional[dict]:
        """See switch_alternative()."""
        row = self._shown_message(conn, message_id, conversation_id)
        chosen = (
            conn.execute(
                select(message_alternatives).where(
                    (message_alternatives.c.message_id == message_id)
                    & (message_alternatives.c.position == position)
                )
            ).fetchone()
            if row is not None
            else None
        )
        if chosen is None:
            return None
        chosen = chosen._mapping
        record = conn.execute(
            select(message_tool_records.c.record).where(
                message_tool_records.c.message_id == message_id
            )
        ).scalar()
        conn.execute(
            delete(message_alternatives).where(
                (message_alternatives.c.message_id == message_id)
                & (message_alternatives.c.position == position)
            )
        )
        conn.execute(
            insert(message_alternatives).values(
                message_id=message_id,
                position=row["alternative_position"] or 1,
                conversation_id=conversation_id,
                tool_record=_jsonb(record),
                branch=row["alternative_branch"],
                **_version_values(row),
            )
        )
        shown, branch = row["alternative_branch"] or 0, chosen["branch"] or 0
        if branch != shown:
            _park_following(conn, conversation_id, message_id, shown)
        result = self._show_version(conn, row, chosen, position)
        if branch != shown:
            _show_parked(conn, conversation_id, message_id, branch)
        log.info(f"Message {message_id} shows its version {position}")
        return result

    @staticmethod
    def _shown_message(conn: Connection, message_id: int, conversation_id: str):
        """A message of the conversation, locked until its version is changed; None without one."""
        row = conn.execute(
            select(messages)
            .where(
                (messages.c.id == message_id)
                & (messages.c.conversationId == conversation_id)
            )
            .with_for_update()
        ).fetchone()
        return row._mapping if row is not None else None

    def show_message(
        self, message_id: int, conversation_id: str, position: Optional[int] = None
    ) -> Optional[list[int]]:
        """
        Show a message that isn't shown, as it follows another version of a message before it: each
        message on the way to it shows the (newest) version with the branch it is in.

        Args:
            message_id: The message.
            conversation_id: The conversation's UUID.
            position: Also show this version of it.

        Returns:
            The ids of the messages that show another version now; None if there is no such message
            or version.
        """
        with self.connection() as conn:
            # Checked before anything is switched: a request that can't be fulfilled changes nothing
            row = conn.execute(
                select(messages.c.alternative_position).where(
                    messages.c.id == message_id,
                    or_(
                        messages.c.conversationId == conversation_id,
                        messages.c.parked_in == conversation_id,
                    ),
                )
            ).fetchone()
            if row is None:
                return None
            if position == (row.alternative_position or 1):
                position = None
            if position is not None:
                version = conn.execute(
                    select(message_alternatives.c.position).where(
                        message_alternatives.c.message_id == message_id,
                        message_alternatives.c.position == position,
                    )
                ).scalar()
                if version is None:
                    return None

            changed = []
            for at, branch in _path_to(conn, conversation_id, message_id):
                version = conn.execute(
                    select(func.max(message_alternatives.c.position)).where(
                        (message_alternatives.c.message_id == at)
                        & (func.coalesce(message_alternatives.c.branch, 0) == branch)
                    )
                ).scalar()
                self._switch_alternative(conn, at, conversation_id, version)
                changed.append(at)
            if position is not None:
                self._switch_alternative(conn, message_id, conversation_id, position)
                changed.append(message_id)
            return changed

    def delete_alternative(
        self, message_id: int, conversation_id: str
    ) -> tuple[Optional[dict], list[int]]:
        """
        Delete the version of a message that is shown: the next one is shown in its place (the
        previous one, if it was the last), and the others close the gap. The messages after it are
        deleted with it if no other version shares them. Files an answer's tools made stay in the
        conversation.

        Args:
            message_id: The message's id.
            conversation_id: The conversation's UUID.

        Returns:
            (the stored message, None if there is no such message or it has no other version; the
            ids of the messages that were deleted with the version)
        """
        with self.connection() as conn:
            row = self._shown_message(conn, message_id, conversation_id)
            if row is None:
                return None, []
            shown = row["alternative_position"] or 1
            others = conn.execute(
                select(message_alternatives)
                .where(message_alternatives.c.message_id == message_id)
                .order_by(message_alternatives.c.position)
            ).fetchall()
            if not others:
                return None, []
            later = [other for other in others if other.position > shown]
            chosen = (later[0] if later else others[-1])._mapping
            conn.execute(
                delete(message_alternatives).where(
                    (message_alternatives.c.message_id == message_id)
                    & (message_alternatives.c.position == chosen["position"])
                )
            )
            old_positions = _renumber_alternatives(conn, message_id)
            # Its place among the others, now that the deleted one is gone
            position = 1 + sum(1 for old in old_positions if old < chosen["position"])

            deleted = []
            branches = {other.branch or 0 for other in others}
            old_branch, branch = row["alternative_branch"] or 0, chosen["branch"] or 0
            if branch != old_branch:
                if old_branch in branches:
                    _park_following(conn, conversation_id, message_id, old_branch)
                else:
                    deleted = self._delete_following(conn, conversation_id, message_id)
            result = self._show_version(conn, row, chosen, position)
            if branch != old_branch:
                _show_parked(conn, conversation_id, message_id, branch)
            if len(branches) == 1 and branch:
                # All versions left share the messages after them, as versions do from the start
                conn.execute(
                    update(message_alternatives)
                    .where(message_alternatives.c.message_id == message_id)
                    .values(branch=None)
                )
                conn.execute(
                    update(messages)
                    .where(messages.c.id == message_id)
                    .values(alternative_branch=None)
                )
                result["alternative_branch"] = None
            log.info(
                f"Deleted the version shown of message {message_id} and {len(deleted)} message(s) "
                f"after it; it shows another one now"
            )
            return result, deleted

    def _show_version(self, conn: Connection, row, version, position: int) -> dict:
        """Write a version (a message_alternatives row) into its message's row, at this position."""
        message_id, conversation_id = row["id"], row["conversationId"]
        others = conn.execute(
            select(func.count())
            .select_from(message_alternatives)
            .where(message_alternatives.c.message_id == message_id)
        ).scalar()
        result = conn.execute(
            update(messages)
            .where(messages.c.id == message_id)
            .values(
                version=messages.c.version + 1,
                lastModified=int(datetime.now(timezone.utc).timestamp()),
                alternative_position=position if others else None,
                alternative_branch=version["branch"] if others else None,
                **_version_values(version),
            )
            .returning(messages)
        ).fetchone()
        conn.execute(
            delete(message_tool_records).where(
                message_tool_records.c.message_id == message_id
            )
        )
        if version["tool_record"]:
            conn.execute(
                insert(message_tool_records).values(
                    message_id=message_id,
                    conversation_id=conversation_id,
                    record=version["tool_record"],
                )
            )
        if row["roleName"] != "system" or (row["alternative_branch"] or 0) != (
            version["branch"] or 0
        ):
            self._drop_summary_covering(conn, conversation_id, message_id)
        return self._row_to_dict(result)

    def get_alternative_places(self, message_ids: Iterable[int]) -> dict:
        """
        The versions of these messages that aren't shown, and how many messages of their own follow
        them: those a version of another branch than the one shown has.

        Returns:
            {message id: {position: (branch, messages parked at that branch)}}, only for messages
            with other versions.
        """
        ids = list(message_ids)
        if not ids:
            return {}
        with self.connection() as conn:
            parked = {
                (row.parked_message_id, row.parked_branch): row.count
                for row in conn.execute(
                    select(
                        messages.c.parked_message_id,
                        messages.c.parked_branch,
                        func.count().label("count"),
                    )
                    .where(messages.c.parked_message_id.in_(ids))
                    .group_by(messages.c.parked_message_id, messages.c.parked_branch)
                )
            }
            rows = conn.execute(
                select(
                    message_alternatives.c.message_id,
                    message_alternatives.c.position,
                    message_alternatives.c.branch,
                ).where(message_alternatives.c.message_id.in_(ids))
            ).fetchall()
        places: dict = {}
        for row in rows:
            branch = row.branch or 0
            places.setdefault(row.message_id, {})[row.position] = (
                branch,
                parked.get((row.message_id, branch), 0),
            )
        return places

    def get_conversation_alternatives(self, conversation_id: str) -> dict:
        """
        The versions not shown of a conversation's messages (export), also of messages that aren't
        shown themselves.

        Returns:
            {message id: [message_alternatives rows as dicts, in the order of their positions]}.
        """
        with self.connection() as conn:
            rows = conn.execute(
                select(message_alternatives)
                .where(message_alternatives.c.conversation_id == conversation_id)
                .order_by(
                    message_alternatives.c.message_id, message_alternatives.c.position
                )
            ).fetchall()
        result: dict = {}
        for row in rows:
            result.setdefault(row.message_id, []).append(self._row_to_dict(row))
        return result

    def get_parked_messages(self, conversation_id: str) -> dict:
        """
        The messages of a conversation that aren't shown, as they follow another version (export).

        Returns:
            {(message id, branch) they follow: [messages rows as dicts, oldest first]}.
        """
        with self.connection() as conn:
            rows = conn.execute(
                select(messages)
                .where(messages.c.parked_in == conversation_id)
                .order_by(messages.c.id)
            ).fetchall()
        result: dict = {}
        for row in rows:
            result.setdefault((row.parked_message_id, row.parked_branch), []).append(
                self._row_to_dict(row)
            )
        return result

    def update_agent_message(
        self,
        message_id: int,
        conversation_id: str,
        content: str = None,
        status: str = None,
        error: str = None,
        steps: list = None,
        model_id: int = None,
        model_name: str = None,
        usage: dict = None,
    ) -> Optional[dict]:
        """
        Update an existing agent message.

        Args:
            message_id: The message's ID.
            conversation_id: The conversation's UUID.
            content: New response text (optional).
            status: New status (optional).
            error: New error message (optional).
            steps: New steps list (optional).
            model_id: Catalog model that wrote the message (optional).
            model_name: Copy of the model's display name (optional).
            usage: Token usage as built by Usage.to_api() (optional).

        Returns:
            Updated message dictionary or None if not found.
        """
        log.debug(f"Updating agent message {message_id}: status={status}")
        import time as time_module

        values = {"lastModified": int(time_module.time())}
        if content is not None:
            values["content"] = content
        if status is not None:
            values["agent_status"] = status
        if error is not None:
            values["agent_error"] = error
        if steps is not None:
            values["agent_steps"] = steps
        if model_id is not None:
            values["model_id"] = model_id
        if model_name is not None:
            values["model_name"] = model_name
        if usage is not None:
            values["usage"] = usage

        with self.connection() as conn:
            stmt = (
                update(messages)
                .where(
                    (messages.c.id == message_id)
                    & (messages.c.conversationId == conversation_id)
                )
                .values(**values)
                .returning(messages)
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.debug(f"Updated agent message: {message_id}")
            return self._row_to_dict(result)

    # =========================================================================
    # Session CRUD Operations
    # =========================================================================

    def get_session(self, session_key: str) -> Optional[dict]:
        """
        Get a session by its key.

        Args:
            session_key: The session key.

        Returns:
            Session dictionary or None if not found/expired.
        """
        log.debug(f"Getting session: {session_key[:8]}...")
        with self.connection() as conn:
            stmt = select(sessions).where(
                (sessions.c.session_key == session_key)
                & (sessions.c.expires_at > datetime.utcnow())
            )
            result = conn.execute(stmt).fetchone()
            session = self._row_to_dict(result)
            if session:
                log.debug(f"Found valid session for user {session.get('user_id')}")
            else:
                log.debug("Session not found or expired")
            return session

    def create_session(
        self,
        session_key: str,
        user_id: int,
        email: str,
        expires_at: datetime,
        is_guest: bool = False,
        csrf_token: str = None,
        auth_method: str = None,
        is_admin: bool = False,
        id_token: str = None,
    ) -> dict:
        """
        Create a new session.

        Args:
            session_key: Unique session key.
            user_id: User ID for the session.
            email: User's email.
            expires_at: Session expiration datetime.
            is_guest: Whether this is a guest session.
            csrf_token: CSRF token (optional).
            auth_method: How the user logged in: guest, mock or oidc.
            is_admin: Whether the login granted admin rights (OIDC_ADMIN_ROLE).
            id_token: The OIDC ID token, for logging out at the provider.

        Returns:
            The created session dictionary.
        """
        with self.connection() as conn:
            stmt = (
                insert(sessions)
                .values(
                    session_key=session_key,
                    user_id=user_id,
                    email=email,
                    expires_at=expires_at,
                    is_guest=is_guest,
                    csrf_token=csrf_token,
                    auth_method=auth_method,
                    is_admin=is_admin,
                    id_token=id_token,
                )
                .returning(sessions)
            )
            result = conn.execute(stmt).fetchone()
            log.debug(f"Created session for user {user_id}")
            return self._row_to_dict(result)

    def update_session_activity(self, session_key: str) -> bool:
        """
        Update a session's last activity timestamp.

        Args:
            session_key: The session key.

        Returns:
            True if updated, False if not found.
        """
        log.debug(f"Updating session activity: {session_key[:8]}...")
        with self.connection() as conn:
            stmt = (
                update(sessions)
                .where(sessions.c.session_key == session_key)
                .values(last_activity=datetime.utcnow())
            )
            result = conn.execute(stmt)
            updated = result.rowcount > 0
            if not updated:
                log.debug("Session not found for activity update")
            return updated

    def delete_session(self, session_key: str) -> bool:
        """
        Delete a session.

        Args:
            session_key: The session key.

        Returns:
            True if deleted, False if not found.
        """
        log.debug(f"Deleting session: {session_key[:8]}...")
        with self.connection() as conn:
            stmt = delete(sessions).where(sessions.c.session_key == session_key)
            result = conn.execute(stmt)
            deleted = result.rowcount > 0
            if deleted:
                log.debug("Session deleted")
            else:
                log.debug("Session not found for deletion")
            return deleted

    def delete_expired_sessions(self) -> int:
        """
        Delete all expired sessions.

        Returns:
            Number of sessions deleted.
        """
        with self.connection() as conn:
            stmt = delete(sessions).where(sessions.c.expires_at < datetime.utcnow())
            result = conn.execute(stmt)
            count = result.rowcount
            if count > 0:
                log.info(f"Cleaned up {count} expired sessions")
            return count

    def delete_stale_guest_users(self, created_before: datetime) -> int:
        """
        Delete guest users without an active session, with their conversations,
        settings and uploaded files.

        Every guest login creates its own user (users.is_guest). Once its sessions
        have expired nobody can reach that user's data again. The uploads (with
        their derived files) and the cached speech of the conversations are
        deleted from FILES_DIR after the rows.

        Args:
            created_before: Only delete guest users created before this time (UTC).

        Returns:
            Number of guest users deleted.
        """
        with self.connection() as conn:
            active = select(sessions.c.user_id).where(
                sessions.c.expires_at >= datetime.utcnow()
            )
            stale = select(users.c.id).where(
                users.c.is_guest.is_(True),
                users.c.created_at < created_before,
                users.c.id.not_in(active),
            )
            stale_ids = [row[0] for row in conn.execute(stale)]
            if not stale_ids:
                return 0
            file_ids = [
                row[0]
                for row in conn.execute(
                    select(uploaded_files.c.file_id).where(
                        uploaded_files.c.user_id.in_(stale_ids)
                    )
                )
            ]
            conversation_ids = [
                row[0]
                for row in conn.execute(
                    select(conversations.c.id).where(
                        conversations.c.userId.in_(stale_ids)
                    )
                )
            ]
            # Messages go with their conversations (ON DELETE CASCADE)
            conn.execute(
                delete(conversations).where(conversations.c.userId.in_(stale_ids))
            )
            conn.execute(
                delete(user_settings).where(user_settings.c.user_id.in_(stale_ids))
            )
            conn.execute(delete(sessions).where(sessions.c.user_id.in_(stale_ids)))
            if file_ids:
                conn.execute(
                    delete(file_description_cache).where(
                        file_description_cache.c.file_id.in_(file_ids)
                    )
                )
            conn.execute(
                delete(uploaded_files).where(uploaded_files.c.user_id.in_(stale_ids))
            )
            conn.execute(delete(users).where(users.c.id.in_(stale_ids)))

        # The files go once the rows are committed, so a failed transaction keeps them
        from backend.services.file_utils import delete_stored_file
        from backend.services.speech import runs as speech_runs

        for file_id in file_ids:
            try:
                delete_stored_file(file_id)
            except OSError as e:
                log.warning(f"Could not delete file {file_id} of an expired guest: {e}")
        for conversation_id in conversation_ids:
            speech_runs.forget(conversation_id)
        log.info(
            f"Deleted {len(stale_ids)} expired guest users with their conversations "
            f"and {len(file_ids)} uploaded files"
        )
        return len(stale_ids)

    def delete_sessions_by_user(self, user_id: int) -> int:
        """
        Delete all sessions for a user.

        Args:
            user_id: The user's ID.

        Returns:
            Number of sessions deleted.
        """
        log.debug(f"Deleting all sessions for user: {user_id}")
        with self.connection() as conn:
            stmt = delete(sessions).where(sessions.c.user_id == user_id)
            result = conn.execute(stmt)
            count = result.rowcount
            if count > 0:
                log.info(f"Deleted {count} sessions for user {user_id}")
            return count

    # =========================================================================
    # Guest Usage CRUD Operations
    # =========================================================================

    def get_guest_usage(self, key: str) -> Optional[dict]:
        """
        Get a counter of the guests' limits (backend/security/guest_limits.py).

        Args:
            key: The counter's key, "<counter>:<address>".

        Returns:
            The row (ip_address, request_count, last_request_at) or None.
        """
        with self.connection() as conn:
            stmt = select(guest_usage).where(guest_usage.c.ip_address == key)
            return self._row_to_dict(conn.execute(stmt).fetchone())

    def count_guest_usage(
        self, key: str, amount: int, limit: int, window: timedelta
    ) -> Optional[datetime]:
        """
        Count requests against one of the guests' limits.

        One statement checks the limit and counts, so requests that arrive together can't
        all slip under it. A counter starts again once `window` has passed since its last
        counted request; a refused request doesn't move that time.

        Args:
            key: The counter's key, "<counter>:<address>" (stored in the column ip_address).
            amount: How many requests to count.
            limit: How many the counter takes per window.
            window: How long after its last counted request a counter starts again.

        Returns:
            None if the requests were counted, else the time (UTC, naive) the counter starts again.
        """
        now = datetime.utcnow()
        with self.connection() as conn:
            if amount <= limit:
                expired = guest_usage.c.last_request_at < now - window
                stmt = (
                    pg_insert(guest_usage)
                    .values(ip_address=key, request_count=amount, last_request_at=now)
                    .on_conflict_do_update(
                        index_elements=[guest_usage.c.ip_address],
                        set_={
                            "request_count": case(
                                (expired, amount),
                                else_=guest_usage.c.request_count + amount,
                            ),
                            "last_request_at": now,
                        },
                        where=or_(
                            expired, guest_usage.c.request_count + amount <= limit
                        ),
                    )
                    .returning(guest_usage.c.request_count)
                )
                if conn.execute(stmt).fetchone() is not None:
                    return None
            last = conn.execute(
                select(guest_usage.c.last_request_at).where(
                    guest_usage.c.ip_address == key
                )
            ).scalar()
        return (last or now) + window

    def delete_stale_guest_usage(self, last_request_before: datetime) -> int:
        """
        Delete the counters of the guests' limits that have started again anyway.

        Args:
            last_request_before: Delete counters whose last counted request was before this time (UTC).

        Returns:
            Number of counters deleted.
        """
        with self.connection() as conn:
            stmt = delete(guest_usage).where(
                guest_usage.c.last_request_at < last_request_before
            )
            return conn.execute(stmt).rowcount

    def get_guest_file_ids(self) -> list[str]:
        """The IDs of all files that belong to guests (their uploads and what tools made for them)."""
        with self.connection() as conn:
            stmt = (
                select(uploaded_files.c.file_id)
                .select_from(
                    uploaded_files.join(users, uploaded_files.c.user_id == users.c.id)
                )
                .where(users.c.is_guest.is_(True))
            )
            return [row[0] for row in conn.execute(stmt)]

    # =========================================================================
    # User Settings CRUD Operations
    # =========================================================================

    def get_user_settings(self, user_id: int) -> Optional[dict]:
        """
        Get user settings.

        Args:
            user_id: The user's ID.

        Returns:
            User settings dictionary or None if not found.
        """
        log.debug(f"Getting settings for user: {user_id}")
        with self.connection() as conn:
            stmt = select(user_settings).where(user_settings.c.user_id == user_id)
            result = conn.execute(stmt).fetchone()
            settings = self._row_to_dict(result)
            if settings:
                log.debug(
                    f"Found settings: theme={settings.get('theme')}, language={settings.get('language')}"
                )
            else:
                log.debug(f"No settings found for user {user_id}")
            return settings

    def upsert_user_settings(
        self,
        user_id: int,
        theme: str,
        language: str,
        default_model_id=UNSET,
        background=UNSET,
        background_dim=UNSET,
        background_blur=UNSET,
        editing_mode=UNSET,
        memory_model_id=UNSET,
        auto_hide_prompt=UNSET,
        default_persona_id=UNSET,
        speech_prompt_single=UNSET,
        speech_prompt_roleplay=UNSET,
        speech_model_id=UNSET,
        speech_chat_model=UNSET,
    ) -> dict:
        """
        Create or update user settings.

        Args:
            user_id: The user's ID.
            theme: Theme setting ('auto', 'dark', 'light').
            language: Language setting ('en', 'de', etc.).
            default_model_id: Catalog model for new conversations; None clears it,
                UNSET keeps the stored value.
            background: Chat background ('none', 'aurora', 'ridges', 'custom'); UNSET keeps it.
            background_dim: Dimming of the background image in percent; UNSET keeps it.
            background_blur: Blur of the background image in pixels; UNSET keeps it.
            editing_mode: 'guided' or 'manual'; UNSET keeps it.
            memory_model_id: Catalog model of the memory review; None clears it (the
                conversation's model), UNSET keeps it.
            auto_hide_prompt: What agents hide on their own; None follows the server's text,
                UNSET keeps it.
            default_persona_id: Agent new conversations start with; None clears it (no agent),
                UNSET keeps it.
            speech_prompt_single: Rewrites a message before one voice reads it aloud; None
                follows the default, UNSET keeps it.
            speech_prompt_roleplay: The same for roleplay.
            speech_model_id: Catalog model that rewrites; None clears it (the auxiliary
                model), UNSET keeps it.
            speech_chat_model: Whether the chat's own model rewrites first; UNSET keeps it.

        Returns:
            The user settings dictionary.
        """
        log.debug(
            f"Upserting settings for user {user_id}: theme={theme}, language={language}, "
            f"default_model_id={default_model_id}, background={background}"
        )
        values = {"theme": theme, "language": language}
        for column, value in (
            ("default_model_id", default_model_id),
            ("background", background),
            ("background_dim", background_dim),
            ("background_blur", background_blur),
            ("editing_mode", editing_mode),
            ("memory_model_id", memory_model_id),
            ("auto_hide_prompt", auto_hide_prompt),
            ("default_persona_id", default_persona_id),
            ("speech_prompt_single", speech_prompt_single),
            ("speech_prompt_roleplay", speech_prompt_roleplay),
            ("speech_model_id", speech_model_id),
            ("speech_chat_model", speech_chat_model),
        ):
            if value is not UNSET:
                values[column] = value

        with self.connection() as conn:
            # Try to update first
            stmt = (
                update(user_settings)
                .where(user_settings.c.user_id == user_id)
                .values(**values)
                .returning(user_settings)
            )
            result = conn.execute(stmt).fetchone()

            if result is None:
                # Insert if not exists
                log.debug(f"Creating new settings for user {user_id}")
                stmt = (
                    insert(user_settings)
                    .values(
                        user_id=user_id,
                        **values,
                    )
                    .returning(user_settings)
                )
                result = conn.execute(stmt).fetchone()
                log.info(f"Created settings for user {user_id}")
            else:
                log.debug(f"Updated settings for user {user_id}")

            return self._row_to_dict(result)

    # ==================== File Description Cache ====================

    def get_cache_entry(self, cache_key: str) -> Optional[str]:
        """
        Get a cached file description.

        Args:
            cache_key: The cache key (SHA256 of file_id + query).

        Returns:
            The cached description or None if not found.
        """
        log.debug(f"Getting cache entry: {cache_key[:16]}...")
        with self.connection() as conn:
            stmt = select(file_description_cache.c.description).where(
                file_description_cache.c.cache_key == cache_key
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.debug("Cache hit")
            else:
                log.debug("Cache miss")
            return result[0] if result else None

    def set_cache_entry(
        self,
        cache_key: str,
        file_id: str,
        description: str,
        query: Optional[str] = None,
    ) -> None:
        """
        Store a file description in the cache.

        Args:
            cache_key: The cache key (SHA256 of file_id + query).
            file_id: The original file ID.
            description: The generated description.
            query: Optional query used for the description.
        """
        log.debug(f"Setting cache entry for file: {file_id}")
        with self.connection() as conn:
            # Use upsert pattern (ON CONFLICT DO UPDATE)
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            stmt = (
                pg_insert(file_description_cache)
                .values(
                    cache_key=cache_key,
                    file_id=file_id,
                    query=query,
                    description=description,
                )
                .on_conflict_do_update(
                    index_elements=["cache_key"], set_={"description": description}
                )
            )
            conn.execute(stmt)
            log.debug(f"Cached description for file {file_id}")

    def delete_cache_by_file(self, file_id: str) -> int:
        """
        Delete all cached descriptions for a file.

        Args:
            file_id: The file ID to delete cache entries for.

        Returns:
            Number of entries deleted.
        """
        log.debug(f"Deleting cache entries for file: {file_id}")
        with self.connection() as conn:
            stmt = delete(file_description_cache).where(
                file_description_cache.c.file_id == file_id
            )
            result = conn.execute(stmt)
            count = result.rowcount
            if count > 0:
                log.debug(f"Deleted {count} cache entries for file {file_id}")
            return count

    # =========================================================================
    # Uploaded File Operations
    # =========================================================================

    def register_uploaded_file(self, file_id: str, user_id: int, **values) -> None:
        """
        Record a stored file and its owner; only that user can read it.

        Args:
            file_id: The file ID (stored filename without extension).
            user_id: The owner: the uploader, or the user a tool made it for.
            values: Further columns of uploaded_files: name, mime_type, size_bytes, width, height,
                and for a tool's file conversation_id, message_id, source, origin, details. An
                upload gets its conversation when its message is stored (_link_message_files()).
        """
        with self.connection() as conn:
            conn.execute(
                insert(uploaded_files).values(
                    file_id=file_id, user_id=user_id, **values
                )
            )
            log.debug(f"Registered file {file_id} for user {user_id}")

    def get_file(self, file_id: str) -> Optional[dict]:
        """A stored file's row (uploaded_files), or None."""
        with self.connection() as conn:
            row = conn.execute(
                select(uploaded_files).where(uploaded_files.c.file_id == file_id)
            ).fetchone()
            return self._row_to_dict(row)

    def get_conversation_files(
        self, conversation_id: str, user_id: int, hidden_too: bool = False
    ) -> list[dict]:
        """
        The files of a conversation, oldest first: what its messages attach and what tools
        created in it. Only the user's own files. A side chat also has those of its parent's
        messages up to the one it was forked from (docs/side_chats.md).

        Args:
            conversation_id: The conversation's UUID.
            user_id: The conversation's owner.
            hidden_too: Also those of messages that aren't shown, as they follow another version
                of a message (docs/answer_versions.md).
        """
        condition = uploaded_files.c.conversation_id == conversation_id
        if not hidden_too:
            condition &= ~self._parked_file()
        fork = self.get_fork(conversation_id)
        if fork:
            condition = or_(condition, self._files_of_fork(fork))
        with self.connection() as conn:
            stmt = (
                select(uploaded_files)
                .where(condition, uploaded_files.c.user_id == user_id)
                .order_by(uploaded_files.c.created_at, uploaded_files.c.file_id)
            )
            return [self._row_to_dict(row) for row in conn.execute(stmt)]

    def get_file_owner(self, file_id: str) -> Optional[int]:
        """
        Get the user ID of the user who uploaded a file.

        Args:
            file_id: The file ID.

        Returns:
            User ID, or None if the file has no owner (unknown file, or uploaded
            before uploads had an owner and referenced by no message).
        """
        with self.connection() as conn:
            stmt = select(uploaded_files.c.user_id).where(
                uploaded_files.c.file_id == file_id
            )
            result = conn.execute(stmt).fetchone()
            return result[0] if result else None

    def get_owned_file_ids(self, user_id: int, file_ids: Iterable[str]) -> set[str]:
        """
        Get the file IDs among the given ones that a user uploaded.

        Args:
            user_id: The user's ID.
            file_ids: The file IDs to check.

        Returns:
            The subset of file_ids that belong to the user.
        """
        file_ids = list(file_ids)
        if not file_ids:
            return set()
        with self.connection() as conn:
            stmt = select(uploaded_files.c.file_id).where(
                (uploaded_files.c.user_id == user_id)
                & (uploaded_files.c.file_id.in_(file_ids))
            )
            return {row[0] for row in conn.execute(stmt)}

    def delete_uploaded_file(self, file_id: str) -> bool:
        """
        Delete a file's owner record (after the file itself was deleted).

        Args:
            file_id: The file ID.

        Returns:
            True if deleted, False if the file had no record.
        """
        with self.connection() as conn:
            result = conn.execute(
                delete(uploaded_files).where(uploaded_files.c.file_id == file_id)
            )
            return result.rowcount > 0

    # =========================================================================
    # Model Catalog Operations (providers, models, personas)
    # =========================================================================

    def _catalog_values(self, table, values: dict) -> dict:
        """
        Check a values dictionary for a catalog table insert or update.

        JSONB values of None become SQL NULL. Unknown or read-only columns
        raise a ValueError, so mapping mistakes surface instead of being dropped.

        Args:
            table: The SQLAlchemy table (llm_providers, llm_models or personas).
            values: Column name to value.

        Returns:
            The values, ready for insert() or update().

        Raises:
            ValueError: If a key is not a writable column of the table.
        """
        writable = set(table.c.keys()) - _CATALOG_READ_ONLY_COLUMNS
        unknown = set(values) - writable
        if unknown:
            raise ValueError(
                f"Unknown column(s) for {table.name}: {', '.join(sorted(unknown))}"
            )
        return {
            key: _jsonb(value) if isinstance(table.c[key].type, JSONB) else value
            for key, value in values.items()
        }

    # ----- Providers -----

    def get_llm_providers(self) -> list[dict]:
        """
        Get all catalog providers with the number of models each one has.

        Returns:
            List of provider dictionaries (including model_count), ordered by name.
        """
        log.debug("Getting all LLM providers")
        with self.connection() as conn:
            query = self._load_query(
                "complex.sql", "get_llm_providers_with_model_count"
            )
            results = conn.execute(text(query)).fetchall()
            provider_list = [self._row_to_dict(row) for row in results]
            log.debug(f"Found {len(provider_list)} LLM providers")
            return provider_list

    def get_llm_provider_by_id(self, provider_id: int) -> Optional[dict]:
        """
        Get a catalog provider by its ID, with its model count.

        Args:
            provider_id: The provider's ID.

        Returns:
            Provider dictionary (including model_count) or None if not found.
        """
        log.debug(f"Getting LLM provider: {provider_id}")
        with self.connection() as conn:
            query = self._load_query("complex.sql", "get_llm_provider_with_model_count")
            result = conn.execute(text(query), {"provider_id": provider_id}).fetchone()
            provider = self._row_to_dict(result)
            if not provider:
                log.debug(f"LLM provider not found: {provider_id}")
            return provider

    def get_llm_provider_by_name(self, name: str) -> Optional[dict]:
        """
        Get a catalog provider by its unique name.

        Args:
            name: The provider's name (exact match).

        Returns:
            Provider dictionary or None if not found.
        """
        log.debug(f"Getting LLM provider by name: {name}")
        with self.connection() as conn:
            stmt = select(llm_providers).where(llm_providers.c.name == name)
            result = conn.execute(stmt).fetchone()
            return self._row_to_dict(result)

    def create_llm_provider(self, values: dict) -> dict:
        """
        Create a catalog provider.

        Args:
            values: Column values (name, kind, privacy_tier, ...). Left-out
                columns take their defaults.

        Returns:
            The created provider dictionary.

        Raises:
            sqlalchemy.exc.IntegrityError: If the name is already taken.
        """
        with self.connection() as conn:
            stmt = (
                insert(llm_providers)
                .values(**self._catalog_values(llm_providers, values))
                .returning(llm_providers)
            )
            result = conn.execute(stmt).fetchone()
            provider = self._row_to_dict(result)
            log.info(f"Created LLM provider: {provider['id']} ({provider['name']})")
            return provider

    def update_llm_provider(self, provider_id: int, values: dict) -> Optional[dict]:
        """
        Update a catalog provider. Every key in values is written, None sets NULL.

        Args:
            provider_id: The provider's ID.
            values: Column values to change.

        Returns:
            Updated provider dictionary or None if not found.

        Raises:
            sqlalchemy.exc.IntegrityError: If the new name is already taken.
        """
        log.debug(f"Updating LLM provider {provider_id}: columns={sorted(values)}")
        if not values:
            return self.get_llm_provider_by_id(provider_id)

        with self.connection() as conn:
            stmt = (
                update(llm_providers)
                .where(llm_providers.c.id == provider_id)
                .values(**self._catalog_values(llm_providers, values))
                .returning(llm_providers)
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.info(f"Updated LLM provider: {provider_id}")
            return self._row_to_dict(result)

    def delete_llm_provider(self, provider_id: int) -> bool:
        """
        Delete a catalog provider. Its models are deleted via ON DELETE CASCADE.

        Args:
            provider_id: The provider's ID.

        Returns:
            True if deleted, False if not found.
        """
        log.debug(f"Deleting LLM provider: {provider_id}")
        with self.connection() as conn:
            stmt = delete(llm_providers).where(llm_providers.c.id == provider_id)
            result = conn.execute(stmt)
            deleted = result.rowcount > 0
            if deleted:
                log.info(f"Deleted LLM provider: {provider_id} (and its models)")
            return deleted

    # ----- Models -----

    def get_llm_models(
        self,
        enabled_only: bool = False,
        guests_only: bool = False,
        auxiliary_only: bool = False,
        provider_id: int = None,
    ) -> list[dict]:
        """
        Get catalog models with their provider's name, kind, currency and tier.

        Each row has the llm_models columns plus provider_name, provider_kind,
        currency, provider_privacy_tier, provider_enabled and
        effective_privacy_tier. Higher sort_order first, then display name.

        Args:
            enabled_only: Only enabled models of enabled providers.
            guests_only: Only models available to guests.
            auxiliary_only: Only models marked as auxiliary (titles, speech preprocessing).
            provider_id: Only models of this provider.

        Returns:
            List of model dictionaries.
        """
        log.debug(
            f"Getting LLM models: enabled_only={enabled_only}, guests_only={guests_only}, "
            f"auxiliary_only={auxiliary_only}, provider_id={provider_id}"
        )
        with self.connection() as conn:
            query = self._load_query("complex.sql", "get_llm_models_with_provider")
            results = conn.execute(
                text(query),
                {
                    "enabled_only": enabled_only,
                    "guests_only": guests_only,
                    "auxiliary_only": auxiliary_only,
                    "provider_id": provider_id,
                },
            ).fetchall()
            model_list = [self._row_to_dict(row) for row in results]
            log.debug(f"Found {len(model_list)} LLM models")
            return model_list

    def get_llm_model_by_id(self, model_id: int) -> Optional[dict]:
        """
        Get a catalog model by its ID, with its provider's details joined in
        (same columns as get_llm_models).

        Args:
            model_id: The model's ID (llm_models.id).

        Returns:
            Model dictionary or None if not found.
        """
        log.debug(f"Getting LLM model: {model_id}")
        with self.connection() as conn:
            query = self._load_query("complex.sql", "get_llm_model_with_provider")
            result = conn.execute(text(query), {"model_id": model_id}).fetchone()
            model = self._row_to_dict(result)
            if not model:
                log.debug(f"LLM model not found: {model_id}")
            return model

    def get_llm_model_by_name(
        self, provider_id: int, display_name: str
    ) -> Optional[dict]:
        """
        Get a catalog model by its natural key (provider and display name).

        Args:
            provider_id: The provider's ID.
            display_name: The model's display name (exact match).

        Returns:
            Model dictionary (llm_models columns only) or None if not found.
        """
        log.debug(
            f"Getting LLM model by name: provider={provider_id}, name={display_name}"
        )
        with self.connection() as conn:
            stmt = select(llm_models).where(
                (llm_models.c.provider_id == provider_id)
                & (llm_models.c.display_name == display_name)
            )
            result = conn.execute(stmt).fetchone()
            return self._row_to_dict(result)

    def create_llm_model(self, values: dict) -> dict:
        """
        Create a catalog model.

        Args:
            values: Column values (provider_id, display_name, model_id, ...).
                Left-out columns take their defaults.

        Returns:
            The created model dictionary (llm_models columns only).

        Raises:
            sqlalchemy.exc.IntegrityError: If the provider already has a model
                with this display name, or the provider does not exist.
        """
        with self.connection() as conn:
            stmt = (
                insert(llm_models)
                .values(**self._catalog_values(llm_models, values))
                .returning(llm_models)
            )
            result = conn.execute(stmt).fetchone()
            model = self._row_to_dict(result)
            log.info(f"Created LLM model: {model['id']} ({model['display_name']})")
            return model

    def update_llm_model(self, model_id: int, values: dict) -> Optional[dict]:
        """
        Update a catalog model. Every key in values is written, None sets NULL.

        Args:
            model_id: The model's ID.
            values: Column values to change.

        Returns:
            Updated model dictionary (llm_models columns only) or None if not found.

        Raises:
            sqlalchemy.exc.IntegrityError: If the new display name is taken for the provider.
        """
        log.debug(f"Updating LLM model {model_id}: columns={sorted(values)}")
        with self.connection() as conn:
            if not values:
                stmt = select(llm_models).where(llm_models.c.id == model_id)
                return self._row_to_dict(conn.execute(stmt).fetchone())

            stmt = (
                update(llm_models)
                .where(llm_models.c.id == model_id)
                .values(**self._catalog_values(llm_models, values))
                .returning(llm_models)
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.info(f"Updated LLM model: {model_id}")
            return self._row_to_dict(result)

    def delete_llm_model(self, model_id: int) -> bool:
        """
        Delete a catalog model.

        Personas that used it as their default lose the default (ON DELETE SET NULL).
        Conversations, settings and messages keep the ID; the resolver skips it.

        Args:
            model_id: The model's ID.

        Returns:
            True if deleted, False if not found.
        """
        log.debug(f"Deleting LLM model: {model_id}")
        with self.connection() as conn:
            stmt = delete(llm_models).where(llm_models.c.id == model_id)
            result = conn.execute(stmt)
            deleted = result.rowcount > 0
            if deleted:
                log.info(f"Deleted LLM model: {model_id}")
            return deleted

    # ----- Personas -----

    def get_personas(
        self, enabled_only: bool = False, guests_only: bool = False
    ) -> list[dict]:
        """
        Get personas, higher sort_order first, then name.

        Args:
            enabled_only: Only enabled personas.
            guests_only: Only personas available to guests.

        Returns:
            List of persona dictionaries.
        """
        log.debug(
            f"Getting personas: enabled_only={enabled_only}, guests_only={guests_only}"
        )
        with self.connection() as conn:
            stmt = select(personas)
            if enabled_only:
                stmt = stmt.where(personas.c.enabled.is_not(False))
            if guests_only:
                stmt = stmt.where(personas.c.available_to_guests.is_(True))
            stmt = stmt.order_by(
                func.coalesce(personas.c.sort_order, 0).desc(),
                personas.c.name,
                personas.c.id,
            )
            results = conn.execute(stmt).fetchall()
            persona_list = [self._row_to_dict(row) for row in results]
            log.debug(f"Found {len(persona_list)} personas")
            return persona_list

    def get_persona_by_id(self, persona_id: int) -> Optional[dict]:
        """
        Get a persona by its ID.

        Args:
            persona_id: The persona's ID.

        Returns:
            Persona dictionary or None if not found.
        """
        log.debug(f"Getting persona: {persona_id}")
        with self.connection() as conn:
            stmt = select(personas).where(personas.c.id == persona_id)
            result = conn.execute(stmt).fetchone()
            return self._row_to_dict(result)

    def get_persona_by_name(self, name: str) -> Optional[dict]:
        """
        Get a persona by its unique name.

        Args:
            name: The persona's name (exact match).

        Returns:
            Persona dictionary or None if not found.
        """
        log.debug(f"Getting persona by name: {name}")
        with self.connection() as conn:
            stmt = select(personas).where(personas.c.name == name)
            result = conn.execute(stmt).fetchone()
            return self._row_to_dict(result)

    def create_persona(self, values: dict) -> dict:
        """
        Create a persona.

        Args:
            values: Column values (name, system_prompt, variables, ...).
                Left-out columns take their defaults.

        Returns:
            The created persona dictionary.

        Raises:
            sqlalchemy.exc.IntegrityError: If the name is already taken.
        """
        with self.connection() as conn:
            stmt = (
                insert(personas)
                .values(**self._catalog_values(personas, values))
                .returning(personas)
            )
            result = conn.execute(stmt).fetchone()
            persona = self._row_to_dict(result)
            log.info(f"Created persona: {persona['id']} ({persona['name']})")
            return persona

    def update_persona(self, persona_id: int, values: dict) -> Optional[dict]:
        """
        Update a persona. Every key in values is written, None sets NULL.

        Args:
            persona_id: The persona's ID.
            values: Column values to change.

        Returns:
            Updated persona dictionary or None if not found.

        Raises:
            sqlalchemy.exc.IntegrityError: If the new name is already taken.
        """
        log.debug(f"Updating persona {persona_id}: columns={sorted(values)}")
        if not values:
            return self.get_persona_by_id(persona_id)

        with self.connection() as conn:
            stmt = (
                update(personas)
                .where(personas.c.id == persona_id)
                .values(**self._catalog_values(personas, values))
                .returning(personas)
            )
            result = conn.execute(stmt).fetchone()
            if result:
                log.info(f"Updated persona: {persona_id}")
            return self._row_to_dict(result)

    def delete_persona(self, persona_id: int) -> bool:
        """
        Delete a persona. Conversations keep the ID; the persona prompt is then skipped.

        Args:
            persona_id: The persona's ID.

        Returns:
            True if deleted, False if not found.
        """
        log.debug(f"Deleting persona: {persona_id}")
        with self.connection() as conn:
            stmt = delete(personas).where(personas.c.id == persona_id)
            result = conn.execute(stmt)
            deleted = result.rowcount > 0
            if deleted:
                log.info(f"Deleted persona: {persona_id}")
            return deleted
