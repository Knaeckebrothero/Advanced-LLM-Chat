# Agent clinic: adversary report 1 (Q8)

- **Question:** Why does the plan in `docs/agent_clinic.md` fail? Above all its package 1 (revisions of agents and skills, runs of the background jobs, what each answer was told, the entry "What it was told"), and what in the later packages would make package 1 the wrong thing to record.
- **Lens:** adversary
- **Date:** 2026-12-30 · **Checkouts:** this repository @ `38e8355` (branch `develop`, one intended uncommitted line in `backend/llm/prompts.py`); the note @ `38e8355`
- **Searched:** the note and its script `noted_test.py`; `backend/api/messages.py`, `backend/llm/`, `backend/services/` (history, memory snapshot, review, consolidation, knowledge base, hidden content, skills, MCP, story builder, answer runs), `backend/database/`, `backend/catalog/`; `docs/knowledge_base.md`, `docs/conversation_file.md`, `docs/memory_checkup.md`; the web for statistics of evals, recording of prompts, prompt injection, SillyTavern's storage
- **What was run:** read-only queries on a local copy of the owner's instance (counts only, see [Probe log](#probe-log)) and two small calculations. No repository test was run. While this was written, another session changed `messages.py`, `db.py` and `schema.sql` in the same checkout; code is cited as of `38e8355`. The first part of the parallel report `agent_clinic_research_seams_1.md` was seen after the findings here were made; nothing here rests on it.

## Answer

Recording is right, but the plan records in a form that would be wrong from its first day, and it argues for part of it with a claim that doesn't hold. **Three things have to change before the first row is written.** First, "the history itself is already stored" is false once a message is edited, inserted, deleted or switched, so "What it was told" would show a history the model never got, without saying so. Second, texts shared by hash belong to nobody, so they outlive a deleted chat. Third, a record is only useful for the later test bench if the request can be rebuilt from it word for word, while the note's bench ("built as Regenerate does") builds from today's agent and overwrites the chat's memory snapshot on the way. The case for recording runs is overstated: of the 43 memory lines said to lead nowhere, 36 can be followed through the revisions already stored, 33 of them to a chat. And the first case, the note's proof, used none of the three records: it needed the stored answers with their thinking, the source code and a script. So package 1 should shrink to what is lost for good (agents' and skills' revisions, the exact prompt, tools and settings per answer, a thin row per run), without a new page, and the test script on real answers should come next, before the read-only file. [V] for the code, measured counts in the probe log, the order is a recommendation.

## Objections

Severity: **blocks** = wrong to build as written; **must be handled** = in the same package; **accept** = known and fine.

### Is the record complete and true?

| # | Objection | Severity | Evidence | What answers it |
|---|---|---|---|---|
| O1 | **The history is not "already stored".** An edit overwrites the text, an inserted message gets an id between two old ones and so appears in the past of later answers, a switched version replaces what later answers were given, a deletion leaves nothing. The note's own table says "missing: the state before an edit", but its section on what to record says the opposite. | **Blocks** the entry "What it was told", not the recording | E1–E4 | Store a fingerprint of the assembled history, with first id, last id and count. When shown, rebuild and compare: "as sent" or "changed since". Never show a rebuilt history as the sent one |
| O2 | **The model's settings are not what was sent.** Claude gets no temperature or top_p whatever the catalog says, effort names are mapped, `extra_body` replaces computed keys. | Must be handled | E5 | Record what the adapter's `request_options()` returns, plus `extra_body` |
| O3 | **Other differences are invisible:** images left out by a limit learned from a refused request, reasoning a provider couldn't decrypt, thinking the API dropped, documents and images read again later, cuts that depend on environment settings. | Accept | E6, E7 | Say in the dialog what it covers: prompt, tools, settings, and whether the history still matches |
| O4 | **A prompt "built for the page" changes the evidence.** `_memory_prompt()` always stores a new snapshot when one is due. It runs for the system prompt shown in manual editing, for the token indicator and for `ask_after_message()`. So looking at a quiet chat replaces the one snapshot that says what its last answer was told, and the note's interview "without leaving a trace" leaves one. | Must be handled | E8 | Record only in `stream_generate`. Give `prompt_memory()` a way not to store, as `with_notes()` has |
| O5 | What is true, against this report's own brief: prompt and tools stay the same for all calls of an answer, and what the loop adds is in the tool record. Tools of MCP servers come live from the server, so only a record can say what they were. | Accept: speaks for the plan | E9 | One record per answer is enough |

