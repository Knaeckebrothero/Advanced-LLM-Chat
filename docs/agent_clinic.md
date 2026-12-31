# The clinic: why an agent does what it does, and how to change it

**Status (2026-12-31): designed and researched, nothing of it is built.** What the owner decided is under [Decided by the owner](#decided-by-the-owner), and how to go on under [Where to pick up](#where-to-pick-up). The owner wants the monitoring first (what this note calls history) and the diagnosis later, so [the design](#the-design-the-history) and the [work packages](#work-packages) cover the monitoring in full, and [the rest of the clinic](#later-the-clinic-itself) only as far as it decides what has to be recorded now. The names are working names. The research is in [research/agent_clinic/](research/agent_clinic/); "Q9 E12" means row E12 of the report on question 9 (list under [Sources](#sources)). [V] was read in the code, [T] is proven by a test, [M] was measured for this note, [P] comes from a primary source, [I] is a conclusion that nobody ran.

## Where to pick up

1. **Next is package 1,** what each answer was told. It needs no decision, and the work on stories that had its files open is committed. Then packages 2 and 3, which need none either. Package 6, archiving a chat, stands alone and is best built before package 3, as the gentler choice next to deleting.
2. **Package 4 starts with a clickable mockup** for the owner, before any code.
3. **What exists:** the prompt line of the first case is replaced (`865050b`). The database part of package 2 is written and tried: [catalog_revisions_trial.sql](research/agent_clinic/catalog_revisions_trial.sql) and its [script](research/agent_clinic/catalog_revisions_trial.py), 16 of 16 checks on 2026-12-31. The test of the first case is [noted_test.py](research/agent_clinic/noted_test.py).
4. **Still open** are the [decisions 3 to 8](#decisions-for-the-owner), none of which package 1, 2, 3 or 6 waits for.
5. **The first draft** (`38e8355`) has more of the brainstorm on the later parts than this version, above all "What others do" and "The test bench". Read it together with the [corrections](#corrections-to-the-draft).

## Goal

An agent (the *patient*) has a habit the user wants gone, or lacks one they want. In the clinic the user and a second agent (the *surgeon*) look into the patient, find what causes the habit by testing instead of guessing, change that one thing, and check later whether it helped. For this, the app first has to keep what it forgets today: **what each answer was told, every earlier state of the agents and skills, and what the background jobs did to the memory.** That is the subject of this note. It is useful without the rest, since the user can then see on any answer what stood in its prompt.

**Not a goal of the monitoring:** finding causes, running tests, or changing an agent; a general tracing system for developers; statistics over all users; a history of models and MCP servers (what they contributed to an answer is recorded with the answer); records for guests; an exact reproduction of an old answer, which isn't possible even with the same request (Q7 E8 [P]).

## In short

1. **Three records, all new, none replaces anything:** the exact request texts with each answer, a revision of an agent or skill at every change, and one row per run of the memory review and the nightly consolidation.
2. **They are small.** For 60 days of real use the texts of 804 answers take 4.5 MB, which is about 27 MB a year. [M]
3. **Record what was sent, never rebuild it.** An old answer's memory can be rebuilt with certainty for 86 % of the answers and its agent's prompt not at all (Q9 [V]). Others learned the same: MediaWiki keeps every revision and still can't show an old page as it was, because it fills in today's templates (Q7 E2 [P]).
4. **Recording comes first and has no page.** Every day without it is lost, while a page can be built any time. The view on an answer follows right after.
5. **More of the past can be followed than the draft said.** Of the 43 memory lines last worded by the consolidation, 33 lead back to a chat through the revisions that are already stored (Q3, Q8 [V]).

## The first case

**Complaint:** agents say "Noted, …" and the like. The owner suspected Kimi K3, or a memory deep inside an agent.

**Examination** (a local copy of the owner's instance, answers copied into other chats counted once): every kind of model did it in some form. Kimi K3 used the word in 7 of 57 answers that saved something and in 2 of 381 that didn't. No agent's prompt has it. In their thinking the models quoted an instruction, the last line of `kb_prompt()` in `backend/llm/prompts.py`: **"Mention briefly when you save or change something."** A second source had been found a month earlier, a character's card in the notes that made the character say it.

**Test:** five invented messages worth saving, each answered six times per model and variant, with the real prompt and tools and faked saving. A cheap model judged blind whether an answer announces the save, whatever the word ([script](research/agent_clinic/noted_test.py)). [M]

| Answers that announce the save, of 30 | The line as it is | Removed | Replaced by "The chat already shows what you save …, so don't mention it" |
|---|---|---|---|
| Kimi K3 | 30 | 11 | 4 |
| GLM-5.3 | 27 | 19 | 12 |
| Answers that still saved (Kimi K3 / GLM-5.3) | 27 / 30 | 25 / 29 | 26 / 29 |

**What it shows:** for Kimi K3 the line causes most of it. For GLM-5.3 it causes a smaller part, and most of the habit is the model's own. The replacement helps both, but that proves a cure and not a cause, since a new instruction can suppress a habit from anywhere. The 30 answers are five messages answered six times and not 30 independent cases: with GLM-5.3 the replacement worked on three of the messages and hardly on the other two.

**What it doesn't show:** whether it holds in long, real chats, where a model also copies its earlier answers; and whether a memory adds to it in a real agent, since the test used an invented one.

**Treatment:** the line was replaced with the tested one (`865050b`). Asked outright to save or forget something, both models still confirm it (12 of 12 answers read by hand).

**What it taught:** the cause can be in the app itself. The models' thinking was the best lead, so it has to be kept, also for the background jobs. A cheap judge was good enough: on the first 60 answers its counts matched those made by hand in five of six cells and were one off in the sixth. And none of the three records of this note was needed for it, because the cause still stood in the code. A cause that has been changed since can only be found with them (Q8).

## Questions and answers

| # | Question | Answer | Evidence | Status |
|---|---|---|---|---|
| Q1 | What makes up a request, and where can it be recorded once? | System prompt, tool definitions, settings, history. One place: `stream_generate`, right before its only `run_agent()` call. Every part of the prompt is only ever appended, so cut positions describe it | [V] read again for this note | Answered |
| Q1 | What must happen to the record when an answer is regenerated, switched, deleted, promoted, edited? | It has to move with the answer's version. A column in `ANSWER_VERSION_COLUMNS` does that by itself | [V] `store_answer_version()`, `promote_side_chat()` | Answered |
| Q1 | Is the history already stored? | Only until something in it is edited, inserted, deleted, switched or summarized. A hash with the record shows whether it still is what the model got | [V] | Answered |
| Q2 | Who writes agents and skills, and what must a revision hold? | More places than the draft said: renaming or deleting a skill and deleting an MCP server change agents too, and the start of a new version can. A database trigger misses none of them | [V]; trigger tried with the real functions, 16 of 16 checks [M] | Answered |
| Q3 | Where is a background run recorded, and does a line lead to it? | In `run_memory_agent()`, which both jobs use. The revisions point to the run | [V] | Answered |
| Q3 | Can the consolidation name the chat for each line? | Its transcript has only titles today. Whether a model names chats reliably is unknown | [V] for the first part | Open, tested first in package 5 |
| Q4 | What was decided before? | Nothing speaks against the records. The owner's rules that apply: store everything, tokens are no argument against memory features, mockups before larger pages, no side-by-side comparison of agents or models | [V] project notes | Answered, one row in the [decisions](#decisions-for-the-owner) |
| Q5, Q9 | How are repeating texts stored, and how large does it get? | Each text once per chat, removed with the chat: 4.5 MB for 60 days. Shared across all chats it would be 2.1 MB, in full per answer 19.1 MB | [M] on 804 real answers | Answered |
| Q6 | How are changes and a long prompt shown readably? | Lines first, then words inside a changed line, in one column. A prompt as its parts with their share, one opened at a time | [P] | Answered, the look needs a mockup |
| Q7 | How do others keep this? | Recording the request with the answer is the common way, and storing each text once under its hash is too. Rebuilding from versions, event sourcing and tracing systems are the alternatives | [P] | Answered |
| Q8 | Why would the draft fail? | It showed a history the model may never have got, its texts would have outlived a deleted chat, and its record couldn't have been used for a test later | [V] | Answered, taken over |
| Q9 | How well can the past be rebuilt? | The memory: one certain version for 622 of 723 answers (86 %), the exact text without an assumption for 396 (55 %). An agent's prompt and MCP tools: not at all | [V] by replaying the rules on real data | Answered |
| – | Can the host that answered be recorded? | Yes for Cortecs: the response header `X-Cortecs-Provider` names it, streamed or not. Nothing reads it today | [M] one call each | Answered |

## The design: the history

### What each answer was told

**The texts** go to a new table, once per chat:

| `prompt_texts` | |
|---|---|
| `conversation_id` | the chat, `ON DELETE CASCADE` |
| `hash` | SHA-256 of the text in UTF-8; with `conversation_id` the primary key |
| `content` | the text |
| `created_at` | |

Three kinds of text go in, each exactly as it was sent: **the whole system prompt** as one text, **the tool definitions** as one text (the JSON as sent, as text and not `jsonb`, which would reorder it), and **the summary** of the oldest messages if one was used. The next answer of the chat mostly has the same ones, and `INSERT … ON CONFLICT DO NOTHING` then stores nothing.

**The record** is a JSON column `request` on `messages` and `message_alternatives`, about 530 bytes:

| Key | Holds |
|---|---|
| `format`, `time` | 1, and readers skip what they don't know. The answer's start time, as in `messages.time`: a record whose time differs from its message's belongs to another version and isn't shown |
| `prompt`, `parts` | the hash of the system prompt, and `[[name, end], …]`: where each part ends in it. Names: `agent`, `app`, `skills`, `mcp`, `memory`, `instructions`, or `own` for a chat with a prompt of its own |
| `tools` | the hash of the definitions |
| `model` | the API's model id, the provider's name, the kind of API, and the host if the provider names it |
| `settings` | what the adapter really sends: limit, temperature, top_p, reasoning, `extra_body`. Never keys, headers or addresses |
| `agent` | id, name and newest revision. Today a message doesn't say which agent wrote it, only the chat does, and it names the present one |
| `history` | how many messages went along, how many were left out, a hash over their roles and stored texts, and a hash over the messages as sent |
| `summary`, `continued`, `images` | the summary's hash, whether the note that asks to go on was added, the image limit in use |
| `app` | the app's version |

**Why the prompt is one text with cut positions** and not a text per part: the stored text is then exactly the one the model got and nothing has to be joined. It works because `build_system_prompt()` and every function after it (`with_skills()`, `with_mcp_servers()`, `with_memory()`, `with_instructions()`) only append. [V] The price is that a changed memory stores the whole prompt again. That is counted in the 4.5 MB.

**Two hashes for the history,** because they answer different questions. The one over the stored texts tells the page whether the chat before the answer still is what it was ("changed since"). The one over the messages as sent lets a later test prove that it rebuilt the request word for word, and drop the example otherwise.

**When it is written.** The texts right before `run_agent()`, in a short transaction of their own. The record in the fields that `store()` writes with the answer, so finished, stopped and failed answers all get it. **A failure here never costs an answer:** it is logged and the answer goes on without a record.

**What isn't recorded:** guests; a story's builder (its prompt holds the whole source chat); titles, summaries, scripts for reading aloud and stories, which aren't answers. Conversation files don't carry the records.

**What happens to it later:** an edited answer keeps its record. **Make it a conversation** copies the texts its messages name. Deleting a chat deletes its texts. Texts of a deleted answer stay until the chat goes. There is no time limit, as with messages.

**The app's version** doesn't reach the backend today. The image gets it as a build argument from the workflow, and `APP_VERSION` is empty in development.

### Agents and skills

One table for both, filled by a trigger in the database:

| `catalog_revisions` | |
|---|---|
| `id`, `kind`, `item_id` | `persona` or `skill`, and its id. No foreign key, so the history survives the deletion |
| `action` | `first`, `create`, `update`, `delete` |
| `state` | the whole row as JSON, without `id`, the dates and `sort_order` |
| `changed` | the names of the changed fields |
| `user_id`, `reason` | who and why, if the writer said so |
| `created_at` | |

- **A trigger, since it can't be forgotten.** Agents change in `db.create_persona()`, `update_persona()` and `delete_persona()`, but also when a skill is renamed or deleted (`skills.py`), when an MCP server is deleted (`mcp/store.py::delete_server`), and in steps that a new version runs once. A fork's own code is covered as well. The app has such a trigger already, `create_message_memory_vault_trigger`. [V]
- **Who and why** come through `set_config('app.user_id', …, true)` in the writer's transaction. Without it both stay empty, and the revision is still there.
- **The first revision** of what exists is made by the start, only where there is none.
- **Tried** in a disposable database with the app's real functions: 16 of 16 checks ([SQL](research/agent_clinic/catalog_revisions_trial.sql), [script](research/agent_clinic/catalog_revisions_trial.py)). A second start adds nothing, saving the same values adds nothing, a changed order adds nothing, renaming a skill gives a revision for the skill and the agent, and the user doesn't leak into the next transaction. [M]

**Going back** (with the page, package 4) makes a new revision with the old behaviour: prompt, variables, description, tools, skills, MCP servers, memory switches, image, speech, and the name if it is free. **It never brings back who may use the agent** (`public`, `available_to_guests`, `enabled`, `hidden`, `created_by`), so undoing a prompt can't show an agent to guests again. Skills and servers that no longer exist are left out, and the dialog says which. If the agent's own memory would be switched, the dialog asks separately. A version is visible to whom the agent was visible then, by the rule of `persona_of_another()`.

### Runs of the background jobs

One row per call of `run_memory_agent()`: for the review one per part of a chat, for the consolidation one per memory and night.

| `memory_runs` | |
|---|---|
| `user_id`, `vault`, `kind` | whose memory, which one, `review` or `dream` |
| `status`, `error` | `running` before the model starts, then `done`, `failed`, or `interrupted` (what a restart left running) |
| `chats` | `[{id, first, last}]`: which messages of which chats it really read |
| `memory_revision` | the memory it started from |
| `prompt`, `model`, `usage`, `app` | the exact system prompt; model id and name; tokens; the app's version |
| `steps`, `closing` | thinking, tool calls and results in the format of `messages.agent_steps`; the last line |
| `started_at`, `ended_at` | |

The transcript the model read isn't stored, only which messages it had, so a run holds no copy of a chat beyond what its thinking and closing line quote.

`kb_note_revisions` gets two empty-by-default columns, `memory_run_id` and `message_id`. Then every line leads to the run or the answer that wrote it. They are set in one place, `_add_revision()`, from two new fields of `Writer`.

**Thinking is kept in full.** It was the best lead in the first case and is the only part that can't be recovered. The thin alternative (Q8) would save little: the owner's instance has had 25 consolidations in 25 days and about 190 review runs (Q3 P2, P5).

**Where a line comes from is calculated when it is asked for,** by following the revisions back: each memory tool changes at most one line per revision, so a replaced line leads to its earlier wording. This needs no table and works for the past. On the owner's largest memory it takes about 50 ms to load and 41 to 162 ms to follow (Q9 [V]). For 7 of the 43 lines there is no earlier wording. For those only the night's chats can be named, once runs are recorded.

### What deleting does

The owner wants both as a best effort, not as a guarantee.

**A chat is deleted:** every run that read it loses `steps` and `closing`; the row stays and says why it is empty. This can be traced, since each run lists its chats: `delete_conversation()` empties the runs whose `chats` contain the id, in the same transaction. Side chats that are deleted with a chat go the same way. A run that is still going when a chat it read is deleted looks again before it stores its thinking. A night that read other chats too loses its thinking as well; that is the smaller part: the median night reads one chat, the fullest read five (Q3 P2).

What this doesn't reach, and isn't meant to: the lines in the memory and the notes, which stay on purpose, as today; a later run that quotes such a line; and backups.

**A memory or a note is deleted for good:** a run goes with it only if nothing else that it wrote is left. `delete_note()` looks at the runs its revisions name and deletes those that no revision of another note names. With the memory go also the runs that wrote nothing. A run belongs to exactly one memory (one per knowledge base and night, one per reviewed part of a chat), so it never has to be split between two.

**In practice most runs will stay when only the memory is deleted:** on the owner's instance 22 of 25 nights and 64 of 78 reviews (counted per chat and day) wrote to the memory and to a note as well, mostly the journal or a topic's note. [M] They go once those notes are deleted too. Until then they hold the memory's text of that time in their `prompt`.

### Archiving a chat (package 6)

The owner's idea of 2026-12-31: a chat leaves the sidebar, and everything it left behind stays. **Today the choice is only between keeping a chat in the sidebar and deleting it.** Deleting keeps the memory's lines too, but takes away what they rest on: the page then says "in a deleted chat", and the clinic has nothing to look at. Archiving is the answer to that, and it makes the best effort above enough, since a chat is then only deleted when it really should be gone.

- **What it is:** `conversations.archived_at`, empty for all chats today. **Archive** stands in a conversation's menu above **Delete**, and the question before deleting offers it as well.
- **What stays:** messages, files, side chats, the story, what the answers were told, the runs that read it, and every line's way back to it. The review still reads what it hasn't read yet.
- **Where it can be found:** in a list "Archived chats" and by **Search chats**, marked as archived. The agents' search over past chats finds it as before. (Recommended, not decided.)
- **How it comes back:** **Bring back** in its menu, or a new message in it.
- **The seam:** the column in `schema.sql` and `tables.py`; `update_conversation()` and its `PATCH` route; `conversation.ts` with its models, so it syncs to every device; `visibleConversations$` in `chat-state.service.ts` for the sidebar; the menu in `conversation.component.html`; `chat_search.py` returns the mark. An older version of the app ignores the field and shows the chat.
- **To look at before building:** where the list stands (a mockup), menu or swipe on a phone, guests, and whether a conversation file carries the mark (recommended: no).

### What the user sees (package 4)

- **What it was told,** opened from the details under the model's name on an answer: the parts with their share of the tokens, each opened on a tap; tools; settings; model and host; and for the history how many messages went along and whether they were changed since. A part that is the same as in the answer before says so, and a changed one shows the difference. The raw text can be copied. Answers without a record don't have the entry. On a device in family mode it isn't offered.
- **History of an agent or skill** on the Agents page: the versions with who and when, the changes or the full text, and going back. Today the last one to save wins silently, so saving gets a check of the version it was based on (409).
- **Where a line comes from, and what the job did last night,** on the Knowledge base page.
- **Differences** with the package `diff` (jsdiff 10.0.1, BSD-3-Clause; about 4.3 kB compressed, Q6): lines first, then the words of a changed line, in one column, marked with `<ins>` and `<del>` and by more than colour.

Mockups come before any of it.

## The seam

| Where | Change |
|---|---|
| `backend/api/messages.py` | `stream_generate`: build the record before `run_agent()`, from `_answer_parts()`; put it in the fields of `store()`. `_answer_context()` stays as it is, since other callers unpack its six values |
| `backend/services/answer_record.py` | **New:** cut positions, hashes, the texts' insert, the check "changed since". One function computes the history's hash for both the record and the page |
| `backend/services/conversation_history.py` | Says how many of the newest messages went along. `fit()` keeps the newest ones without gaps, so a number is enough |
| `backend/llm/openai_chat.py`, `openai_responses.py`, `anthropic_chat.py` | The settings they send, given back by the function that sends them; the host from the response's headers |
| `backend/llm/agent_loop.py` | Hands the host on |
| `backend/database/db.py` | `request` in `ANSWER_VERSION_COLUMNS`, `_version_values()`, `create_agent_message()`, `store_answer_version()`; `promote_side_chat()` also copies the texts; `delete_conversation()` empties the runs that read the chat |
| `backend/services/memory_review.py`, `memory_dream.py` | `run_memory_agent()` writes the run and collects its steps |
| `backend/services/knowledge_base.py`, `backend/llm/tools.py` | `Writer.memory_run_id` and `message_id`, set in `knowledge_base_tools()`, written by `_add_revision()`; `delete_note()` deletes the runs that nothing else names |
| `backend/catalog/service.py`, `services/skills.py`, `services/mcp/store.py` | The user and the reason for the trigger |
| `schema.sql`, `tables.py`, `db_init.py` | Three tables, one trigger with its function, four columns; `EXPECTED_TABLES` and `drop_order`. New columns of `kb_note_revisions` stand after the block that creates it |
| `docker/backend.Dockerfile`, `.github/workflows/docker-build.yml` | `APP_VERSION` |
| Package 4: `src/app/chat-ui/chat-ui-message/`, `catalog-admin/`, `knowledge-base/` | The three views; dialogs loaded only when opened, as `story-opener.service.ts` does |

**Reused as they are:** the way an answer's versions move, the format of the steps and the component that shows them, the history of the notes as the pattern for the agents' one, `persona_of_another()`, and `migrate_schema()`, which adds the columns.

**Not a second version of something that exists:** `conversation_memory_snapshots` keeps the memory in use and is overwritten on purpose, for the provider's cache. `message_tool_records` keeps what the tools returned. Neither has the prompt, the definitions or the settings. The three old answer endpoints (`/generate`, `/regenerate`, `/send-and-generate`) have no callers in the app and get no record.

## Work packages

Each can be released alone. Packages 1 to 3 have no page.

| # | What | Gate |
|---|---|---|
| **1. What each answer was told** | `prompt_texts`, the column `request`, the app's version, the host | In `answer_versions_test.py`: text, tools and settings of the record equal what the fake server received, for a finished, stopped, failed and regenerated answer, and after a switch and a deletion. In `side_chats_test.py`: the same after **Make it a conversation**. An answer whose record can't be written is stored all the same. Guests and a story's builder leave none. No key or address in any record. Measured on the longest chat of the local copy: under 20 ms per answer (a target, not measured yet) |
| **2. Agents and skills** | `catalog_revisions` and its trigger, who and why | The 16 checks of the trial as a test in `skills_test.py`, and the catalog's import and an MCP server's deletion through the real app. `app_init --prod` twice gives one first revision each |
| **3. Background runs** | `memory_runs`, the two columns of `kb_note_revisions` | In `knowledge_base_test.py`: a row per part and per night with thinking, tool calls and the chats read; a failure; a restart in between; every revision names its run or its answer; deleting a chat, also while a run reads it, and deleting the memory or a note do what [What deleting does](#what-deleting-does) says |
| **4. The views** | What it was told; the agents' history with going back; a line's origin and the runs | A clickable mockup for desktop and phone first, seen by the owner. Then live in the browser: for a real answer the text shown equals the stored one; after an earlier message is edited, the view says so; going back never changes who may use an agent (test) |
| **5. The consolidation names its chats** | Numbers for the chats in its transcript and an argument for the source on its memory tools | First a script on invented nights with 1, 3 and 5 chats and known origins. Built only if at least 9 of 10 lines name the right chat; the number is a proposal |
| **6. Archiving a chat** | `conversations.archived_at`, the menu, the list, the search's mark. Needs none of the others | A mockup of the list first. Tests: archived on one device, gone from the other's sidebar after its sync; the search and the agents' past chats still find it; a new message brings it back; its lines in the memory still lead to it; **Make it a conversation**, the story and deleting work on an archived chat. Live on desktop and phone width |

Packages 1 to 3 touch `messages.py`, `db.py`, `schema.sql`, `tables.py` and `db_init.py`, where the work on stories has been going on in the same checkout (its last commit there: `8f32504`). Look at `git status` first and commit by hunk.

## What can go wrong

| Failure | Handled by |
|---|---|
| Recording breaks or slows an answer | Its own transaction, `try/except` with a log line, a measured limit in the gate |
| A record stands with the wrong version of an answer | Its `time`; the gate switches, regenerates and deletes versions |
| The record says something else than was sent | It takes the same objects that go to `run_agent()`; the gate compares with what the server received |
| A later function changes the prompt in the middle, and the cut positions are wrong | A test over all combinations of parts: each part's text starts where the part before ends. The whole text stays right in any case |
| The page shows a history the model never got | The hash; "changed since" instead of a silent guess |
| A text has a NUL character, which Postgres refuses | The record is left out and logged |
| A secret ends up in a record | Settings are a list of allowed names. `ModelConfig` also holds the key and headers and is never written as a whole. A prompt with a secret in it is stored, as the agent's prompt itself is |
| Texts outlive a deleted chat | They belong to the chat and go with it. This is why they aren't shared between chats |
| Quotes from a deleted chat stay in a run's thinking | `delete_conversation()` empties it, as far as [What deleting does](#what-deleting-does) goes |
| The trigger fails and with it saving an agent | It only copies the row. Its function has no condition that can fail on a new column [M] |
| The nightly job's row can't be written | The run fails and its period stays open, so the next night takes it again |
| A run stops halfway | `interrupted`, set at the next start |
| MCP servers with large definitions fill the table | About 38 kB per distinct text [I], once per chat and change. The size is checked four weeks after the release |
| The records exist and nobody looks | Package 4 comes before anything else of the clinic |

## Proof, rollout and the way back

- **Tests:** the gates above, in the existing scripts with their own databases. `python -m backend.llm.tests.run_all` for the settings and the host of all three APIs.
- **Live:** ten answers in the browser with different models (OpenAI's two APIs, Anthropic, Cortecs), an agent with MCP servers, one Stop and one Regenerate. Each record is compared with the server's log of the request.
- **Rollout** as for every release: `app_init --prod` twice on a restored copy, the demo, `pg_dump -Fc`, the private instance. Everything is additive: new tables, and columns that are empty for old rows.
- **The way back** is the image before. The older version ignores the new tables and columns. The trigger goes on writing revisions, which does no harm. An answer that the older version regenerates or switches keeps the record of the version before [V]; its `time` gives that away, and it isn't shown.
- **After four weeks:** the size of the three tables, and how many answers have no record and why.

## Alternatives that lost

| Alternative | Why not |
|---|---|
| **Texts shared by all chats under their hash** (the draft; the closest one) | Half the size (2.1 against 3.9 MB), but nobody owns a text. It needs a table of who uses it and a cleanup that must never be wrong, or private texts stay after their chat was deleted. 1.8 MB in 60 days isn't worth that |
| A full copy per answer | The simplest. 19.1 MB in 60 days, and more with MCP servers, in a database of 44 MB |
| A table `message_requests` instead of a column | Every move of a version (regenerate, switch, delete, promote) would need its own code. The column moves with the others |
| Only versions of agents and memory, and rebuilding by time | Exact for 55 % of past answers even for the memory (Q9), blind to releases and MCP servers, and wrong without saying so (Q7 E1–E3 [P]) |
| A helper function for revisions plus a check that all writers use it (Q2) | Needs every writer to be changed, and forks could miss it |
| A tracing system beside the app | Langfuse needs Postgres, ClickHouse, Redis and blob storage (Q7 E14 [P]), would hold private chats a second time, and knows nothing of a memory that writes itself |
| Event sourcing, or the memory in git | A new foundation for the app where three tables are enough (Q7 E19 [P]) |
| **Doing nothing** | Right if a cause always still stands in the code, as in the first case. But agents' prompts are overwritten and the memory turns over about ten times in eight weeks |

## Decided by the owner

| When | Question | Decision |
|---|---|---|
| 2026-12-30 | What comes first? | The monitoring. Diagnosing more habits comes later; the owner knows some, but has to look for the examples first |
| 2026-12-30 | A history of the agents and of the background jobs' runs? | Yes, both |
| 2026-12-30 | The background jobs' instructions, fixed in the code today | The surgeon has to be able to change them. How is decision 4 |
| 2026-12-30 | Agents that share a memory | "Group therapy" is wanted |
| 2026-12-30 | The line behind "Noted, …" | Replaced, committed on 2026-12-31 (`865050b`) |
| 2026-12-31 | 1. A chat is deleted: does the thinking of the runs that read it go too? | Yes, as a best effort. [What deleting does](#what-deleting-does) says what is reached and what isn't |
| 2026-12-31 | 2. A memory is deleted for good: do its runs go too? | Yes, as a best effort. A run that wrote something else as well stays |
| 2026-12-31 | Keeping a chat's traces without having it in the sidebar | [Archiving a chat](#archiving-a-chat-package-6), the owner's idea |

## Decisions for the owner

None of these is needed before packages 1, 2, 3 and 6. The numbers go on from the two that are decided.

| # | Decision | Options | Recommendation | Why | What would settle it |
|---|---|---|---|---|---|
| 3 | "No side-by-side comparison of agents or models" was your decision on 2026-10-30. Does it also cover tests inside a case? | a) no; b) yes | a | It was about a page for comparing answers. A case has to count variants | Your word |
| 4 | Instructions of your own for the background jobs | a) added to the built-in ones; b) replacing them | Test first | Added ones keep later improvements, but may lose against the built-in text where they contradict it (Q8) | A trial with five instructions on the test bench |
| 5 | Applying a treatment | a) a button per proposal; b) directly, with a way back | a | It changes every later chat | Your word, after a mockup |
| 6 | What tests may cost without asking | an amount per case | 1 € | The first case cost at most about 5 € in total | Your word |
| 7 | Which model is the surgeon? | a) any agent the user picks; b) one fixed strong model | a | As with a story's builder | Cases whose cause is known |
| 8 | The names | clinic, patient, surgeon or doctor, file, case | "Clinic" and "case" on the page, plain names in tables and addresses | Most treatments change one line, so "doctor" may fit better than "surgeon" | Your word, with the mockup |

