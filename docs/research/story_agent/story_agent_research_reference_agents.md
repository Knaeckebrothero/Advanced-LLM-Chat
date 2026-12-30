# An agent beside one piece of work: reference report (Q11)

- **Question:** How is an agent built well that works together with a user on one piece of work beside it: size and number of its tools, what they return, what it knows of the user's view, when it asks and when it acts, how it works for ten minutes without losing the user, how its work is undone, and when a second agent is worth it?
- **Lens:** reference (how others build it, and what is measured)
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 254312e, note `docs/story_agent.md` @ 254312e
- **Searched:** `backend/services/tools/story_tools.py`, `backend/llm/` (`agent_loop.py`, `tools.py`, `tool_record.py`, `openai_responses.py`, `anthropic_chat.py`), `backend/services/memory_snapshot.py`, `backend/services/story/`, `backend/api/messages.py`, `src/app/story/`, `docs/stories.md`, `docs/skills.md`, `docs/background_answers.md`, `docs/answer_versions.md`; Anthropic's engineering posts, blog and API docs, OpenAI's API docs, Cognition, Google Research, the docs of Grok Build (formerly Cursor), Replit, Figma, Notion, Google Docs and GitHub Copilot, MCP, AG-UI, arXiv and CHI papers

## Answer

One agent that alone changes the story, with about seven tools split by what they cause and not by what they touch. The tool that costs money stays a tool of its own. A place in the story is shown by a link in the answer, not by a tool. A tool that takes minutes must end its wait when the user writes, show its progress to the user as it goes, and return before the provider's cache runs out. What the user sees goes with the user's message, once, stored with it, and never into the system prompt. Only what costs money or can't be taken back is asked for, as one concrete proposal, and the code enforces it, not the prompt. Undo is a snapshot of the whole story before each turn that changes something, and it stays visible in the chat. A helper is worth it in two places: the writers that exist already, and a listener with a fresh context, called as a tool. What always holds goes into the prompt, how a tool works into its description. The craft can be a skill the owner edits, but the code has to put it into the prompt here, since models often don't load skills. No to-do tool: a plan in a sentence or two, and the scenes' own states on the page. [P] for the parts, [I] for the whole applied to this story

## Evidence

### 1. How many tools, and how big

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | "Consolidate related operations into fewer tools": group them into one tool with an `action` parameter, since "fewer, more capable tools reduce selection ambiguity" | [P] | https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools |
| E2 | The test for a split: "If a human engineer can't definitively say which tool should be used in a given situation, an AI agent can't be expected to do better" | [P] | https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents |
| E3 | "Avoid overlapping, single-purpose tools." "Keep narrow tools that enforce a boundary or that testing shows are useful." (December 2026) | [P] | https://claude.dev/blog/unhobbling-agent-harnesses/ |
| E4 | OpenAI: "Aim for fewer than 20 functions available at the start of a turn", "just a soft suggestion", and combine functions that are always called in sequence | [P] | https://developers.openai.com/api/docs/guides/function-calling |
| E5 | Claude Code has about 20 tools. "The bar to add a new tool is high, because this gives the model one more option to think about" | [P] | https://claude.dev/blog/seeing-like-an-agent/ |
| E6 | The description is "by far the most important factor in tool performance": what it does, when to use it and when not, its limits, at least 3 to 4 sentences | [P] | https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools |
| E7 | Results: only what the next step needs, names and simple numbers instead of cryptic ids, a `concise` or `detailed` option, a cap (Claude Code: 25,000 tokens), and errors that say what to do | [P] | https://www.anthropic.com/engineering/writing-tools-for-agents |
| E8 | Today: five story tools. They already use the page's scene numbers, line numbers, and errors that say what to do | [V] | `backend/services/tools/story_tools.py::story_tools` |
| E9 | An agent with every tool group but the graph has up to 18 tools of its own. With five story tools that is 23, with the draft's nine it is 27, before any MCP server | [V] for the list, [I] for the sum | `backend/llm/tools.py`, `backend/api/messages.py::_answer_parts` |

