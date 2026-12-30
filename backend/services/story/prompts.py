"""
What the models are asked for a story (docs/stories.md), and their answers read.

Every request is the same system prompt and the whole chat, then what is wanted. So the provider's
cache has the chat from the second request on, and every writer knows all of the story.
"""

import re
from dataclasses import dataclass
from typing import Mapping, Optional

from backend.services.speech.script import NARRATOR, parse_script, without_tags
from backend.services.story.transcript import Place, Transcript, bounds

# How the user's character is called while nobody knows its name
PLAYER = "the player's character"

SYSTEM = """You turn a roleplay chat into an audio play. In the chat a player and a storyteller write a story together: the player writes what {player} says and does ("I"), the storyteller writes everybody else. Actions often stand between asterisks. Every paragraph has a number, [message.paragraph].

You work in steps, and each request says which one it wants: cutting the chat into scenes, writing notes for the writers, or writing the script of one scene. Write in the language of the chat."""

_CUT_RULES = """- A new scene begins where the place changes, where time passes, or where the situation turns into another one. A walk to another room counts if what follows plays there.
- A scene can begin in the middle of a message. Sometimes a message jumps ahead or sums up what happens in between: that belongs to the start of the scene it leads to, or to the end of the one before.
- A scene is at least a small episode. One that would be longer than about 12 messages is cut where its mood or what they do turns.
- What isn't part of the story belongs to no scene: planning it, questions and wishes to the storyteller.
- Don't cut a chat that plays in one situation: it is one scene."""

_SCENE_LINE = (
    "first paragraph | last paragraph | title | place and time | what happens, in one short sentence\n"
    "The title has one to four words and gives nothing away. Place and time are short, such as "
    '"Market stall, Saturday morning" or "Her kitchen, minutes later".'
)

CUT = f"""Cut the chat into scenes.

{_CUT_RULES}

Answer with these two lines first:
Title: a title for the whole story, two to five words
Player: the name of the player's character, or - if the chat never says it
Then one line per scene, and nothing else:
{_SCENE_LINE}"""

EXTEND = f"""The chat was cut into scenes before, and has gone on since:
{{scenes}}

New are the paragraphs from [{{new}}] on. Cut them into scenes as well.

{_CUT_RULES}
- If the new paragraphs go on with the last scene, begin with a line for that scene, from its first paragraph to its new end. Else leave it out.

Answer with one line per new or longer scene, and nothing else:
{_SCENE_LINE}"""

_NOTES_RULES = """Every scene is written on its own by another writer. Write down what each of them has to know so that all scenes sound like one story by one author. Only what the chat says, no inventions. In at most 350 words, under these headings:

People: who they are to each other, looks, clothes and how these change, how each speaks.
What happened before: what the story refers to but never tells.
Threads: things that come back (objects, jokes, words, promises), each with the scene where it starts and where it returns.
Arc: what the whole story is about and where its turns are.
Tone: how the narrator sounds.

Plain text without Markdown."""

NOTES = f"""Write the notes for the writers. The chat was cut into these scenes:
{{scenes}}

{_NOTES_RULES}"""

NOTES_EXTEND = """The chat went on, and scenes were added. These are all of them now:
{scenes}

The notes for the writers were made before that:
{notes}

Add what the writers of the new scenes have to know, and what the others now have to prepare. Leave the rest as it is, word for word. Answer with the whole notes and nothing else, as plain text without Markdown."""

