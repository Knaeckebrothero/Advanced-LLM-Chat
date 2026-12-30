"""
The agent's memory as a conversation's system prompt shows it (docs/knowledge_base.md, "The memory in
the prompt").

A provider's prompt cache only reads the part of a request that starts like an earlier one, word for
word. The memory sits in the system prompt, ahead of the whole history: a prompt that took the memory
fresh for every answer lost the cache whenever the memory changed (the agent saved a line, the memory
review or the nightly consolidation ran, a new day began), and the next answer paid the full input
price for the whole history once more.

So a conversation keeps a snapshot of the memory, as the Claude apps do (their memory stays as it was
when the conversation or the session began; what changes reaches the model as a note in the
conversation, or in the next one):

- The snapshot is taken at the conversation's first answer, and again once nothing was answered for
  MEMORY_SNAPSHOT_REFRESH_MINUTES (the provider's cache is gone by then anyway) or the conversation's
  knowledge base or family mode changed.
- Meanwhile the system prompt shows it with its day, unchanged, and what changed (lines added and
  removed, a new day) goes to the model as a note at the start of the newest user message
  (change_note(), with_notes()): what changed since the model was told last, by the snapshot or by
  the newest note after it. The note stays with that message (table message_memory_notes) and goes
  back with it in every later request, so the history stays as the model saw it: the provider's
  cache reads all of it, and Claude keeps its thinking of the turns since (a moving note changed the
  message before it on every turn, which dropped the last answer's thinking and, with Claude's
  automatic caching, the whole history from the cache; seen on 2026-12-16).
- The agent's own saves in this conversation are also in its history, as its tool calls and results.
"""

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import List, Optional, Tuple

from backend.config import MEMORY_SNAPSHOT_REFRESH_MINUTES
from backend.database import db
from backend.llm.prompts import memory_today

log = logging.getLogger(__name__)

NOTE_START = "<memory-update>"
NOTE_END = "</memory-update>"
NOTE_CHANGED = (
    "Your memory changed since the start of this conversation; the memory in your instructions "
    "is still the one from then. The lines that changed:"
)


@dataclass
class PromptMemory:
    """The memory an answer's system prompt shows, the memory as it is now, and what changed since."""

    content: Optional[str]  # The memory as the prompt shows it; None or '' = empty
    day: date  # The day the prompt calls today
    note: Optional[
        str
    ]  # What changed since the snapshot; None = nothing (with_notes() tells it)
    current: str = ""  # The memory as it is now
    today: Optional[date] = None  # The day as it is now
    since_ms: int = (
        0  # When the snapshot was taken (ms): notes of later messages build on it
    )
    taken_now: bool = (
        False  # The snapshot was taken for this answer: the prompt has it all, no note
    )


def prompt_memory(
    conversation_id: str,
    memory: Optional[str],
    vault: int,
    family_mode: bool,
    today: Optional[date] = None,
) -> PromptMemory:
    """
    The memory for the system prompt of the conversation's next answer: its snapshot, with a note on
    what changed since, or the memory as it is now (stored as the new snapshot).

    Args:
        conversation_id: The conversation.
        memory: The memory as it is now (the memory note's content, without hidden lines for a
            device in family mode); None = empty.
        vault: Its knowledge base (0: the user's shared one, else the persona's id).
        family_mode: Whether the answer is for a device in family mode.
        today: The day as it is now (memory_today() unless given).
    """
    today = today or memory_today()
    current = (memory or "").strip()
    snapshot = db.get_memory_snapshot(conversation_id)
    reason = _refresh_reason(conversation_id, snapshot, vault, family_mode)
    if reason:
        db.save_memory_snapshot(conversation_id, vault, family_mode, current, today)
        log.debug(f"Memory snapshot of {conversation_id} taken ({reason})")
        return PromptMemory(current, today, None, current, today, taken_now=True)
    note = change_note(snapshot["content"], snapshot["day"], current, today)
    if note:
        log.debug(f"Memory of {conversation_id} changed since its snapshot")
    taken = snapshot.get("taken_at")
    since_ms = (
        int(taken.replace(tzinfo=timezone.utc).timestamp() * 1000)
        if isinstance(taken, datetime)
        else 0
    )
    return PromptMemory(
        snapshot["content"], snapshot["day"], note, current, today, since_ms
    )


