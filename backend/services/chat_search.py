# backend/services/chat_search.py
"""
The user's own search over their chats, the sidebar's "Search chats" (docs/chat_search.md).

Not to be confused with the agents' search (past_chats.py): that one takes regular expressions and
sees one memory, this one takes the words a person types and sees every chat of the user. Both use
the trigram index on message_search_text(content).
"""

import logging
import re

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.database import db
from backend.services import hidden_content
from backend.services.past_chats import role_of

log = logging.getLogger(__name__)

QUERY_MAX_CHARS = 200
MIN_CHARS = 2  # A single letter is in nearly every message
MAX_TERMS = 10
STATEMENT_TIMEOUT_MS = 5000

CONVERSATIONS = 30  # The chats one search shows, those with the newest matches
HITS = 3  # Matches shown per chat ...
HITS_OF_ONE = 200  # ... and in a search in a single one
SNIPPET_CHARS = 180
SNIPPET_LEAD = 50  # Of them before the match

_QUERY_CANCELED = "57014"  # Postgres: the statement timeout
_TERM_RE = re.compile(r'"([^"]+)"|(\S+)')


class SearchTooSlow(Exception):
    """The search took longer than STATEMENT_TIMEOUT_MS."""


def split_query(query: str) -> list[str]:
    """What a message must contain, all of it: the words, and text in quotes as it is."""
    terms = []
    for quoted, word in _TERM_RE.findall(query):
        term = " ".join(quoted.split()) or word.strip('"')
        if term and term.lower() not in (known.lower() for known in terms):
            terms.append(term)
    return terms[:MAX_TERMS]


def _like(term: str) -> str:
    """The term as an ILIKE pattern that finds it anywhere, its % and _ taken literally."""
    return "%" + re.sub(r"([\\%_])", r"\\\1", term) + "%"


def snippet(body: str, terms: list[str]) -> str:
    """The part of a message, on one line, that has the most of the terms (the first such part)."""
    body = " ".join(body.split())
    pattern = re.compile("|".join(re.escape(term) for term in terms), re.IGNORECASE)
    found = [(match.start(), match.group().lower()) for match in pattern.finditer(body)]
    best, most = 0, 0
    for position, _ in found:
        end = position + SNIPPET_CHARS - SNIPPET_LEAD
        here = len({term for at, term in found if position <= at < end})
        if here > most:
            best, most = position, here
        if most == len(terms):
            break
    start = max(0, best - SNIPPET_LEAD)  # The match is in the first line or two
    if start:
        # Begin with a whole word, if one begins before the match
        space = body.find(" ", start, best)
        start = space + 1 if space >= 0 else start
    part = body[start : start + SNIPPET_CHARS]
    if start + SNIPPET_CHARS < len(body):
        part = part.rstrip() + "…"
    return ("…" if start else "") + part


def _versions_before(conn, message_ids: list[int]) -> dict[int, int]:
    """
    For messages that aren't shown: the version they are behind, of the message before them that
    shows another one now (its newest version with the branch they are in).
    """
    if not message_ids:
        return {}
    rows = conn.execute(
        text("""
            WITH RECURSIVE way AS (
                SELECT id AS found, parked_message_id AS at, parked_branch AS branch
                FROM messages WHERE id = ANY(:ids) AND parked_message_id IS NOT NULL
                UNION ALL
                SELECT way.found, m.parked_message_id, m.parked_branch
                FROM messages m JOIN way ON m.id = way.at
                WHERE m.parked_message_id IS NOT NULL
            )
            SELECT way.found, max(a.position) AS position
            FROM way
            JOIN messages m ON m.id = way.at AND m.parked_message_id IS NULL
            JOIN message_alternatives a ON a.message_id = way.at AND coalesce(a.branch, 0) = way.branch
            GROUP BY way.found
        """),
        {"ids": message_ids},
    )
    return {row.found: row.position for row in rows}


