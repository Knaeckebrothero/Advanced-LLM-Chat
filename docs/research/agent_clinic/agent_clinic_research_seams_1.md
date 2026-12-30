# Agent clinic: seams report 1 (Q1)

- **Question:** What exactly makes up the request behind an answer on every path that produces one, at which single seam can it be recorded so that the record is what was really sent, and what must happen to the record over the answer's life? And where in the frontend does an entry "What it was told" on an answer land?
- **Lens:** seams
- **Date:** 2026-12-30 · **Checkouts:** this repository @ `38e8355` (branch `develop`), the note `docs/agent_clinic.md` @ `38e8355`
- **Searched:** `backend/api/messages.py`, `backend/llm/` (loop, three adapters, prompts, tools, images, tool record, tests), `backend/services/` (history, summary, memory snapshot, side chats, conversation file, speech, story, MCP tools, memory review and consolidation), `backend/database/` (`db.py`, `schema.sql`, `tables.py`, `db_init.py`), `src/app/chat-ui/`, `src/app/services/`, `src/assets/i18n/`, `docs/model_catalog_api.md`, `docs/side_chats.md`, `docs/answer_versions.md`, `docs/conversation_file.md`. No web sources.
- **What was run:** only reading, plus one script outside the repository that imports the prompt and tool functions and measures them (rows 12 and 13). No repository test was run. [T] names a test that asserts the finding, as read.

## Answer

Every answer the chat shows is made by `stream_generate`. In it, `_answer_parts()` builds the system prompt and tools, `event_generator` assembles the history, and one `run_agent()` call sends it. The system prompt and tools stay the same for all model calls of an answer, and what the loop adds is already kept in the tool record, so one record per answer is enough. The seam has two halves in `event_generator`: build the record from the values handed to `run_agent()`, directly before that call, and write it in the inner function `store()`, the one place that stores finished, stopped and failed answers. The record must hold the options the adapter computes, not the catalog's columns, because they differ. "The history itself is already stored" is only true until a message is edited, deleted or inserted, a version is switched, or the summary is replaced, so the record needs each sent message's id and version to notice that. A key of answer and version position would break, because positions are renumbered; a request id among the columns that move with a version does not. In the frontend a message has no menu, only a row of icon buttons; the natural place is the details that open under the model's name, leading to a dialog. [V], the choice of place [I]

## Evidence

### Paths

| # | Finding | Label | Source |
|---|---|---|---|
| 1 | `stream_generate` covers a new message (stored by `/send` first), Generate without one, an edited message (patched, later ones deleted, then generated), Regenerate (`regenerateId`: history before the answer, same id), side chats, a story's builder, a conversation with its own system prompt, guests, models without tools and the environment model. All go through `_answer_context()`, which calls `_answer_parts()`. | [V] | `backend/api/messages.py::stream_generate`, `::_answer_context`, `::_answer_parts` |
| 2 | Differences inside `_answer_parts()`: the builder alone gets its own prompt and tools, no memory and no instructions; an agent in the builder's chat gets the builder's section and tools added; an own system prompt replaces everything built from the agent, but tools stay and system messages follow; a model without tool support gets no tools and no skills; the environment model has `config.id` None. | [V] | `backend/api/messages.py::_builder_parts`, `::_builder_prompt`, `::_own_system_prompt`, `::_agent_tools` |
| 3 | An own prompt is sent as it is, with the system messages after it; without either there is no system message. Generate after an answer appends `CONTINUE_NOTE`, which is stored only as a step. | [T] | `backend/llm/tests/test_summary.py::test_system_prompt_is_shown_and_can_be_replaced`, `::test_generate_after_an_answer_asks_the_model_to_go_on` |
| 4 | Three older endpoints make answers without `_answer_parts()`: `/generate`, `/regenerate`, `/send-and-generate`. They use `_system_prompt()` and one plain model call, without tools, memory or skills, and store no model or usage. `/regenerate` overwrites the text without keeping a version. No component calling them was found in the frontend, only service and repository methods. | [V] | `backend/api/messages.py::generate_message`, `::regenerate_message`, `::send_and_generate_message`; `backend/services/llm.py::generate_reply`; `src/app/services/chat.service.ts::generateMessage`; `src/app/repositories/message.repository.ts::sendAndGenerate` |
| 5 | `/send` with an agent message stores an answer the browser had; no request is known for it. | [V] | `backend/api/messages.py::_save_agent_message` |
| 6 | Same building, no answer: `ask_after_message()` (reading aloud, notes with `store=False`), `context_size()`, `summarize_conversation()`, and reading or setting the system prompt. | [V] | `backend/api/messages.py::ask_after_message`, `::context_size`, `::summarize_conversation`, `::get_system_prompt`, `::set_system_prompt` |
| 7 | `run_agent()` is also called by the memory review, which the nightly consolidation uses too, and by the smoke test. A recorder inside it would catch those, and it knows neither parts, message ids nor summary. | [V] | `backend/services/memory_review.py::run_memory_agent`; `backend/services/memory_dream.py`; `backend/llm/smoke_test.py`; `backend/llm/agent_loop.py::run_agent` |

