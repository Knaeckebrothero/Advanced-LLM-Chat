# backend/services/message_versions.py
"""
The versions of messages as the browser shows them (docs/answer_versions.md). What they are, and
which messages follow which of them, is in the database layer (db.py, "Branches").
"""

from typing import Iterable

from backend.database import db

NO_VERSIONS = {
    "alternativePosition": None,
    "alternativeCount": None,
    "alternativeTails": None,
}


def versions_for_client(rows: Iterable[dict]) -> dict[int, dict]:
    """
    The versions of these messages (messages rows), by message id: the place of the one shown, how
    many there are, and in alternativeTails for each of them the number of messages of its own that
    follow it, None for one that shares the messages with the version shown. Without any that has
    its own, alternativeTails is None. Messages without other versions are left out.
    """
    shown = {
        row["id"]: row["alternative_position"]
        for row in rows
        if row.get("alternative_position")
    }
    if not shown:
        return {}
    branches = {
        row["id"]: row.get("alternative_branch") or 0
        for row in rows
        if row["id"] in shown
    }
    result = {}
    for message_id, places in db.get_alternative_places(shown).items():
        count = len(places) + 1
        tails = [
            places[position][1]
            if position in places and places[position][0] != branches[message_id]
            else None
            for position in range(1, count + 1)
        ]
        result[message_id] = {
            "alternativePosition": shown[message_id],
            "alternativeCount": count,
            "alternativeTails": tails
            if any(tail is not None for tail in tails)
            else None,
        }
    return result