def search(
    user_id: int,
    query: str,
    conversation_id: str | None = None,
    family_mode: bool = False,
) -> dict:
    """
    The user's chats with messages that contain every term of the query (split_query()), regardless
    of case, the chat with the newest match first. Side chats are chats of their own; the chats
    with the builders of stories are left out, and with family_mode hidden chats too.

    Messages that aren't shown are found too: the ones that follow another version of a message, and
    the other versions themselves (docs/answer_versions.md). Each message is one match, with the
    version it shows if that has the terms, else with the newest one that has them.

    Args:
        conversation_id: Only this chat, with up to HITS_OF_ONE of its matches.

    Returns:
        {"conversations": [{"id", "name", "matches": in all, "hits": [{"messageId", "role",
         "snippet", "version": the version it is in or behind, if that isn't shown now, "position":
         the version of the message itself to show for it, if that is another one}], newest
         first}], "more": there are further chats with matches}.

    Raises:
        SearchTooSlow: It was stopped after STATEMENT_TIMEOUT_MS.
    """
    terms = split_query(query)
    if max((len(term) for term in terms), default=0) < MIN_CHARS:
        return {"conversations": [], "more": False}

    params = {
        "user_id": user_id,
        "hits": HITS_OF_ONE if conversation_id else HITS,
        "conversations": CONVERSATIONS + 1,
        **{f"term_{i}": _like(term) for i, term in enumerate(terms)},
    }
    conditions = ['c."userId" = :user_id', "c.story_of IS NULL"]
    has_terms = " AND ".join(
        f"message_search_text(%s.content) ILIKE :term_{i}" for i in range(len(terms))
    )
    if family_mode:
        conditions.append(f"NOT {hidden_content.CONVERSATION_SQL}")
    if conversation_id:
        conditions.append("c.id = :conversation_id")
        params["conversation_id"] = conversation_id

    # The texts are read last, only those of the messages in the result. The messages that aren't
    # shown are asked for on their own (parked_in), so that each part can use its index
    where = " AND ".join(conditions)
    in_message, in_version = has_terms.replace("%s", "m"), has_terms.replace("%s", "a")
    sql = f"""
        WITH found AS (
            SELECT m.id, c.id AS conversation_id, c.name, NULL::integer AS version_at
            FROM messages m JOIN conversations c ON c.id = m."conversationId"
            WHERE {where} AND {in_message}
            UNION ALL
            SELECT m.id, c.id, c.name, NULL
            FROM messages m JOIN conversations c ON c.id = m.parked_in
            WHERE {where} AND {in_message}
            UNION ALL
            SELECT a.message_id, c.id, c.name, a.position
            FROM message_alternatives a JOIN conversations c ON c.id = a.conversation_id
            WHERE {where} AND {in_version}
        ), single AS (
            SELECT DISTINCT ON (id) * FROM found ORDER BY id, version_at DESC NULLS FIRST
        ), matches AS (
            SELECT *, count(*) OVER w AS total, max(id) OVER w AS newest,
                   row_number() OVER (PARTITION BY conversation_id ORDER BY id DESC) AS n
            FROM single
            WINDOW w AS (PARTITION BY conversation_id)
        ), ranked AS (
            SELECT *, dense_rank() OVER (ORDER BY newest DESC) AS place FROM matches WHERE n <= :hits
        )
        SELECT ranked.id, ranked.conversation_id, ranked.name, ranked.total, ranked.version_at,
               m."roleName" AS role_name, m.parked_in IS NOT NULL AS parked,
               message_search_text(coalesce(a.content, m.content)) AS body
        FROM ranked
        JOIN messages m ON m.id = ranked.id
        LEFT JOIN message_alternatives a ON a.message_id = ranked.id AND a.position = ranked.version_at
        WHERE ranked.place <= :conversations
        ORDER BY ranked.place, ranked.id DESC
    """
    try:
        with db.connection() as conn:
            conn.execute(
                text(f"SET LOCAL statement_timeout = {int(STATEMENT_TIMEOUT_MS)}")
            )
            rows = conn.execute(text(sql), params).mappings().all()
            behind = _versions_before(conn, [row["id"] for row in rows if row["parked"]])
    except DBAPIError as e:
        code = getattr(e.orig, "pgcode", None) or getattr(e.orig, "sqlstate", None)
        if code != _QUERY_CANCELED:
            raise
        log.warning(f"A search over chats took longer than {STATEMENT_TIMEOUT_MS} ms")
        raise SearchTooSlow() from e

    found: dict[str, dict] = {}
    for row in rows:
        conversation = found.setdefault(
            row["conversation_id"],
            {
                "id": row["conversation_id"],
                "name": row["name"] or "",
                "matches": row["total"],
                "hits": [],
            },
        )
        conversation["hits"].append(
            {
                "messageId": row["id"],
                "role": role_of(row["role_name"]),
                "snippet": snippet(row["body"] or "", terms),
                "version": behind.get(row["id"], row["version_at"]),
                "position": row["version_at"],
            }
        )
    conversations = list(found.values())
    return {
        "conversations": conversations[:CONVERSATIONS],
        "more": len(conversations) > CONVERSATIONS,
    }