### Is it needed?

| # | Objection | Severity | Evidence | What answers it |
|---|---|---|---|---|
| O6 | **The first case used none of the three records.** It used stored answers and thinking, today's agents' prompts, the source and a script with a made-up agent, memory and messages. When the line arrived is answered by git (2026-11-04, with the memory feature). | Must be handled, in the reasoning | E10, E11 | Argue for the record with what can't be rebuilt, not with this case |
| O7 | **"For 70 % of them nothing leads to the chat behind them" is wrong.** Every change of the memory is a revision of its own, and `memory_replace` swaps exactly one line. Followed back, 33 of the 43 lines reach a revision that names a chat, 3 reach the user's own edit, and 7 were added by the consolidation. | Must be handled: correct the note | E12, probe P2 | Show the origin from the revisions. It needs no new table and works for the past too |
| O8 | **A run row adds less than it says.** "The chats of that night" can be listed today from the time of the revisions and the messages before it. What can't be rebuilt: the model, the instructions, what it read, its thinking. For the 7 added lines, a list of a night's chats is still not the chat. | Must be handled: make it thin | E13 | One row: job, memory, period, chat ids, model, app version, status, closing line, tokens. No thinking and no tool results until a case needs them |
| O9 | **The memory of an old answer can be rebuilt well.** Every version is kept, and the snapshot follows a fixed rule (first answer, or 30 minutes without one). The app's own sections are in git. What is truly gone: agents' and skills' texts, MCP tools, the user's values and name in the prompt, settings, and which release was running. The backend doesn't know its own version. | Must be handled | E14, E15 | Those are the package. Add the version to the record; it is the cheapest part and the timeline needs it |

### Costs the note doesn't name

| # | Objection | Severity | Evidence | What answers it |
|---|---|---|---|---|
| O10 | **A failing record would lose the answer.** If it is written in the answer's transaction, an error makes `store("complete")` fail, the handler calls `store("error")`, which fails the same way, and the answer is gone. A NUL character in an MCP server's description is enough: Postgres refuses it, and today that text never reaches the database. | Must be handled | E16, probe P5 | The texts in a savepoint or transaction of their own, errors logged and swallowed. OpenTelemetry's hook for the same purpose does that (E17) |
| O11 | **"Per answer and version" is a moving key.** Positions of versions are renumbered on delete and swapped on switch. | Must be handled | E18 | A small JSON column `request` beside `usage`, listed in `ANSWER_VERSION_COLUMNS`, so it moves with its version in regenerate, switch, delete and promote |
| O12 | **"Two places only" is wrong.** Agents are also changed by renaming and deleting a skill and by deleting an MCP server, in SQL of their own, and once each by two migrations. Deleting an agent isn't mentioned. | Must be handled | E19 | A trigger on `personas` and `skills` catches all, also in downstream repositories. Who changed it comes from a setting of the transaction, NULL otherwise |
| O13 | **A full copy per change copies noise.** An agent's row holds its image as a data URL, its place in the list and its voices. | Must be handled | E20, probe P4 | Only the columns that shape an answer, and only when one of them changed |
| O14 | **An agent has no model.** The file "(prompt, model, tools, memory)", "a new model" in the timeline, and "per agent and chat" don't match the code: the model belongs to the request, the chat or the user's settings. Effort and temperature belong to the catalog's model and reach every agent at once, without history. | Must be handled | E21 | Settings per answer (O2) cover it. Correct the note, or decide that agents get a model |
| O15 | **Growth is not a reason against it.** About 210 different system prompts in eight weeks, near 19,000 characters each, make about 4 MB. The notes' revisions take 13 MB already. | Accept. It speaks against sharing texts by hash across chats: that saves little and costs an owner | E22, probe P3, P4 | One text per chat and hash |
| O16 | **The story builder's prompt holds the whole source chat.** Recording it would copy that chat with every change. | Must be handled | E23 | No records for `story_of` chats |
| O17 | Schema: the first revision is a backfill. `schema.sql` runs at every start in one transaction, and one failing statement aborts the rest. | Must be handled, small | E24 | `INSERT … WHERE NOT EXISTS`, which can run every time |
| O18 | Side chat promotion copies messages, tool records and versions; the texts must come along. Export leaves tool records out already, so records can stay out too. | Accept | E25 | Copy the texts in `promote_side_chat()`; "no record" is honest for imports |
| O19 | Upkeep: a test script with a database of its own, texts in two languages, and changes in the files downstream repositories merge. Another session is changing the same files today. | Accept | E26 | Record without interface first. Land after the story's work, not beside it |

