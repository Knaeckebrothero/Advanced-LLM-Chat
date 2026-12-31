"""
What the models are asked for a story (docs/stories.md), and their answers read.

Every request is the same system prompt and the whole chat, then what is wanted. So the provider's
cache has the chat from the second request on, and every writer knows all of the story.
"""

import re
from dataclasses import dataclass, replace
from typing import Mapping, Optional

from backend.services.speech.script import NARRATOR, parse_script, without_tags
from backend.services.story.transcript import Place, Transcript, bounds

# How many turns of the scenes around it a writer reads, where they are written already
NEIGHBOR_TURNS = 4
# How many turns at the end and at the start of a scene can change when two scenes are joined
SEAM_TURNS = 6
# How a turn begins: "Name: "
_TURN = re.compile(r"^[^:\[\]\n]{1,60}:")
# How the user's character is called while nobody knows its name
PLAYER = "the player's character"

SYSTEM = """You turn a roleplay chat into an audio play. In the chat a player and a storyteller write a story together: the player writes what {player} says and does ("I"), the storyteller writes everybody else. Actions often stand between asterisks. Every paragraph has a number, [message.paragraph].

You work in steps, and each request says which one it wants: cutting the chat into scenes, writing notes for the writers, writing the script of one scene, or joining two scenes. Write in the language of the chat."""

_CUT_RULES = """- A new scene begins where the place changes, where time passes, or where the situation turns into another one. A walk to another room counts if what follows plays there.
- A scene can begin in the middle of a message. Sometimes a message jumps ahead or sums up what happens in between: that belongs to the start of the scene it leads to, or to the end of the one before.
- A scene is at least a small episode. One that would be longer than about 12 messages is cut where its mood or what they do turns.
- What isn't part of the story belongs to no scene: planning it, questions and wishes to the storyteller.
- Don't cut a chat that plays in one situation: it is one scene."""