### 2. A tool that takes minutes

| # | Finding | Label | Source |
|---|---|---|---|
| E10 | Claude's async tools: the app answers the slow call at once with `status: "running"`, Claude goes on, and the result comes later. Made for tools "that take minutes". For one that takes seconds "an ordinary result is simpler" | [P] | https://platform.claude.com/docs/en/agents-and-tools/tool-use/async-tools |
| E11 | A wait ends when a result is there, **the user sends a message**, or the time limit passes, "whichever comes first". The user's words then go last in the same message | [P] | https://platform.claude.com/docs/en/agents-and-tools/tool-use/make-tool-calls-async |
| E12 | OpenAI has the same since GPT-6 Astra: `async: true` on a function, and a wait tool the app builds. The model can also ask the user a question that way and work on meanwhile | [P] | https://developers.openai.com/api/docs/guides/async-tool-calling |
| E13 | MCP Tasks: "return a durable handle instead of blocking", with a status, for the same reasons (timeouts, restarts, progress, questions in the middle) | [P] | https://modelcontextprotocol.io/extensions/tasks/overview |
| E14 | Messages while the agent works are standard. Claude Code hands a queued one over as soon as the running tool calls finish, in the same turn. Grok Build lets the user queue it or steer "at the agent's next tool call". GitHub's Copilot SDK has both, Figma's agent a queue | [P] | https://code.claude.com/docs/en/interactive-mode, https://docs.grok.com/build/agents-window/agent/overview, https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/steering-and-queueing, https://help.figma.com/hc/en-us/articles/37998629035799 |
| E15 | What the user writes in the middle of a tool loop: Claude's docs relay it in a system message after the tool result. For Sonnet 5.5 and Haiku 5.5, which may ignore that, it goes as a text block after the last `tool_result`, in the same user message | [P] | https://platform.claude.com/docs/en/build-with-claude/mid-conversation-system-messages |
| E16 | "A wait that outlasts the cache's lifetime loses the cache." Claude's default is 5 minutes, refreshed by each use. One hour is possible: writing costs 2 times the input price instead of 1.25 | [P] | https://platform.claude.com/docs/en/agents-and-tools/tool-use/async-tools-with-other-features, https://platform.claude.com/docs/en/build-with-claude/prompt-caching |
| E17 | OpenAI keeps the cache for 30 minutes by default on GPT-5.6 and later | [P] | https://developers.openai.com/api/docs/guides/prompt-caching |
| E18 | Today the story tools block up to 900 seconds and look only at the story's task. They send no progress | [V] | `backend/services/tools/story_tools.py::story_tools` (`wait_until`, `WAIT_SECONDS`) |
| E19 | The runtime can already show steps while a tool runs, and a step with a known id replaces the earlier one. Only the MCP servers' questions use it | [V] | `backend/llm/agent_loop.py::_run_tools`, `backend/llm/tools.py::step_sink` |
| E20 | While the builder answers, the user can't say anything: the page drops the message, and the server answers 409. Only Stop works | [V] | `src/app/story/story-builder.component.ts::send`, `docs/background_answers.md` |
| E21 | An answer has at most 10 model calls (`AGENT_MAX_STEPS`). Grok Build has "no limit on the number of tool calls Agent can make during a task" | [V], [P] | `backend/config.py`, https://docs.grok.com/build/agents-window/agent/overview |
| E22 | A stopped answer keeps its text but loses its tool record, so the next answer doesn't know what the agent already did. The project knows this gap | [V] | `docs/answer_versions.md` ("Stopped answers", "Not built"), `backend/llm/agent_loop.py::run_agent` |
| E23 | Stopping the answer doesn't stop the story's task: the tool only waits for it | [V] for the code, [I] for the effect | `backend/services/story/runs.py::start`, `stop` |

### 3. What the user sees, without breaking the cache