### What the request is

| # | Finding | Label | Source |
|---|---|---|---|
| 8 | Within one answer, system prompt and tools are constant. Between calls only the assistant messages and tool results are added; before the last allowed call `STEP_LIMIT_NOTE` is added and `tool_choice` is `none`. These additions are in the tool record. | [V] | `backend/llm/agent_loop.py::run_agent`; `backend/llm/tool_record.py::record` |
| 9 | Each call applies the image limit again. A refusal "At most N images" lowers the limit for this process and repeats the request once. The learned limit is logged, not stored. | [V] | `backend/llm/agent_loop.py::run_agent`; `backend/llm/images.py::refused_image_limit`, `::learn_image_limit` |
| 10 | The settings sent are not the catalog's columns. Claude never gets temperature or top_p and always gets `max_tokens`; its effort is mapped; `extra_body` keys replace computed ones; the Responses API has its own set. `request_options()` and `apply_extra_body()` depend only on the config and their arguments. | [V] | `backend/llm/anthropic_chat.py::request_options`, `::effort_of`; `backend/llm/openai_chat.py::request_options`, `::apply_extra_body`; `backend/llm/openai_responses.py::request_options` |
| 11 | The whole system prompt is its sections joined with a blank line: agent prompt or identity, format, tools, files, graph, knowledge base, past chats, then skills, MCP servers, memory, the builder's section and the instructions. Every later function only appends. | [V] | `backend/llm/prompts.py::build_system_prompt`, `::with_skills`, `::with_mcp_servers`, `::with_memory`, `::with_instructions` |
| 12 | A prompt with agent text, tool sections, skills, MCP servers, memory and instructions, cut where each function appended, joins back to exactly the same text. | [V], run here | Script over the functions of row 11 |
| 13 | Sizes: the app's own sections for files, web search, web fetch, knowledge base and past chats are 7,979 characters. Those groups give 16 tools, whose definitions are 14,795 characters of JSON. Measured with the known uncommitted line in `prompts.py`. | [V], run here | `backend/llm/prompts.py::build_system_prompt`; `backend/llm/tools.py::tools_for_groups`, `::ToolRegistry.openai_schemas` |
| 14 | The agent's prompt is rendered first (`{{date}}`, `{{user_name}}`, `{{language}}`, the user's values), so one with `{{date}}` is a new text every day. The memory part names the snapshot's day. | [V] | `backend/catalog/resolver.py::render_prompt`; `backend/llm/prompts.py::with_memory` |
| 15 | The builder's prompt contains the whole source chat. | [V] | `backend/services/tools/story_tools.py::builder_prompt` |
| 16 | The history depends on the summary, memory notes, story notes, tool records, the image limit, the token budget (which depends on model, prompt and tools), the message cap and environment settings. `fit()` keeps the newest entries that fit; `assemble()` does not report how many. `context_size()` already computes sent and left-out counts. | [V] | `backend/services/conversation_history.py::ConversationHistoryBuilder`, `::history_token_budget`, `::message_token_cap`, `::ConversationHistoryBuilder.fit`, `::ConversationHistoryBuilder.assemble`; `backend/api/messages.py::context_size` |
| 17 | Documents attached to a message are read again for each request, and an image whose file is gone becomes a note. So the same rows can give another request later. | [V] | `backend/services/conversation_history.py::ConversationHistoryBuilder`; `backend/llm/images.py::resolve_images` |

### Is the history already stored?