## Later: the clinic itself

This part is the brainstorm in short, with what the research corrected. It isn't ready to be built. The order after package 5: the test bench as a script on real answers, then the patient's page, then the surgeon and cases, then follow-up.

- **The patient** is an agent with the memory it uses. **Its file** has the agent as it is now, a timeline of everything that changed it (its revisions, the runs, releases by the app's version, treatments), and its habits as cases.
- **A case** goes from the complaint with examples, collected with **Add to a case** on an answer, over a yes/no question asked of all past answers, the suspects, a test and a diagnosis to a treatment as a diff that the user approves, and check-ups later.
- **The surgeon** is an agent beside the page, built like a story's builder. Its chats need a marker of their own to stay out of the patient's memory: `conversations.story_of` can't be reused, and an agent picked as builder keeps its memory tools. It sees the thinking, which the agents' own past chat search leaves out. In Anthropic's study reasoning models named a hint they had used in only 25 % and 39 % of cases ([2505.05410](https://arxiv.org/abs/2505.05410)), so thinking is a lead and not proof.
- **The patient can be asked,** but `ask_after_message()` isn't free of traces: after 30 quiet minutes it can replace the chat's memory snapshot.
- **The test bench** takes the recorded request of a real answer, changes one thing, and counts how often the habit shows. It can't be "built as Regenerate does", which uses today's agent and can overwrite the snapshot. It starts from the record, proves with the hash that the request is the same word for word, fakes all tools, and runs the unchanged request first. Answers to one message aren't independent of each other, so several different examples count for more than many repeats ([2411.00640](https://arxiv.org/abs/2411.00640)). The words "clear" and "unclear" need a rule that is written down before the test. In a chat of 60,000 tokens, six variants with 10 answers each send 3.6 million tokens: about 10 € with Kimi K3, or about 2 € if each variant's first answer runs alone and the others read the provider's cache (list prices, calculated).
- **When two lines say the same, removing one shows nothing,** as the authors of ContextCite warn ([2409.00729](https://arxiv.org/abs/2409.00729)). A scan by blocks comes first: the app's sections, the agent's prompt, the memory, the notes it read, its earlier answers. Then the guilty block is halved until the line is found. A chat's own history is always a suspect, since models carry their style forward ([2602.24287](https://arxiv.org/abs/2602.24287)).
- **A diagnosis that sounds right says little.** In ReplayRCA the models whose diagnoses agreed most with the consensus were often not the ones whose fixes worked, so a fix is run against a placebo ([2610.41025](https://arxiv.org/abs/2610.41025)).
- **Places to treat:** a memory line or a note, the agent's prompt (admins), the instructions of the background jobs, and the app's own prompt, where the clinic can only report. A model's effort is a setting of the catalog and applies to everybody.
- **Aftercare:** what was derived from a removed line lives on in other notes, summaries and running chats ([2609.04875](https://arxiv.org/abs/2609.04875), [2608.10502](https://arxiv.org/abs/2608.10502)). The surgeon lists it.
- **The background jobs** get instructions per memory, since a deleted bad line can come back the next night.
- **Group therapy:** a change to a shared memory names every agent it reaches and is tested with each. A habit that all agents have points to the app or the shared memory, one that follows the model to the model, and one that a single agent has to its prompt or its own notes.
- **The weekly check-up** (`docs/memory_checkup.md`) becomes the routine visit and is built on this.
- **Vital signs** over time in the patient's file: the memory's size against its limit, lines changed per night, the share of lines without a known origin, the length of answers, and how often each known habit shows up.
- **More ideas:** solved cases as a test set before a new prompt or model goes live; keeping good habits on purpose; a second opinion from another model that doesn't see the first diagnosis; a twin of the patient to chat with before a treatment; each morning what the consolidation changed, with undo; finding lines that change no answer, since the shared memory is at 94 % of its limit.

**What others do:** no tool was found that covers the way from a habit over its cause in a memory or prompt to a tested change. SillyTavern shows the prompt behind a reply, as long as it is still stored in that browser. Langfuse and LangSmith open a recorded call to edit and run it again, for developers. Letta shows an agent's context and memory. Of six memory systems whose code was read in a study, none that merges entries records which ones it merged ([2612.15556](https://arxiv.org/abs/2612.15556)).

## Out of scope

- Everything under [Later](#later-the-clinic-itself), and changing anything automatically.
- Rebuilding the prompts of old answers. It can be added to the view later: the memory with its certainty, never the agent's prompt.
- A history of models and MCP servers. The same trigger could cover them with one line each.
- Records in conversation files.

## Corrections to the draft

The version before is `38e8355`.

1. "For 70 % of them nothing leads to the chat behind them" (What influences an answer): of the 43 lines last worded by the consolidation, 33 lead to a chat through earlier revisions, 3 to an edit by the user, and 7 have no earlier wording. [V] Q3, Q8
2. "The history itself is already stored" (History): only until something in it is edited, inserted, deleted, switched or summarized. [V] `backend/api/messages.py`, `db.py`
3. "Agents are written in two places only" (History): also when a skill is renamed or deleted, an MCP server is deleted, an agent is deleted, and by steps of a new version. [V] `skills.py`, `mcp/store.py`, `db.py`
4. "`prompt_texts` under its hash", shared by all answers (History): texts belong to their chat. [M] sizes, [V] deletion
5. "Built as Regenerate does" (The test bench): Regenerate uses today's agent and can overwrite the memory snapshot. [V] `_answer_parts()`, `memory_snapshot.py`
6. "The line causes most of it" (The first case): for Kimi K3 (30 to 11), not for GLM-5.3 (27 to 19). [M]
7. "30 answers per model and variant" (The first case) are five messages answered six times. "10 answers per variant showed a strong effect, 30 were needed for the weaker one" doesn't follow from that. [M] recounted per message
8. "The main cause was neither the model nor a buried memory" (In short): not the model for Kimi K3; and a memory wasn't tested in a real agent. [V] `noted_test.py`
9. `ask_after_message()` "without leaving a trace" (The surgeon): it can replace the memory snapshot. [V]
10. "As the builder's do (`conversations.story_of`)" (The surgeon): the marker means a story and can't be reused, and an agent picked as builder keeps its memory tools. [V]
11. "The model, its effort: per agent and chat" (Where to treat) and the model in the patient's file: agents have no model, and effort is set in the catalog for everybody. [V]
12. "Missing: effort, temperature, host" (What influences an answer): also top_p, the limit, `extra_body`, the API, the provider, and which agent answered. [V] `ModelConfig`, `tables.py`
13. The memory's version of an old answer "can be rebuilt by time, roughly" (same): one certain version for 86 %, the exact text for 55 %. [V] Q9
14. "An answer's menu" (History): an answer has icon buttons and details under the model's name, no menu. [V] `chat-ui-message.component.html`
15. "SillyTavern has a Prompt Itemization icon on every reply" (What others do): only on replies whose prompt is still stored in that browser. [P] its `itemized-prompts.js`

## Where the reports disagreed

- **Trigger or helper function for the agents' history?** Q2 recommended the helper with a check, Q8 the trigger. Tried in a database with the real functions, the trigger passed every check and needs no writer to change.
- **Texts shared by hash or per chat?** Q1 and Q5 followed the draft and added a cleanup, Q8 wanted them to go with the chat. Measured, the difference is 1.8 MB in 60 days, so per chat.
- **A table or a column for the record?** Q1 kept the table, Q8 a column. The code moves the columns in `ANSWER_VERSION_COLUMNS` by itself, so the column.
- **Runs in full or thin?** Q3 full, Q8 a thin row. Full, because the thinking can't be recovered; emptying it when a chat is deleted answers Q8's concern.
- **A page first, or recording first?** Q8 wanted no page in the first package. The records come first, and the view directly after.
- **How many lines lead to a chat?** Q3 and Q8 count 33 of the 43 lines from the consolidation. Q9 counts all 61 lines and all authors: 53 (87 %) lead to a chat. Both hold.
- **Refer to the memory's revision, or keep its text?** Q9 suggested the revision's id, which is smaller. The text stands in the prompt anyway, and a deleted note would leave a gap.

## Side-findings

Raised by the reports, not checked again and not fixed, unless marked.

- `--force-reset` doesn't drop some newer tables (skills, MCP servers, memory snapshots), and `EXPECTED_TABLES` doesn't check them (Q2, Q3; the lists read again: true).
- The token indicator and the shown system prompt of manual editing can replace the chat's memory snapshot, which costs the provider's cache (Q1, Q8, Q9).
- **Make it a conversation** doesn't copy the notes about memory changes (`message_memory_notes`) (Q1).
- `docs/model_catalog_api.md` and `docs/answer_versions.md` say that a stopped answer has no tool record. Since `a9c706a` it has one (Q1, Q4).
- The three old answer endpoints are still served, and `/generate` takes a system prompt from the client (Q1).
- A seeded agent or skill that was renamed comes back under its old name (Q2).
- A private agent whose creator is deleted becomes everybody's (Q2).
- A consolidation whose database calls fail still counts as done (Q3).
- `docs/user_management_implementation.md` is an old plan, and `application.log` grows without rotation (Q4).
- `--theme-error` and `--theme-success` are used but defined in no theme (Q6).
- The note about memory changes tells a reworded line as one removed and one added (Q6).
- A NUL character in a tool's result would lose the answer, and `delete_user()`, which has no caller, would fail (Q8).
- 149 answers in 8 chats carry the memory of an agent that was made after them (Q9).
- A snapshot can be taken again while the first answer after a pause is still being written (Q9).

## Sources

Reports in [research/agent_clinic/](research/agent_clinic/), all of 2026-12-30:

| Q | Report | About |
|---|---|---|
| Q1, Q2, Q3 | [seams_1](research/agent_clinic/agent_clinic_research_seams_1.md), [seams_2](research/agent_clinic/agent_clinic_research_seams_2.md), [seams_3](research/agent_clinic/agent_clinic_research_seams_3.md) | The request behind an answer; agents and skills; the background jobs |
| Q4 | [trail](research/agent_clinic/agent_clinic_research_trail.md) | What was decided and tried before |
| Q5, Q6 | [reference_storage](research/agent_clinic/agent_clinic_research_reference_storage.md), [reference_display](research/agent_clinic/agent_clinic_research_reference_display.md) | Storing repeating texts; showing differences and prompts |
| Q7 | [framing](research/agent_clinic/agent_clinic_research_framing.md) | How others solved the problem |
| Q8 | [adversary](research/agent_clinic/agent_clinic_research_adversary.md) | Why the draft would fail |
| Q9 | [live_probe](research/agent_clinic/agent_clinic_research_live_probe.md) | Sizes and rebuilding, measured on real data |

Outside sources the design leans on: Google's [Rules of Machine Learning](https://developers.google.com/machine-learning/guides/rules-of-ml) (rules 29 and 31), MediaWiki's [page history](https://www.mediawiki.org/wiki/Help:History), OpenTelemetry's [GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai), the logging of the tool [`llm`](https://llm.datasette.io/en/stable/logging.html) (each text once under its hash), [jsdiff](https://github.com/kpdecker/jsdiff). The papers under [Later](#later-the-clinic-itself) are recent preprints, read in part through summaries.

Read again or tried for this note, at `38e8355`: `stream_generate`, `_answer_parts()`, `prompts.py`, the three adapters, `store_answer_version()`, `promote_side_chat()`, `delete_conversation()`, `init_tables()`, `run_memory_agent()`, `knowledge_base.py`; the trigger in a disposable database (again on 2026-12-31, with the script now in the repository); the sizes per chat on a local copy of the owner's instance, read only; Cortecs' response headers with two tiny calls.

**Refinement record (2026-12-30).**

- **Tier:** M, because it adds tables and touches the answer path, the background jobs and three places of the app's pages.
- **Agents:** 9 in one wave: 3 seams, 1 trail, 2 reference, 1 framing, 1 adversary, 1 live probe.
- **Tokens:** 2,633,555 by the agents. **Wall-clock:** about 23:17 to 23:45.
- **Corrections:** 15. **Decisions:** 8, two of them answered on 2026-12-31. **Side-findings:** 14.
- **Checklist:** passed after the first synthesis, without a second round.