| # | Finding | Label | Source |
|---|---|---|---|
| E24 | Any change in the system prompt or the tools loses the cache for all that follows. Claude Code sends what changed as a note in the next user message or tool result | [P] | https://claude.dev/blog/lessons-from-building-claude-code-prompt-caching-is-everything/ |
| E25 | "Put an updated value in its own text block of the user message you're about to send … State it only when it changes, and leave it there. Store any context that your code adds to a message with that message" | [P] | https://platform.claude.com/docs/en/build-with-claude/preserved-thinking/change-tools-or-instructions |
| E26 | The project does exactly this for the memory: a note that is stored with its user message and goes back with it word for word. A note that moved had cost the cache | [V] | `backend/services/memory_snapshot.py` (module text, `with_notes`), table `message_memory_notes` |
| E27 | What others send: Notion takes the open page by default, and only the selected blocks if there are any. Claude Code in VS Code sends the selection and the open file's path, shows them at the prompt box, and lets the user take them out. A queued message keeps the selection of the moment it was sent | [P] | https://www.notion.com/help/notion-agent, https://code.claude.com/docs/en/vs-code-guide |
| E28 | OpenAI trained canvas to make targeted edits when the user has selected text, "otherwise favoring rewrites" | [P] | https://openai.com/index/introducing-canvas/ |
| E29 | AG-UI's run input has `context` and `state` for this. How they reach the model "is the producer's business". Changes of the page come back as a snapshot or JSON Patch | [P] | https://docs.ag-ui.com/spec/1.0/basic/run-input, https://docs.ag-ui.com/concepts/state |
| E30 | **OpenAI's models from GPT-6.2 on put the top-level `instructions` after the input, outside the cache.** Those tokens are billed "at the uncached input-token rate on every request, even if you repeat identical instructions". Reusable instructions belong in a first `developer` message | [P] | https://developers.openai.com/api/docs/guides/prompt-caching |
| E31 | The runtime sends the system prompt as `instructions` on the Responses API. The builder's system prompt holds the whole chat, and so does every request of the story's writers | [V] | `backend/llm/openai_responses.py::_request`, `backend/services/tools/story_tools.py::builder_prompt`, `backend/services/story/prompts.py` (module text) |
| E32 | So with GPT-6.3 Astra (the only model of the catalog that hears) the whole chat costs the full input price in every model call. A chat of 100,000 tokens: about $0.80 instead of $0.04 per call, at $8 and $0.40 per million | [I], not measured | E30, E31, prices in `docs/model_provider_strategy.md` |

### 4. Asking and approving

| # | Finding | Label | Source |
|---|---|---|---|
| E33 | Claude Code's users approve 97 % of the permission prompts. Of the **plans** they are shown, they reject 39 % | [P] | https://claude.com/blog/auto-mode-default-in-claude-code |
| E34 | In a test with 1,053 paid testers, people caught a dangerous command 13.6 % of the time: about 17 % early in a session, about 5 % after 50 or more prompts | [P] | same post |
| E35 | With experience, people stop approving single actions and interrupt instead: full auto-approve goes from about 20 % to over 40 % of sessions, interruptions from 5 % to about 9 % of turns | [P] | https://www.anthropic.com/research/measuring-agent-autonomy |
| E36 | Why Claude Code stops by itself: most often to offer a choice between approaches (35 %), to ask for approval in 11 % | [P] | same study |
| E37 | OpenAI for GPT-6: "The user should be approving a concrete, reviewable result", no permission for "reversible tasks", and the approval as the final step. GPT-6.2: stop only for a change of scope, a real block, a decision only the user can make, or something irreversible | [P] | https://developers.openai.com/api/docs/guides/latest-model/gpt-6-astra, https://developers.openai.com/api/docs/guides/latest-model/gpt-6.2-astra |
| E38 | Microsoft's Magentic-UI, 12 users: approvals wanted for payments and e-mails, felt needless for low risk. Having to approve a plan they had just changed themselves "felt excessive". They wanted a third choice next to yes and no. Two of them preferred several questions at once to questions spread over time | [P] | https://arxiv.org/abs/2507.22358 |
| E39 | "Enforce risky steps in your own code." The tool refuses until the app's own records show the approval, and takes the step's values from there | [P] | https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-async-tool-output-safely |
| E40 | That voices are made only when the user asks stands in the prompt and in `story_voice`'s description. No code checks it. The prompt has one exception: lines reworded after a refusal are spoken again without asking. That a refused part isn't sent again is enforced in code | [V] | `backend/services/tools/story_tools.py::BUILDER`, `backend/services/story/voices.py::KEPT` |
| E41 | Story writing, 30 users, CHI 2026: proposals to choose from gave significantly more autonomy and ownership than text written straight in, but felt like less of a contribution and took more mental effort | [P] | https://doi.org/10.1145/3772318.3790848 |
| E42 | Writing partners that speak up by themselves (16 users, one week): welcome at the edge of the view, as a question, and gone if ignored. Their advice: "Make ignoring the default" | [P] | https://arxiv.org/abs/2609.01588 |

