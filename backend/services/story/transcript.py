"""
The chat a story is from, as numbered paragraphs (docs/stories.md).

The models see "[12.3] text": paragraph 3 of the chat's 12th message. A scene can begin in the
middle of a message, so its bounds are paragraphs. Stored are the message's id and the paragraph's
number, since the messages' numbers move when one is deleted.
"""

import hashlib
import re
from dataclasses import dataclass
from functools import cached_property
from typing import Optional

from backend.database import db
from backend.services.speech.runs import message_text

# (message id, number of the paragraph): these compare in the order of the chat
Place = tuple[int, int]


@dataclass(frozen=True)
class Paragraph:
    place: Place
    ref: str  # "12.3"
    text: str


@dataclass(frozen=True)
class ChatMessage:
    id: int
    number: int  # Its place among the messages of the story's chat, from 1
    by_user: bool
    paragraphs: tuple[Paragraph, ...]


class Transcript:
    """A chat's messages without the system messages and those without text."""

    def __init__(self, rows: list[dict]):
        self.messages: list[ChatMessage] = []
        for number, row in enumerate(rows, 1):
            parts = [p.strip() for p in re.split(r"\n\s*\n", message_text(row))]
            paragraphs = tuple(
                Paragraph((row["id"], n), f"{number}.{n}", part)
                for n, part in enumerate(filter(None, parts), 1)
            )
            if paragraphs:
                self.messages.append(
                    ChatMessage(
                        row["id"], number, row["roleName"] == "user", paragraphs
                    )
                )

    @classmethod
    def load(cls, conversation_id: str) -> "Transcript":
        return cls(db.get_messages_from(conversation_id))

    @cached_property
    def paragraphs(self) -> list[Paragraph]:
        return [p for message in self.messages for p in message.paragraphs]

    @cached_property
    def _by_ref(self) -> dict[str, Paragraph]:
        return {p.ref: p for p in self.paragraphs}

    @property
    def last_id(self) -> int:
        return self.messages[-1].id if self.messages else 0

    def find(self, ref: str) -> Optional[Paragraph]:
        """A paragraph by its reference; "12" is the first one of message 12."""
        ref = ref.strip().strip("[]").strip()
        return self._by_ref.get(ref) or self._by_ref.get(f"{ref}.1")

    def find_end(self, ref: str) -> Optional[Paragraph]:
        """As find(), but "12" is the last paragraph of message 12."""
        ref = ref.strip().strip("[]").strip()
        if "." in ref:
            return self._by_ref.get(ref)
        ends = [p for p in self.paragraphs if p.ref.split(".")[0] == ref]
        return ends[-1] if ends else None

    def after(self, place: Place) -> Optional[Paragraph]:
        return next((p for p in self.paragraphs if p.place > place), None)

    def between(self, first: Place, last: Place) -> list[Paragraph]:
        return [p for p in self.paragraphs if first <= p.place <= last]

    def text(self, player: str) -> str:
        """The whole chat for a model; player: how the user's character is called there."""
        lines = []
        for message in self.messages:
            who = (
                f"the player, who plays {player}"
                if message.by_user
                else "the storyteller"
            )
            lines.append(f"\n--- Message {message.number}, by {who}")
            lines += [f"[{p.ref}] {p.text}" for p in message.paragraphs]
        return "\n".join(lines).strip()

    def fingerprint(self, first: Place, last: Place) -> str:
        """Changes when the text between two places does."""
        text = "\n\n".join(p.text for p in self.between(first, last))
        return hashlib.sha256(text.encode()).hexdigest()[:16]


def bounds(scene: dict) -> tuple[Place, Place]:
    """Where a scene (a story_scenes row) begins and ends."""
    return (
        (scene["first_message"], scene["first_paragraph"]),
        (scene["last_message"], scene["last_paragraph"]),
    )
