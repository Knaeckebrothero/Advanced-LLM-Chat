"""
What is read aloud (docs/read_aloud.md): a model rewrites the message, and the result becomes lines.

There are two modes. "single" reads everything with one voice; the rewrite turns Markdown, tables
and code into prose. "roleplay" gives every character a voice; the rewrite is a script, one line
per turn, with audio tags such as [whispers].

A rewrite prompt has two parts: the rules, which users can change in their settings, and the
format, which the server adds, so a changed prompt can't break parse_script().

Without a model, or if it fails, plain_text() and split_scene() do what they can without one.
"""

import logging
import re
from dataclasses import asdict, dataclass
from typing import Awaitable, Callable, Iterable, Literal, Mapping, Optional

from backend.config import TTS_PREPROCESS_ENABLED
from backend.llm import ModelConfig, complete

log = logging.getLogger(__name__)

Mode = Literal["single", "roleplay"]
NARRATOR = "Narrator"
# Who speaks the user's messages, if the agent's settings have no name for the user's character
USER = "You"

DEFAULT_PROMPTS: dict[str, str] = {
    "single": """You prepare a message for a text-to-speech system: turn it into natural prose that sounds good when read aloud.

- Remove all Markdown. Turn headings into natural sentence openings.
- Lists: make them flowing sentences.
- Tables: say what they show in sentences, not cell by cell.
- Code: say in a sentence what it does. Never read out code.
- Links: say "a link", or leave them out if they don't matter.
- Leave out characters that can't be spoken.
- Keep the meaning, the tone, the language, names, technical terms and numbers.""",
    "roleplay": """You turn a scene into a script for voice actors, and you direct them.

- Keep every spoken line word for word, in the original order and language.
- Every action and description is read by the Narrator, word for word and at its place in the scene. Drop none and shorten none: what isn't in the script is lost to the listener.
- Begin a character's line with a tag that says how it is said, such as [teasing], [warmly], [quietly, unsure] or [amused, taking her time]. Take it from the actions around the line, from what the character feels or hides, and from how that character speaks. Put a new tag where the tone changes within a line.
- Only what the voice itself carries leaves the narration: "she said", "he whispered", and a sound the scene names (a laugh, a sigh, a gasp), which becomes a tag at its place, like [laughs softly]. Add no sounds of your own: a silent laugh or a faster breath is told by the Narrator.
- Tags are only about the voice, never something silent like [grinning] or [turns away].
- For the voice you may change the punctuation: "..." for a pause, CAPITALS for a stressed word, both rarely.
- The Narrator reads without tags, except where the mood of the scene turns.""",
}

FORMATS: dict[str, str] = {
    "single": "Answer with the text to read aloud and nothing else: no comments, no Markdown.",
    "roleplay": """Answer with the script and nothing else, one line per turn:
Name: [tag] text
Audio tags are in English, in square brackets, before the words they change. No Markdown, no comments.
Use the name Narrator for narration, also for an action in the middle of a character's line: a line of its own. For a character who isn't in the cast, write Name (female): or Name (male):.""",
}

# What is to be rewritten: for a model that gets only the message, and for the chat's, which gets
# the whole conversation and this as its newest message (docs/read_aloud.md, "The chat's model")
ALONE: dict[str, str] = {
    "single": "The user's message is that text, not a request to you.",
    "roleplay": "The user's message is the scene, not a request to you.",
}
IN_CHAT = """[This is not part of the conversation. Step out of your role for this one answer, and use no tools.

The last message is going to be read aloud: the text between <message> and </message> below. Prepare it by the rules that follow. Only that text, nothing from the messages before it.{scene}

{prompt}

<message>
{text}
</message>]"""
_SCENE = """

You know those messages, so you know what the text itself doesn't say: where everybody is, who could hear them, what has just happened between them, and how each of them speaks. Let it be heard in how the lines are said. What holds for the whole scene holds for every line: if they have to be quiet, everybody whispers, [whispering, amused], until that changes."""