| # | Finding | Label | Source |
|---|---|---|---|
| 18 | An edit overwrites the text and raises `messages.version`; the old text is gone. For an answer it also drops the text between its tool calls from the tool record. | [V] | `backend/database/db.py::update_message`; `backend/llm/tool_record.py::with_text` |
| 19 | Deleting removes the row with its notes and tool record. An inserted message gets an id between its neighbours, so later it looks as if it had always been there. | [V] | `backend/database/db.py::delete_message`, `::insert_message_next_to`; `backend/database/queries/schema.sql` (`message_tool_records`, `message_memory_notes`) |
| 20 | Switching versions keeps both texts, but nothing says which one a later answer got. | [V] | `backend/database/db.py::switch_answer_alternative` |
| 21 | There is one summary per conversation. A new one overwrites it, and a change to a covered message drops it. | [V] | `backend/database/db.py::save_conversation_summary`, `::_drop_summary_covering` |
| 22 | A side chat reads its parent's messages live until it is made a conversation. | [V] | `docs/side_chats.md`; `backend/database/db.py::get_fork` |
| 23 | `messages.version` rises with an edit, a new version and a switch, not with a rating. The ids and versions of the sent messages therefore reveal each of the changes in rows 18 to 20; the first id alone does not. | [V] for the counter, [I] for the conclusion | `backend/database/db.py::update_message`, `::store_answer_version`, `::_show_version` |

### Writing and the answer's life

| # | Finding | Label | Source |
|---|---|---|---|
| 24 | `store()` is called for finished answers, for stopped ones (only once the model has begun) and for failed ones. It never awaits, since it also runs while a cancellation is handled. It passes one set of fields to `store_answer_version()` or `create_agent_message()`, each one transaction with the tool record. | [V] | `backend/api/messages.py::stream_generate` (inner `store`); `backend/database/db.py::store_answer_version`, `::create_agent_message` |
| 25 | An answer that fails before `run_agent()` is stored as failed although no request was sent. A history without messages, or without a user message, stores nothing. | [V] | `backend/api/messages.py::stream_generate` |
| 26 | A version's columns move by one list, `ANSWER_VERSION_COLUMNS`, used by regenerate, switch, delete, import and promotion. Tool records are moved by separate code in each of them. | [V] | `backend/database/db.py::ANSWER_VERSION_COLUMNS`, `::_version_values`, `::_show_version` |
| 27 | Version positions are not stable: gaps are closed, an answer without versions has NULL, and a version that failed without text is not kept. | [V] | `backend/database/db.py::_renumber_alternatives`, `::_failed_without_text` |
| 28 | The schema keeps tool records apart from `messages` so that they never travel with a message list. | [V] | `backend/database/queries/schema.sql` (`message_tool_records`) |
| 29 | Making a side chat a conversation copies the parent's messages under new ids, with all remaining columns, tool records and versions. It copies neither the summary nor the memory notes. It keeps a map from old to new ids. | [V] | `backend/database/db.py::promote_side_chat` |
| 30 | Conversation files leave out tool records, the model and the agent. An imported version takes only the listed columns the file has. | [V] | `docs/conversation_file.md`; `backend/database/db.py::import_conversation` |
| 31 | Deleting a conversation cascades to its rows; expired guests' conversations are deleted the same way. Texts keyed only by hash would have no foreign key that removes them. | [V] for the cascade, [I] for the hash | `backend/database/db.py::delete_conversation`, `::delete_stale_guest_users` |
| 32 | A copy of the memory per conversation already exists. | [V] | `backend/database/queries/schema.sql` (`conversation_memory_snapshots`) |

### Guests, reuse

| # | Finding | Label | Source |
|---|---|---|---|
| 35 | Guests use the same path, and the system prompt endpoint has no guest check. | [V] | `backend/api/messages.py::stream_generate`, `::get_system_prompt` |
| 36 | Nothing records requests today. The loop logs model, message count and tool names. `message_requests` and `prompt_texts` occur only in the note. | [V] | `backend/llm/agent_loop.py::run_agent`; search over the repository |

### Frontend

| # | Finding | Label | Source |
|---|---|---|---|
| 37 | A message has no menu, only the row `.message-actions` of icon buttons. The model's name in its header is a button that opens tokens and cost, shown when the answer has a model name and usage. | [V] | `src/app/chat-ui/chat-ui-message/chat-ui-message.component.html`, `chat-ui-message.component.ts::showUsage`, `::usageSummary` |
| 38 | The same component shows messages in the chat, the side chat panel and the story builder. | [V] | `src/app/chat-ui/chat-ui.component.html`; `src/app/chat-ui/side-chat-panel/side-chat-panel.component.html`; `src/app/story/story-builder.component.html` |
| 39 | `SystemPromptComponent` shows one text with its tokens, cut until opened, always with edit buttons; it has no read-only input. `AgentStepsComponent` uses expansion panels. | [V] | `src/app/chat-ui/system-prompt/`; `src/app/chat-ui/chat-ui-message/agent-steps/` |
| 40 | Dialogs are standalone components opened through `MatDialog`, some by a small service of their own. | [V] | `src/app/components/conversation-files/conversation-files-dialog.service.ts`; `src/app/story/story-since-dialog.component.ts` |
| 41 | Texts live in `en.json` and `de.json`; the existing groups are `systemPrompt.*` and `message.*`. | [V] | `src/assets/i18n/en.json`, `src/assets/i18n/de.json` |

