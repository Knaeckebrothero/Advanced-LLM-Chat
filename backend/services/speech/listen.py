"""
A whole chat read aloud (docs/read_aloud.md, "A whole chat").

Every message is a section with a speech of its own, the same one a tap on "read aloud" makes. So
what was made before is used again, and an edited message only needs its own section made again.
The app puts the sections one after the other and plays them as one file.

listen() makes what is missing, from a message on, as a task of its own: the app can be closed. It
is not stored: after a restart of the server the sections that are ready are still there, and
another tap makes the rest.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

from backend.database import db
from backend.services import answer_runs
from backend.services.speech import providers, runs
from backend.services.speech.providers import SpeechError

log = logging.getLogger(__name__)

# How many sections are made at once: the next is there before the one before it is over
AT_ONCE = 2
# What a section that wasn't made may be tried again in one run
TRIES = 2
# Sections without speech that are left out, and never tried again: the text decides it
LEFT_OUT = ("refused", "empty", "too_long")
# Every other section would fail as well
HOPELESS = ("key", "quota", "voice", "unavailable")
# After so many refused (or otherwise failed) sections it stops: a service can count refusals
# against the account. Another tap goes on after them
MAX_FAILED = 3
# Characters of a message that take a second to read
CHARS_PER_SECOND = 16

# Gives what asks the chat's model about a message (runs.plan())
AskAbout = Callable[[dict], Callable[[str], Awaitable[str]]]


@dataclass(eq=False)
class ListenRun:
    """The making of a chat's sections."""

    conversation_id: str
    first: int  # The message it begins with
    user: dict
    ask_about: AskAbout
    task: Optional[asyncio.Task] = None
    error: Optional[str] = None  # Why it stopped before the end: SpeechError.code
    tries: dict[int, int] = field(default_factory=dict)
    failed: dict[str, int] = field(default_factory=dict)
    making: set[int] = field(default_factory=set)

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


# The newest run of each conversation; one that ended is kept for its error
_runs: dict[str, ListenRun] = {}


def _sections(conversation_id: str, first: int) -> list[dict]:
    """The messages that are read, each with the state of its speech (None without one)."""
    states = {s["messageId"]: s for s in runs.conversation_states(conversation_id)}
    return [
        {
            "message": message,
            "text": runs.message_text(message),
            "state": states.get(message["id"]),
        }
        for message in db.get_messages_from(conversation_id, first)
        if runs.message_text(message)
    ]


def _is_missing(section: dict) -> bool:
    """Whether a section still has to be made; one that is being made counts as well."""
    state = section["state"]
    return (
        state is None
        or state["status"] in runs.RUNNING
        or (state["status"] == "failed" and state["error"] not in LEFT_OUT)
    )


def state(conversation_id: str, first: int = 0) -> dict:
    """The sections from a message on and how far they are, with what the missing ones take."""
    run = _runs.get(conversation_id)
    sections = _sections(conversation_id, first)
    missing = [section for section in sections if _is_missing(section)]
    characters = sum(len(section["text"]) for section in missing)
    return {
        "making": bool(run and run.running),
        "error": run.error if run and not run.running else None,
        "sections": [
            {
                "messageId": section["message"]["id"],
                "byUser": section["message"]["roleName"] == "user",
                "status": (section["state"] or {}).get("status") or "none",
                "leftOut": bool(section["state"])
                and not _is_missing(section)
                # Ready is the only other one that isn't missing
                and section["state"]["status"] == "failed",
                "error": (section["state"] or {}).get("error"),
                "duration": (section["state"] or {}).get("duration"),
                "madeAt": (section["state"] or {}).get("madeAt") or 0,
            }
            for section in sections
        ],
        "missing": {
            "messages": len(missing),
            "seconds": round(characters / CHARS_PER_SECOND),
            "credits": _credits(conversation_id, characters),
        },
    }


def _provider(conversation_id: str) -> Optional[providers.Provider]:
    settings = runs.speech_settings(conversation_id)
    chosen = providers.choose(settings.get("provider"), settings.get("voice"))
    return chosen[0] if chosen else None


def _credits(conversation_id: str, characters: int) -> Optional[int]:
    """About what the service takes for it, if it counts in credits."""
    provider = _provider(conversation_id)
    if provider is None or provider.credits_per_char is None:
        return None
    return round(characters * provider.credits_per_char)


async def credits_left(conversation_id: str) -> Optional[int]:
    provider = _provider(conversation_id)
    return await provider.credits_left() if provider else None


def start(conversation_id: str, first: int, user: dict, ask_about: AskAbout) -> None:
    """
    Make the missing sections from a message on. A run that is going on is replaced, which goes
    on with the sections it was making.

    :raises SpeechError: 'unavailable' without a provider.
    """
    if _provider(conversation_id) is None:
        raise SpeechError("unavailable")
    run = ListenRun(conversation_id, first, user, ask_about)
    _runs[conversation_id] = run
    run.task = asyncio.create_task(_make(run), name=f"listen-{conversation_id}")


def stop(conversation_id: str) -> None:
    """Make no more sections; the ready ones stay."""
    run = _runs.pop(conversation_id, None)
    for message_id in run.making if run else ():
        runs.forget(conversation_id, message_id)


async def _make(run: ListenRun) -> None:
    try:
        await asyncio.gather(*(_work(run) for _ in range(AT_ONCE)))
    except Exception as e:
        log.error(f"Listening to {run.conversation_id} failed: {e}", exc_info=True)
        run.error = "failed"


async def _work(run: ListenRun) -> None:
    """Make one section after the other, always the first one that is missing."""
    while (
        _runs.get(run.conversation_id) is run
        and run.error is None
        and not answer_runs.server_closing()
    ):
        # Looked up every time: messages can be edited, deleted or added meanwhile
        message = next(
            (
                section["message"]
                for section in _sections(run.conversation_id, run.first)
                if _is_missing(section)
                and section["message"]["id"] not in run.making
                and run.tries.get(section["message"]["id"], 0) < TRIES
            ),
            None,
        )
        if message is None:
            return
        run.tries[message["id"]] = run.tries.get(message["id"], 0) + 1
        run.making.add(message["id"])
        try:
            error = await _make_section(run, message)
        finally:
            run.making.discard(message["id"])
        if error in HOPELESS:
            run.error = error
        elif error is not None and error not in ("empty", "too_long"):
            run.failed[error] = run.failed.get(error, 0) + 1
            if run.failed[error] >= MAX_FAILED:
                run.error = error


async def _make_section(run: ListenRun, message: dict) -> Optional[str]:
    """The speech of one message; why there is none, if there is none."""
    message_id = message["id"]
    message = db.get_message_by_id(message_id, run.conversation_id)
    if message is None:  # Deleted since
        return None
    try:
        planned = runs.plan(
            message, run.conversation_id, run.user, False, run.ask_about(message)
        )
        if isinstance(planned, runs.SpeechPlan):
            runs.start(planned, for_chat=True)
    except SpeechError as e:
        if e.code in LEFT_OUT:  # Kept, so that the app knows it isn't on its way
            runs.leave_out(run.conversation_id, message_id, e.code)
        return e.code
    await runs.wait_for(message_id)
    made = runs.state(message_id)  # None: edited or deleted meanwhile
    return made["error"] if made and made["status"] == "failed" else None