### 5. Undo

| # | Finding | Label | Source |
|---|---|---|---|
| E43 | Claude Code makes a checkpoint per prompt and keeps the newest 100. The user goes back in files, conversation or both | [P] | https://code.claude.com/docs/en/checkpointing |
| E44 | Its known holes: a message sent in the middle of a turn has no checkpoint, edits of background helpers are usually missing, and going back can discard what the user changed since | [P] | same page |
| E45 | Replit puts a line "Checkpoint made" into the chat, with "Rollback here", "Changes" and "Preview". A dialog lists what will be restored, and one can also go forward again | [P] | https://docs.replit.com/learn/build-with-agent, https://docs.replit.com/features/version-control/checkpoints-and-rollbacks |
| E46 | Grok Build restores files only. The messages stay | [P] | https://docs.grok.com/build/agents-window/agent/overview |
| E47 | What goes wrong: Figma's Undo button "doesn't stay visible for long", Cmd+Z doesn't cover the agent's edits, "there's no selective revert", and a user's agent said it couldn't undo its own changes | [S], with the answers of Figma's support | https://forum.figma.com/ask-the-community-7/does-figma-ai-agent-support-undo-55401 |
| E48 | Magentic-UI's users asked to change an earlier step and run again from there | [P] | https://arxiv.org/abs/2507.22358 |
| E49 | A story's audio parts are named by what is said and by whom. So an old version plays without new credits as long as its files are kept. Today everything is deleted but the parts of the present and the one earlier version | [V], the consequence [I] | `backend/services/story/voices.py::audio_path`, `backend/services/story/runs.py::_tidy_files` |

### 6. One agent or helpers

| # | Finding | Label | Source |
|---|---|---|---|
| E50 | Cognition, April 2026: multi-agent systems work best "when writes stay single-threaded and the additional agents contribute intelligence rather than actions". A reviewer without the writer's context found more | [P] | https://cognition.com/blog/multi-agents-working |
| E51 | Asked to judge their own work, agents respond "by confidently praising the work", most of all where it's a matter of taste. A separate judge is easier to make strict, but needs criteria, examples and several rounds of tuning | [P] | https://www.anthropic.com/engineering/harness-design-long-running-apps |
| E52 | The same post, on music: "Claude can't actually hear, which made the QA feedback loop less effective with respect to musical taste" | [P] | same post |
| E53 | A separate grader with a rubric improved task success by up to 10 points in Anthropic's tests with generated files | [P] | https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/ |
| E54 | Too much of it costs without helping: a reviewer for every tool call cost about 89 % more without better results, forced delegation about 55 % more. A single agent with skills "often outperformed a pre-defined team of specialist sub-agents" | [P], costs from one support-desk benchmark of their own | https://claude.dev/blog/unhobbling-agent-harnesses/ |
| E55 | Google Research, 180 configurations: more agents gave +81 % on work that splits, and 39 to 70 % less on work where each step needs the one before | [P] | https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/ |
| E56 | Claude Code's rule: the main conversation for "frequent back-and-forth or iterative refinement", a helper for self-contained work that returns a summary. OpenAI: "Start with one agent whenever you can" | [P] | https://code.claude.com/docs/en/sub-agents, https://developers.openai.com/api/docs/guides/agents/orchestration |
| E57 | One request to GPT-6.3 Astra takes at most 64 MiB of **decoded** audio, with the audio of earlier turns and tool results. In the project's format that may be about 13 minutes | [P], the minutes [I] | https://developers.openai.com/api/docs/guides/audio-understanding |