### Conventions and tests

| # | Finding | Label | Source |
|---|---|---|---|
| 42 | A new table goes into `schema.sql` (`CREATE TABLE IF NOT EXISTS`, no semicolon in comments), `tables.py`, and the two lists in `db_init.py` (expected tables, drop order). A new column also gets `ALTER TABLE … ADD COLUMN IF NOT EXISTS`; `app_init --prod` adds columns it finds in the `CREATE TABLE` blocks. | [V] | `backend/database/db.py::init_tables`; `backend/database/db_init.py::EXPECTED_TABLES`, `::drop_all_tables`, `::parse_schema_columns`, `::migrate_schema`; `CLAUDE.md` |
| 43 | The fake OpenAI server keeps every request body, so a test can compare a record with what was really sent. | [V] | `backend/llm/tests/fake_openai_server.py::FakeOpenAIServer` |
| 44 | Tests on this path: `answer_versions_test.py` (regenerate, switch, delete, failed, stopped, export and import), `side_chats_test.py` (history, promotion), `background_answers_test.py` (Stop), and offline `test_summary.py`, `test_tools.py`, `test_images.py`, `test_memory_snapshot.py`. `skills_test.py` unpacks the six values of `_answer_context()`, so widening that tuple breaks it. | [V] | `backend/services/tests/`; `backend/llm/tests/` |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "Changes of the memory told during the chat: yes, message_memory_notes" (What influences an answer) | Yes. A note stays with its user message and goes when that is deleted. There is none with an own system prompt, and promotion does not copy them. | [V] | `backend/services/memory_snapshot.py::with_notes`; `backend/database/db.py::save_memory_note`, `::promote_side_chat` |
| "The memory in the prompt: one snapshot per conversation, overwritten" (same) | Yes. It is taken again after a pause, and when the vault or family mode changes. | [V] | `backend/services/memory_snapshot.py::prompt_memory`; `backend/database/db.py::save_memory_snapshot` |
| "Model, tokens, cost: yes, per answer; missing: effort, temperature, host" (same) | Yes for `stream_generate`, but more is missing: top_p, output limit, `extra_body`, which API, the provider and its model id. `model_name` is only the display name, and catalog rows are changed in place. Usage includes the summary's calls. No adapter reads which host answered. | [V] | `backend/api/messages.py::stream_generate` (inner `store`, `total_usage`); `backend/llm/openai_chat.py::stream_turn` |
| "Notes, files, web pages and past chats it read: yes, the tool record and the steps" (same) | With limits. The record has the full results and the steps a cut version. A round without its results is left out (an answer stopped or broken off there), attached documents' text is in neither, and an edit drops text between calls. | [V] | `backend/llm/tool_record.py::record`, `::with_text`; `docs/model_catalog_api.md` ("Tool calls of earlier answers") |
| "The test bench: the request of a real answer, built as Regenerate does, with one thing changed" | Partly. The building is reusable without storing an answer; `ask_after_message()` does it. But it gives today's agent, app text, memory snapshot, summary, settings and MCP tools, not the past ones, and it can overwrite the chat's snapshot. | [V] | `backend/api/messages.py::ask_after_message`; `backend/services/memory_snapshot.py::prompt_memory` |
| "The history itself is already stored" (History, item 3) | Only until something is edited, deleted, inserted, switched or summarized (rows 18 to 22). The note's own table lists the state before an edit and a replaced summary as missing, which contradicts item 3. | [V] | `docs/agent_clinic.md` ("What influences an answer", item 3) |

## Fit to our constraints

- **Byte-identical prompts:** the parts can be recorded without touching the text sent (rows 11 and 12).
- **Schema:** additive only, no backfill. Older answers have no record.
- **Offline first:** the view asks the server when opened, as the system prompt does; nothing in IndexedDB changes.
- **Content-Security-Policy:** not affected; the view is an Angular component.
- **Downstream forks:** a fork that adds a prompt section adds a named part. If the parts are the source of the joined text, it cannot forget to record one.
- **Parallel work:** uncommitted changes of another session touch `store()` and the note step of `stream_generate`, and add tables in the same schema files. The seam stays the same, but the edit will meet theirs.

## Not found

- Any place that stores or logs a whole request.
- Any code that reads which host behind a gateway answered.
- A component that still calls the three older answer endpoints.
- How large records and texts become in real conversations: not measured.

## Recommendation

