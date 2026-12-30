# The clinic: trail report 1 (Q4)

- **Question:** What has this project already decided, tried or rejected about keeping prompts, versions, histories, snapshots and logs of model calls, and which open plans or known problems touch a history of agents, of background runs and of what each answer was told?
- **Lens:** Trail (the project's own notes and history)
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 38e8355 (`develop`). Another session had uncommitted changes in the checkout (the story's marks, and the line of `kb_prompt()` from the first case). They are not judged here.
- **Searched:** in `docs/`: `agent_clinic.md`, `generalization_refactor.md`, `memory_checkup.md`, `knowledge_base.md`, `past_chats.md`, `answer_versions.md`, `side_chats.md`, `background_answers.md`, `model_catalog_api.md`, `stories.md`, `story_agent.md`, `skills.md`, `conversation_file.md`, `user_management_implementation.md` and the chart's README whole; the parts that touch the question of `files.md`, `authentication.md`, `model_provider_strategy.md`, `mcp.md`, `read_aloud.md`, `compact_chat.md`, `attachment_rework.md`; `docs/research/`, `reports/`, `research_notes/` by search. Code: `schema.sql`, the prompt and memory paths, `memory_review.py`, `memory_dream.py`, `memory_snapshot.py`, `catalog.py`, `logging.py`. History: `git log --all` by message, and `git log --all -S` on `prompt_history`, `prompt_version`, `persona_revision`, `agent_version`, `langfuse`, `langsmith`, `LANGCHAIN_TRACING`, `callback_handler`, `request_log`, `prompt_log`, `llm_logs`, `api_logs`, `system_prompts`, `prompt_texts`, `message_requests`, `memory_runs`, `run_id`, `crud_operations.log`.

## Answer

**No history of agents, no record of prompts and no trace of model calls was ever built, and none was rejected either.** The project has decided the pieces around it. Everything that changes what a model was told is kept beside its message in a table of its own (tool records, memory notes). Every write to a note is a full copy with its author. The memory in a prompt is a snapshot that exists for the provider's cache and is overwritten. Answers have versions but no branches. The three records therefore continue the existing line and contradict no decision. Four things do need care. First, the owner decided on 2026-10-30 that there is "no side-by-side comparison of agents or models", which later parts of the clinic would reopen. Second, the note is wrong that agents are written in two places only: four more statements change `personas`. Third, no message records which agent wrote it, which the note doesn't list as missing. Fourth, "run", "version", "snapshot" and "file" already have other meanings here. [V], the reading as a whole [I]

## Evidence

"Owner" means that the notes say so. "Builder" means that they don't name the owner. The last column is my reading [I], not a decision.

### Decisions on keeping what was said and written

| # | Decision | By | Label | Source | Means for the three records |
|---|---|---|---|---|---|
| D1 | **Memory in the prompt:** a snapshot per conversation, one row, overwritten at the first answer, after 30 quiet minutes, and when the memory or family mode changed. Reason: the memory stands before the history, and every change made the whole history cost full price. Reading it fresh for every answer was the earlier way | Not stated | [V] [T] | a8a9c5a; `docs/knowledge_base.md`, "Memory"; `backend/services/memory_snapshot.py::prompt_memory`; `backend/llm/tests/test_memory_snapshot.py::test_snapshot_taken_anew` | It was never meant as a record. Keep it, and record its text elsewhere |
| D2 | **Changes of the memory during a chat** go as a note with the user's message and stay with it. The first version was "never stored" and moved to the newest message each turn. That cost Claude its last thinking and most of the cache | Owner (item 22) | [V] [T] | d1f3cce; `docs/generalization_refactor.md`, item 22; table `message_memory_notes`; `test_notes_stay_with_their_message` | Shows the rule: what a model was told is kept as it was sent. `message_story_notes` copies it |
| D3 | **Tool records:** an answer's tool calls and results as the model got them, in a table of their own, so no list of messages carries them. Built because models denied what they had done | Not stated | [V] [T] | `docs/model_catalog_api.md`, "Runtime"; `backend/llm/tool_record.py`; `backend/llm/tests/test_summary.py::test_stream_generate_keeps_and_replays_tool_calls` | The nearest model for a table per answer |
| D4 | Tool results are stored whole and cut only when sent again. The text of a loaded skill is never cut | Builder | [V] | `backend/services/conversation_history.py::replayed_record`, `::UNCUT_TOOLS` | The text of a **loaded** skill at the time is already kept with its answer |
| D5 | **Reasoning** goes back in later turns: for models with `reasoning_passback` since 0.1.250, for Claude and the Responses API since 2026-12-16. OpenAI requests keep `store: false` | Owner (items 21, 22) | [V] | `docs/generalization_refactor.md`, "Decisions made by the user"; `docs/model_catalog_api.md`, "Runtime" | Nothing may be looked up at the provider later. Only our own record exists |
| D6 | A reasoning level per chat was looked into and left out: "the per-model level on the Agents page is enough for the owner" | Owner | [V] | `docs/generalization_refactor.md`, "Release 0.1.250" | Effort is a setting of the model row, so an answer's effort is lost when an admin changes it |
| D7 | **Versions of an answer:** arrows on every answer, **no branches**, since a tree "would have to reach every reader of the messages". Editing your own message makes no versions. The server stores stopped answers | Owner | [V] [T] | 07caaa2; `docs/answer_versions.md`, "Decisions"; `backend/services/tests/answer_versions_test.py` | A record per answer has to belong to the version and move with it on a switch, as the tool record does |
| D8 | **Revisions of notes:** every write is a full copy in the same transaction, with action, author, conversation, agent and reason. The conversation and agent have no foreign key, so they outlive what they name. Restoring is a new revision. Edits name the version they started from (409 otherwise) | Not stated | [V] [T] | `docs/knowledge_base.md`, "Notes"; table `kb_note_revisions`; `backend/services/tests/knowledge_base_test.py::test_revisions`, `::test_page_edits_and_versions` | The ready pattern for agents and skills |
| D9 | Notes in a git repository, as in the project they were adapted from, were dropped: "Postgres holds the only copy" | Not stated | [V] | `docs/knowledge_base.md`; `docs/generalization_refactor.md`, "How the app works now" | Keeping prompts in git, as Letta does, would go against this |
| D10 | "Delete for good" removes a note with **all** its versions. Only the page can do it, agents only archive | Not stated | [V] [T] | `docs/knowledge_base.md`, "The Knowledge base page" | See K3: a record of what was told keeps the text |
| D11 | **Versions of a story:** one row per answer of the builder, a switch between two states, the newest 20 kept. What the user changed since is never taken back unasked. A history per scene lost, since it can't bring back a merged list | Builder, with the owner's decisions of the same day | [V] [T] | a9c706a; `docs/stories.md`, "Taking something back"; `docs/story_agent.md`, "Alternatives that lost"; `backend/services/story/versions.py::KEPT`; `backend/services/tests/story_test.py::test_versions` | The pattern for undoing a treatment. The only record with a limit |
| D12 | **The system prompt can be seen,** in manual editing, as the next answer gets it. It is built live and not stored. A chat can have its own prompt, one state, overwritten, "not in its conversation file" | Owner's wish | [V] [T] | 53f87aa; `docs/model_catalog_api.md`, "The system prompt in the chat"; `backend/api/messages.py::get_system_prompt`, `::set_system_prompt`; `test_system_prompt_is_shown_and_can_be_replaced` | "What it was told" is the same view, for the past. An overwritten own prompt is one more lost state |
| D13 | **Summaries:** one row per conversation, replaced by the next, dropped when a message it covers changes | Not stated | [V] | table `conversation_summaries`; `docs/model_catalog_api.md`, "Runtime" | Its text has to go into the record, a reference would point to nothing |
| D14 | **Every request begins as the one before.** Changes of the prompt have to keep that, and it is tested | Not stated | [V] [T] | `docs/knowledge_base.md`, "Saving on its own" ("the same as before byte for byte", fb445e6); `backend/llm/tests/test_summary.py::test_every_request_continues_the_one_before` | Recording must only read what is sent |
| D15 | **Skills** are written by admins, attached per agent, loaded on demand. "Always in the prompt" was rejected | Owner | [V] | `docs/skills.md`, "Decisions" | The table holds only the present state |
| D16 | Seeding never overwrites an agent or a skill. An **import** in the app does, and "also undoes edits made in the app" | Owner | [V] | `docs/model_catalog_api.md`, "Catalog file"; `backend/catalog/catalog_file.py::import_catalog` | The strongest case for a history: one click overwrites many prompts |

### What is deliberately not stored or logged

| # | Finding | Label | Source |
|---|---|---|---|
| L1 | Per answer only model, its name and the usage are kept. The built prompt, the tool definitions, effort and temperature aren't | [V] | table `messages`; `backend/database/db.py::create_agent_message`; `backend/llm/types.py::Usage` |
| L2 | **Nor is the agent.** `persona_id` is a column of the conversation, which can change its agent in the middle. Of the agent, a message keeps only `memory_vault` | [V] | tables `conversations`, `messages`; `docs/past_chats.md`, "Which memory a message belongs to" |
| L3 | The closing words of the review and the consolidation: "your answer is only logged", and the log cuts them at 200 characters. Steps and thinking are dropped | [V] | `backend/services/memory_review.py::REVIEW_PROMPT`, `::run_memory_agent`, `::_review`; `backend/services/memory_dream.py::dream` |
| L4 | Changes and tokens of a run live in `ReviewResult`, in memory. Only `POST /api/kb/review` returns them | [V] | `backend/services/memory_review.py::ReviewResult` |
| L5 | An edit of an agent is logged with its id, the names of the fields and the user, never the contents | [V] | `backend/api/catalog.py::admin_update_persona` |
| L6 | The addresses `web_fetch` opens are kept out of the log, as they "can carry a signature or a search" | [V] | `docs/files.md`, "Web addresses" |
| L7 | Conversation files leave out tool records, ids, models, agents and files | [V] | `docs/conversation_file.md`, "Format" |
| L8 | Keys are never stored. Users' header values and OAuth tokens are encrypted | [V] | `docs/model_provider_strategy.md`, "Behavior"; `docs/mcp.md` |
| L9 | A general rule against prompts or chat texts in the log is written nowhere. In practice the log has ids, counts and short closing lines | [V] for the practice, [I] for the rule | `backend/security/logging.py`; the sources above |

### The background jobs' trace today

| # | Finding | Label | Source |
|---|---|---|---|
| J1 | Review: revisions with author `review` and the conversation, and two marks on the conversation. Consolidation: revisions with author `dream` and **no** conversation, and one overwritten row per user and memory in `memory_dreams` | [V] [T] | `backend/services/memory_dream.py::dream`; `backend/database/db.py::set_memory_dream`; `knowledge_base_test.py::test_memory_review`, `::test_memory_dream` |
| J2 | The CronJob's log lies on an empty volume, and the cluster keeps the pod of one successful and three failed runs. So a night's log is gone after the next good one | [V], the effect [I] | `helm/advanced-llm-chat/templates/memory-dream.yaml` |
| J3 | One review can be several model runs: a long chat is read in parts, each marked when done. If a later part fails, the earlier parts' changes stay | [V] | `backend/services/memory_review.py::_review` |
| J4 | The CronJob ends after 3,600 seconds at the latest. A run killed there writes nothing about itself | [V] for the limit, [I] for the effect | chart value `backend.memoryDream.activeDeadlineSeconds`; `backend/services/memory_dream.py` |
| J5 | Both jobs share `run_memory_agent()`, so one place sees every step and usage event | [V] | `backend/services/memory_review.py::run_memory_agent` |
| J6 | Agents with **Saves on its own** off get no review and no consolidation. A review only joins their messages to the memory, without a model | [V] [T] | fb445e6; `docs/knowledge_base.md`, "Saving on its own"; `knowledge_base_test.py::test_saves_only_when_told` |

### The owner on privacy, restrictions and guests

| # | Decision | Label | Source | Means for this design |
|---|---|---|---|---|
| P1 | "No safety rules and no restrictions: the agent stores everything, personal and sensitive topics included" (2026-11-04) | [V] | `docs/generalization_refactor.md`, item 9 | Leaving things out of the records for being personal would be new |
| P2 | Token cost is no argument for the memory (2026-11-04) | [V] | `docs/memory_checkup.md`, "Cost" | |
| P3 | "Usability first, privacy preferred". "Privacy is shown, not enforced" | [V] | `docs/model_provider_strategy.md`, "Principles" | The surgeon's model gets the patient's chats: show its tier, don't forbid it |
| P4 | Earlier advice for a stricter memory (consent, cascading deletes, no memory in logs, retention) was research for a therapist agent. The owner's decision P1 went another way | [V] for both, the link [I] | `reports/AI chat memory across sessions.md`, "Open decisions"; item 9 | Don't cite it as a rule |
| P5 | An agent is its creator's until **Public** is on, also for other admins. This replaced "no private agents" | [V] | item 16; `backend/catalog/service.py::update_persona` | A private agent's history belongs to its creator too |
| P7 | Guests have no memory and no knowledge base. Their data is deleted once the session has expired, and whatever costs a model call or stores data has a limit | [V] [T] | `docs/authentication.md`, "Guests"; `backend/database/db.py::delete_stale_guest_users`; `backend/security/tests/guest_limits_test.py` | A table that names users without a cascade would block that deletion |
| P8 | Known and open: guests can read the prompts of the agents they may use, through `/api/personas` | [V] | `docs/generalization_refactor.md`, "Known issues" | Showing the prompt on an answer reveals nothing new. An agent's **earlier** prompts would |
| P9 | The tool records were never reviewed for security | [V] | same section | The new tables would hold more of the same kind |

### Growth, backups, restores, migrations

| # | Finding | Label | Source |
|---|---|---|---|
| G1 | Only guests' data expires, and only story versions have a limit. Messages, tool records and revisions are kept without one | [V] | `docs/authentication.md`, "Guests"; `backend/services/story/versions.py::KEPT` |
| G2 | Before a release of the private instance: the demo first, then `pg_dump -Fc`, then compare row counts. Migrations are tried on a restored copy, with `app_init --prod` twice ("a second run adds nothing") | [V] | `docs/generalization_refactor.md`, "Homelab deployment" |
| G3 | The way back is the image before, so a release only adds tables and columns, with `ON DELETE CASCADE` | [V] | `docs/story_agent.md`, "Proof, rollout and the way back" |
| G4 | `schema.sql` runs at every start in one transaction: no semicolons in comments, no statement that can fail, and one-time fills detected before columns are added. That comments are split too was found while building the past chats | [V] | `CLAUDE.md`, "Data Layer"; `docs/generalization_refactor.md`, item 12 |
| G5 | A change of the Postgres image needed all text indexes rebuilt | [V] | `docs/knowledge_base.md`, "Postgres with pgvector" |
| G6 | Compose has a documented backup command. The chart's README has no section on backups | [V] | `docker/README.md`; `helm/advanced-llm-chat/README.md` |
| G7 | An agent's image is a data URL in its row. A full copy per change repeats it each time | [V], the effect [I] | table `personas`, `avatar` |

### Open plans this serves or collides with

| # | Plan | Relation | Label | Source |
|---|---|---|---|---|
| N1 | Weekly check-up: table `memory_checkups`, flag `conversations.checkup`, and "where each memory line comes from" (first revision with the line, its author, date and conversation) | Same instrument as the clinic's. It is to be built on the clinic | [V] | `docs/memory_checkup.md` |
| N2 | A diff between two versions of a note | Served. Agents, skills and stories could share it | [V] | `docs/knowledge_base.md`, "Not built yet" |
| N3 | Pointers from the memory to chats: "the journal could name it" | Served by naming the chat in the consolidation | [V] | `docs/past_chats.md`, "Later" |
| N4 | A jump from a step to a message | Needed to open a line's source. The user's search already does it | [V] | `docs/past_chats.md`, "Later"; `docs/chat_search.md` |
| N5 | Branches of an answer, "if switching older answers in place turns out to confuse" | A record per version would survive it | [V] | `docs/answer_versions.md`, "Later" |
| N6 | **"Agents don't include a model, and there is no side-by-side comparison of agents or models"** | **Collides** with the admission test, the second opinion, group comparison, and tests that swap the model | [V] for the decision, [I] for the collision | `docs/generalization_refactor.md`, "Decisions made by the user (2026-10-30)" |
| N7 | Users' own agents and skills | Their histories would then be per user | [V] | `docs/skills.md`, "Later" |
| N8 | Whether a side chat's model is told so | Changes what an answer is told. A side chat also reads its parent live, so a later edit there changes its past | [V] | `docs/side_chats.md`, "Not built", "The history of a side chat" |

### Words that already mean something

| Word | Meaning today | Label | Source |
|---|---|---|---|
| **run** | An answer being written (`AnswerRun`, `runId` in the stream and for Stop). Also the tasks for speech and stories, `run_agent()`, and a release's number. The notes say "run" for a night of the consolidation too | [V] | `backend/services/answer_runs.py`; `backend/services/speech/runs.py`; `backend/services/story/runs.py` |
| **revision** | Only a note's (`kb_note_revisions`). The page calls it "History" | [V] | `backend/services/knowledge_base.py`; `src/app/knowledge-base/note-history.component.ts` |
| **version** | The edit counter of a message and a conversation; to users, an answer's versions; a note's newest revision; a story's switch; the format of catalog and conversation files | [V] | `messages.version`; `docs/answer_versions.md`; `story_versions` |
| **alternative** | An answer's version, in code | [V] | table `message_alternatives` |
| **snapshot** | Only the memory in a conversation's prompt | [V] | `backend/services/memory_snapshot.py` |
| **record** | An answer's tool record | [V] | `backend/llm/tool_record.py` |
| **history** | What the model gets of the chat, and the page's list of a note's versions | [V] | `backend/services/conversation_history.py` |
| **file** | A file of a conversation, a kept file of a note, "All files", the catalog file, the conversation file | [V] | `docs/files.md`; `docs/conversation_file.md` |
| **note** | A knowledge base note, a memory note, a story note, the note that asks a model to go on | [V] | tables `kb_notes`, `message_memory_notes`, `message_story_notes` |
| **change**, **take**, **proposal** | Parts of a story. "Proposal" is also the check-up's word | [V] | `backend/services/story/`; `docs/memory_checkup.md` |
| **review**, **dream** | The memory review; the nightly consolidation, in code and as authors | [V] | `kb_note_revisions.author` |
| **check-up** | The planned weekly pass. The clinic also uses it for a case's follow-up | [V] | `docs/memory_checkup.md`; `docs/agent_clinic.md`, "A case" |
| **persona** | An agent, in code | [V] | table `personas` |
| **case, patient, surgeon, treatment, timeline** | No meaning found in the code | [V] | search over `backend`, `src/app`, `helm`, `catalog` |

### Earlier products and removed code

| # | Finding | Label | Source |
|---|---|---|---|
| H1 | No table for prompts, traces, audits or versions of agents was ever in the repository. The searched names have no hit, except those in the next three rows and the ones the clinic's note itself proposes (38e8355) | [V] | `git log --all -S`, `git log --all --grep` |
| H2 | `langsmith` was only a line in `requirements.txt`, from 2025-12-02 to 2026-10-30. No setup for tracing was found | [V] | b05ff6d, 7334fe7 |
| H3 | `run_id` was the id of a step in the old LangGraph agent, not a stored run | [V] | `git log --all -S run_id`, `backend/services/agent.py` |
| H4 | In July 2025 a middleware logged each request's method, path, size, status and time into `crud_operations.log`, not its body. Today everything goes to one `application.log` | [V] | 2beb8d6; ec744e1; `backend/security/logging.py` |
| H5 | The 2024 app kept a system prompt per conversation, and in June 2025 there was one per user. Both held one state | [V] | 604e8dd, 307b612, 63eefcb, 38f531d |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "Agents' prompts are overwritten, and the background jobs leave almost no trace" (In short) | **Yes.** The log has who changed which fields, not the text. For the jobs, see J1 to J4 | [V] | `backend/database/db.py::update_persona`; `backend/api/catalog.py::admin_update_persona` |
| "The review and the agents name the chat, the consolidation doesn't" (What influences an answer) | **Yes,** in the code. The counts beside it come from the owner's instance and weren't checked [U] | [V] | `backend/services/memory_dream.py::dream`; `backend/services/memory_review.py::_review` |
| The surgeon's chats "stay out of the patient's memory, the review and the consolidation, as the builder's do (`conversations.story_of`)" (The surgeon) | **For the builder, yes, with two limits.** The review, the consolidation, past chats, the sidebar and the chat search leave them out. But an agent picked as builder keeps its memory tools and is only asked to save nothing unless the user wants it. And `story_of` can't be reused: it points to the story's conversation, with one builder chat for each | [V] [T] | `backend/database/db.py::get_conversations_for_memory_review`, `::get_memory_dream_activity`; `backend/services/past_chats.py::_left_out`; `backend/services/chat_search.py`; `backend/services/tools/story_tools.py` (the builder's prompt for an agent); index `idx_conversations_story_of`; `story_test.py::test_builder` (for past chats it only checks that the source names the column) |
| "`docs/memory_checkup.md` (planned on 2026-11-28, not built)" (The weekly check-up) | **Yes.** The doc says it was written on 2026-11-27, and it was committed on 2026-11-28. No code names it | [V] | 081e20b; search for `checkup` in `backend`, `src`, `helm` |
| "Changing an agent's prompt needs an admin, as today" (Who may use it) | **Yes,** and a private agent also needs its creator. But every user can replace the whole prompt of one conversation | [V] | `backend/api/catalog.py::admin_update_persona`; `backend/catalog/service.py::update_persona`; `backend/api/messages.py::set_system_prompt` |
| *Not asked:* "Agents are written in two places only … and the catalog import goes through them" (History) | **No.** The import does go through them. But renaming or deleting a skill and deleting an MCP server change `personas` with statements of their own, and `delete_persona()` removes the row | [V] | `backend/services/skills.py::update_skill`, `::delete_skill`; `backend/services/mcp/store.py`; `backend/database/db.py::delete_persona` |
| *Not asked:* "The history itself is already stored" (History) | **Mostly.** An edited message keeps only its new text, and a switched answer changes what later ones seem to have read | [V], the effect [I] | `docs/answer_versions.md`, "Decisions"; `docs/generalization_refactor.md`; `CLAUDE.md`, "Message System" |

## Fit to our constraints

- **The records fit.** They follow D2, D3 and D8, need only new tables and columns (G3), and don't change a request (D14).
- **K1, who:** `db.update_persona()` doesn't get the user. `service.update_persona()` does, but the statements in `skills.py` and `store.py` don't pass through it. [V]
- **K2, versions:** regenerating, switching and deleting a version move the tool record. A record of what was told has to be moved in the same functions, or an answer shows another version's prompt. [I] `backend/database/db.py::store_answer_version`, `::switch_answer_alternative`, `::delete_answer_alternative`
- **K3, deleting:** texts stored once under a hash belong to no conversation, so no cascade reaches them. A memory line that the user deletes for good would stay readable in old prompts. Today's snapshots and memory notes already keep such copies, but only as long as their chat exists. [I]
- **K4, size:** the memory is a part of the prompt and, in the clinic note's own count, had 602 different lines in eight weeks. So "the texts repeat from answer to answer" holds for the app's and the agent's parts, and less for the memory. No measurement was found. [I]

## Not found

- A decision for or against recording prompts, model calls or agents' versions.
- A rule on how long anything of a signed-in user is kept, or a figure for the size or growth of the database.
- A restore after a loss of data. The notes only tell of restored copies for testing.
- The app's own version in the code or the database. A record can't name the release that wrote it without something new. (Searched: `APP_VERSION`, `IMAGE_TAG`, `BUILD_SHA`, `GIT_SHA`.)

## Recommendation

1. **Copy the notes' pattern for agents and skills** (D8): full copy, same transaction, author, reason, no foreign key to what may be deleted, restore as a new revision, 409 on an old version. Write the revision where every statement passes, which includes the ones in `skills.py` and `store.py`, and keep the last state of a deleted agent. Leave the image out or store it once (G7).
2. **Keep what was told beside the message** (D3), per version of the answer, and move it wherever the tool record moves. Add **the agent's id and name** (L2), the effort and the app's version.
3. **Open a job's row when it starts** and close it at the end, so that a killed run shows (J4). One row per review with its parts (J3). Fill it in `run_memory_agent()`.
4. **Choose names that are free.** `memory_runs.run_id` would stand beside the answer's `runId`: `memory_jobs` and `job_id` are unused as far as searched. Avoid "file" for a patient, and keep "check-up" for one of its two meanings.
5. **Give the surgeon's chats a marker of their own,** and leave them out in every place that names `story_of` today.
6. **Decide before building what deleting means** (K3).
7. **Ask the owner about N6** before the test bench compares models or agents. A test inside a case may be something else than the comparison they declined, but the notes don't say.

## New questions

1. Does "no side-by-side comparison of agents or models" (2026-10-30) still stand, and does it cover tests in a case?
2. When a user deletes a note for good or a chat, must its text also go from the stored prompts?
3. Is there a limit on how long records are kept, or are they kept like messages, without one?
4. Who may see an agent's earlier prompts: admins only, or everybody who can read the present one (P8)?
5. Are guests' answers recorded too? They would go with the guest's data, but they add writes to a public demo.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| The status line of `docs/story_agent.md` says that packages 1 and 2 are built. Its own table says the same of 3 and 4 | [V] | `docs/story_agent.md`, "Work packages" |
| Still listed as missing, but built since a9c706a: the tool record of a stopped answer | [V] | `docs/answer_versions.md`, "Later"; `docs/generalization_refactor.md`, "Known issues" |
| `docs/user_management_implementation.md` is an old plan that was built differently, and doesn't say so. `docs/authentication.md` describes what exists | [V] | both |
| `application.log` grows without a limit: a plain `FileHandler`, no rotation | [V] | `backend/security/logging.py` |
| The part of `test_builder` on past chats checks the source's text, not a search | [V] | `backend/services/tests/story_test.py::test_builder` |

## Confidence

**High** for what was decided and for the code as it is: both were read at 38e8355, and most decisions stand in a note and in a commit. **Medium** for "never tried": the searches went through all refs by name and content, but only for the names listed above, and work that was never committed leaves no trace. **Low** for growth, since no figure exists.