### Privacy and safety

| # | Objection | Severity | Evidence | What answers it |
|---|---|---|---|---|
| O20 | **`prompt_texts` under a hash has no owner.** It holds memories and chats' own prompts. Deleting a chat, a guest or a user cascades to nothing there; removing them needs a count of references and a clean-up job. | **Blocks** as designed | E27 | `(conversation_id, hash)` as the key, with `ON DELETE CASCADE`. No clean-up, no sharing between users. SillyTavern keeps its records per chat and deletes them with it (E28). No records for guests |
| O21 | **What a device in family mode leaves out can't be filtered from old texts reliably.** | Must be handled | [V] | The entry and its endpoint don't exist there |
| O22 | **"Forget this" and "delete for good" reach less.** Removing a line leaves it in revisions, notes to the model, tool records and steps today; the record adds copies. Deleting the memory note is documented to remove all versions, which would no longer be so. | Must be handled for "delete for good", accept for a line | E30 | Delete the prompt texts of that memory's chats with the note, or say in the dialog what stays |
| O23 | **An agent's prompt shown to others is mostly not new.** Whoever may use an agent can read its built prompt today. New are: an agent made private or a prompt cleaned after the answer, and earlier private versions of an agent made public later. | Must be handled | E31 | Old answers keep what their user was served, which is fair. The history of an agent follows `persona_of_another()`, and versions from before it was public stay with its creator |
| O24 | **The case in an agent's revision tells admins about a user.** A complaint quotes a chat; the revision is read by every admin. | Must be handled when cases arrive | [I] | Store a case id that only its owner can open |
| O25 | **`ModelConfig` holds the API key** and the provider's headers. Storing it whole would put them in the database. | Must be handled | E32 | Name the fields that are stored |
| O26 | A run's tool calls and closing line quote chats and survive their deletion, as note revisions do today. | Must be handled | E33 | Chat ids only; the closing line is the one text |

### The numbers of the first case