### 7. Prompt, tool description or skill

| # | Finding | Label | Source |
|---|---|---|---|
| E58 | Vercel: in 56 % of the cases the skill was never used, and it then helped as little as no documentation. With an explicit instruction 79 % passed, with the text in the prompt 100 % | [P], one framework's tasks | https://vercel.com/blog/agents-md-outperforms-skills-in-our-agent-evals |
| E59 | A paper of October 2026: agents load 73.6 % of the skills they need when there are no others, and 27.4 % among 1,000 irrelevant ones. Choosing the skill beforehand keeps 73.9 % | [P] | https://arxiv.org/abs/2610.18522 |
| E60 | The project's own decision: "guidance that must always apply goes into the agent's own prompt" | [V] | `docs/skills.md` |
| E61 | **Without a picked agent, the builder has only the story tools:** no `use_skill`, so a skill never reaches it | [V] | `backend/api/messages.py::_builder_parts` |
| E62 | "Avoid prescribing steps unless their order or completeness matters." Give the goal, the reasons and what finished means | [P] | https://claude.dev/blog/unhobbling-agent-harnesses/ |
| E63 | An unclear or conflicting skill can make GPT-6 Astra pause and stop early. OpenAI's advice: say that the user's words come before the skill | [P] | https://developers.openai.com/api/docs/guides/latest-model/gpt-6-astra |

### 8. A plan or a to-do list

| # | Finding | Label | Source |
|---|---|---|---|
| E64 | Claude Code began with a to-do tool shown to the user. Later the reminders made Claude "think that it had to stick to the list". On models after Opus 4.7 and Sonnet 4.6 the task tools are off by default, since Claude "keeps track of multi-step work without a written checklist" and they take up context. They stay on in background and cloud sessions | [P] | https://claude.dev/blog/seeing-like-an-agent/, https://code.claude.com/docs/en/tools-reference#task-tool-availability |
| E65 | 248 people with a planning agent, CHI 2025: letting them edit the plan lowered its quality overall, above all where it was already right. It helped where the plan had an error | [P], an old model (GPT-3.5) | https://arxiv.org/abs/2502.01390 |
| E66 | Magentic-UI's users liked to edit the plan, mostly to put in their own preferences, and wanted to see later changes to it | [P] | https://arxiv.org/abs/2507.22358 |
| E67 | A prompt is enough: "tell the user in a sentence or two what you plan to do", then a short update at each larger part, change of plan or slow step. Opus 5.6 then did so reliably, for about 10 % more output. OpenAI suggests an update about every 60 seconds | [P] | https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6, https://developers.openai.com/api/docs/guides/latest-model/gpt-6.3-astra |
| E68 | Showing where the agent is and what it does softened the disruption a proactive agent causes (18 programmers) | [P] | https://arxiv.org/abs/2502.18658 |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "So 'the full package' is there" (What the agent has today) | Only with a picked agent. The builder alone has no skills, memory, web search or knowledge base | [V] | `backend/api/messages.py::_builder_parts` |
| "No way back but one step per scene (`earlier`), and none for the list of scenes and the notes" (What is missing, 5) | Yes | [V] | `backend/database/tables.py::story_scenes`, `backend/services/story/runs.py::undo` |
| "A checkpoint before every turn of the agent that changes something" (Proposal) | Right unit, as in Claude Code. It must also hold what the writers' task changes, and what the user sent in the middle of a turn | [P], [I] | E43, E44 |
| "A skill … so that any agent can use it and the owner can change it" (Proposal) | The owner can change it. That an agent uses it can't be relied on, and the builder alone can't load it | [P], [V] | E58, E59, E61 |
| "Proposals before what costs money or replaces much, everything else done at once and undoable" (Proposal) | Cost: yes. "Replaces much": no longer needed once the whole turn can be undone | [P], [I] | E37, E38, E43 |
| "Each message carries what the user sees and hears" (Proposal) | Yes, if it's stored with the message and only says what changed | [P], [V] | E25, E26 |

