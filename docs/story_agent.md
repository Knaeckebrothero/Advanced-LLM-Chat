# The story's agent: from start to finish

**Status: draft, 2026-12-30. Nothing of this is built.** What exists is in [stories.md](stories.md), "The builder".

## Problem

A chat is retold as an audio play on a page of its own, and an agent sits beside it. The owner wants that agent to work on the play from start to finish and help the user make something great of it: with everything it has in a chat (knowledge base, web search, skills, memory), and with tools for the play itself. It should visit scenes and parts of them, change them, and listen to the audio, then help to refine single moments. Not every model can listen, but some can.

Sound effects and music are a topic of their own, after this one. The tools here shouldn't stand in their way.

## What the agent has today

- An agent the user picks keeps its prompt, tools, skills, MCP servers and memory, and gets the builder's five tools and the builder's section of the prompt (`_answer_parts()`, `story_tools()`, `builder_prompt()`). So "the full package" is there, on `develop`.
- `story_read`, `story_write`, `story_edit`, `story_change`, `story_voice`, and the whole numbered chat in its prompt.

## What is missing

1. **It is deaf.** It writes tags and has voices made, and never knows how they sound. Nothing checks the audio either: a tag read aloud as a word, a missing line, a wrong voice, a long silence are only found by the user.
2. **It can't have a line spoken again.** The same text by the same voice is the same part (`KEPT` in `voices.py`), so a badly acted line can only be repeated by changing its text, and the user can't either.
3. **It can't touch the voices:** who speaks with which voice and how (`personas.speech`) is only in the agent's settings, and it can't look for a voice for a side character.
4. **It doesn't know where the user is:** which scene is open, what was just heard, which line is meant by "this one". It can't show the user a place either.
5. **No way back** but one step per scene (`earlier`), and none for the list of scenes and the notes. An agent that works on its own for minutes needs a safe way back.
6. **It only reacts.** Nothing says what a good play is, in which order to work on one, when to ask and when to go on.

## Measured (2026-12-30, one invented line of 5.6 s)

| Model | Audio input |
|---|---|
| GPT-6.3 Astra, Responses API | Yes, as `{"type": "input_audio", "audio_url": "data:audio/mpeg;base64,…"}`, also inside a tool's result (`function_call_output`). Exact words, and it heard that "[pause]" was read aloud as a word. 160 input tokens with the question |
| GPT-6.3 Astra, Chat Completions | No: only text and images |
| GPT-6 Astra, GPT-6.2 Sol | No: "Audio input is not supported by this model" |
| Gemma 4 26B-A4B (vLLM) | No: "does not have an audio tower" |
| `gpt-audio-1.5`, Chat Completions | Yes (`input_audio` with `data` and `format`), 55 audio tokens |

Whether a model hears the acting, or guesses it from the words, isn't known. When voices were picked, an audio model gave nearly the same points to all samples ([read_aloud.md](read_aloud.md), "Choosing voices").

## Proposal

- **`story_listen`:** a scene, or lines of it. A model with audio input gets the cut itself with the lines and when each begins. For any other model, one that can hear listens in its place and answers a question about it.
- **`supports_audio`** in the model catalog, and audio parts in requests and the history, built like the images.
- **A check without a model** after the voices are made: a transcript against the script, silences, loudness, speed per line. What stands out goes to the agent and the page.
- **Takes:** a part can be spoken again. The takes are kept, and the user or the agent picks one.
- **`story_cast`:** read and change who speaks with which voice and how, look for voices, make a short sample.
- **The page and the agent know of each other:** each message carries what the user sees and hears, and the agent can open a place of the story for the user.
- **A checkpoint** before every turn of the agent that changes something, with a way back to it.
- **A skill for directing a play** (the order of the work, what makes a scene good, tags that work), so that any agent can use it and the owner can change it.
- **It stays with the user:** proposals before what costs money or replaces much, everything else done at once and undoable.

## Open questions

- Can today's models judge acting well enough to act on it, and how is it asked so that the answer is worth something?
- What do existing tools for audio plays, podcasts and audiobooks let their agents do, and what do users like and hate about them?
- Few tools with many options or many small ones? How long may a tool take, and how does an agent work for ten minutes without losing the user?
- One agent that does everything, or helpers (one that listens, one that writes)?
- What does listening cost, for a line, a scene, a play of an hour? What happens to audio in later turns?
- What can the voice service do to repeat, steer and fix a single line?
- Who may hear the story? It is a private chat, and a listening model is another service that gets it.