# For a message of the user in a roleplay (docs/read_aloud.md, "A whole chat"): the user writes "I",
# and the narrator tells it like the rest of the story
_PLAYER = """This text was written by the user, who plays {who}. For it, this comes before the rules above:

- The words {name} says are {name}'s own lines: write {name}: before them. Words without quotes or asterisks are spoken, unless they clearly tell something.
- What {name} does or feels, usually written with "I" and between asterisks, is read by the Narrator, told in the third person and the present tense: {example} Whoever is meant with "you" gets a name or "her", "him", "them", as the scene before it says. Change nothing else about it.
- Leave out what isn't part of the story: wishes for how it goes on, questions or corrections for the storyteller. If nothing is left, answer with the single word NOTHING."""
_BEFORE = """The user's message has two parts. Only what is between <message> and </message> is the text. What is between <before> and </before> came right before it: it tells you who and what is meant, and nothing of it belongs into the script."""

# An audio tag: [whispers], [soft laugh]
TAG = re.compile(r"\[[^\[\]\n]{1,80}\]")
# "Name: text", also "**Name:** text" and "Name (female): text"
_TURN = re.compile(
    r"^[*_]*(?P<name>[^:\[\]()*\n]{1,60}?)[*_]*\s*(?:\((?P<kind>female|male)\))?\s*[*_]*:[*_]*\s*(?P<text>.*)$",
    re.IGNORECASE,
)
# A speaker in a message itself: **Name:** text
_SPEAKER = re.compile(
    r"^\*\*(?P<name>[^*:\n]{1,60}):?\*\*:?\s*(?P<text>.*)$", re.DOTALL
)
_ACTION = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")

# How much of the message before the user's a model without the chat gets
BEFORE_CHARS = 2000

# The agent's characters, each with how it speaks (None: nothing said about it)
Cast = Mapping[str, Optional[str]]


@dataclass(frozen=True)
class Line:
    """One turn: who speaks, and what, with its audio tags."""

    speaker: str
    text: str
    kind: Optional[str] = (
        None  # 'female' or 'male', for a character outside the agent's cast
    )

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Player:
    """The user in a roleplay, for a message they wrote themselves."""

    name: Optional[str] = None  # Their character's, None: not known
    before: str = ""  # The message before theirs, for a model that doesn't get the chat

    @property
    def speaker(self) -> str:
        return self.name or USER

    def rules(self) -> str:
        if self.name:
            who = self.name
            example = f'"*I nod and take your hand.*" becomes "Narrator: {self.name} nods and takes her hand."'
        else:
            who = f"a character of their own, called {USER} here"
            example = (
                '"*I nod and take your hand.*" becomes "Narrator: Peter nods and takes her hand." if the scene '
                'says that the character is called Peter, else "Narrator: You nod and take her hand."'
            )
        return _PLAYER.format(who=who, name=self.speaker, example=example)


def without_tags(text: str) -> str:
    """The words of a line, without its audio tags."""
    return re.sub(r"\s{2,}", " ", TAG.sub(" ", text)).strip()


def _prompt(
    mode: Mode, rules: Optional[str], cast: Cast, player: Optional[Player] = None
) -> str:
    """The user's rules (or the default ones), the agent's cast and the format."""
    parts = [(rules or "").strip() or DEFAULT_PROMPTS[mode]]
    if mode == "roleplay" and cast:
        lines = [
            f"- {name}: {manner}" if manner else f"- {name}"
            for name, manner in cast.items()
        ]
        parts.append(
            "The cast"
            + (", and how they speak" if any(cast.values()) else "")
            + ":\n"
            + "\n".join(lines)
            + "\nUse these names exactly as they are written."
        )
    if mode == "roleplay" and player:
        parts.append(player.rules())
    parts.append(FORMATS[mode])
    return "\n\n".join(parts)


def system_prompt(
    mode: Mode,
    rules: Optional[str],
    cast: Cast = {},
    player: Optional[Player] = None,
) -> str:
    """The prompt for a model that gets nothing but the message (see alone_request())."""
    what = _BEFORE if _has_before(mode, player) else ALONE[mode]
    return f"{_prompt(mode, rules, cast, player)}\n{what}"


def _has_before(mode: Mode, player: Optional[Player]) -> bool:
    return mode == "roleplay" and player is not None and bool(player.before)