| # | Objection | Severity | Evidence | What answers it |
|---|---|---|---|---|
| O27 | **"The line causes most of it" holds for Kimi K3, not for GLM-5.3.** Without the line GLM still announces the save in 19 of 30, so the line accounts for 8 of 27. "The main cause was neither the model …" contradicts that row. | Must be handled: reword | The note's table | "For Kimi K3 the line, for GLM-5.3 mostly something else" |
| O28 | **30 answers are 5 messages, asked 6 times each.** The same message's answers aren't independent. Even naively, "removed" against "replaced" is unclear for each model alone (11 against 4: p = 0.07; 19 against 12: p = 0.12). If answers to one message resemble each other moderately (0.3), 30 count as about 12. | Must be handled | Probe P6; E34 | Report per message. More messages rather than more runs |
| O29 | **The test measured another thing than the complaint.** The owner complained about "Noted, …". The judge counts any announcement of a save. In real chats Kimi K3 used the word in 7 of 57 saving answers, in the test it announced in 30 of 30. The script counts the word too; the note doesn't give that number. | Must be handled | `noted_test.py::JUDGE_REQUEST`, `::main` | Give both counts |
| O30 | **"A rest belongs to the models themselves" wasn't tested.** With the line removed, the prompt still says "Never say you saved something unless the tool confirmed it", and the save rules stay. | Must be handled | `backend/llm/prompts.py::kb_prompt`, `noted_test.py::VARIANTS` | A variant without the rest of the section |
| O31 | **The replacement proves a cure, not a cause.** It forbids the behaviour outright, which would lower it whatever caused it. | Must be handled in the method | `noted_test.py::LINE` | Diagnose with "removed", judge the treatment apart |
| O32 | **A buried memory was not ruled out,** since the test's memory was made up. It shows that the line is enough, not that nothing else contributes in the real agent. | Must be handled: reword | `noted_test.py::MEMORY`, `::PERSONA` | One run with the real agent's memory |
| O33 | "The judge matched in five of six cells" compares totals. A wrong yes and a wrong no cancel out. "10 were enough, 30 were needed" was decided after looking. | Accept | The note, "What it taught" | Agreement per answer; fix the number beforehand |

What stands: for Kimi K3 the drop from 30 to 11 is large in any reading, and replacing the line was a cheap and sensible change.

### Second-order effects and later packages

| # | Objection | Severity | Evidence | What answers it |
|---|---|---|---|---|
| O34 | **The bench as described can't use the record.** Regenerate reads today's agent, skills, memory and MCP tools, and stores a snapshot and a memory note. | **Blocks** package 3, and decides the form of package 1 | E8, E35 | Record exact texts and tool definitions. Proof: a test where the request rebuilt from the record equals what the fake server received. The bench gets a builder of its own that writes nothing |
| O35 | **`run_id` may be the wrong key for origins.** If the consolidation later names the chats of each line, a line has several, and a revision has one `conversation_id`. | Must be handled before package 4 | `schema.sql`, `kb_note_revisions` | Decide now: a list of chat ids on the revision |
| O36 | **Instructions added to the built-in ones lose.** That is why "Saves on its own" exists: an agent's own words had no effect, because the built-in section comes after them. "Never save …" would stand beside "when in doubt, save it". | Must be handled, open decision 4 | E36 | Test it before choosing "added" |
| O37 | **Chats steer the surgeon.** They hold web pages and results of MCP servers, and the surgeon proposes changes to prompts and memory that reach every later chat. | Must be handled in package 4 | E37 | Approval per change, as planned; chats marked as data; no tool that applies |
| O38 | **Treatments pile up.** The first one replaced 50 characters by 95, and a line per annoyance ends in a prompt of prohibitions. A memory at 94 % of its limit has no room for them. | Must be handled in package 4 | Probe P6; the note | Removing is tried first and preferred when it is close |
| O39 | **Annoyance picks the examples,** so the rate looks high before and falls by itself afterwards. A new model or topic moves it too. | Must be handled in package 5 | [I] | The rate before comes from all answers, never from the collected ones |
| O40 | **The order hides the value.** The note calls the test "the heart of it" and puts it third, after a read-only page. | Must be handled | The note, "In short" and "Packages" | See the order below |

### Names

| # | Objection | Severity | Evidence | What answers it |
|---|---|---|---|---|
| O41 | "Clinic", "patient" and "surgeon" call an agent the user likes ill, promise surgery for one changed line, and clash with agents that play a therapist or a character. | Accept as working names, not in the interface | [I]; `docs/knowledge_base.md` names a therapist-like agent | Say what it does: "History", "What it was told", "Why does it do this?" |
| O42 | Names in the schema stay for good. The author `dream` in the revisions is what the pages call the consolidation. | Must be handled | `backend/database/queries/schema.sql`, `kb_note_revisions` | No metaphor in tables, columns or addresses. The note's proposed names are neutral already, except "case" |

