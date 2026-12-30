# The clinic: seams report 2 (Q2)

- **Question:** How does a complete history of agents (`personas`) and skills land in this code: which code writes them, what must a revision hold, what do restore, delete, import and seeding mean for it, and how does the Agents page show it?
- **Lens:** Seams
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 38e8355, note `docs/agent_clinic.md` @ 38e8355. Another session changed `schema.sql`, `tables.py` and `db_init.py` (story tables) in the working tree during the research. The writers and the table lists were checked against the commit.
- **Searched:** `backend/database/` (`db.py`, `db_init.py`, `tables.py`, `queries/`), `backend/app_init.py`, `backend/catalog/`, `backend/api/` (`catalog.py`, `knowledge_base.py`, `messages.py`, `conversations.py`, `mcp.py`), `backend/services/` (`skills.py`, `knowledge_base.py`, `mcp/`, `memory_*.py`, `story/versions.py`, `file_store.py`, `hidden_content.py`), `backend/llm/`, `src/app/catalog-admin/`, `src/app/knowledge-base/`, the tests, `docs/skills.md`, `docs/model_catalog_api.md`, `docs/past_chats.md`, `docs/stories.md`, `docs/knowledge_base.md`. No web sources were needed.

## Answer

The history fits the code well, but the note's claim about the seam is wrong. `personas` has more writers than `db.create_persona()` and `db.update_persona()`: renaming or deleting a skill and deleting an admin's MCP server change agents with raw SQL in two other modules, `db.delete_persona()` removes them, and one-time backfills change them at a start [V]. Skills are written in three functions, none of which knows who the user is [V]. So a revision has to be written by one shared helper, inside the transaction of each of these writers. A revision should hold the whole row as JSON, with the skills by name and the creator and `public` at the time, so that later columns are included and the existing visibility rule works on old versions. The history of notes is a good pattern (the version is the newest revision's id, a conflict check, a restore is a new revision), but its code is tied to notes. Agents and skills have no conflict check today, and the agent dialog sends every field but the image, so the last save silently wins [V]. A plain restore through the existing update would be refused when a skill or an MCP server of the old version is gone [V]. The history alone doesn't explain an old answer: messages don't store their agent, and a chat's agent and variable values are overwritten [V]. That link has to be part of the third record, `message_requests`.

## Evidence

### Who writes agents and skills

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | Creating and editing an agent on the Agents page goes through the service to `db.create_persona()` and `db.update_persona()`. The user is known in the service, but not passed on to `db` | [V] | `backend/api/catalog.py::admin_create_persona`, `admin_update_persona`; `backend/catalog/service.py::create_persona`, `update_persona` |
| E2 | The import of a catalog file goes through the same service functions, with the importing admin as user. Seeding goes through `create_persona()` only, without a user; existing agents are kept | [V], seeding also [T] | `backend/catalog/catalog_file.py::_import_persona`, `_save`, `seed_catalog`; `backend/catalog/tests/catalog_api_test.py::run_seeding` |
| E3 | Renaming a skill changes the lists of all agents that have it, with a raw `UPDATE personas` in the skill's transaction | [V], [T] | `backend/services/skills.py::update_skill`; `backend/services/tests/skills_test.py::check_agents_rename_delete` |
| E4 | Deleting a skill takes it off the agents, also with a raw `UPDATE personas` | [V], [T] | `backend/services/skills.py::delete_skill`; `skills_test.py::check_agents_rename_delete` |
| E5 | Deleting an admin's MCP server takes its slug off the agents, with a third raw `UPDATE personas`. It stores `[]` where the service stores NULL for "none" | [V] | `backend/services/mcp/store.py::delete_server`; `backend/catalog/service.py::_check_mcp_servers` |
| E6 | Three one-time backfills update agents: the creator, `public`, and the turned-around sort orders. Each runs only at the start that adds its column, after the schema and in its transaction | [V] | `backend/database/db.py::backfill_persona_creators`, `backfill_persona_public`, `reverse_sort_orders`, `init_tables`; `backend/database/db_init.py::execute_schema_sql` |
| E7 | An agent is deleted by `db.delete_persona()`. Deleting a user would also set `created_by` to NULL through the foreign key, but nothing calls `db.delete_user()` | [V] | `backend/database/db.py::delete_persona`, `delete_user`; `schema.sql::create_personas_table` |
| E8 | Skills are written by `create_skill()`, `update_skill()` and `delete_skill()`. The `SKILL.md` import, the catalog import and seeding go through the first two. None of them takes a user; only the API's log line names one | [V] | `backend/services/skills.py`; `catalog_file.py::_import_skill`; `backend/api/catalog.py::admin_update_skill` |
| E9 | A write always runs the `UPDATE` when fields were sent, also when nothing differs. The trigger then sets a new `updated_at` | [V] | `db.py::update_persona`; `skills.py::update_skill`; `schema.sql::create_personas_trigger` |

### Triggers in this repository

| # | Finding | Label | Source |
|---|---|---|---|
| E10 | Triggers here fill in a column of the row that is being written: `updated_at`, and `messages.memory_vault`. None writes to another table | [V] | `schema.sql::create_update_timestamp_function`, `create_message_memory_vault_trigger` |
| E11 | The reason given for the memory trigger applies here too: messages are stored in four places "and none may be missed" | [V] | `docs/past_chats.md`, "Which memory a message belongs to" |
| E12 | Nothing hands the user or a reason to the database. `set_config` and `current_setting` are not used, and `SET LOCAL` only sets the statement timeout | [V] | `backend/services/past_chats.py`, `chat_search.py`; search over `backend/` |

### What a change means for answers

| # | Finding | Label | Source |
|---|---|---|---|
| E13 | An answer reads the agent's row when it starts. So an edit reaches every running chat with its next answer, except a chat with a system prompt of its own | [V] | `backend/catalog/resolver.py::persona_prompt_for_conversation`, `persona_tool_groups`, `persona_skills`; `backend/api/messages.py::_answer_parts`, `_own_system_prompt` |
| E14 | The agent's prompt is the start of the system prompt. The skills' names and descriptions follow later | [V] | `backend/llm/prompts.py::build_system_prompt`, `with_skills` |
| E15 | A change of the beginning loses the provider's cache from there on, and Claude drops the thinking after it once. The docs name a change of the agent's tools and a new `{{date}}` as such causes; an edited prompt works the same way | [V], the edited prompt [I] | `docs/model_catalog_api.md`, "What changes the history here" |
| E16 | The text of a skill is only sent when the agent loads it. That text then stays in the answer's tool record and is never cut. So for an answer that loaded a skill, the text of the time is kept already | [V], [T] for the cut | `backend/services/conversation_history.py::UNCUT_TOOLS`; `test_loaded_skills_are_never_cut` in `backend/llm/tests/test_history.py`, named in `docs/skills.md`, "Testing" |
| E17 | A message doesn't store its agent. It has the model's id and name, the usage and `memory_vault`, which is an agent's id only for one with its own memory | [V] | `schema.sql::create_messages_table`, `create_conversation_memory_vault_function` |
| E18 | A chat's agent and variable values are one row that `PATCH` overwrites. The agent can change in the middle of a chat | [V] | `backend/api/conversations.py`, `db.update_conversation()` call; `docs/past_chats.md`, "Per message, not per conversation" |
| E19 | A new version of an answer keeps the answer's id. The time it was written is in `time`, not in the id | [V] | `db.py::last_answer_time`; `docs/answer_versions.md` |
| E20 | A variable without a value falls back to its default, and unknown placeholders stay in the text. Values of variables that no longer exist are ignored, not deleted | [V] | `resolver.py::render_prompt` |
| E21 | The memory review and the nightly consolidation also get the agent's prompt, so its version matters for them too | [V] | `backend/services/memory_review.py`, `memory_dream.py`, calls of `persona_prompt_for_conversation` |

### Models

| # | Finding | Label | Source |
|---|---|---|---|
| E22 | An agent has no model. The chat's model answers, else the user's default, else the first enabled one | [V] | `docs/model_catalog_api.md`, "Personas (agents)"; `resolver.py::resolve_model` |
| E23 | Effort, temperature, `top_p`, `extra_body`, output limit, images per request, the API and the model's name at the provider are columns of the model. Admins overwrite them, and they apply to every agent and chat. The provider's address is written again at every start | [V] | `schema.sql::create_llm_models_table`; `service.py::update_model`, `upsert_provider`; `resolver.py::build_model_config` |
| E24 | An answer keeps the model's id, its display name and the usage, but none of these settings | [V] | `schema.sql::create_messages_table`, `create_message_alternatives_table` |
| E25 | `ModelConfig` has everything the call used in one object, also the API key and the provider's headers | [V] | `backend/llm/types.py::ModelConfig` |

### Saving and conflicts

| # | Finding | Label | Source |
|---|---|---|---|
| E26 | `PersonaOut` has no version and no time of the last change. `SkillOut` has `updatedAt`, which nobody sends back. Neither update checks what the edit started from | [V] | `backend/models/catalog.py::PersonaOut`, `PersonaUpdate`, `SkillOut`, `SkillUpdate` |
| E27 | The agent dialog starts from the list as the page loaded it and sends every field, except an unchanged image. An edit made elsewhere since then is overwritten without a word | [V], the overwriting [I] | `src/app/catalog-admin/persona-dialog.component.ts::save`; `catalog-admin.store.ts::savePersona` |
| E28 | Notes have the check: the version is the id of the newest revision, read under a row lock. A stale `base_version` is a `KBConflict`, HTTP 409 with the code `conflict` | [V], [T] | `backend/services/knowledge_base.py::_version`, `update_note`; `backend/api/knowledge_base.py::_error`; `knowledge_base_test.py::test_page_edits_and_versions` |
| E29 | The catalog's 409 already means "the name is taken", with plain text. The skills list asks "Replace?" on any 409 of an import | [V] | `service.py::CatalogConflict`; `backend/api/catalog.py::_http_error`; `src/app/catalog-admin/skills-tab.component.ts::importFile` |

### Who may see what

| # | Finding | Label | Source |
|---|---|---|---|
| E30 | An agent that isn't public is seen, changed and exported only by its creator. For other admins it is a 404 | [V], [T] | `resolver.py::persona_of_another`; `service.py::_persona_for`; `catalog_api_test.py::run_private_agents_and_default` |
| E31 | The rule reads only `public` and `created_by` from a dictionary. It would work on an old state that has both | [V], the use [I] | `resolver.py::persona_of_another` |
| E32 | `public` can change both ways. An agent without a creator that is made private becomes the saving admin's | [V], [T] | `service.py::update_persona`; `catalog_api_test.py::run_private_agents_and_default` |
| E33 | Skills are seen by every admin. The list leaves out the names of other creators' private agents | [V] | `backend/api/catalog.py::_shown_agents` |
| E34 | The current prompt of a usable agent goes to every user with the picker's list. So the history adds only old versions to what users can see today | [V] | `backend/models/catalog.py::PublicPersona`; `service.py::persona_public` |

### The history of notes

| # | Finding | Label | Source |
|---|---|---|---|
| E36 | `_add_revision()` stores the whole note after every change, in the same transaction, with the action, the author, the chat, the agent and a reason. A save that changes nothing adds no revision | [V] | `knowledge_base.py::_add_revision`, `update_note` |
| E37 | The list comes without contents, newest first. One version is loaded at a time | [V], [T] | `knowledge_base.py::list_revisions`, `get_revision`; `knowledge_base_test.py::test_api` |
| E38 | Restoring is an update with the old values and a reason ("Restored the version of …"), so nothing is lost. | [V], [T] for the new revision | `knowledge_base.py::restore_revision`; `schema.sql::create_kb_note_revisions_table`; `knowledge_base_test.py::test_page_edits_and_versions` |
| E39 | Deleting a note for good deletes its revisions. They are never thinned out otherwise | [V] | `knowledge_base.py::delete_note`; `schema.sql::create_kb_note_revisions_table` |
| E40 | All of this is written for notes: the queries, the store, the labels and the preview. The page shows a version in full, not what changed | [V] | `knowledge_base.py::_revisions_query`; `src/app/knowledge-base/note-history.component.ts`, `kb-labels.ts` |
| E41 | General parts of the page's code: the layout (list beside preview, stacked on a phone), the counter that drops late answers, `formatDateTime()`, and the way it handles a conflict on restore | [V] | `note-history.component.ts::select`, `restoreSelected`; `note-history.component.scss`; `kb-labels.ts::formatDateTime` |
| E42 | No text comparison was found in the frontend, and none of the usual packages in `package.json`. The backend uses Python's `difflib` | [V] | `package.json`; `backend/services/hidden_content.py` |

### Restoring and deleting

| # | Finding | Label | Source |
|---|---|---|---|
| E43 | An update with a skill or an MCP server that no longer exists is refused with 400. A tool group the app no longer has fails the check of the request | [V], skills [T], tool group [I] | `skills.py::check_agent_skills`; `backend/services/mcp/servers.py::check_persona_servers`; `PersonaUpdate.tools`; `catalog_api_test.py::run_skills` |
| E44 | Reading an agent is lenient: unknown tool groups and skills are left out | [V] | `service.py::_tools`; `skills.py::skills_by_name` |
| E45 | A skill can be renamed, an MCP server's slug can't change | [V] | `skills.py::update_skill`; `backend/models/mcp.py::McpServerUpdate` |
| E46 | The agent dialog shows picked skills and servers that no longer exist, so that they can be removed | [V] | `persona-dialog.component.ts`, constructor (`mcpOptions`, `skillOptions`) |
| E47 | Chats and knowledge bases keep the id of a deleted agent, without a foreign key. The knowledge base page still lists its notes | [V] | `schema.sql::create_conversations_table`, `create_kb_notes_table`; `backend/api/knowledge_base.py::_vaults` |
| E48 | Seeding finds agents and skills by name. A deleted one comes back at the next start with a new id. A renamed one also comes back, as a second one under the old name | [V], renamed [I] | `catalog_file.py`, module text, `_import_persona`, `_import_skill` |
| E49 | Undo of the builder's changes to a story has a rule for the same problem: what was changed since is never taken back unasked | [V] | `docs/stories.md`, "Taking something back"; `backend/services/story/versions.py::ChangedSince` |

### Size and storage

| # | Finding | Label | Source |
|---|---|---|---|
| E50 | An agent's image is a data URL of a WebP of at most 256 pixels per edge, quality 85 | [V], [T] | `backend/services/file_store.py::agent_image`; `catalog_api_test.py::run_agent_images` |
| E51 | Encoded the same way, random noise of 256 × 256 pixels gives 66 KB, blurred noise 10 KB. The first is about the worst case. No real images were measured | [I] | own measurement with Pillow, 2026-12-30 |
| E52 | Nine columns were added to `personas` after its first version (own memory, hidden, MCP servers, skills, creator, public, image, auto memory, speech) | [V] | `schema.sql`, the `ALTER TABLE personas` statements |
| E53 | A story's versions keep the row as JSON, with the column list taken from the table itself | [V] | `backend/services/story/versions.py::SCENE_COLUMNS`, `_held` |

### Conventions for tables and backfills

| # | Finding | Label | Source |
|---|---|---|---|
| E54 | A new table goes into `schema.sql` (`CREATE TABLE IF NOT EXISTS`, one column per line, since `--prod` reads them line by line), `tables.py`, and in `db_init.py` into `EXPECTED_TABLES` and the drop order | [V] | `db_init.py::parse_schema_columns`, `EXPECTED_TABLES`, `drop_all_tables` |
| E55 | The schema runs on two paths, `init_tables()` and `db_init`, and each calls the backfills itself | [V] | `db.py::init_tables`; `db_init.py::execute_schema_sql` |
| E56 | Two patterns for a backfill exist. One is detected before the schema runs, for a new table by its absence. The other is an idempotent statement that runs at every start | [V] | `db_init.py::initialize_database` (`uploaded_files`); `schema.sql::backfill_conversations_last_message_at` |
| E57 | The catalog is seeded after the schema and its backfills. The chart runs one backend and replaces it with `Recreate` by default | [V] | `backend/app_init.py::main`, `run_catalog_seed`; `helm/advanced-llm-chat/templates/backend.yaml`, `values.yaml` |

### What does part of this already

| # | Finding | Label | Source |
|---|---|---|---|
| E58 | The catalog export has every agent and skill in full, and importing it restores them by name, skills first. It is made by hand, says nothing about who, when or why, and leaves out other creators' private agents | [V] | `catalog_file.py::export_catalog`, `import_catalog` |
| E59 | A skill can be downloaded as `SKILL.md` and imported again with replace. That keeps whether it is enabled | [V], [T] | `skills.py::import_skill_md`; `catalog_api_test.py::run_skills` |
| E60 | The log names the admin and the fields of a change, not the values | [V] | `backend/api/catalog.py::admin_update_persona` |

### Tests

| # | Finding | Label | Source |
|---|---|---|---|
| E61 | `skills_test.py` covers skills and the agents' lists in-process, in a database it creates. `mcp_test.py` does the same for MCP servers | [V] | `backend/services/tests/skills_test.py`, `mcp_test.py` |
| E62 | `catalog_api_test.py` covers the API, visibility, import, seeding and images. It needs a running backend and wipes the catalog | [V] | `backend/catalog/tests/catalog_api_test.py`, module text, `wipe_catalog` |
| E63 | The frontend has one spec for the Agents page, about the auxiliary model, and none for the knowledge base page | [V] | `src/app/catalog-admin/catalog-admin.store.spec.ts`; no `*.spec.ts` in `src/app/knowledge-base/` |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "Agents are written in two places only (`db.create_persona()`, `db.update_persona()`)" (History, 1) | **No.** Also `update_skill()`, `delete_skill()`, `delete_server()`, `delete_persona()` and three backfills | [V] | E3–E7 |
| "and the catalog import goes through them" (History, 1) | Yes for agents. Skills have writers of their own | [V] | E2, E8 |
| "a history with restore, like the notes" (History, 1) | The pattern fits. The code can't be reused as it is, and a restore needs a rule for what is gone | [V] | E36–E45 |
| "The first revision is the state on the day this arrives" (History, 1) | Possible with the repository's patterns. It must run after the other backfills | [V], the order [I] | E6, E55, E56 |
| Kept today of the agent's prompt, tools and skills: "the current state" (What influences an answer) | Yes. One exception: the text of a skill an answer loaded is in its tool record | [V] | E16 |
| "The model, its effort: per agent and chat" (Where to treat) | **No.** The model is per chat or user default. The effort is a setting of the model, for everybody | [V] | E22, E23 |
| "The agent's prompt: editable on the Agents page, admins only" (Where to treat) | Yes, and a private agent only by its creator. A chat can also have a system prompt of its own | [V] | E13, E30 |

## Fit to our constraints

- **Postgres and SQLAlchemy Core:** a table with a JSONB column and an index is enough. It has no statement that can fail.
- **Startup rules:** the first revisions can be written by an idempotent function at the end of both schema paths, so no detection flag is needed.
- **Downstream forks:** a JSON copy of the row takes along columns a fork adds. Raw SQL in a fork that changes agents would miss the helper; the guard in the recommendation covers that.
- **Angular Material and i18n:** the dialogs of the Agents page already get the page's store. Texts the server writes into `reason` are English and can't be translated, so what the app itself did should be a code.
- **Public repository:** revisions are data in the database. Nothing of them reaches the repository or the catalog export.

## Not found

- A history, an audit table or a conflict check for agents, skills, models or MCP servers: searched the schema, `catalog/`, `skills.py` and the Agents page.
- A trigger that writes to another table, or a way to hand the user to the database: searched `schema.sql` and `backend/`.
- A component or helper in the frontend that shows the difference between two texts: searched `src/app` and `package.json`.
- A place where a message stores its agent or the variable values: searched the schema and `messages.py`.
- A test that two edits of an agent at the same time behave in some defined way.

## Recommendation

1. **One helper, called by every writer in its own transaction.** For example `backend/database/revisions.py`, which imports only the tables, so `db.py`, `skills.py` and `mcp/store.py` can use it. It takes the connection, the row before and after, and a small "change" (action, user, reason). `create_skill()`, `update_skill()`, `delete_skill()`, `import_skill_md()` and `delete_server()` need a user parameter; the `db` functions an optional one.
2. **A guard instead of a trigger.** Before a write, the helper compares the locked row with its newest revision. If they differ, it first stores the row as it is, with the action "found". The same comparison runs for all agents and skills at every start, after the backfills. This writes the first revision, catches changes made by SQL, by a fork or by an older version of the app, and never loses a state that the app is about to overwrite. It compares only the columns both sides have, so a new column doesn't add a revision to every agent.
   - A trigger would miss nothing either. But it would need the user and the reason through session settings, and it would be the first here that writes to another table. It is the fallback if the guard proves too weak.
3. **What a revision holds:** the item's id without a foreign key, the action, the state as JSON (all columns but `id`, `created_at`, `updated_at`), the names of the changed columns, the user's id without a foreign key (NULL: the server), a reason, the revision it was restored from, and the time.
   - The image stays in the state. It is small (E51), and the list must not load the states.
   - `created_by` and `public` belong in the state for the visibility rule, `enabled` and `sort_order` for completeness.
   - Leave out a column for the case until cases exist. Adding one later is a single line.
   - As both kinds have the same shape, one table with a `kind` is less code than two. Two tables work as well.
4. **No revision when nothing changed.** Compare the states the way the API shows them, since `[]` and NULL mean the same for skills and servers (E5), and an older `speech` lacks newer keys. Otherwise every "Save" and every import of a full export adds a revision to every agent.
5. **A conflict check with the same change:** `version` (the newest revision's id) in `PersonaOut` and `SkillOut`, an optional `baseVersion` in the updates, checked under a row lock. The 409 needs a code of its own, since 409 already means a taken name. The dialog then offers to load the new state or save anyway, as the note editor does.
6. **Restore is a new revision, and takes back behaviour, not access.**
   - Restored: prompt, variables, description, tools, skills, MCP servers, both memory switches, image, speech, and the name if it is free.
   - Kept as they are now: `public`, `available_to_guests`, `enabled`, `hidden`, `sort_order`, `created_by`. Otherwise undoing a prompt could show an agent to guests again. Notes and the `SKILL.md` import do the same (E38, E59).
   - What no longer exists is left out, and the page says so before the restore. A renamed skill is found through the skills' history: the skill that had the name at that time, under its present name.
   - The two memory switches need a word in the dialog: `own_memory` moves the agent to another knowledge base.
   - The page should say that running chats get the restored prompt with their next answer, and that each pays its input once without the cache. That is the same as for any edit.
7. **Deleting keeps the history,** with a last revision "deleted". Chats and notes still point to the id, so an agent restored under its old id gets them back. That needs an insert of its own, as `_catalog_values()` refuses an `id`. If the name was taken meanwhile, for example by seeding, it needs another one. A way to delete the history as well is the owner's decision.
8. **Who sees it:** admins, through `_persona_for()`, and each version also through `persona_of_another()` with its own `public` and `created_by`. So drafts from the time when an agent was private stay its creator's after it is made public. The same rule decides who sees a deleted agent.
9. **No history for models now.** Settings stored per answer (`message_requests`) explain an answer and show when an effort changed. They don't give an undo, which is worth little for a handful of numbers. Store `ModelConfig` without the API key and the headers.
10. **Link the answer to the history.** `message_requests` should have the agent's id, the id of its newest revision and the variable values. `memory_runs` should have the revision too. For older answers the revision can only be guessed from the message's `time` (not its id) and the chat's present agent.
11. **The Agents page:** a history button on each agent's card and each skill, which opens a dialog with the list beside the version. Make the list a component of its own that takes neutral entries (icon, label, date, reason, current), and use it in the notes' history too. For prompts, what changed against the version before matters more than the full text, so the server can send a line comparison with `difflib`. The look needs a mockup.
12. **Tests:** a new `backend/services/tests/agent_history_test.py` in the style of `skills_test.py`. Its core is one check after every writer in E1–E8: the newest revision equals the row. Then the guard, no revision without a change, the conflict, restoring with missing and renamed skills, deleting and restoring under the old id, and visibility across a change of `public`. A few API cases in `catalog_api_test.py`, and specs for the store and the list component. The new tables must go into the drop order of `db_init.py`, or a reset leaves old revisions behind that would match new ids.

## New questions

- Should a deleted agent's history be kept for good, or can its creator delete it (the owner's decision)?
- May a restore bring back `own_memory` without asking, as it changes which knowledge base the agent writes to?
- Should the history also cover the admins' MCP servers? Their names, descriptions and instructions are part of the prompt. `message_requests` covers the explaining, not the undo.
- Does the page need a text field for "why", or is a reason only given by treatments and by the app?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| `--force-reset` doesn't drop `skills`, `mcp_servers`, `mcp_tokens`, `mcp_oauth_flows`, `mcp_auto_accept` and `conversation_memory_snapshots`, so their rows survive a reset | [V], the effect [I] | `backend/database/db_init.py::drop_all_tables` |
| `EXPECTED_TABLES` lacks 12 tables of the schema, among them `skills`, the MCP and the story tables, so the check at the end doesn't notice when one is missing | [V] | `db_init.py::EXPECTED_TABLES` |
| If the user who created a private agent is deleted in the database, the agent becomes everybody's, as one without a creator is. The app itself never deletes signed-in users | [I] | `schema.sql::create_personas_table`; `resolver.py::persona_of_another` |
| A seeded agent or skill that is renamed in the app comes back under its old name at the next start | [I] | `catalog_file.py::_import_persona`, `_import_skill` |

## Confidence

High for the writers, the missing conflict check, the pattern of the notes and what a restore runs into: all of it was read in the code, and much is covered by tests. Medium for the recommendation, above all the guard and the restore under the old id, since nothing was built or run. The image sizes come from artificial images.
