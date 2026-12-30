# agent_clinic: seams report 3 (Q3)

- **Question:** Where and how is one run of the memory review and of the nightly consolidation recorded, so that any line of the memory or a note leads to the run that wrote it and to the chat it came from? Can the consolidation name the chat for each line it writes?
- **Lens:** Seams
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 38e8355 (develop). Other sessions had uncommitted changes in the checkout (the story feature, one line of `prompts.py`). None touches the code this report rests on.
- **Searched:** `backend/services/memory_review.py`, `memory_dream.py`, `knowledge_base.py`, `hidden_content.py`, `tools/kb_tools.py`, `story/`; `backend/llm/agent_loop.py`, `tools.py`, `tool_record.py`; `backend/api/messages.py`, `knowledge_base.py`, `conversations.py`; `backend/database/`; the Helm chart; the test scripts; the Knowledge base page; `docs/`; the commit messages. A local copy of an instance, read-only, counts only. Graphiti's and mem0's source.

Labels as in the template. **[measured]** marks counts from the [probe log](#probe-log): one instance, one user, seven weeks.

## Answer

**Record a run in a new table `memory_runs`, one row per model run, that is per call of `run_memory_agent()`, which both jobs go through.** The row is made before the model starts and completed when it ends. The run's id reaches the revisions the way author, conversation and agent do today: a field on `Writer`, set in `knowledge_base_tools()`, written by `_add_revision()`, which is the only place that writes revisions [V]. The agent's own saves can point to their answer in the same way, since the message id is fixed before the tools are built [V].

**The consolidation can't name a chat today.** Its transcript gives each chat's title and no id, and its tools have no argument for it [V][T]. A `sources` argument with the numbers of the chats in the transcript, stored on the revision, fits the existing pattern of arguments that only some writers get [V]. Whether models fill it in reliably was not found and has to be tested.

**Much of the past can be traced without any of this.** Every memory tool call changes one line and makes one revision, so the difference between two revisions says which line replaced which [V]. Followed back that way, 33 of the 43 lines that the consolidation worded last lead to a revision with a chat [measured]. What can't be recovered is why a line was reworded, and which chat of a night caused it.

## Evidence

### The life of a run

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | Both jobs run the model through `run_memory_agent()`: the review once per part of a long chat, the consolidation once per knowledge base | [V] | `backend/services/memory_review.py::_review`, `backend/services/memory_dream.py::dream` |
| E2 | It keeps successful writes, the usage and the answer's text. It drops the thinking, failed calls, searches and reads, and the tool record, though `run_agent()` yields all of them | [V] | `memory_review.py::run_memory_agent`, `backend/llm/agent_loop.py::run_agent` |
| E3 | What is left (`ReviewResult`, `DreamResult`) goes to the log, to the answer of `POST /api/kb/review` and to the job's output. Nothing is stored | [V] | `memory_review.py::ReviewResult`, `memory_dream.py::main`, `backend/api/knowledge_base.py::review_conversation` |
| E4 | Stored state is only a cursor: `memory_dreams` has one row per user and knowledge base, overwritten each night, and a chat has `memory_reviewed_until` and `memory_review_failed_at` | [V] | `backend/database/db.py::set_memory_dream`, `::set_memory_review` |
| E5 | Each part of a long review is a fresh model run with the memory as it is then. The mark moves after each part, so a failure in part 3 keeps parts 1 and 2 | [V] | `memory_review.py::_review` |
| E6 | `result.usage` adds up over all parts, so a row per part needs its own `Usage` | [V] | `memory_review.py::run_memory_agent` |
| E7 | A failed model call still yields its usage before the error, and what it had already written stays. The log line of a failure leaves the usage out | [V] | `agent_loop.py::run_agent`, `memory_review.py::_review` |
| E8 | A failed review is tried again after 60 minutes, and the chat stays due for 7 days. "Not available" follows the same hourly rhythm | [V] | `memory_review.py::RETRY_MINUTES`, `backend/config.py::MEMORY_REVIEW_MAX_AGE_DAYS` |
| E9 | A failed consolidation covers the same period again the next night. The Kubernetes job itself isn't repeated (`backoffLimit: 0`) and is stopped after an hour by default | [V] | `memory_dream.py::dream_due`, `helm/advanced-llm-chat/templates/memory-dream.yaml`, `values.yaml` |
| E10 | If the process is stopped mid-run, no code records it: both jobs catch `Exception`, which a cancellation isn't, and the mark stays where it was. The next run reads the same messages again, with the first one's changes already in the memory | [V] for the code, [I] for the effect | `memory_review.py::_review`, `memory_dream.py::dream`, `backend/main.py::lifespan` |
| E11 | No model runs for `joined`, `not_available` and `nothing_new`. "Nothing to save" is different: a model ran, and the status is `done` without changes | [V][T] | `memory_review.py::_review`, `knowledge_base_test.py::test_memory_review`, `::test_saves_only_when_told` |
| E12 | A review on request runs the same code under the same lock | [V] | `memory_review.py::review_conversation` |
| E13 | A regenerated answer moves the mark back, so one message can be read by several reviews | [V] | `db.py::store_answer_version` |

### How a writer gets into a revision

| # | Finding | Label | Source |
|---|---|---|---|
| E14 | `knowledge_base_tools()` builds one frozen `Writer` (user, author, conversation, agent, vault, …) and binds it to all six writing tools. `_add_revision()` copies it into the row. No other code inserts revisions | [V][T] | `backend/llm/tools.py::knowledge_base_tools`, `backend/services/knowledge_base.py::Writer`, `::_add_revision`, `backend/llm/tests/test_tools.py` |
| E15 | The consolidation passes `{"id": None, "persona_id": vault or None}`, so its revisions have no chat | [V] | `memory_dream.py::dream` |
| E16 | An answer's id is set at the start of `event_generator()` and passed down as `answer_id` as far as `_group_tools()`, which gives it to `web_fetch` and not to the knowledge base tools | [V] | `backend/api/messages.py::stream_generate`, `tools.py::_group_tools` |
| E17 | The answer is stored only when it ends, so a pointer to it can't be a foreign key. `story_versions.message_id` already does this, with that reason in its comment | [V] | `messages.py::stream_generate`, `backend/database/queries/schema.sql` (`story_versions`) |
| E18 | A regenerated answer keeps its id, so the id alone doesn't say which version saved. The revision's time against the versions' times does | [V] | `db.py::store_answer_version`, `message_alternatives` |
| E19 | Existing agent saves can be traced by time already: 265 of 272 fall into an answer whose steps show that write (`metadata.kbNote`, within three seconds). For 7 no step was found | [measured] | P5 |

### Where a line comes from

| # | Finding | Label | Source |
|---|---|---|---|
| E20 | Every revision holds the whole text. Each memory tool call changes at most one line and makes one revision: `memory_add` adds one, `memory_remove` removes one, `memory_replace` does both. Only an edit on the page can change several at once | [V] | `knowledge_base.py::memory_add`, `::memory_replace`, `::memory_remove`, `::_change_memory` |
| E21 | The data agrees: of 656 revisions by agent, review and consolidation, none added or removed more than one line | [measured] | P3 |
| E22 | "The first revision that has this line" finds only its last wording. For 43 of 61 lines that is the consolidation, and the search would stop there. Following each replacement to the line before it reaches a revision with a chat for 33 of the 43 | [measured] | P4 |
| E23 | Of the other 10, 3 end at an edit by the user and 7 at a line the consolidation added itself | [measured] | P4 |
| E24 | A merge of three lines is one replacement and two removals, in separate revisions. Nothing ties them together except that they are close in time. A run id would | [V] | `tools.py::knowledge_base_tools` (`memory_replace`), `_change_memory` |
| E25 | Reading 657 revisions with 10.9 million characters took 33 ms, and finding the first revision of every line 12 ms. With a regular expression on every line it was 424 ms | [measured] | P6 |

### Naming the chats

| # | Finding | Label | Source |
|---|---|---|---|
| E26 | The transcript heads each chat with `### <title>`. No id, so two chats with the same title can't be told apart | [V][T] | `memory_dream.py::_transcript`, `knowledge_base_test.py::test_memory_dream`, `::test_hidden_api_and_agents` |
| E27 | These four tools already have arguments that only some writers get: `hidden` on all four for an agent that marks content, `files` on the two note tools for an agent in a chat. A third of this kind needs no new mechanism | [V][T] | `tools.py::knowledge_base_tools` (`files_param`, `hidden_param`), `test_tools.py` |
| E28 | The check of arguments drops unknown ones, turns `["1", "3"]` into numbers and takes a list sent as JSON text. A missing required argument is refused with a message, an empty list isn't "missing" | [V] | `tools.py::_check_arguments` |
| E29 | The app already gives a model numbers in place of ids: a story's builder sees `[12.3]` for a paragraph, and the message ids are stored | [V] | `backend/services/story/transcript.py` |
| E30 | If the period doesn't fit the window, messages are shortened and the oldest left out. So the chats of the period are not always the chats that were read | [V] | `memory_dream.py::_transcript` |
| E31 | "The night's chats" is often not precise enough: the median night had 1 chat and the largest 5, but 24 of the 43 lines come from a night with 5 | [measured] | P2, P4 |
| E32 | The project had the idea before: "the journal could name it, so `chat_read` can open the source of a line" | [V] | `docs/past_chats.md`, "Later" |

**Evidence on weaker models** is thin. For it: DeepSeek V4.1 Flash, DeepSeek V4 Pro and Claude Haiku 5.5 used the optional `files` argument of `kb_write` correctly in single live tests [V: `docs/generalization_refactor.md`, the item on files in notes]. Against it: numbers and lists arrive as strings often enough that the code handles it [V: `tools.py::_check_arguments`], and models often skip an optional step, such as loading a skill [S: `docs/skills.md`, citing Vercel and others]. Gemma 4 was never tried with the past chat tools [V: `docs/past_chats.md`].

### Deletion, upgrades

| # | Finding | Label | Source |
|---|---|---|---|
| E36 | Deleting a chat deletes its messages, steps and tool records with it. Revisions keep its id, and the page then says "in a deleted chat" | [V] | `schema.sql`, `db.py::delete_conversation`, `note-history.component.html` |
| E37 | Deleting a user deletes notes, revisions and `memory_dreams` | [V][T] | `schema.sql`, `knowledge_base_test.py::test_deleting_a_user_deletes_the_notes` |
| E38 | The CronJob waits for Postgres, not for the migration, and never creates tables itself. During an upgrade it can start with a new image on an old schema | [V] for the parts, [I] for the case | `memory-dream.yaml`, `_helpers.tpl` (`llmchat.waitForPostgres`), `main.py::lifespan` |
| E39 | If a revision couldn't be written then, the tool call would return an error to the model, the run would still end as `done`, and the period would count as covered. That night would be lost silently | [I] from the code | `agent_loop.py::_run_tool`, `memory_review.py::run_memory_agent`, `memory_dream.py::dream_due` |
| E40 | The other way round is harmless: an old image leaves a new nullable column empty | [I] | `knowledge_base.py::_add_revision` |
| E41 | `app_init --prod` adds missing columns before it creates missing tables. A column that references a new table would fail there | [V] for the order, [I] for the failure | `backend/database/db_init.py::initialize_database`, `::migrate_schema`, `::parse_schema_columns` |

### How others keep the origin

| # | Finding | Label | Source |
|---|---|---|---|
| E42 | Graphiti keeps the ids of its sources on every fact (`episodes`). When a new fact turns out to be a duplicate, its sources are added to the existing one's | [P] | https://github.com/getzep/graphiti/blob/main/graphiti_core/edges.py, https://github.com/getzep/graphiti/blob/main/graphiti_core/utils/maintenance/edge_operations.py |
| E43 | mem0's history table has the old and the new text of a memory, the event and an actor, but no column for a conversation or a run | [P] | https://github.com/mem0ai/mem0/blob/main/mem0/memory/storage.py |

## Probe log

A local copy of an instance in the development Postgres, `default_transaction_read_only=on`, `SELECT` only, through `psql` and a throwaway Python script outside the repository. No setup, nothing to tear down.

| # | Query | Result |
|---|---|---|
| P1 | Revisions by author, with and without a conversation | review 581, consolidation 286, agent 273, user 101. The consolidation's and the user's have no conversation, all others do. The shared memory has 657 of them |
| P2 | The consolidation's revisions split where nothing happened for 60 minutes, and the chats with messages between two runs | 25 runs on 25 days, all in the same hour, the longest 479 s. The split is the same at 15 and at 240 minutes. Median 6 changes, at most 73. Chats per night: median 1, at most 5, by today's agents and chats |
| P3 | Lines added and removed per revision of the shared memory | Review: 219 replaced, 67 added, 21 removed, 2 without a changed line. Consolidation: 193, 24, 37. Agent: 55, 35, 3. User: one edit, 8 added and 12 removed |
| P4 | Each line of today's memory followed back through replacements | Last worded by the consolidation 43, review 10, agent 4, user 4. Of the 43: 33 reach a chat, 3 end at the user, 7 at the consolidation. Depth: median 3, at most 17. The nights of those 43: 24 lines with 5 chats, 3 with 3, 11 with 2, 4 with 1, 1 with none found |
| P5 | Agent saves matched to the newest answer that began before them | 265 confirmed by a step, 7 without one, 1 chat deleted. The review's changes, split at 10 minutes, give 191 runs in 52 chats |
| P6 | Time on this machine; size of the steps of stored answers with more than five steps | 33 ms loading, 12 ms or 424 ms scanning. Steps: median 25,544 characters, at most 151,124 |

A followed chain shows that one line took another's place. Whether the two say related things was not read.

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| The review made 581 changes, the consolidation 286, the agents 273, the user 101 (What influences an answer) | Yes | [measured] | P1 |
| "The review and the agents name the chat, the consolidation doesn't" | Yes | [V][measured] | E14, E15, P1 |
| "43 of the 61 lines … have their present wording from the consolidation" | Yes | [measured] | P4 |
| "so for 70 % of them nothing leads to the chat behind them" | **No.** For 33 of the 43 the replacements lead to a chat. Of the other 10, 3 lead back to the user's own edit, so 7 of 61 lines have no origin but a night | [measured] | E22, E23 |
| 602 different lines in eight weeks | About: 601 here, counted without date and mark | [measured] | P4 |
| "The background jobs leave almost no trace" | Yes: only the revisions stay | [V] | E2 to E4 |
| `run_id` leads a line to "the chats of that night" (History, item 2) | Yes, but on a night with several chats not to the one | [V][measured] | E31 |
| One row per run also holds "the chats it read" | Only if the transcript says what it left out | [V] | E30 |
| The first revision that has a line tells where it comes from (`docs/memory_checkup.md`, step 1) | Not enough: for most lines it stops at the last rewording | [measured] | E22 |

## Fit to our constraints

- **Provider caches:** nothing changes in the memory's text or in the agent's tools. Sources live on the revision, and only the consolidation gets the argument.
- **`schema.sql`:** one table and three nullable columns, all additive, and nothing to backfill.
- **CronJob only:** the job keeps its process and writes its rows itself. No new Helm resource.
- **Downstream forks:** one table gets wider, one is new. `memory_dreams` stays as it is.
- **What exists isn't enough:** the page's history shows versions of one note, says "consolidation" without a link, and knows neither lines nor runs. `changes_since()` lists changed notes per author for the consolidation's request. Neither makes the record redundant, but the history does make a first view possible without it [V].

## Not found

- A measurement of how often a model fills in an optional argument correctly over a whole run. Nothing in the project's notes, commits or tests.
- Any case in the project where a model was asked to name its source per line.
- Model, tokens, thinking and closing lines of past runs. They went to the log. Whether old logs still exist wasn't checked.
- Past runs that changed nothing. They left no trace apart from the cursor.

## Recommendation

### The record

1. **`memory_runs`, one row per call of `run_memory_agent()`.** A long review then has one row per part, each with its own request, thinking and tokens.

   | Column | Holds |
   |---|---|
   | `id`, `user_id`, `vault` | `user_id` with `ON DELETE CASCADE`, `vault` as in `memory_dreams` |
   | `kind` | `review` or `dream`, as plain text so that the weekly check-up can join later |
   | `status`, `error` | `running`, `done`, `failed`, `interrupted` |
   | `chats` | `[{"id", "first", "last"}]`: which messages of which chats it really got. No titles, they are looked up |
   | `memory_version` | The revision of the memory it started from, instead of the text |
   | `instructions` | Hashes into `prompt_texts` if item 3 of the note comes with it, else the text without the memory |
   | `model_id`, `model_name`, `usage` | As on `messages`, through `Usage.to_api()` |
   | `steps`, `closing` | The steps in the format of `messages.agent_steps`, so the chat's component can show them, and the last line |
   | `started_at`, `ended_at` | |

   The transcript isn't stored: the messages are there, and `chats` says which. The tool record isn't either: the steps have the arguments in full and the first 1,000 characters of each result.

2. **Which outcomes get a row:** every one where a model ran, so also "Nothing to save" (why it saved nothing is a question the clinic will ask) and failures. Not `joined`, `nothing_new` or `not_available`. Since a failed review repeats hourly for up to a week, a failure without any change should replace the previous such row of the same chat.
3. **Insert before the model starts, as `running`.** The backend marks its leftover reviews `interrupted` at start, and a consolidation does the same for its own knowledge base. In the CronJob a failed insert must fail the run: then an old schema (E38, E39) costs nothing, because the period stays open. In the review the same rule is simplest.
4. **The three columns on `kb_note_revisions`,** all nullable and without foreign keys, as `conversation_id`: `run_id BIGINT`, `message_id BIGINT`, `sources TEXT[]`.

### The smallest change that carries the id

- `Writer`: `run_id` and `message_id`. `_add_revision()`: two more values.
- `knowledge_base_tools()`: parameters `run_id` and `answer_id`. `_group_tools()` passes the `answer_id` it already has.
- `_review()` and `dream()`: start the row, pass its id to the tools and to `run_memory_agent()`, which collects the steps (a step with a known id replaces the earlier one, as in stream-generate) and completes the row in a `finally`.

`message_id` is worth taking along because it costs one line, but it isn't urgent: E19 shows that the past can be traced without it.

### The origin of a line

**Compute it when it is read, don't store it per line.** Load the note's revisions, follow a line through its replacements, and return the chain: every wording with author, time, run and chats. It is fast enough (E25), works for all the history that exists, and can't go out of step with the text.

- **A merge:** show the lines removed in the same run next to the replacement. `run_id` makes that exact.
- **A line's sources** are those of its whole chain, as Graphiti adds them up. So the consolidation needs to name only the chats of its own night, not where the old line came from.
- **Notes** work the same way for appended lines. Where `kb_update` replaced the whole text, only unchanged lines can be followed.

### Letting the consolidation name the chats

- The transcript numbers the chats: `### [2] Sailing plans`.
- `memory_add`, `memory_replace`, `kb_write` and `kb_update` get `sources`, a list of integers: "The numbers of the conversations this comes from. Empty if you only tidied up." Only the consolidation gets it, bound to its map from number to id. The review doesn't need it, since `conversation_id` already says it.
- **Required, with an empty list allowed.** A forgotten argument then comes back once with a clear message, while a pattern or a mere tidying has an honest answer. This is a guess until it is tested.
- **An unknown number never blocks a save.** Store the valid ones and say in the result which one was ignored.
- The result and `kb_read` don't show sources to the agent.
- **Test it first,** as a script like `noted_test.py`: invented nights with 1, 3 and 5 chats, the models in use as memory models and one weak one. Count how often `sources` is right, wrong and empty, and whether the runs still write as much as without it.

### Deletion, retention

- **A deleted chat:** empty `steps` and `closing` of the runs that read it, in `db.delete_conversation()`, and keep the rest of the row. Its messages are gone, so quotes from them shouldn't stay in a trace nobody thinks of. This also empties a night's run that read other chats. It is the owner's decision, see below.
- **Size:** at the size of today's long answers (P6), a few hundred runs are some megabytes [I]. No retention rule is needed yet.

### The past

Don't write invented rows. For revisions without `run_id`, the page groups the consolidation's by time (P2) and the review's by chat and time, lists the chats with messages in that period and says that this is a reconstruction.

### Other background work

Leave titles, summaries, speech scripts and stories out: none of them writes to a memory. Summaries do shape answers, but they belong to item 3 of the note, which already names "the summary used".

### Conventions, tests, docs

- In `schema.sql`, `memory_runs` and the `ALTER TABLE kb_note_revisions ADD COLUMN IF NOT EXISTS …` lines go **after** the block that creates `kb_note_revisions`. The other `add_…` blocks stand before it, and there a new database would fail. A partial index on `run_id` goes into `create_indexes`.
- One column per line and no `);` inside a comment of the table: `parse_schema_columns()` reads the file with regular expressions [V].
- `tables.py`, and `EXPECTED_TABLES` and `drop_order` in `db_init.py`.
- Tests: extend `test_memory_review` and `test_memory_dream` in `knowledge_base_test.py` (a row per part, thinking kept, failure, an interrupted run, `sources` with an unknown number), and a new test for following a line through a replacement and a merge. The fake model server can already send reasoning. `test_tools.py` gets the `message_id` of a writer.
- `docs/knowledge_base.md` ("History", "Memory review", "Nightly consolidation"), `docs/past_chats.md` ("Later") and one line in `CLAUDE.md`.

### What to change in the note

- Replace "for 70 % of them nothing leads to the chat" with the numbers above.
- The read-only page of package 2 can show origins from the first day. Package 1 adds why and which chat.
- `docs/memory_checkup.md`, step 1, should follow replacements instead of taking the first revision that has the line.

## New questions

1. How reliably do the models in use fill in `sources`, and does the argument change what they write? Needs a test with real models.
2. For the owner: when a chat is deleted, should the thinking of the runs that read it go too (recommended), or stay as evidence for the clinic?
3. Do the followed chains make sense to a reader, or does a line sometimes replace one on another subject? Needs someone to read a sample of the 33.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| Any database error during a consolidation has the effect of E39 already today: failed writes, status `done`, the period counts as covered | [I] | `agent_loop.py::_run_tool`, `memory_dream.py::dream_due` |
| `drop_order` and `EXPECTED_TABLES` lack `conversation_memory_snapshots`, `skills` and the `mcp_*` tables, so `--force-reset` leaves them and the check doesn't miss them | [V] | `backend/database/db_init.py::drop_all_tables` |

## Confidence

High for the paths in the code, for how the id is carried and for the origin on read: all of it was read, and the last was tried on real history. Medium for the numbers as such, since they come from one instance with one user. Low for how well models will name their chats: nothing was found, and nothing was tested.