## Evidence

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | An edit overwrites `content` and raises the version; the old text isn't kept. With `delete_following` later messages are deleted | [V] | `backend/database/db.py::Database.update_message` |
| E2 | An inserted message gets an id in the middle between its neighbours | [V] | `backend/database/db.py::Database.insert_message_next_to` |
| E3 | The history takes the version of each answer that is shown now; a switch rewrites the `messages` row | [V] | `backend/database/db.py::Database.switch_answer_alternative`, `::_show_version`; `backend/services/conversation_history.py::ConversationHistoryBuilder.build_entries` |
| E4 | 31 of 690 answers have an earlier message that was changed after them (copies of promoted side chats left out; inserted and deleted messages not counted, so this is a lower bound). Rare, but nothing marks them | Measured | Probe P1 |
| E5 | Claude: "Not sending temperature/top_p", effort mapped by `effort_of()`; `extra_body` keys win over computed settings | [V] | `backend/llm/anthropic_chat.py::request_options`, `::effort_of`; `backend/llm/openai_chat.py::apply_extra_body` |
| E6 | A refused image count is learned for the process and the call repeated; undecryptable reasoning is left out and the call repeated; dropped thinking is only logged | [V] | `backend/llm/agent_loop.py::run_agent`, `backend/llm/images.py::learn_image_limit`; `backend/llm/openai_responses.py::_create`; `backend/llm/anthropic_chat.py::_log_transformations` |
| E7 | Long messages and tool results are cut by `HISTORY_MESSAGE_TOKENS` and `HISTORY_TOOL_RESULT_CHARS`; a missing file becomes a note | [V] | `backend/services/conversation_history.py::message_token_cap`, `::replayed_record`, `::_resolved` |
| E8 | `prompt_memory()` stores a snapshot whenever one is due and has no way not to; `with_notes()` has `store=False`. `_memory_prompt()` runs for `get_system_prompt()`, `context_size()` and `ask_after_message()` | [V] | `backend/services/memory_snapshot.py::prompt_memory`, `::with_notes`; `backend/api/messages.py::_memory_prompt`, `::get_system_prompt`, `::context_size`, `::ask_after_message` |
| E9 | One `system_prompt` and one registry for all calls; the loop's additions, the step limit's note included, go into the record | [V] | `backend/llm/agent_loop.py::run_agent`; `backend/llm/tool_record.py::record` |
| E10 | The script builds its prompt from today's code with a made-up agent, memory, history and five messages | [V] | `docs/research/agent_clinic/noted_test.py` |
| E11 | The line came with commit `e3a6292` on 2026-11-04 | [V] | `git log -S` on `backend/llm/prompts.py` |
| E12 | A memory change is one revision; `memory_replace` swaps one line, `memory_add` adds one, `memory_remove` removes one | [V] | `backend/services/knowledge_base.py::_change_memory`, `::memory_replace`, `::memory_add`, `::memory_remove` |
| E13 | A run goes over the chats with messages in its period; `memory_dreams` keeps only the end of the last period; the run's model, reads and thinking are logged or dropped | [V] | `backend/database/db.py::Database.get_memory_dream_activity`, `::set_memory_dream`; `backend/services/memory_dream.py::dream`; `backend/services/memory_review.py::run_memory_agent` |
| E14 | Snapshots are refreshed by a fixed rule: first answer, a pause of `MEMORY_SNAPSHOT_REFRESH_MINUTES` (30), another knowledge base or family mode | [V] | `backend/services/memory_snapshot.py::_refresh_reason` |
| E15 | No version of the app in the backend, the Dockerfile's settings or the chart's environment was found. Releases are tagged images | [V] | `.github/workflows/docker-build.yml`; search over `backend/`, `docker/`, `helm/` |
| E16 | Answer and tool record are one transaction; the error handler stores again with the same fields; an exception there ends the run with a log line | [V] for the path, [I] for the lost answer | `backend/database/db.py::Database.create_agent_message`; `backend/api/messages.py::stream_generate`; `backend/services/answer_runs.py::_drive` |
| E17 | OpenTelemetry's hook that receives inputs, outputs and the system instruction: "any exception raised by on_completion() is logged and swallowed" | [P] | https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation-genai/util.html |
| E18 | Positions are renumbered after a delete; the columns of a version move together | [V] | `backend/database/db.py::_renumber_alternatives`, `::_version_values`, `::ANSWER_VERSION_COLUMNS` |
| E19 | Further writers of `personas` | [V] | `backend/services/skills.py::update_skill`, `::delete_skill`; `backend/services/mcp/store.py::delete_server`; `backend/database/db.py::backfill_persona_creators`, `::backfill_persona_public`, `::Database.delete_persona` |
| E20 | `personas` holds `avatar` (a data URL), `sort_order`, `speech` | [V] | `backend/database/queries/schema.sql`, `personas` |
| E21 | `personas` has no model; the order is request, chat, user's default, first model. Effort and temperature are columns of `llm_models` | [V] | `backend/catalog/resolver.py::resolve_model`; `backend/database/queries/schema.sql`, `personas`, `llm_models` |
| E22 | Within a chat the prompt stays the same word for word until the snapshot is taken again, on purpose, for the provider's cache | [V] | `backend/services/memory_snapshot.py` (module text) |
| E23 | `builder_prompt()` puts the whole transcript into the prompt | [V] | `backend/services/tools/story_tools.py::builder_prompt` |
| E24 | All statements of `schema.sql` run in one transaction at every start | [V] | `backend/database/db.py::Database.init_tables`; `CLAUDE.md`, "Data Layer" |
| E25 | Promotion copies messages, tool records and versions; the export leaves tool calls and results out | [V] | `backend/database/db.py::Database.promote_side_chat`; `docs/conversation_file.md` |
| E26 | `CLAUDE.md` lists 12 scripts under `backend/services/tests`, each feature with its own; `de.json` and `en.json` have 1,355 lines each | [V] | `CLAUDE.md`; `src/assets/i18n/` |
| E27 | Chats, guests and notes are deleted through cascades; a table without a chat or user isn't reached. A guest can set a chat's own system prompt | [V] | `backend/database/db.py::Database.delete_conversation`, `::delete_stale_guest_users`; `backend/api/messages.py::set_system_prompt` |
| E28 | SillyTavern stores its itemized prompts under the chat's id and removes them on `CHAT_DELETED` | [P] | https://raw.githubusercontent.com/SillyTavern/SillyTavern/release/public/scripts/itemized-prompts.js |
| E30 | Copies of the memory today: `kb_note_revisions`, `message_memory_notes.memory`, `conversation_memory_snapshots`. "Deleting for good asks first and removes all versions" | [V] | `backend/database/queries/schema.sql`; `docs/knowledge_base.md` |
| E31 | `GET /system-prompt` gives the built prompt to anyone with a chat with the agent. An agent that isn't public is only its creator's, also for admins | [V] | `backend/api/messages.py::get_system_prompt`; `backend/catalog/resolver.py::persona_usable`, `::persona_of_another`; `backend/catalog/service.py::_persona_for` |
| E32 | `ModelConfig` has `api_key` and `default_headers` | [V] | `backend/llm/types.py::ModelConfig` |
| E33 | A revision's `conversation_id` has no foreign key and is kept when the chat is deleted | [V] | `backend/database/queries/schema.sql`, `kb_note_revisions` |
| E34 | Several answers to the same question violate the assumption of independent draws; clustered errors can be over three times the naive ones; more runs per question soon stop helping | [P] | https://arxiv.org/html/2411.00640v1 |
| E35 | Regenerate resolves agent, skills, tools, MCP servers and memory now; only the history is cut at the message | [V] | `backend/api/messages.py::_answer_parts` |
| E36 | "its notes fill up with logs … whatever its own prompt says (the built-in section comes after it)" | [V] | `docs/knowledge_base.md`, "Saving on its own" |
| E37 | Indirect injection comes through websites and files, also unintentionally; OWASP advises least privilege, human approval and marking untrusted content | [P] | https://genai.owasp.org/llmrisk/llm01-prompt-injection/ |