def _refresh_reason(
    conversation_id: str, snapshot: Optional[dict], vault: int, family_mode: bool
) -> str:
    """Why the prompt takes the memory as it is now, '' to keep the snapshot."""
    if snapshot is None:
        return "the first one"
    if snapshot["vault"] != vault or bool(snapshot["family_mode"]) != family_mode:
        return "another knowledge base or family mode"
    last = db.last_answer_time(conversation_id)
    if last is None:
        return "no answer yet"
    if time.time() * 1000 - last > MEMORY_SNAPSHOT_REFRESH_MINUTES * 60_000:
        return "after a pause"
    return ""


def _lines(memory: str) -> List[str]:
    return [line.strip() for line in (memory or "").splitlines() if line.strip()]


def change_note(old: str, old_day: date, new: str, today: date) -> Optional[str]:
    """
    The note on what changed between the memory the prompt shows (old, of old_day) and the memory as
    it is now: the lines added and removed, and a new day. None when nothing changed.
    """
    old_lines, new_lines = _lines(old), _lines(new)
    old_set, new_set = set(old_lines), set(new_lines)
    added = [line for line in new_lines if line not in old_set]
    removed = [line for line in old_lines if line not in new_set]
    parts = []
    if added or removed:
        parts.append(NOTE_CHANGED)
        if added:
            parts.append("Added:\n" + "\n".join(added))
        if removed:
            parts.append("Removed:\n" + "\n".join(removed))
    if today != old_day:
        parts.append(f"Today is now {today:%A}, {today.isoformat()}.")
    if not parts:
        return None
    return "\n".join([NOTE_START, *parts, NOTE_END])


def noted(content, note: str):
    """A user message's content with the note at its start (text, or a text part before the others)."""
    if isinstance(content, list):
        return [{"type": "text", "text": note}, *content]
    return f"{note}\n\n{content or ''}"


def with_notes(
    entries: List[Tuple[int, dict]],
    memory: Optional[PromptMemory],
    conversation_id: str,
    store: bool = True,
) -> List[Tuple[int, dict]]:
    """
    The history entries (message id, message) with the memory notes their user messages were sent
    with, and a note for the newest user message when the memory changed since the model was told
    last: since the snapshot, or since the newest note of a message after it. That note is stored
    with the message (not with store=False: the token indicator only estimates), so it stays there.

    Args:
        entries: The history entries, oldest first (ConversationHistoryBuilder.build_entries()).
        memory: The memory of the answer's system prompt (prompt_memory()); None without the memory.
        conversation_id: The conversation being answered.
    """
    user_ids = [
        message_id for message_id, message in entries if message.get("role") == "user"
    ]
    stored = db.get_memory_notes(user_ids) if user_ids else {}
    newest = user_ids[-1] if user_ids else None
    if (
        memory is not None
        and not memory.taken_now
        and newest is not None
        and newest not in stored
    ):
        told = [
            stored[message_id]
            for message_id in user_ids
            if memory.since_ms < message_id < newest and message_id in stored
        ]
        old, old_day = (
            (told[-1]["memory"], told[-1]["day"])
            if told
            else (memory.content or "", memory.day)
        )
        note = change_note(old, old_day, memory.current, memory.today or memory.day)
        if note:
            if store:
                db.save_memory_note(
                    newest,
                    conversation_id,
                    note,
                    memory.current,
                    memory.today or memory.day,
                )
            stored = {**stored, newest: {"note": note}}
    if not stored:
        return entries
    return [
        (
            message_id,
            {
                **message,
                "content": noted(message.get("content"), stored[message_id]["note"]),
            },
        )
        if message_id in stored and message.get("role") == "user"
        else (message_id, message)
        for message_id, message in entries
    ]