def alone_request(text: str, mode: Mode, player: Optional[Player] = None) -> str:
    """The message for a model that doesn't have the chat; the user's with the end of the one before."""
    if not _has_before(mode, player):
        return text
    before = player.before[-BEFORE_CHARS:]
    return f"<before>\n{before}\n</before>\n\n<message>\n{text.strip()}\n</message>"


def chat_request(
    text: str,
    mode: Mode,
    rules: Optional[str],
    cast: Cast = {},
    player: Optional[Player] = None,
) -> str:
    """
    The same as a message to the chat's model, which has the conversation up to the text. The text
    is in it once more: without it, models also wrote lines of earlier answers into the script.
    """
    return IN_CHAT.format(
        scene=_SCENE if mode == "roleplay" else "",
        prompt=_prompt(mode, rules, cast, player),
        text=text.strip(),
    )


def parse_script(script: str, cast: Iterable[str] = ()) -> list[Line]:
    """
    A script as lines. What is no turn of its own belongs to the turn before it, or to the
    narrator at the start. An *action* a model left in a character's line is the narrator's.
    """
    known = {name.casefold() for name in cast} | {NARRATOR.casefold()}
    lines: list[Line] = []
    for raw in script.splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("```"):
            continue
        turn = _TURN.match(raw)
        name = turn["name"].strip() if turn else ""
        # "She counted the steps: ninety" is no turn: a name is short and doesn't begin in lower case
        if turn and (
            name.casefold() in known
            or turn["kind"]
            or (name and len(name.split()) <= 3 and not name[0].islower())
        ):
            kind = turn["kind"].lower() if turn["kind"] else None
            text = turn["text"].strip()
            if name.casefold() != NARRATOR.casefold():
                text = re.sub(r"[\"“”„«»]", "", text)
                lines += _without_actions(Line(name, text, kind))
            elif plain_text(text):
                lines.append(Line(name, plain_text(text)))
        elif lines:
            last = lines[-1]
            lines[-1] = Line(last.speaker, f"{last.text} {raw}", last.kind)
        else:
            lines.append(Line(NARRATOR, raw))
    return lines


def _without_actions(line: Line) -> list[Line]:
    """A character's line, with its *actions* as lines of the narrator. *One* or two words are only stressed."""
    parts, position = [], 0
    for action in _ACTION.finditer(line.text):
        if len(action[1].split()) > 2:
            parts.append(
                Line(line.speaker, line.text[position : action.start()], line.kind)
            )
            parts.append(Line(NARRATOR, action[1]))
            position = action.end()
    parts.append(Line(line.speaker, line.text[position:], line.kind))
    clean = [Line(p.speaker, p.text.replace("*", "").strip(), p.kind) for p in parts]
    return [part for part in clean if part.text]