## Fit to our constraints

- **No framework:** everything here fits the thin runtime. The story's task already is the lasting handle that E10 to E13 ask for. The memory notes already show how a note stays with its message.
- **Many models:** native async tools exist only for Claude and GPT-6. The chats also run on open models through Chat Completions. So waiting has to be the app's own work, inside an ordinary tool.
- **No redundant tools:** the sources agree with the rule. Their one exception, a narrow tool that enforces a boundary, is the voices' cost.
- **Voices cost money:** checking approval in code is what Anthropic asks for (E39).
- **iPhone:** answers already run on without the app. An Undo that disappears after a moment (E47) would be missed by somebody who comes back later.
- **Private chat:** a listener is a second reader of the story. If it runs on another provider, that is a decision for the user, once, and not something the agent may do by itself.

## Not found

- A measured comparison of one merged tool against several small ones for an agent that edits a document. The advice is the vendors' own experience.
- A study of an agent that directs or edits audio beside a user.
- Official OpenAI pages on Codex's queue and steer settings (only forum posts). OpenAI's API has mid-turn steering, but only over WebSocket.
- What an answer with GPT-6.3 Astra reads from the cache in the builder's chat. The effect in E32 follows from the documentation and isn't measured.
- How long people watch an agent before they leave. Only Claude Code's own numbers: the median turn lasts about 45 seconds.

## Recommendation

**Tools: seven, two of them new.** Split by what they cause.

| Tool | What | Why it is one |
|---|---|---|
| `story_read` | State, scripts, notes, what the check found, takes, who speaks how | All that only reads text |
| `story_write` | Scenes written anew by the writers | Minutes, another model |
| `story_edit` | Lines: their text, a pause, which take plays | Small, at once, free |
| `story_change` | Title, notes, list of scenes, back to an earlier version | The story as a whole |
| `story_voice` | Make missing voices, or a line once more as a new take | **The only one that costs credits**, so approval is checked in one place |
| `story_listen` | A scene or lines, with a question | Another kind of result, and left out where nobody can hear |
| `story_cast` | Look for voices, try one, set who speaks with which and how | Belongs to a settings object. A change should count for this story, not for all chats of the agent, or it needs a question first |

- **No tool to show a place.** The agent writes a link to a scene or line in its answer and the user taps it, as with files and notes today. The view never jumps while somebody reads or listens.
- **Results:** what changed, what it means for the voices ("2 of 14 parts have to be made, about 60 credits"), and problems. Not the script again.

**Long work.**
1. While it waits, a tool sends one step that replaces itself: "Scene 3 of 9 is written". It costs no tokens.
2. A message from the user ends the wait. The tool returns how far it got, and the user's words follow in the same turn. They are kept in the tool record at that place, so the history stays the same word for word.
3. A tool waits at most about four minutes, then returns "still running", and the agent decides. That keeps Claude's cache.
4. More model calls for this chat than 10, with the limit told to the agent.
5. Keep the tool record of a stopped answer. Without it an agent that was stopped after eight minutes knows nothing of them. This matters more here than anywhere else in the app.
6. Stop says what goes on: the story's task has its own Stop.