_WRITE = """Write scene {number} of {count}, paragraphs [{first}] to [{last}]: {place}. {happens}

The notes for all writers:
{notes}
{before}
{task}

{rules}
- Begin with where and when it is, leading over from the scene before. End on its last strong moment.
- Leave out what isn't part of the story, such as wishes to the storyteller.
- Begin a character's line with a tag that says how it is said, such as [teasing] or [nervous, too fast], and put a new one where the tone changes. A sound the scene names (a laugh, a sigh) becomes a tag. Tags are in English and only about the voice, never something silent like [grinning]. The Narrator reads without tags, except where the mood turns.
- How loud somebody speaks has to fit the place: in a street, a shop or a café they talk normally. The voice actors take [low], [quietly], [softly] and [close to his ear] as a whisper, so write those only where somebody really whispers. Else say it by the mood: [teasing], [amused], [warmly].
{cast}
Answer with the script and nothing else, one line per turn:
Name: [tag] text
Use the name Narrator for narration. For a character who isn't in the cast, write Name (female): or Name (male):. No Markdown, no comments."""

STYLES: dict[str, tuple[str, str]] = {
    "free": (
        "Adapt the scene for an audio play. The chat is your source, not your text: chat messages take turns, answer each other late and tell the same thing from two sides, and a story doesn't. Somebody hears it who has never seen the chat, and should never notice that it was one.",
        """- Tell the scene as one continuous event. Merge, move, shorten and reword freely, dialogue too. Two people can interrupt each other, answer at once, or say nothing.
- Dialogue: keep the lines that make the characters who they are, the best ones as they are. Drop what only repeats the other's words to answer them, and split long speeches with the other's reactions.
- Narration carries the scene: a proper paragraph where there is something to see or feel, nothing where the voice says enough. Third person, present tense, {player} like everybody else.
- Nothing that matters gets lost or added: what happens, what is decided, what is felt, and the threads from the notes.""",
    ),
    "close": (
        "Write it as an audio play that somebody hears who has never seen the chat, and stay close to the chat.",
        """- Messages overlap: one tells what is done, the next tells it again from the other side, or goes back to something that was said before it. Tell everything once, in the order in which it happens. Put a reaction next to what it reacts to.
- Gather small actions into proper narration, in flowing sentences in the third person and the present tense, between the lines where it helps the listener. Not a stage direction before every line. You may reorder, merge and reword the narration. Lose nothing that matters.
- Spoken words stay as they are, all of them, in their order. Correct slips of the pen, and merge lines of the same character that belong together. Invent no new ones.
- {player} is told like everybody else, never "I". What {player} thinks or feels is narrated.""",
    ),
}

_AGAIN = """
This scene was written before:
{script}

Write it anew with this change: {instruction}
Keep what the change doesn't touch.
"""


@dataclass(frozen=True)
class SceneCut:
    """A scene as a model or the builder named it."""

    first: Place
    last: Place
    title: str
    place: str
    happens: str

    def columns(self) -> dict:
        return {
            "first_message": self.first[0],
            "first_paragraph": self.first[1],
            "last_message": self.last[0],
            "last_paragraph": self.last[1],
            "title": self.title,
            "place": self.place,
            "happens": self.happens,
        }


@dataclass(frozen=True)
class Cut:
    title: str
    player: Optional[str]
    scenes: list[SceneCut]


def _clean(text: str, limit: int) -> str:
    return " ".join(text.replace("*", "").split()).strip('"“”„ .')[:limit]


def in_order(scenes: list[SceneCut], transcript: Transcript) -> list[SceneCut]:
    """The scenes in the chat's order; one that begins within the one before begins after it."""
    result: list[SceneCut] = []
    for scene in sorted(scenes, key=lambda s: (s.first, s.last)):
        first = scene.first
        if result and first <= result[-1].last:
            following = transcript.after(result[-1].last)
            if following is None or following.place > scene.last:
                continue  # All of it is in the scene before
            first = following.place
        if first <= scene.last:
            result.append(
                SceneCut(first, scene.last, scene.title, scene.place, scene.happens)
            )
    return result


