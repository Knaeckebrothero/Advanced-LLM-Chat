"""
Offline test of the memory in a conversation's system prompt (backend/services/memory_snapshot.py).

    python -m backend.llm.tests.test_memory_snapshot

On a fake database: the first answer takes the memory as it is; while the conversation goes on the
prompt keeps that snapshot and its day, and what changed since (lines added and removed, a new day)
becomes a note; after a pause, or with another knowledge base or family mode, the prompt takes the
memory anew. The note goes at the start of the newest user message, also one with images, and stays
with that message: later requests send it there again, and a newer message gets a note only for what
changed since (with_notes()).
"""

import asyncio
import sys
import time
import traceback
from datetime import date

from backend.services import memory_snapshot
from backend.services.memory_snapshot import (
    NOTE_END,
    NOTE_START,
    PromptMemory,
    change_note,
    noted,
    prompt_memory,
    with_notes,
)

MONDAY, TUESDAY = date(2026, 11, 16), date(2026, 11, 17)
MEMORY = "## About the user\n- Likes foxes.\n- Lives in Vienna."


class FakeDB:
    """The snapshot table and the time of the newest answer."""

    def __init__(self):
        self.snapshots = {}
        self.last_answer = None
        self.saves = 0
        self.notes = {}  # message id -> row

    def get_memory_snapshot(self, conversation_id):
        return self.snapshots.get(conversation_id)

    def save_memory_snapshot(self, conversation_id, vault, family_mode, content, day):
        self.saves += 1
        self.snapshots[conversation_id] = {
            "conversation_id": conversation_id,
            "vault": vault,
            "family_mode": family_mode,
            "content": content,
            "day": day,
        }

    def get_memory_notes(self, message_ids):
        return {
            message_id: self.notes[message_id]
            for message_id in message_ids
            if message_id in self.notes
        }

    def save_memory_note(self, message_id, conversation_id, note, memory, day):
        self.notes.setdefault(
            message_id,
            {
                "message_id": message_id,
                "conversation_id": conversation_id,
                "note": note,
                "memory": memory,
                "day": day,
            },
        )

    def last_answer_time(self, conversation_id):
        return self.last_answer

    def answered(self, minutes_ago):
        self.last_answer = int((time.time() - minutes_ago * 60) * 1000)


def with_fake_db(test):
    async def run():
        fake, saved = FakeDB(), memory_snapshot.db
        memory_snapshot.db = fake
        try:
            await test(fake)
        finally:
            memory_snapshot.db = saved

    run.__name__ = test.__name__
    return run


async def test_change_note():
    assert change_note(MEMORY, MONDAY, MEMORY, MONDAY) is None
    # Lines moved or blank lines added: nothing to tell
    assert (
        change_note(
            MEMORY,
            MONDAY,
            "\n- Lives in Vienna.\n\n## About the user\n- Likes foxes.\n",
            MONDAY,
        )
        is None
    )
    note = change_note(
        MEMORY,
        MONDAY,
        MEMORY.replace("- Lives in Vienna.", "- Lives in Graz.\n- Has a cat."),
        MONDAY,
    )
    assert note.startswith(NOTE_START) and note.endswith(NOTE_END), note
    assert (
        "Added:\n- Lives in Graz.\n- Has a cat." in note
        and "Removed:\n- Lives in Vienna." in note
    ), note
    assert "Today is" not in note
    # A new day only
    assert (
        change_note(MEMORY, MONDAY, MEMORY, TUESDAY)
        == f"{NOTE_START}\nToday is now Tuesday, 2026-11-17.\n{NOTE_END}"
    )
    # From an empty memory
    note = change_note("", MONDAY, "- Likes foxes.", MONDAY)
    assert "Added:\n- Likes foxes." in note and "Removed" not in note, note


async def test_noted():
    assert noted("And now?", "NOTE") == "NOTE\n\nAnd now?"
    # A message with images: the note is its first part
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,Rk9Y"}}
    assert noted([{"type": "text", "text": "Look"}, image], "NOTE") == [
        {"type": "text", "text": "NOTE"},
        {"type": "text", "text": "Look"},
        image,
    ]


def turns(*texts):
    """History entries: a user message and an answer per text, ids 1000, 2000, ..."""
    entries = []
    for index, text in enumerate(texts):
        entries.append(((index + 1) * 1000, {"role": "user", "content": text}))
        entries.append(
            (
                (index + 1) * 1000 + 500,
                {"role": "assistant", "content": f"Answer to {text}"},
            )
        )
    return entries