**What the user sees.** A short block with the user's message, stored with it, only if it changed: the step of the page, the open scene, the marked or last heard line with its time, and what the user changed since the last answer. The composer shows it as a chip that can be removed. A marked line means a small edit, not a rewrite.

**Move the system prompt into a first `developer` message** for the Responses API, before anything else is built on GPT-6.3 Astra. Check `cached_tokens` before and after.

**Asking.**
- One question for money, as a finished proposal: which scenes or lines, how many characters, about how many credits, with "yes", "no" and a free answer. If the user asked for the voices, that was the approval, and there is no second one.
- An allowance per story ("up to 500 credits without asking") instead of many small questions. The code counts it. Lines reworded after a refusal, which are spoken again without asking today, would count against it too.
- Also ask before what reaches outside this story: the agent's voice settings, and another company's model that gets to hear it.
- Everything else at once. No question for a rewrite, since it can be undone.
- On taste, offer two or three directions and let the user choose. Ask all open questions at once, and go on with what doesn't depend on them.

**Undo.**
- A snapshot of the whole story (scenes, scripts, parts, takes, cast, notes, title) before the first change of a turn, on the server. It also covers what the writers change.
- Under the answer that changed something, a line that stays: "Scene 3: 4 lines, scene 5 written anew · Show · Undo". Undo works for all or for one scene, and can itself be undone.
- It puts the story back and leaves the chat. The agent is told with the next message.
- If the user changed something since, say so first.
- Keep the audio of all kept snapshots, so that going back costs nothing.

**One agent.** It alone decides what changes. Helpers only as tools:
- **The writers**, as today.
- **A listener** with a fresh context: it gets the audio, the lines, what the scene should feel like and a question. It answers per line with what it heard, against fixed criteria, and is told to be strict. Use it for whole scenes, also for a model that hears, since audio fills the request (E57) and the one who wrote a line judges it too kindly (E51). For one or two lines, a model that hears listens itself. After the voices, at the end, not after each step.
- No planner, no forced delegation.

**Where the instructions go.** Prompt: the goal, who decides, money, how to talk with the user. Tool descriptions: what each tool does, when to use it and when not. The craft (what makes a scene good, which tags work): one skill the owner can edit, whose text the code puts into the builder's prompt, before the chat. It says what good is, not in which steps to get there.

**No to-do list.** The prompt asks for one or two sentences before longer work and a short line at each larger part. The page is the list: each scene shows its state and whether the agent is at it.

**Order:** the `developer` message and the record of stopped answers, then snapshots with Undo, then waits that can be interrupted with progress, then the note on the view, then listening, takes and cast.

## New questions

- What does a builder answer with GPT-6.3 Astra read from the cache today, and after moving the system prompt?
- Is a cast per story wanted, or should a change also hold for reading the chat aloud?
- Should an agent whose turn has ended start by itself when the voices are ready, or wait for the user's next message?
- Does a second message in the middle of an answer belong only to the builder's chat, or to all chats? The runtime would need it for both.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| E30 and E31 concern every chat with a GPT-6.2 or later model, not only the story: the system prompt with the memory is never read from the cache. Side chats and reading aloud count on that | [P], [V], the effect [I] | `backend/llm/openai_responses.py::_request` |
| Claude's requests use the 5-minute cache everywhere, so a story tool that waits longer loses the whole chat from the cache | [V], the effect [P] | `backend/llm/anthropic_chat.py::stream_turn` |
| Cursor's site says "Cursor is now Grok Build", and its docs lead to `docs.grok.com` | [P] | https://cursor.com/changelog |

## Confidence

High for tools, approvals, undo and one writer: several vendors say the same, partly with numbers, and it fits the code. High that `instructions` aren't cached, by OpenAI's own words, medium for what it costs here, since nobody measured it. Medium for the listener: the evidence is from code and web design, not from audio, and whether a model hears acting is another question. Medium for the numbers of vendors about their own products: they aren't independent.