_SCENE_LINE = (
    "first paragraph | last paragraph | title | place and time | goes on or new | what happens, in one short sentence\n"
    "The title has one to four words and gives nothing away. Place and time are short, such as "
    '"Market stall, Saturday morning" or "Her kitchen, minutes later".\n'
    'Write "goes on" if the scene goes straight on from the one before: the same people, and nothing is '
    "skipped in between, even if they walk into the next room. For a listener that is one scene. Write "
    '"new" if time has passed, or if it plays somewhere else and the way there isn\'t told. The first '
    'scene is "new".'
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
{around}
{task}

{rules}
{edges}
- Leave out what isn't part of the story, such as wishes to the storyteller.
- Nobody speaks before the listener knows who it is: a new voice is named right before it, or by whoever talks to it.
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

_JOIN = """Join scene {number} and scene {following}. They were written at the same time, by writers who didn't know each other's text. Now write {what}, so that the story goes on from one to the other as if one author had told it.

The notes for all writers:
{notes}

Scene {number}, {place}:
{before}

Scene {following}, {next_place}:
{after}

{meeting}
- Nothing is told twice: a place, a gesture, an image or a thought that both passages tell stays only where it works better.
- Put right what doesn't fit: the time, clothes, who is where, what they hold, the mood they are in.
- No summary, no outlook, and don't explain the transition.
- The rest of both scenes stays as it is, so what you write has to fit it as well. Nothing new happens, and nothing that matters gets lost.
- Change only what the transition needs. Good lines stay word for word{spoken}. What fits already stays as it is.
- Each passage stays about as long as it was, with the same names, and with tags as in the scripts.

Answer with the new {passages} and nothing else, one line per turn:
{answer}"""

# How a scene begins, by whether it goes straight on from the one before (story_scenes.goes_on)
_BEGINS = {
    True: "- It goes straight on from the scene before. For the listener both are one scene, so it has no introduction: don't say where or when it is, who is there, what they wear or what has just happened. Begin with the next thing somebody does or says.",
    False: "- Something was skipped since the scene before. Begin with where and when it is, in a sentence or two that lead over from there.",
    None: "- If it goes straight on from the scene before, it has no introduction: begin with the next thing somebody does or says. Only if time has passed or the place is another one, begin with where and when it is.",
}
_BEGINS_STORY = "- It is the first scene of the story: begin with where and when it is."
_ENDS = "- End on its last strong moment."
_ENDS_OPEN = "- The next scene goes straight on from its end, so don't round it off: no closing sentence, no outlook."

# The same where two scenes are joined
_MEET = {
    True: "- For the listener this is one scene: nothing is skipped, and [START] follows [END] without a pause. So [START] has no introduction. Take out what says where or when it is, who is there, what they look like or wear, and what has just happened, and begin with the next thing somebody does or says. [END] doesn't round anything off.",
    False: "- Something was skipped between them, and the listener hears a short pause. [START] says where and when it goes on, in a sentence or two, and may pick up something of [END] where that comes naturally, such as a sound, an object, a look or a word.",
    None: "- The listener hears [START] right after [END]. If the story goes straight on, [START] has no introduction: take out what says where or when it is, who is there and what has just happened, and begin with the next thing somebody does or says. Only if time has passed or the place is another one, say where and when it goes on, in a sentence or two.",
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
    goes_on: Optional[bool] = None  # Straight on from the scene before; None: not said

    def columns(self) -> dict:
        return {
            **({} if self.goes_on is None else {"goes_on": self.goes_on}),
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
            result.append(replace(scene, first=first))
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
        goes_on = None
        if len(parts) > 5 and re.fullmatch(r"\W*(goes on|new)\W*", parts[4].lower()):
            goes_on = "new" not in parts.pop(4).lower()
        first, last = transcript.find(parts[0]), transcript.find_end(parts[1])
        if first and last and first.place <= last.place:
            scenes.append(
                SceneCut(
                    first.place,
                    last.place,
                    _clean(parts[2], 80),
                    _clean(parts[3], 120),
                    " ".join(" ".join(parts[4:]).split())[:300],
                    goes_on,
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
    before: Optional[dict] = None,
    after: Optional[dict] = None,
) -> str:
    """
    What the writer of a scene is asked.

    Args:
        scene: The story_scenes row; with an instruction and a script it is written anew.
        cast: The characters who have a voice, with how they speak.
        before, after: The scenes around it. One with a script is there already, so this one has
            to fit it. One without is written at the same time, and joined with this one later.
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
    edges = [
        _BEGINS[scene["goes_on"]] if before else _BEGINS_STORY,
        _ENDS_OPEN if after and after["goes_on"] else _ENDS,
    ]
    around = []
    if before:
        around.append(f"The scene before: {before['place']}. {before['happens']}")
        if before["script"]:
            ending = "\n".join(turns(before["script"])[-NEIGHBOR_TURNS:])
            around.append(f"It ended with:\n{ending}")
    if after:
        around.append(f"The scene after it: {after['place']}. {after['happens']}")
        if after["script"]:
            beginning = "\n".join(turns(after["script"])[:NEIGHBOR_TURNS])
            around.append(f"It begins with:\n{beginning}")
    return _WRITE.format(
        number=number,
        count=count,
        first=first,
        last=last,
        place=scene["place"] or "somewhere",
        happens=scene["happens"],
        notes=notes.strip(),
        edges="\n".join(edges),
        around="\n" + "\n".join(around) + "\n" if around else "",
        task=task,
        rules=rules.format(player=player),
        cast=(
            f"\nThe cast{', and how they speak' if any(cast.values()) else ''}:\n{members}\n"
            "Use these names exactly as they are written.\n"
            if members
            else ""
        ),
    )


def turns(script: str) -> list[str]:
    """A script's turns as they are written: "Name: text", with the lines that go on with it."""
    result: list[str] = []
    for line in filter(str.strip, script.splitlines()):
        if _TURN.match(line) or not result:
            result.append(line.strip())
        else:
            result[-1] += "\n" + line.strip()
    return result


def start_of(script: str) -> tuple[list[str], list[str]]:
    """The turns at a scene's start that may be written anew to join it, and the others."""
    all_turns = turns(script)
    size = min(SEAM_TURNS, (len(all_turns) + 1) // 2)
    return all_turns[:size], all_turns[size:]


def end_of(script: str) -> tuple[list[str], list[str]]:
    """The turns before a scene's end, and those that may be written anew. Never those of start_of()."""
    all_turns = turns(script)
    size = min(SEAM_TURNS, len(all_turns) // 2)
    return all_turns[: len(all_turns) - size], all_turns[len(all_turns) - size :]


def join_request(
    *, before: dict, scene: dict, number: int, sides: str, notes: str, style: str
) -> str:
    """
    What is asked to join two scenes that were written without each other.

    Args:
        before, scene: The two story_scenes rows, with their scripts.
        number: The number of the first one.
        sides: What may change: "both", only the "end" of the first, or only the "start" of the second.
    """
    first, end = end_of(before["script"])
    start, rest = start_of(scene["script"])
    passages = [name for name in ("end", "start") if sides in ("both", name)]
    names = {
        "end": f"the end of scene {number}",
        "start": f"the start of scene {number + 1}",
    }
    fixed = [names[name] for name in names if name not in passages]
    return _JOIN.format(
        number=number,
        following=number + 1,
        what=" and ".join(names[name] for name in passages)
        + (f" anew ({fixed[0]} stays as it is)" if fixed else " together"),
        notes=notes.strip(),
        place=before["place"] or "somewhere",
        next_place=scene["place"] or "somewhere",
        before="\n".join([*first, "[END]", *end]),
        after="\n".join(["[START]", *start, "[REST]", *rest]),
        meeting=_MEET[scene["goes_on"]],
        spoken=(
            ", and what is spoken stays as it is, all of it"
            if style == "close"
            else ", above all what is said"
        ),
        passages=" and ".join(f"[{name.upper()}]" for name in passages),
        answer="\n".join(f"[{name.upper()}]\nName: [tag] text" for name in passages),
    )


def read_join(
    answer: str, asked: Mapping[str, list[str]]
) -> Optional[dict[str, list[str]]]:
    """
    The passages of an answer to join_request().

    :param asked: The passages that were asked for ("end", "start"), as they were.
    :return: The new turns of each; None if one is missing or has another size, as when a model refuses.
    """
    found: dict[str, list[str]] = {}
    lines: Optional[list[str]] = None
    for line in answer.replace("**", "").splitlines():
        mark = re.match(r"^\W*(END|START|REST)\W*$", line)
        if mark:
            lines = found.setdefault(mark[1].lower(), [])
        elif lines is not None and not line.strip().startswith("```"):
            lines.append(line)
    result = {}
    for name, old in asked.items():
        new = turns("\n".join(found.get(name, [])))
        size, was = (len(without_tags("\n".join(t))) for t in (new, old))
        if (
            not new
            or not _TURN.match(new[0])
            or not 0.2 * was <= size <= 2.5 * was + 200
        ):
            return None
        result[name] = new
    return result


def is_a_script(answer: str, source: str, cast: Mapping[str, Optional[str]]) -> bool:
    """
    Whether an answer is the scene. A model that refuses says so in a few sentences, which would
    be read aloud in its place: a script has turns, and isn't tiny next to its part of the chat.
    """
    lines = parse_script(answer, cast)
    said = sum(len(without_tags(line.text)) for line in lines)
    return any(map(_TURN.match, answer.splitlines())) and said >= min(
        0.12 * len(source), 600
    )


def speakers(script: str, cast: Mapping[str, Optional[str]]) -> list[str]:
    """Who speaks in a script, without the narrator."""
    names = dict.fromkeys(line.speaker for line in parse_script(script, cast))
    return [name for name in names if name.casefold() != NARRATOR.casefold()]