## Probe log

Environment: a local copy of the owner's instance in the development Postgres. Every query ran with `default_transaction_read_only=on`. They returned counts and sizes, except P2, whose script outside the repository read the memory's revisions and printed counts only. Nothing was set up, so nothing had to be removed. It is the copy the note used: 866 answers, revisions 581 / 286 / 273 / 101 by review, consolidation, agents and user.

| # | Query | Result |
|---|---|---|
| P1 | Answers with an earlier message in their chat whose version is above 1 and whose last change is more than two minutes after the answer | 31 of 690 without promoted side chats. With them 113 of 866, mostly because a copy counts as changed |
| P2 | For each of the 61 lines of the shared memory: the revision that brought it, and if the consolidation wrote it by replacing one line, the replaced line's revision, and so on | 43 in the consolidation's wording. Of these 33 end at a revision that names a chat, 3 at an edit of the user, 7 at a line the consolidation added. At most 7 steps, 2 on average. The consolidation's 254 changes: 193 replaced one line, 24 added one, 37 removed one |
| P3 | Answers that are a chat's first, or come more than 30 minutes after the one before (an estimate of how many different prompts there were) | 210 of 866 |
| P4 | Sizes | `kb_note_revisions` 13 MB, `messages` 11 MB, `message_tool_records` 6.8 MB, whole database 44 MB. Snapshots 9,746 characters on average, agents' prompts 1,618, agents' images 11,929. The app's sections for files, tools, knowledge base and past chats about 8,000 |
| P5 | `'{"a":"x\u0000y"}'::jsonb`; psycopg2's `adapt()` on a text with NUL | "unsupported Unicode escape sequence"; "A string literal cannot contain NUL (0x00) characters" |
| P6 | Calculated: Fisher's exact test, two-sided, on the note's table; effective number `30 / (1 + 5 × r)`; length of the two lines | 30→11: p < 0.0001. 27→19: 0.03. 11→4: 0.07. 19→12: 0.12. r = 0.3: 12, r = 0.5: 8.6. 50 and 95 characters |

