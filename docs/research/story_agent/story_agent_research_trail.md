# The story's agent: trail report 1 (Q4)

- **Question:** What was decided, rejected, planned or measured before in this project that touches an agent working on a story: its tools, listening to audio, voices, asking before costs, undo, helpers (agents that start other agents), and tools' long runtimes?
- **Lens:** Trail (the project's own notes and history)
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 254312e (`develop`)
- **Searched:** in `docs/`: `story_agent.md`, `stories.md`, `read_aloud.md`, `side_chats.md`, `skills.md`, `mcp.md`, `memory_checkup.md`, `background_answers.md` whole; the parts that touch the question of `generalization_refactor.md`, `files.md`, `knowledge_base.md`, `past_chats.md`, `answer_versions.md`, `model_catalog_api.md`, `model_provider_strategy.md`, `attachment_rework.md`, `compact_chat.md`; `docs/research/`, `reports/` and `research_notes/` by search only. History: `git log --all` by message, `git log --all -S` on `story_tools`, `input_audio`, `audio_url`, `gpt-audio`, `gpt-4o-audio`, `supports_audio`, `previous_request_ids`, `whisper`, `transcribe`, `listen.py`, `subagent`, `AGENT_MAX_STEPS`, `ANSWER_SHUTDOWN_WAIT`, `sound effect`, `music`. Commits 4782eb6, a57a01a, 29dd5f6, 86454aa, 90ff6b0, fa65fdd: messages, file lists and their changes to the docs; their code as it is today, not each diff line by line. Code: `story_tools.py`, `story/runs.py`, `story/voices.py`, `story/prompts.py`, `speech/providers.py`, `speech/script.py`, `agent_loop.py`, `answer_runs.py`, `audio_handler.py`, parts of `api/messages.py`. No web search: the question is about the project.

## Answer

Much of the frame is already decided. The story stops before the voices because they cost money. The user and the agent change the same story. The builder is silent until the user speaks. A refused text is not sent again. Agents, their voices and their skills are edited by admins only. Agents name no model. Images already have the design that audio could copy: references in the tool record, captions, and a helper model for models that can't see. **No earlier attempt to send audio to a chat model was found.** The only trace of an audio model is one sentence about rating voice samples, without the model, the scale or the question. Also not found: a decision about agents that start other agents, and a privacy note about the voice service. Several plans were never built and fit: asking before a tool runs, a running tool with its time, the tool record of a stopped answer, and proposals that the user answers in words. An agent that works for ten minutes meets three limits first: 10 model calls per answer (the last without tools), a server stop that ends it after 100 s, and the loss of its whole tool record when it is stopped. [V], the limits partly [T]

## Evidence

### Decisions

"Owner" means that the notes say so. "Builder" means that the notes say it was decided while building, or don't name the owner. The last column is my reading [I], not a decision.

| # | Decision | By | Label | Source | Means for this design |
|---|---|---|---|---|---|
| D1 | It stops before the voices, since they cost credits. The start dialog can turn that off | Owner | [V] | `docs/stories.md`, "Decided with the owner" | A take is a voice request too, so it needs the user's wish |
| D2 | The builder makes voices only when the user asks. One exception: after it reworded refused lines, it has that scene spoken again | Builder | [V] | `backend/services/tools/story_tools.py::BUILDER` | The rule already has an exception. A new one (takes) has to be written there |
| D3 | The user and an agent change the same story, by buttons or by telling the builder | Owner | [V] | `docs/stories.md`, "Decided with the owner" | What a new tool does should also be on the page |
| D4 | The builder is a side chat like any other and says nothing before the user does. "No greeting and no suggestions" | Owner | [V] | `docs/stories.md`; `docs/generalization_refactor.md`, item 26; 90ff6b0 | Findings of an automatic check belong on the page. The agent gets them when it is asked, it doesn't open with them |
| D5 | The first builder had an opening text made in the browser without a model. It was removed | Owner's use | [V] | a57a01a and 90ff6b0, `docs/stories.md` | Don't bring it back |
| D6 | Reading a chat message by message was built (4782eb6) and replaced the same day: "wasn't what the owner meant" | Owner | [V] | `docs/generalization_refactor.md`, item 26; a57a01a | The chat is the source, not the text |
| D7 | All scenes are written at once, then joined. One after the other was rejected as slow and worse | Owner | [V] | `docs/stories.md`; 29dd5f6 | A change to a scene can touch its neighbours' edges |
| D8 | An introduction and a pause only where something was skipped | Owner's use | [V] | `docs/stories.md`; 86454aa | A check for long silences must know the 1.5 s pause after a scene |
| D9 | How loud somebody speaks has to fit the place. The one complaint about the first sample was a whisper at a market | Owner | [V] | `docs/stories.md`; `backend/services/story/prompts.py::_WRITE` | The one acting fault on record: a useful test for a listening model |
| D10 | Listening is the last step of the page, not a player over it | Owner | [V] | `docs/stories.md`; fa65fdd | "Open a place for the user" has two targets: the scenes and `?view=listen` |
| D11 | A refused part is never sent a second time unchanged. After three refusals in one run it stops | A non-negotiable of this task; the notes don't say who decided it. The number three comes from the replaced version, where it was "a default, the owner wasn't sure" | [V] [T] | `docs/stories.md`, "Voices"; 4782eb6, item 26; `backend/services/tests/story_test.py::test_voices_refuse` | "Speak it again" is for ready parts only |
| D12 | Quality before speed: the rewrite keeps its thinking, no streaming | Owner | [V] | `docs/generalization_refactor.md`, item 24 | A slow, careful listen is fine |
| D13 | Voices are set per agent. Rewrite rules are per user, "none per agent" | Owner | [V] | item 24; `docs/read_aloud.md`, "Database" | A cast per story would be a new place for it |
| D14 | A fixed selection of voices for characters outside the cast, and removing unused audition voices: put off | Owner | [V] | item 24, "Open, put off by the owner" | A tool that looks for side voices touches this. Ask first |
| D15 | Single admin. Models and agents are edited by admins only | Owner | [V] | `docs/generalization_refactor.md`, "Decisions made by the user"; `backend/api/catalog.py::admin_update_persona` | A tool that writes `personas.speech` needs an admin, or the story needs its own cast |
| D16 | Agents don't include a model | Owner | [V] | same section | Who listens is a setting (as the auxiliary, memory and speech models are), not part of an agent |
| D17 | Skills: only admins write and attach them, loaded on demand, only an agent's own, no "always in the prompt". What must always hold goes into the prompt | Owner | [V] | `docs/skills.md`, "Decisions" | See "Conflicts", C1 |
| D18 | One capable tool instead of overlapping ones: one search with regular expressions (owner); no tool that shows a file, since the text does it; `files` as a parameter of the write tools, not a new tool (builder) | Mixed | [V] | items 12 and 14; `docs/files.md`, "Showing a file" | Takes, cast and samples should be options where they fit |
| D19 | Only Stop stops an answer. No notification when it is done | Owner | [V] | `docs/background_answers.md`; item 18 | Ten minutes without the app are fine. The user finds the result when they come back |
| D20 | One answer per conversation (409) | Builder | [V] [T] | `docs/background_answers.md`; `backend/services/tests/background_answers_test.py::test_one_answer_per_conversation` | A helper can't be a second answer in the builder's chat |
| D21 | Every image goes with every request, as a reference to its file. The limit is per model, the oldest go first, each leaves a note | Owner | [V] [T] | `docs/files.md`, "Images in the history"; `backend/llm/tests/test_images.py` | The pattern for audio in later turns, if it is kept at all |
| D22 | A text-only model gets a helper's description, or its answer to `query` | Not stated | [V] | `docs/files.md`, "The agent's tools"; `backend/services/vision_helper.py` | "One that can hear listens in its place" is the same pattern |
| D23 | A model gets a caption before each image and is told that "I can't make it out" is an answer. Pushing for detail makes models invent it | Asked for by the owner | [V] | `docs/files.md`, "What the model is told about images" | The same wording fits a listener |
| D24 | A note about changed state goes with the user's message and stays with it. The moving note cost Claude its thinking and most of the cache | With item 22 (owner) | [V] | `docs/knowledge_base.md`, "A snapshot per conversation"; item 22 | "What the user sees and hears" should be such a kept note, not a part of the system prompt |
| D25 | Every write to a note is a revision with author, reason and conversation. The page's edit names the version it started from. Agents can only archive | Not stated | [V] | `docs/knowledge_base.md`, "History", "Version" | A ready model for checkpoints and for "who changed this" |
| D26 | Versions of an answer: arrows, the one shown is the one that counts, no branches | Owner | [V] | `docs/answer_versions.md`; item 15 | A ready model for takes |
| D27 | Spending through an MCP server is asked in a step. The user can accept automatically for this chat or always, and each spend still shows | Not stated | [V] | `docs/mcp.md`, "Questions from servers" | A ready form for asking before credits are spent |
| D28 | The builder's chat stays out of memory review, consolidation and past chats. An agent saves nothing of the story unless asked | With 90ff6b0 | [V] [T] | `docs/stories.md`, "The builder"; `backend/services/tests/story_test.py::test_builder` | Its notes about the play need a place in the story |
| D29 | "Usability first, privacy preferred"; "Privacy is shown, not enforced" | Owner | [V] | `docs/model_provider_strategy.md`, "Principles" | A listening model is allowed, but the user must see who gets the audio |

### Conflicts between the note's proposal and what is decided

| # | Conflict | Label | Source |
|---|---|---|---|
| C1 | "A skill for directing a play … so that any agent can use it": a skill reaches only agents an admin attached it to. The default builder (no agent picked) has the five story tools and no `use_skill`. Loading is unreliable: one published test never loaded the skill in 56% of cases, and Gemma 4 loaded one in 1 of 2 runs after the prompt was made stricter. An installation that has a skill doesn't get a new version by itself | [V] | `docs/skills.md`, "Why", "Decisions", "Testing", "Starter skills"; `backend/api/messages.py::_builder_parts` |
| C2 | `story_cast` that changes `personas.speech`: this is the agent's setting for reading aloud and for all its stories, and only admins may change it | [V] | `docs/read_aloud.md`, "Database"; `backend/services/story/voices.py::settings`; `backend/api/catalog.py::admin_update_persona` |
| C3 | A part's key is made of voice and text. So another voice makes the character's parts missing again, in every story of that agent, and they cost again | [V] for the key, [I] for the effect | `backend/services/story/voices.py::plan`, `::_new_part` |
| C4 | By the same key, a refused text is sent once more, unchanged, when its voice changes. Whether that breaks D11 isn't decided. The notes say both that a refusal can differ from voice to voice and that repeated attempts count | [I] | `backend/services/story/voices.py::plan`; `docs/read_aloud.md`, "API", "Choosing voices" |
| C5 | "What stands out goes to the agent": see D4 | [V] | `docs/stories.md` |
| C6 | Sounds: the rules for scripts allow only tags about the voice, and reading aloud says "Add no sounds of your own". Sound effects later mean changing these rules | [V] | `backend/services/story/prompts.py::_WRITE`; `backend/services/speech/script.py::DEFAULT_PROMPTS` |

### Planned or named, not built

| # | Idea | Label | Source | Use here |
|---|---|---|---|---|
| N1 | Asking the user before a tool runs, with the step that MCP questions use | [V] | `docs/mcp.md`, "Not built yet"; `docs/generalization_refactor.md`, item 10 | Asking before credits. The parts exist: `backend/llm/tools.py::with_step_sink`, the card, the endpoint. Only MCP tools use the step sink |
| N2 | A running tool shown with its elapsed time, and progress messages | [V] | `docs/generalization_refactor.md`, "Ideas discussed for later" | Long tools |
| N3 | The tool record of a stopped answer. The backlog names "a paid generation" as the case that hurts | [V] | `docs/answer_versions.md`, "Later"; backlog, "Model catalog and runtime" | Needed before an agent works for minutes |
| N4 | Weekly check-up of the knowledge base: checks without a model first, then a model that only proposes, then a numbered list the user answers in words ("1 and 3 yes, 2 no"). At most 15 proposals, declined ones aren't repeated, about 60 model calls. Its decisions are still open | [V] | `docs/memory_checkup.md` | The same shape as "check, listen, propose" |
| N5 | A skill the user picks in the chat (`/name`) | [V] | `docs/skills.md`, "Later" | A way around C1 |
| N6 | Skills ranked by research: roleplay-craft, story-cowriting, continuity-keeper and others | [V] | `docs/skills.md`, "Later" | Material for a directing guide |
| N7 | `VISION_MODEL` as a reference into the catalog | [V] | `docs/model_provider_strategy.md`, "Before deploying to the homelab" | Do it right at once for a listener |
| N8 | Better automatic voices (leave out other languages and robotic ones), and designing a voice from a description | [V] | `docs/read_aloud.md`, "Not built" | Voices for side characters; see D14 |
| N9 | Sounds and music; chapter marks in the downloaded file | [V] | `docs/stories.md`, "Not built" | Out of scope now |
| N10 | A chat longer than the model's window, cut in stretches | [V] | `docs/stories.md`, "Not built" | The builder has the whole chat in its prompt too |
| N11 | A jump from a step to the message it means. Steps that open a note or a chat exist | [V] | item 12, "Later"; `docs/knowledge_base.md`, "Tools" | A step that opens a scene or a line |
| N12 | A diff between two versions | [V] | `docs/knowledge_base.md`, "Not built yet" | Showing what an agent's turn changed |
| N13 | "Consider sub-agent architecture for complex queries" (Phase 3 of an older plan) | [V] | `docs/compact_chat.md` | The only line about helpers in the project's own plans |
| N14 | Whisper on the owner's own model router, for voice features | [V] | `docs/generalization_refactor.md`, "Model test results", "Ideas" | A transcript that never leaves the house. About 15% of that router's requests failed on 2026-10-30 |

### Audio and models that hear: what was tried

| # | Finding | Label | Source |
|---|---|---|---|
| A1 | No code in the history sends audio to a chat model. `input_audio`, `audio_url`, `gpt-audio` and `supports_audio` first appear in the draft note itself (254312e); `gpt-4o-audio` never appears | [V] | `git log --all -S` for each |
| A2 | Audio reaches a model only as a transcript, since 2025-12 through Whisper (API or local) | [V] | `docs/files.md`, "The agent's tools"; `backend/services/audio_handler.py::prepare_audio_for_llm`; f841487 |
| A3 | The transcription returns only text, no times per word. A check of speed or silence can't use it as it is | [V] | `backend/services/audio_handler.py::_transcribe_with_openai` |
| A4 | An audio model rated the voice samples and "gave nearly the same points to all of them, so only listening decides". Added in f0cbd7f. Model, number of samples, scale and prompt aren't written down | [V] | `docs/read_aloud.md`, "Choosing voices" |
| A5 | ElevenLabs' acting tags were checked by transcribing: they are acted out and not read aloud. The note reports that "[pause]" was read as a word. The two don't exclude each other, since the first is about tags for how a line is said | [V], how they fit [I] | `docs/read_aloud.md`, "Directing the voices"; `docs/story_agent.md`, "Measured" |
| A6 | A check without a listener exists for one service: OpenAI's own transcript is compared with the text. Under 90% alike it is made once more, under 50% it counts as refused. ElevenLabs and local servers have no such check | [V] | `backend/services/speech/providers.py::OpenAISpeech`, `::likeness` |
| A7 | The history's budget already counts a flat 2,000 tokens for a media part that isn't an image | [V] | `backend/services/conversation_history.py::MEDIA_PART_TOKENS` |
| A8 | Small open models with audio input (Gemma 4 E2B and E4B) are named in the provider research and were not tried here | [V] for the note, [S] for the fact | `docs/research/eu_inference_providers_notes/open_model_landscape.md` |

### Limits an agent that works for ten minutes would meet

| # | Limit | Value | Label | Source |
|---|---|---|---|---|
| L1 | Model calls per answer | 10. The last has no tools and a note to answer now, so 9 rounds with tools. A round can hold any number of calls, which run at the same time | [V] [T] | `backend/config.py::AGENT_MAX_STEPS`; `backend/llm/agent_loop.py::run_agent`; `backend/llm/tests/test_openai_loop.py` |
| L2 | Other loops set their own | Memory review 16, consolidation 40 | [V] | `backend/services/memory_review.py::MAX_STEPS`; `backend/services/memory_dream.py::MAX_STEPS` |
| L3 | A tool's runtime | The loop has no timeout. The story tools wait up to 900 s for the story's task, which goes on after that. MCP tools have 120 s | [V] | `backend/services/tools/story_tools.py::WAIT_SECONDS`; `backend/llm/agent_loop.py::_run_tools`; `docs/mcp.md` |
| L4 | What the user sees meanwhile | The step of the call, then nothing until the result. The story tools send no steps while they wait. The page asks for the story's state every 2 s | [V] | `backend/services/tools/story_tools.py`; `docs/stories.md`, "API" |
| L5 | Server stop | Waits 100 s for answers and story tasks, then stops them. The pod gets 120 s | [V] [T] | `docs/background_answers.md`; `backend/services/tests/background_answers_test.py::test_shutdown_waits_then_stops` |
| L6 | After that | The story says `interrupted` and goes on when asked. The answer keeps its text and is not continued | [V] [T] | `docs/stories.md`; `backend/services/tests/story_test.py::test_stop_restart_delete` |
| L7 | A stopped answer has no tool record, so the next answer doesn't know which tools ran | whole record lost | [V] | `docs/generalization_refactor.md`, backlog; `backend/llm/agent_loop.py::run_agent` |
| L8 | Stop in the builder's chat | Ends the answer. The story's task is separate and has its own Stop, so voices would go on | [I] | `backend/services/story/runs.py::start`; `docs/stories.md`, "API" |
| L9 | One request to a model | `LLM_TIMEOUT` 120 s; to a voice service `TTS_TIMEOUT` 300 s | [V] | `backend/config.py` |
| L10 | Long tool results | Cut at 20,000 characters in later turns, except loaded skills. A play of 58 minutes has about 52,000 characters of script (15 per second), so reading it all in one call is cut later | [V], the sum [I] | `docs/model_catalog_api.md`; `backend/services/story/voices.py::CHARS_PER_SECOND` |
| L11 | Provider's cache | One host still hit 99% after 22 minutes. Nothing was left after 34 minutes (one host) and 50 (another). The builder's prompt holds the whole chat, so after a long listen it is paid in full | [V], the effect [I] | `docs/model_provider_strategy.md`, update of 2026-11-24 |
| L12 | Requests at once to the models | 6 for a story. With little credit left, only one or two run | [V] | `docs/stories.md`; 29dd5f6 |
| L13 | Requests at once to the voice service | Its Starter plan takes 3. The notes say three scenes at once, but the code lets 2 through | [V] | `docs/stories.md`; `backend/services/speech/providers.py::ElevenLabs` |
| L14 | A part | 1,900 characters and 10 voices. It is the smallest thing that can be made anew | [V] | `docs/stories.md`, "Voices" |
| L15 | Credits | 0.22 per character of the script. A voice with rate 2 cost 1.7 times as much. An hour was once estimated at 65,000 characters and 12,000 credits | [V] | `docs/stories.md`; `docs/read_aloud.md`; 614a729, "Not built" |
| L16 | Times measured | Text of 9 scenes: 70 s plus half a minute for the transitions. Voices: 24 s for 2:20 min of audio | [V] | `docs/stories.md`, "Measured" |
| L17 | Audio size | 16,000 bytes per second: a part of 1,900 characters is about 2 MB, a play of 58 minutes about 56 MB | [V] for the rate, sums [I] | `backend/services/speech/audio.py::BYTES_PER_SECOND` |
| L18 | Undo | One step per scene. A changed list of scenes deletes the text and audio of scenes that go, and nothing keeps the old list or the notes | [V] [T] | `backend/services/story/runs.py::undo`, `::set_cut`, `::_tidy_files`; `backend/services/tests/story_test.py::test_builder` |

### Helpers: what exists

`story_write` is already a helper: another model call writes the scene and doesn't know the builder's chat. The memory review and the consolidation are agent loops of their own, started by the server with their own tools and step limits. No agent starts another agent. [V] `backend/services/tools/story_tools.py`, `backend/services/memory_review.py`, `backend/services/memory_dream.py`

### Privacy tiers and private chats

| # | Finding | Label | Source |
|---|---|---|---|
| P1 | Four tiers: `local`, `eu`, `trusted` (no training, retention zero or for abuse monitoring), `untrusted`. The picker shows the tier, and a chat with an untrusted model shows a notice | [V] | `docs/model_provider_strategy.md`, "Privacy tiers"; `src/app/chat-ui/chat-ui.component.html` |
| P2 | Cortecs is `eu`, the home router `local`, Anthropic and OpenAI `trusted`. The catalog's note on OpenAI: no training on API data, "abuse monitoring retention" | [V] | `catalog/models.json` |
| P3 | So the one catalog model that the note measured as hearing (GPT-6.3 Astra) is `trusted`, not `eu` or `local` | [V] | `docs/story_agent.md`, "Measured"; `catalog/models.json` |
| P4 | Voice services are not in the catalog and have no tier. Their retention isn't in the notes, though every story already sends its script to one | [V] | `docs/read_aloud.md`, "Voice services" |
| P5 | No rule says what may not be sent where. The notes leave it to the user, who sees the tier | [V] | `docs/model_provider_strategy.md`, "Principles" |
| P6 | The voice service's use policy (2026-10-09) forbids some erotic content, doesn't name fiction between consenting adults, and counts repeated attempts to get around it | [V] as the notes read it | `docs/read_aloud.md`, "Choosing voices" |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "When voices were picked, an audio model gave nearly the same points to all samples" (Measured) | Yes, it is written there. It is weak evidence: the model, the scale and the question are not recorded. It says nothing about finding a fault in one line | [V] | `docs/read_aloud.md`, "Choosing voices"; f0cbd7f |
| A picked agent keeps its prompt, tools, skills, MCP servers and memory, and gets the five tools and the builder's section (What the agent has today) | Yes. Prompt, knowledge base tools, two of the story tools and the section are tested with an agent; skills and MCP servers only read in the code | [T] [V] | `backend/services/tests/story_test.py::test_builder`; `backend/api/messages.py::_answer_parts` |
| "The full package is there, on `develop`" | Only with a picked agent. The default builder has the five tools and nothing else. Not released. Not tried: files and voice messages in this chat, and a roleplay agent with its own memory as the builder | [V] | `backend/api/messages.py::_builder_parts`; `docs/generalization_refactor.md`, item 26 |
| The five tools, and the whole numbered chat in the prompt | Yes. A model without tool support gets no tools | [T] [V] | `backend/services/tools/story_tools.py::story_tools`, `::builder_prompt` |
| Sound effects and music were only named as not built | Yes: one line, "Sounds and music.", since a57a01a. No plan, measurement or decision was found. See C6 for rules that work against them | [V] | `docs/stories.md`, "Not built" |
| "It can't have a line spoken again" (missing, 2) | Yes. Same voice and text is the same part, and a ready one is kept | [V] | `backend/services/story/voices.py::KEPT`, `::plan` |
| "No way back but one step per scene" (missing, 5) | Yes, and scenes that go lose their audio too (L18) | [V] [T] | `backend/services/story/runs.py::set_cut` |

## Fit to our constraints

The earlier decisions and the non-negotiables agree. The parts to reuse are in the repository and need no framework: the step sink and the question card, revisions, versions of an answer, notes that stay with a message, references to files in the tool record, and loops with their own step limit. Most friction comes from two proposals, the cast tool (C2 to C4) and the skill (C1).

## Not found

- Any earlier try to have a chat model listen, or its result, apart from A4.
- A decision for or against agents that start other agents.
- What the audio model of A4 was asked.
- Retention, training or a tier of the voice service.
- How long the voices of the long chat took (only that there were 31 parts and 58 minutes), and a measured answer near the step limit.
- A display of a running tool's time in the chat (searched in `src/app/chat-ui/chat-ui-message/agent-steps/`).

## Recommendation

1. **Before longer work:** give the builder's chat its own step limit, as the review and the consolidation have, and keep the tool record of a stopped answer (N3). Without it, an agent that was stopped forgets what it paid for.
2. **Ask with what exists:** the question card (N1, D27) for credits, and proposals as a numbered list answered in words (N4).
3. **Put the directing guide into the builder's prompt** for what must always hold. A skill can hold the details, but the default builder must get it as well (C1).
4. **Give a story its own cast** that starts from the agent's (C2). Show the credits before a change of voice, and let the owner decide C4.
5. **Copy the image design for audio** (D21 to D23), with the listening model picked from the catalog (N7) so that its tier is shown (D29).
6. **Tell the agent where the user is** in a note that stays with the message (D24).
7. **Use the known fault as a test:** a whisper where it doesn't fit (D9), asked as a question about one line and not as points (A4).

## New questions

- May a refused text be sent again when only its voice changes (C4)?
- Should Stop in the builder's chat also stop voices the agent started (L8)?
- What should Regenerate do in the builder's chat after the first version already changed the story? No note covers it.
- May people who aren't admins change voices for their own story?
- What does the voice service keep of the scripts, and which tier would it have?
- Which model rated the samples, and what was it asked? Only the owner can say.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| The notes say three scenes get their voices at once, but `ElevenLabs.PARALLEL` is 2 and its slot is held for the whole call. 29dd5f6 raised only `VOICES_AT_ONCE` | [V] | `backend/services/speech/providers.py::ElevenLabs`; `backend/services/story/runs.py::VOICES_AT_ONCE` |
| Transcription sends `OPENAI_API_KEY` to whatever `WHISPER_BASE_URL` names. Reading aloud was changed so that a local server never gets that key | [V] | `backend/services/audio_handler.py::_get_openai_client`; `docs/read_aloud.md`, "Voice services" |
| The backlog still says that `TTS_BASE_URL` defaults to `OPENAI_BASE_URL`. Item 24 ended that | [V] | `docs/generalization_refactor.md`, "Model catalog and runtime" and item 24 |

## Confidence

High for what is written down: the decisions, plans and limits were read in the notes, and the limits in the code. Medium for what is absent ("not found"): it rests on searches by word over the notes and the history, and talks with the owner that were never written down can't be seen. The effects marked [I] were not run.