def read_cut(answer: str, transcript: Transcript) -> Cut:
    """The scenes a model answered with; none if it said something else."""
    title, player, scenes = "", None, []
    for line in answer.splitlines():
        head = re.match(r"^[\s*#]*(title|player)[\s*]*:(.*)$", line, re.IGNORECASE)
        if head and "|" not in line:
            value = _clean(head[2], 80)
            if head[1].lower() == "title":
                title = title or value
            elif re.search(r"\w", value):
                player = value[:60]
            continue
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        if len(parts) < 5:
            continue
        first, last = transcript.find(parts[0]), transcript.find_end(parts[1])
        if first and last and first.place <= last.place:
            scenes.append(
                SceneCut(
                    first.place,
                    last.place,
                    _clean(parts[2], 80),
                    _clean(parts[3], 120),
                    " ".join(" ".join(parts[4:]).split())[:300],
                )
            )
    return Cut(title, player, in_order(scenes, transcript))


def scene_list(scenes: list[dict], transcript: Transcript) -> str:
    """The scenes (story_scenes rows) as the models read them."""
    lines = []
    for number, scene in enumerate(scenes, 1):
        first, last = refs(scene, transcript)
        lines.append(
            f"{number}. [{first}] to [{last}] {scene['title']} ({scene['place']}): {scene['happens']}"
        )
    return "\n".join(lines)


def refs(scene: dict, transcript: Transcript) -> tuple[str, str]:
    """A scene's first and last paragraph as the models know them, "4.1" and "6.3" ("-" if gone)."""
    inside = transcript.between(*bounds(scene))
    return (inside[0].ref, inside[-1].ref) if inside else ("-", "-")


def write_request(
    *,
    scene: dict,
    number: int,
    count: int,
    transcript: Transcript,
    style: str,
    notes: str,
    player: str,
    cast: Mapping[str, Optional[str]],
    before: Optional[str],
) -> str:
    """
    What the writer of a scene is asked.

    Args:
        scene: The story_scenes row; with an instruction and a script it is written anew.
        cast: The characters who have a voice, with how they speak.
        before: The script of the scene before, whose end this one leads over from.
    """
    task, rules = STYLES[style if style in STYLES else "free"]
    first, last = refs(scene, transcript)
    if scene.get("instruction") and scene.get("script"):
        task += "\n" + _AGAIN.format(
            script=scene["script"].strip(), instruction=scene["instruction"].strip()
        )
    elif scene.get("instruction"):
        task += f"\n\nFor this scene: {scene['instruction'].strip()}"
    members = "\n".join(
        f"- {name}: {manner}" if manner else f"- {name}"
        for name, manner in cast.items()
    )
    ending = "\n".join((before or "").strip().splitlines()[-4:])
    return _WRITE.format(
        number=number,
        count=count,
        first=first,
        last=last,
        place=scene["place"] or "somewhere",
        happens=scene["happens"],
        notes=notes.strip(),
        before=f"\nThe scene before ended with:\n{ending}\n" if ending else "",
        task=task,
        rules=rules.format(player=player),
        cast=(
            f"\nThe cast{', and how they speak' if any(cast.values()) else ''}:\n{members}\n"
            "Use these names exactly as they are written.\n"
            if members
            else ""
        ),
    )


def is_a_script(answer: str, source: str, cast: Mapping[str, Optional[str]]) -> bool:
    """
    Whether an answer is the scene. A model that refuses says so in a few sentences, which would
    be read aloud in its place: a script has turns, and isn't tiny next to its part of the chat.
    """
    lines = parse_script(answer, cast)
    turns = [
        line for line in answer.splitlines() if re.match(r"^[^:\[\]\n]{1,60}:", line)
    ]
    said = sum(len(without_tags(line.text)) for line in lines)
    return bool(turns) and said >= min(0.12 * len(source), 600)


def speakers(script: str, cast: Mapping[str, Optional[str]]) -> list[str]:
    """Who speaks in a script, without the narrator."""
    names = dict.fromkeys(line.speaker for line in parse_script(script, cast))
    return [name for name in names if name.casefold() != NARRATOR.casefold()]
