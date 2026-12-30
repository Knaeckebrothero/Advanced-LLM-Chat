"""
What the builder may spend on voices without asking (docs/stories.md, "What the builder may spend").

A job of its tool story_voice is done at once while it stays within
config.STORY_CREDITS_WITHOUT_ASKING. A larger one becomes a proposal: the story keeps it, the
builder's chat shows it as a card, and nothing is sent before the user says yes there. That yes gives
the builder its amount again. What the user has made with the page's buttons doesn't count.

A proposal as stored (stories.proposal):
    id: counts up
    scenes: the ids of the scenes whose missing voices it is about
    lines: [{"scene": id, "line": number from 0, "text", "whole"}], to be spoken again
    state: 'open', or 'yes' or 'no' until the builder is told (versions.with_notes())
"""

from dataclasses import dataclass, field
from typing import Optional

from backend import config
from backend.database import db
from backend.services.speech.providers import Provider
from backend.services.speech.script import parse_script
from backend.services.story import runs, voices

# A service that doesn't count in credits is measured by the length of the text, as ElevenLabs would
USUAL_CREDITS = 0.40
FREE = ("local",)


class ProposalGone(Exception):
    """It was answered already, there is another one, or all of what it is about was changed."""


@dataclass
class Job:
    """Voices to be made: what is missing in these scenes, or lines once more."""

    scenes: list[int] = field(default_factory=list)  # Their ids
    lines: list[dict] = field(default_factory=list)  # As a proposal's


@dataclass
class Begun:
    # The scenes whose voices weren't being made already, for runs.unwant_voices()
    scenes: list[int] = field(default_factory=list)
    lines: list[dict] = field(default_factory=list)  # Those that are spoken again
    takes: list[str] = field(default_factory=list)  # What plays of each until then
    failed: list[tuple[dict, str]] = field(default_factory=list)  # The others, and why


def characters(rows: list[dict], job: Job) -> int:
    """
    How much text a job sends to the voice service.

    :param rows: The story's scenes.
    """
    scenes = {scene["id"]: scene for scene in rows}
    total = runs.missing_characters(
        [scenes[scene_id] for scene_id in job.scenes if scene_id in scenes]
    )
    whole = {}  # Two lines of one part that is spoken as a whole are one part
    for line in job.lines:
        part = part_of(scenes.get(line["scene"]), line["line"])
        if part and part["status"] == "ready" and not part.get("again"):
            if line["whole"]:
                whole[line["scene"], part["first"]] = part["characters"]
            else:
                total += len(line["text"])
    return total + sum(whole.values())


def part_of(scene: Optional[dict], line: int) -> Optional[dict]:
    parts = (scene or {}).get("parts") or []
    return next((p for p in parts if p["first"] <= line <= p["last"]), None)


def credits(provider: Provider, amount: int) -> int:
    """About what so many characters cost."""
    if provider.id in FREE:
        return 0
    return round(amount * (provider.credits_per_char or USUAL_CREDITS))


def left(conversation_id: str) -> int:
    """What the builder may still spend without asking."""
    spent = db.get_story(conversation_id)["agent_spent"] or 0
    return max(0, config.STORY_CREDITS_WITHOUT_ASKING - spent)


def reserve(conversation_id: str, cost: int) -> bool:
    """Take this from what the builder may spend; False, and nothing taken, if it is more."""
    if cost > left(conversation_id):
        return False
    if cost:
        spent = db.get_story(conversation_id)["agent_spent"] or 0
        db.update_story(conversation_id, agent_spent=spent + cost)
    return True


def give_back(conversation_id: str, cost: int) -> None:
    """What was reserved and not spent."""
    story = db.get_story(conversation_id)
    if story and cost > 0:
        spent = max(0, (story["agent_spent"] or 0) - cost)
        db.update_story(conversation_id, agent_spent=spent)


def propose(conversation_id: str, job: Job) -> None:
    """Ask the user, in place of what was asked before."""
    before = db.get_story(conversation_id)["proposal"] or {}
    db.update_story(
        conversation_id,
        proposal={
            "id": before.get("id", 0) + 1,
            "scenes": job.scenes,
            "lines": job.lines,
            "state": "open",
        },
    )


def _still_there(conversation_id: str, line: dict) -> bool:
    """Whether a line still says what it did when it was asked for."""
    scene = runs.scene_of(conversation_id, line["scene"])
    said = parse_script(
        (scene or {}).get("script") or "", voices.members(conversation_id)
    )
    return line["line"] < len(said) and said[line["line"]].text == line["text"]


def shown(
    story: dict, rows: list[dict], provider: Optional[Provider]
) -> Optional[dict]:
    """An open proposal for the app, with what it takes now; None once there is nothing to it."""
    proposal = story["proposal"] or {}
    if proposal.get("state") != "open" or provider is None:
        return None
    # Without the lines that say something else by now
    lines = [
        line
        for line in proposal["lines"]
        if _still_there(story["conversation_id"], line)
    ]
    amount = characters(rows, Job(proposal["scenes"], lines))
    if not amount:  # Made on the page meanwhile, or gone
        return None
    numbers = {scene["id"]: number for number, scene in enumerate(rows, 1)}
    return {
        "id": proposal["id"],
        "scenes": [numbers[i] for i in proposal["scenes"] if i in numbers],
        "lines": [
            {
                "scene": numbers[line["scene"]],
                "line": line["line"],
                "text": line["text"],
            }
            for line in lines
        ],
        "seconds": voices.seconds_of(amount),
        "credits": credits(provider, amount) if provider.credits_per_char else None,
    }


async def answer(conversation_id: str, number: int, yes: bool, user: dict) -> None:
    """
    What the user says to a proposal. With a yes its voices are made, but for lines that say
    something else by now.

    :raises ProposalGone:
    """
    proposal = db.get_story(conversation_id)["proposal"] or {}
    if proposal.get("id") != number or proposal["state"] != "open":
        raise ProposalGone(number)
    db.update_story(
        conversation_id, proposal={**proposal, "state": "yes" if yes else "no"}
    )
    if not yes:
        return
    begun = await begin(
        conversation_id, Job(proposal["scenes"], proposal["lines"]), user
    )
    if not proposal["scenes"] and not begun.lines and begun.failed:
        db.update_story(conversation_id, proposal=None)
        raise ProposalGone(number)
    db.update_story(conversation_id, agent_spent=0)


async def begin(
    conversation_id: str, job: Job, user: dict, begun: Optional[Begun] = None
) -> Begun:
    """
    Start a job; what can't be done of it is left out.

    :param begun: Filled as it goes, for who may be cancelled in the middle of it.
    """
    begun = begun or Begun()
    if job.scenes:
        begun.scenes = runs.want_voices(conversation_id, job.scenes)
    for line in job.lines:
        part = part_of(runs.scene_of(conversation_id, line["scene"]), line["line"])
        if part and part.get("again"):
            continue  # With another line of it, or it was on its way already
        try:
            if not _still_there(conversation_id, line):
                raise runs.Stopped("changed")
            part = await runs.speak_again(
                conversation_id, line["scene"], line["line"], line["whole"]
            )
            begun.lines.append(line)
            begun.takes.append(part["key"])
        except runs.Stopped as e:
            begun.failed.append((line, e.code))
    if job.scenes or len(begun.failed) < len(job.lines):
        runs.start(conversation_id, user)
    return begun