**What P2 doesn't show:** the chain leads to the chat behind the replaced line. When the consolidation adds something new while replacing, or merges a second line it then removes, that part's origin lies in the same run's other revisions or in that night's chats.

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "The history itself is already stored" (History) | Only while nothing before the answer changes | [V] | E1–E4 |
| "for 70 % of them nothing leads to the chat behind them" (What influences an answer) | No: 7 of 61 lines have no earlier line, 33 of the 43 lead to a chat | Measured | P2 |
| "Agents are written in two places only" (History) | No, five plus two migrations and the deletion | [V] | E19 |
| "the catalog import goes through them" (History) | Yes | [V] | `backend/catalog/catalog_file.py` |
| "The model, its effort: per agent and chat" (Where to treat) | No: per request, chat and user; effort per catalog model | [V] | E21 |
| "The texts repeat from answer to answer, so this stays small" (History) | Yes, also without sharing across chats | [V], P3, P4 | E22 |
| "What a past answer was told can't be fully rebuilt today" (In short) | Yes. The memory and the app's sections mostly can, the rest can't | [V] | E14, E15 |
| "Every day without a record is evidence that can't be recovered" (In short) | For agents, skills, MCP tools and settings | [V] | O9 |
| "`ask_after_message()` … without leaving a trace" (The surgeon) | No: it can replace the chat's memory snapshot | [V] | E8 |
| "The main cause was neither the model nor a buried memory" (In short) | For Kimi K3 likely; for GLM-5.3 not shown; the memory wasn't tested | [I] | O27, O32 |
| "Only the replacement works against that rest too" (The first case) | Suggested, not shown for either model alone | [I] | O28 |

