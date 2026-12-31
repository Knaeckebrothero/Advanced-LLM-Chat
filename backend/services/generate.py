"""
What Generate and Regenerate ask the model for (docs/generate.md) when there is no message of the
user to answer: the user's next message, written in their place, an answer after an answer, the
first message of an empty conversation, and a message written again with an instruction.

Each is a note in the user's place at the end of the history. All before it is what an answer in
the conversation is sent with (system prompt, tools, history), so the provider's cache has most of
it. A note is never stored as a message: only the text it led to is, with the user's instruction
(messages.instruction) for the chat to show.
"""

import re
from dataclasses import dataclass
from typing import List, Optional

from backend.services.conversation_history import CONTINUE_NOTE, needs_continue_note

# The user's next message. The model stays the assistant of its system prompt and writes as the user
# only for this one message: that kept all models tried in the user's voice (2026-12-31)
AS_USER_NOTE = (
    "[Write the user's next message in this conversation, instead of an answer of yours. Write it "
    "the way the user writes: their language, their tone, about their usual length, from what they "
    "know and want. It is only the message itself, as they would type it, without quotation marks "
    "or a comment.{tools}{wish}]"
)
AS_USER_FIRST_NOTE = (
    "[This conversation has no messages yet. Write the user's first message to you, instead of an "
    "answer of yours: something they could want from you, as somebody types it in a chat. It is only "
    "the message itself, without quotation marks or a comment.{tools}{wish}]"
)
NO_TOOLS = " Don't call any tools for it."
# The first message of an empty conversation, of the agent
OPENING_NOTE = (
    "[The user has not written anything yet. Write the first message of this conversation, which "
    "they will answer, without mentioning this note.{wish}]"
)
# An answer with an instruction: to the user's message, or after the model's own
ANSWER_NOTE = "[Answer the user's last message, without mentioning this note.{wish}]"
NEXT_ANSWER_NOTE = (
    "[No new message from the user. Write your next message, which follows your last one, without "
    "mentioning this note.{wish}]"
)
WISH = "\n\nWhat the message should say or do: {instruction}"
# In an empty conversation nothing else shows the language: Kimi K3 wrote German for an English
# instruction that named a German city
FIRST_WISH = (
    "\n\nWhat the message should say or do (write it in the language of this instruction, unless it "
    "asks for another): {instruction}"
)
# A message written again: the history ends with it, so the model sees what it changes
REWRITE_NOTE = (
    "[Write your last message again, changed as follows, in the same language unless that asks for "
    "another. The new text takes its place in the conversation, so write only that text, without "
    "mentioning this note or the change.\n\nWhat to change: {instruction}]"
)
REWRITE_USER_NOTE = (
    "[Write the user's last message again, changed as follows, in the same language unless that asks "
    "for another. The new text takes its place in the conversation, so write only that text, as the "
    "user would type it.{tools}\n\nWhat to change: {instruction}]"
)

# A whole message in a code block or in backticks (Gemma 4 did that once with one it wrote as the user).
# Not quotation marks: in a roleplay they can be the user's own, around what their character says
_IN_CODE = re.compile(r"```\w*\n(?P<block>[^`]+)```|`(?P<line>[^`]+)`")


@dataclass(frozen=True)
class Note:
    """A note in the user's place, and the title of the step that shows it with an answer."""

    text: str
    title: str

    @property
    def message(self) -> dict:
        """The note as the message that ends the history."""
        return {"role": "user", "content": self.text}


def request_note(
    history: List[dict],
    *,
    as_user: bool = False,
    rewrite: bool = False,
    instruction: Optional[str] = None,
    tools: bool = False,
) -> Optional[Note]:
    """
    The note to end the history with, None when the user's message is simply answered.

    :param history: The history to send; with rewrite it ends with the message to write again.
    :param as_user: The message is the user's.
    :param rewrite: Write the history's last message again (needs an instruction).
    :param instruction: What the message should say or do, or what to change about it.
    :param tools: The request has tools (a message of the user is written without them).
    """
    no_tools = NO_TOOLS if tools else ""
    wish = (
        (WISH if history else FIRST_WISH).format(instruction=instruction)
        if instruction
        else ""
    )
    if rewrite:
        template = REWRITE_USER_NOTE if as_user else REWRITE_NOTE
        return Note(
            template.format(instruction=instruction, tools=no_tools),
            "Asked to write it again",
        )
    if as_user:
        template = AS_USER_NOTE if history else AS_USER_FIRST_NOTE
        return Note(
            template.format(tools=no_tools, wish=wish), "Asked for your message"
        )
    if not history:
        return Note(OPENING_NOTE.format(wish=wish), "Asked to begin")
    if needs_continue_note(history):
        return Note(
            NEXT_ANSWER_NOTE.format(wish=wish) if wish else CONTINUE_NOTE,
            "Asked to go on",
        )
    if wish:
        return Note(ANSWER_NOTE.format(wish=wish), "Got your instruction")
    return None


def clean_user_text(text: str) -> str:
    """A message a model wrote in the user's place, out of the code block it put it into as a whole."""
    text = text.strip()
    found = _IN_CODE.fullmatch(text)
    return (found["block"] or found["line"]).strip() if found else text