**Seam**
1. Give `AnswerParts` a list of named parts and make `base_prompt` their join. Keep `build_system_prompt()` and the `with_*` functions as wrappers, since the memory review and tests use them.
2. In `stream_generate`, call `_answer_parts()` directly instead of widening the tuple of `_answer_context()`.
3. Build the record right before `run_agent()` and write it through the fields of `store()`. Read the image limit when storing, so that a learned one is in it.
4. Guard both steps (a savepoint for the write), so that a failure of the record never costs the answer.

**Shape**
- Parts as `[name, hash]`: `agent`, `identity` or `own`, `format`, `tools`, `files`, `graph`, `knowledge_base`, `past_chats`, `skills`, `mcp`, `memory`, `builder`, `instructions`. The note's single "app" part is too coarse for its own scan.
- The hash of the tool definitions.
- Settings: model id, provider name, API, and the options as the adapter computes them. Never the key, headers or base address.
- History: `[id, version]` of each message sent, how many were left out, the summary's hash, whether the continue note was added, the image limit.

Do not keep old message texts. Users delete on purpose, and the ids and versions are enough to say "the chat has changed since".

**Tables**
- `message_requests` with an id made in Python, `message_id` and `conversation_id` (both `ON DELETE CASCADE`), and the record. A column `request_id` in `messages` and `message_alternatives`, listed in `ANSWER_VERSION_COLUMNS`, says which version it belongs to. Switching and regenerating then need no code of their own; deleting a version, or dropping a failed one, should also delete its row.
- `prompt_texts` keyed by `(conversation_id, hash)` with `ON DELETE CASCADE`, not by hash alone. It costs repeats between conversations and saves a clean-up job that would otherwise have to remove deleted users' memory texts. Equal hashes can still be compared across conversations.

**Over the answer's life**

| Event | Record |
|---|---|
| Finished, stopped, failed after the call began | Written with the answer |
| Failed before the call | None |
| New version, switch | Moves with `request_id` |
| Version or message deleted | Deleted |
| Answer's text edited | Kept: it still says what the model got |
| Overwritten by the older `/regenerate` | `request_id` cleared |
| Side chat made a conversation | Rows and texts copied under new ids, message ids in the record mapped; otherwise the copied `request_id` points at the parent's row |
| Export, import | Left out, as the tool records are |
| Conversation deleted | Cascades |

**Exceptions:** no record for guests, whose chats are temporary and who have no clinic. In a builder's chat, store a reference in place of the `builder` part, since it holds the whole source chat.

**Reading:** one endpoint for an answer, with the checks of `get_system_prompt`. Without a record it returns a reconstruction and says so.

**Frontend:** a button "What it was told" in the details under the model's name, for stored answers. An answer without usage needs those details to open too, or it has no entry. It opens a dialog with one collapsible panel per part. Take the text block out of `SystemPromptComponent` as a small read-only component and use it in both. A new icon in the action row is the weaker choice: the row is already long, and this is looked up rarely.

**Tests:** in `answer_versions_test.py`, the joined record equals the system message, tools and settings the fake server received, for a finished, stopped, failed and regenerated answer and after a switch and a deletion. In `side_chats_test.py`, the same after promotion. Offline, that the parts join to the prompt for every combination of sections.

**The note:** change "The history itself is already stored" to what rows 18 to 23 say, and let the test bench start from the record when there is one.

## New questions

- Do the gateways report which host answered, and should the adapters read it?
- How large do records become in long chats, where each answer lists all sent messages? If too large, a digest of ids and versions still shows that something changed, but not what.
- Should the test bench build with a memory snapshot that is never written back? Today `prompt_memory()` has no such switch.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| Reading the system prompt, counting the context, summarizing and `ask_after_message()` can write the conversation's memory snapshot, though they are meant to leave nothing behind. | [V] for the code, [I] for the effect | `backend/services/memory_snapshot.py::prompt_memory` |
| Promotion does not copy the memory notes of the parent's messages, and the document on side chats does not say so. | [V] | `backend/database/db.py::promote_side_chat`; `docs/side_chats.md` |
| `docs/model_catalog_api.md` says a stopped answer is stored without a tool record. The code stores one: `run_agent()` fills `stopped_record` when it is cancelled. | [V] | `docs/model_catalog_api.md` ("Tool calls of earlier answers"); `backend/llm/agent_loop.py::run_agent` |
| The three older answer endpoints are still served, and `/generate` accepts a system prompt from the client. | [V] | `backend/api/messages.py::generate_message` |

## Confidence

High for the paths, the seam and the life of a version: read in the code from the endpoint to the adapters and the database. Medium for the storage choice and the place in the frontend, which are judgements, and for size, which was not measured. No repository test was run for this report.