## Fit to our constraints

A trigger, a JSON column and one table that goes with its chat fit the stack: Postgres, `schema.sql` that runs at every start, one backend replica. Nothing has to change in the provider's requests, so prompt caches keep working. The record touches `stream_generate` in one place before `run_agent()` and one in `store()`. Family mode and guests are met by leaving the feature out there. Downstream repositories get the revisions through the trigger without merging code. The interface part can wait, which keeps both language files and the chat's component out of the first change.

## Not found

- A version of the app that the backend could store: not found in `backend/`, `docker/` or `helm/`.
- The first case's count of the word "Noted" per variant: the script prints it, the note doesn't give it.
- Per-answer agreement of the judge with the reading by hand: not in the note.
- The normative OpenTelemetry text on recording prompts: the page has moved and its new address couldn't be read. Only the Python package's documentation is cited.
- Whether earlier agents' prompts could be taken from database backups: not looked for.

## Recommendation

**The smallest thing that stops losing evidence now,** without any interface:

1. **`persona_revisions` and `skill_revisions` by trigger,** only the columns that shape an answer, with the current state as the first row.
2. **A JSON column `request`** on `messages` and `message_alternatives`: hash of the system prompt, hash of the tool definitions, the settings the adapter sent, the app's version, the summary's hash, and the history's first id, last id, count and fingerprint. Written only for answers of signed-in users in `stream_generate`, not for a story's builder.
3. **`conversation_prompts`** with `(conversation_id, hash)` as key and the exact text, deleted with the chat, written so that a failure is logged and the answer goes on.
4. **`memory_runs`, thin** (O8), and `run_id` on the revisions.

It is done when a test rebuilds the first request of an answer from the record and it equals what the fake server received.

**Cut from package 1:** shared texts, a split into named parts (a difference of two texts shows what changed), the jobs' thinking and tool calls, the reason and case on a revision, restore on the Agents page.

**Order after that:**

1. The bench as a script on real answers, writing nothing to the chat. Two or three more habits solved with it, one of them in a long chat.
2. The entry "What it was told", read-only, with "changed since" where it applies; and the origin of memory lines from the revisions on the Knowledge base page, which needs no record at all.
3. Only then decide whether a page per agent, a second agent and cases are worth building, from what the script's cases lacked.

**In the note:** correct the 70 %, the two places, the model per agent and the stored history; reword the diagnosis for GLM-5.3; say that the result comes from five messages.

## New questions

- Should an agent have a model of its own? The file and the timeline assume it.
- Does a memory's own instruction, added after the built-in rules, change what the review saves? It can be tested with the first case's method before decision 4.
- Which chats should a merged line name: all, or the newest?
- Should deleting the memory for good also clear the notes and snapshots that hold it today?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| Showing the system prompt or the token indicator of a chat quiet for 30 minutes stores a new memory snapshot | [V] | `backend/services/memory_snapshot.py::prompt_memory`; `backend/api/messages.py::get_system_prompt`, `::context_size` |
| A NUL character in a tool's result or a step would make storing the answer fail twice, and the answer would be lost. No filter was found for MCP results | [I], Postgres' refusal measured (P5) | `backend/database/db.py::Database.create_agent_message`; `backend/services/mcp/tools.py::render_result` |
| `delete_user()` has no caller and would fail for a user with chats, since `conversations.userId` has no cascade | [I] | `backend/database/db.py::Database.delete_user`; `backend/database/queries/schema.sql`, `conversations` |

## Confidence

**High** for the record's gaps, the ownership of texts, the further writers and the lines' origins: read in the code, the last one measured on the data the note used. **Medium** for the statistics, since the answers of the test weren't available, only the table, and the similarity of answers to one message is assumed. **Medium** for the order of packages, which is a judgement from one solved case.