@with_fake_db
async def test_notes_stay_with_their_message(fake):
    snapshot = PromptMemory(MEMORY, MONDAY, None, MEMORY, MONDAY, since_ms=500)
    history = turns("Hi")
    # Nothing changed: no note, the entries as they are
    assert with_notes(history, snapshot, "c") is history and fake.notes == {}
    # Without the memory (no knowledge base), or right after the snapshot was taken: no note
    cat = MEMORY + "\n- Has a cat."
    assert with_notes(history, None, "c") is history
    taken = PromptMemory(cat, MONDAY, None, cat, MONDAY, taken_now=True)
    assert with_notes(history, taken, "c") is history and fake.notes == {}

    # The agent saved a line: a note at the start of the newest user message, stored with it
    changed = PromptMemory(
        MEMORY, MONDAY, "(since the snapshot)", cat, MONDAY, since_ms=500
    )
    history = turns("Hi", "And now?")[:-1]
    entries = with_notes(history, changed, "c")
    assert entries[0] == history[0] and entries[1] == history[1], (
        "older messages as they were"
    )
    assert entries[2][1]["content"].startswith(NOTE_START) and entries[2][1][
        "content"
    ].endswith("\n\nAnd now?")
    assert "Added:\n- Has a cat." in entries[2][1]["content"] and list(fake.notes) == [
        2000
    ], fake.notes
    assert history[2][1]["content"] == "And now?", "the entries given are unchanged"

    # The next turn: the note stays with that message, the new one gets none (nothing new since)
    later = with_notes(turns("Hi", "And now?", "Thanks")[:-1], changed, "c")
    assert (
        later[2] == entries[2]
        and later[4][1]["content"] == "Thanks"
        and list(fake.notes) == [2000]
    ), later

    # Another line, and a new day: the newest message's note tells only what changed since the last note
    chess = cat + "\n- Plays chess."
    newer = PromptMemory(
        MEMORY, MONDAY, "(since the snapshot)", chess, TUESDAY, since_ms=500
    )
    last = with_notes(turns("Hi", "And now?", "Thanks", "Bye")[:-1], newer, "c")
    note = last[6][1]["content"]
    assert (
        "Added:\n- Plays chess." in note
        and "Has a cat" not in note
        and "Today is now Tuesday" in note
    ), note
    assert last[2] == entries[2] and sorted(fake.notes) == [2000, 4000]

    # The token indicator only estimates: the note goes with the newest message but is not stored
    owl = chess + "\n- Likes owls."
    guessed = with_notes(
        turns("Hi", "And now?", "Thanks", "Bye", "Hm")[:-1],
        PromptMemory(MEMORY, MONDAY, "x", owl, TUESDAY, since_ms=500),
        "c",
        store=False,
    )
    assert "- Likes owls." in guessed[8][1]["content"] and 5000 not in fake.notes

    # A snapshot taken after the notes: the notes of messages before it don't count, the snapshot does
    retaken = PromptMemory(chess, TUESDAY, "x", owl, TUESDAY, since_ms=4500)
    fresh = with_notes(
        turns("Hi", "And now?", "Thanks", "Bye", "Hm")[:-1], retaken, "c"
    )
    note = fresh[8][1]["content"]
    assert (
        "Added:\n- Likes owls." in note
        and "Plays chess" not in note
        and "Today is" not in note
    ), note
    assert fresh[2] == entries[2], "old notes stay with their messages"


@with_fake_db
async def test_snapshot_kept_while_the_conversation_goes_on(fake):
    # The first answer: the memory as it is, no note
    first = prompt_memory("c", MEMORY, 0, False, today=MONDAY)
    assert (first.content, first.day, first.note) == (
        MEMORY,
        MONDAY,
        None,
    ) and fake.saves == 1
    fake.answered(minutes_ago=2)
    # Unchanged: the same snapshot, no note, nothing stored
    again = prompt_memory("c", MEMORY, 0, False, today=MONDAY)
    assert (again.content, again.day, again.note) == (
        MEMORY,
        MONDAY,
        None,
    ) and fake.saves == 1
    # The agent saved a line: the prompt keeps the snapshot, the note has the line
    changed = MEMORY + "\n- Has a cat."
    kept = prompt_memory("c", changed, 0, False, today=MONDAY)
    assert (
        kept.content == MEMORY
        and "Added:\n- Has a cat." in kept.note
        and fake.saves == 1
    ), kept
    # Past midnight: the prompt's day stays, the note tells the new one
    late = prompt_memory("c", changed, 0, False, today=TUESDAY)
    assert (
        late.day == MONDAY
        and "Today is now Tuesday" in late.note
        and "- Has a cat." in late.note
    ), late


@with_fake_db
async def test_snapshot_taken_anew(fake):
    prompt_memory("c", MEMORY, 0, False, today=MONDAY)
    changed = MEMORY + "\n- Has a cat."
    # No answer yet (e.g. only the token indicator asked): the next answer takes it anew
    assert (
        prompt_memory("c", changed, 0, False, today=MONDAY).note is None
        and fake.saves == 2
    )
    # After a pause longer than the cache lasts
    fake.answered(minutes_ago=memory_snapshot.MEMORY_SNAPSHOT_REFRESH_MINUTES + 1)
    newer = changed + "\n- Plays chess."
    fresh = prompt_memory("c", newer, 0, False, today=TUESDAY)
    assert (fresh.content, fresh.day, fresh.note) == (
        newer,
        TUESDAY,
        None,
    ) and fake.saves == 3, fresh
    # Another knowledge base (the agent changed) or family mode: anew, even right after an answer
    fake.answered(minutes_ago=1)
    assert (
        prompt_memory("c", "- Other vault.", 7, False, today=TUESDAY).content
        == "- Other vault."
    )
    assert (
        prompt_memory("c", "- Visible only.", 7, True, today=TUESDAY).content
        == "- Visible only."
    )
    assert fake.saves == 5
    # An empty memory is kept as empty
    assert prompt_memory("d", None, 0, False, today=TUESDAY).content == ""


TESTS = [
    test_change_note,
    test_noted,
    test_notes_stay_with_their_message,
    test_snapshot_kept_while_the_conversation_goes_on,
    test_snapshot_taken_anew,
]


async def main() -> int:
    failures = 0
    for test in TESTS:
        try:
            await test()
            print(f"PASS  {test.__name__}")
        except Exception:
            failures += 1
            print(f"FAIL  {test.__name__}")
            traceback.print_exc()
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