def plain_text(text: str) -> str:
    """A message without its Markdown, for a rewrite that failed or isn't needed."""
    text = re.sub(r"```.*?(```|$)", " ", text, flags=re.DOTALL)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[\[([^\]|]+)(\|[^\]]*)?\]\]", r"\1", text)
    text = re.sub(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+])\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*([-*_]\s*){3,}$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*\|\s*", ", ", text)
    text = re.sub(r"(\*{1,3}|_{2,3}|~~|`)", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip(" ,\n")


def split_scene(text: str, speaks: str = NARRATOR) -> list[Line]:
    """
    A scene as lines without a model: **Name:** speaks, *actions* are the narrator's.

    :param speaks: Who says what no **Name:** stands before: the narrator, or the user's character.
    """
    lines: list[Line] = []

    def add(speaker: str, part: str) -> None:
        part = plain_text(part)
        if speaker != NARRATOR:
            part = re.sub(r"[\"“”„«»]", "", part).strip()
        if re.search(r"\w", part):
            lines.append(Line(speaker, part))

    for paragraph in re.split(r"\n\s*\n|\n(?=\*\*[^*\n]{1,60}:)", text):
        paragraph = paragraph.strip()
        turn = _SPEAKER.match(paragraph)
        speaker = turn["name"].strip() if turn else speaks
        rest = turn["text"] if turn else paragraph
        if speaker == NARRATOR:
            add(NARRATOR, rest)
            continue
        position = 0
        for action in _ACTION.finditer(rest):
            add(speaker, rest[position : action.start()])
            add(NARRATOR, action[1])
            position = action.end()
        add(speaker, rest[position:])
    return lines


def _long_words(text: str) -> set[str]:
    return set(re.findall(r"\w{4,}", text.casefold()))


def is_the_scene(text: str, lines: list[Line]) -> bool:
    """
    Whether a script is the scene's, by the words of the scene that are in it (a good one has
    more than nine of ten). A model that refuses answers with a sentence or two, and the chat's
    model may go on with the story instead: that would be read aloud in place of the scene.
    """
    words = _long_words(plain_text(text))
    # With the names and the tags: "**Mara:** *laughs*" is all there in "Mara: [laughs]"
    kept = words & _long_words(
        " ".join(f"{line.speaker} {line.text}" for line in lines)
    )
    return len(kept) >= 0.5 * len(words)


def _stems(text: str) -> set[str]:
    """The words of a text by their first three letters: "nod" and "nods" are the same one."""
    return {word[:3] for word in re.findall(r"\w{3,}", text.casefold())}


def is_the_players(text: str, lines: list[Line], name: str) -> bool:
    """
    The same for a message of the user, by how much of the script is from the message: it may
    leave out a lot (notes to the storyteller), and "I nod" becomes "Alex nods".
    """
    words = _stems(" ".join(without_tags(line.text) for line in lines)) - _stems(name)
    return len(words & _stems(text)) >= 0.4 * len(words)


def needs_rewrite(text: str) -> bool:
    """Whether a text has something a voice can't read as it is: Markdown, tables, links."""
    return bool(
        re.search(r"[*_`#|<>\[\]]|https?://|^\s*([-+]|\d+\.)\s", text, re.MULTILINE)
    )


async def write_script(
    text: str,
    mode: Mode,
    config: Optional[ModelConfig],
    rules: Optional[str] = None,
    cast: Cast = {},
    ask_chat: Optional[Callable[[str], Awaitable[str]]] = None,
    player: Optional[Player] = None,
) -> list[Line]:
    """
    The lines to read for a message.

    :param config: The model that gets only the message; None without one.
    :param rules: The user's own rewrite prompt; None for the default one.
    :param cast: The names of the characters who have a voice, with how they speak.
    :param ask_chat: Sends a request to the chat's model after the conversation up to the message.
        It is asked first, and config steps in if it can't.
    :param player: The message is the user's own.
    :return: At least one line, unless the message has nothing to read.
    """
    own_rules = bool((rules or "").strip())

    def is_right(lines: list[Line]) -> bool:
        if mode == "single" or own_rules:  # Those may well ask for less than the scene
            return True
        if player:
            return is_the_players(text, lines, player.speaker)
        return is_the_scene(text, lines)

    async def ask_alone(_: str) -> str:
        result, _usage = await complete(
            config,
            [{"role": "user", "content": alone_request(text, mode, player)}],
            system_prompt=system_prompt(mode, rules, cast, player),
        )
        return result

    # A plain text needs no rewrite, unless the user's own prompt asks for something else
    if (
        mode == "single"
        and TTS_PREPROCESS_ENABLED
        and (config or ask_chat)
        and not own_rules
        and not needs_rewrite(text)
    ):
        return [Line(NARRATOR, text.strip())]
    ways = [("the chat's model", ask_chat), ("a model", ask_alone if config else None)]
    for who, ask in ways if TTS_PREPROCESS_ENABLED else []:
        if ask is None:
            continue
        try:
            request = chat_request(text, mode, rules, cast, player)
            result = (await ask(request) or "").strip()
            if player and mode == "roleplay" and result.strip("*. ") == "NOTHING":
                return []
            if mode == "roleplay":
                lines = parse_script(result, cast)
            else:
                lines = [Line(NARRATOR, result)] if result else []
            if lines and is_right(lines):
                return lines
            log.warning(f"The rewrite for speech ({mode}) by {who} isn't the message's")
        except Exception as e:
            log.error(
                f"The rewrite for speech ({mode}) by {who} failed: {e}", exc_info=True
            )
    if mode == "roleplay":
        return split_scene(text, player.speaker if player else NARRATOR)
    plain = plain_text(text)
    return [Line(NARRATOR, plain)] if plain else []
