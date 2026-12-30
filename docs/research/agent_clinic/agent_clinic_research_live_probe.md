# agent_clinic: live probe report (Q9)

- **Question:** On real data, how large would a record of what each answer was told become, with and without storing repeated texts once, and how exactly can the memory that a past answer saw be rebuilt from the versions of the memory note by time?
- **Lens:** Live probe
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 38e8355, with another session's uncommitted change of one line in `backend/llm/prompts.py`
- **Searched:** a local copy of a private instance's database (60 days, read only); `backend/services/memory_snapshot.py`, `hidden_content.py`, `knowledge_base.py`, `memory_dream.py`, `side_chats.py`, `mcp/tools.py`; `backend/llm/prompts.py`, `tools.py`; `backend/api/messages.py`; `backend/catalog/resolver.py`; `backend/database/db.py`, `schema.sql`; `docs/mcp.md`, `docs/model_catalog_api.md`; the release tags

## Answer

Texts must be stored once. In full, the prompts and tool definitions of 804 answers take 19.1 MB in Postgres, compressed (23.8 kB per answer), next to a database of 44 MB. Each distinct text once takes 2.1 MB, 9 times less [V]. MCP tools can't be rebuilt; the token counts suggest about 38 kB more per answer, which would make it about 32 MB against 2.2 MB [I]. Per year that is about 120 to 280 MB in full and 13 to 20 MB once [I]. The memory can be rebuilt well: every stored snapshot (61 of 61) and every stored note (30 of 30) equals the version that was current at its time [V]. Replaying the rules of `memory_snapshot.py` names one certain version for 622 of 723 answers (86 %) and gives the exact text without any assumption for 396 (55 %). The difference is almost only one setting of the device that nobody stored [V]. The replay was right in 29 of the 30 notes that can check it [V]. So old answers get a usable reconstruction of their memory. Versions alone aren't enough for the rest: agents' prompts have no versions, MCP tools leave no trace, and the stored agent of a chat isn't always the one that answered [V].

## Evidence

"Answers" are generated answers: 866 stored ones without 107 copies, plus 45 earlier versions of regenerated answers (57 without 12 copies), so 804.

### Size (measurement 1)

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | Per answer, the parts that can be rebuilt have a median of 33.4 kB and at most 50.7 kB. All together: 30.0 MB of text, of which 188 texts (2.28 MB) are distinct. | [V] | probe P1 |
| E2 | In Postgres with its default compression (pglz), indexes included: 19.14 MB with every answer's full text, 2.12 MB with each text once (texts 1.69 MB, references 0.43 MB). 9.0 times less. | [V] | P1 |
| E3 | lz4 is larger in both cases: 21.7 and 2.21 MB. | [V] | P1 |
| E4 | A reference costs about 540 bytes per answer as one row per part, about 500 as one JSONB of hashes. | [V] | P1 |
| E5 | Of the 2.28 MB of distinct texts, 2.07 MB are the memory. All others together are 24 texts, 0.21 MB. | [V] | P1 |
| E6 | The versions of the memory note are kept already: 685 versions, 7.0 MB compressed. A reference to a version instead of the text would leave about 0.6 MB for 60 days. | [V] the sizes, [I] the 0.6 MB | P1, P8 |
| E7 | The app's own texts change with releases: 26 releases in the period, 12 different `prompts.py` and 10 different `tools.py`. If every change gave every variant a new text, it would be at most 58 texts, 0.58 MB uncompressed, instead of 15. | [V] | P1b |
| E8 | MCP: in 16 answers of 8 short chats the model counted a median of 9,600 input tokens more than the known parts explain at 4 characters per token. That is about 38 kB of definitions and server texts, more than all of the app's own prompt and tools. As a check, 9 short answers of agents without MCP servers are explained with a median error of 34 tokens. | [I] | P7 |
| E9 | The rate was 13.4 answers per day over the 60 days, 10.9 over the last 28, 18.8 over the last 14. | [V] | P1 |

The parts, in bytes of text. The present prompt and tools were used for all answers, and the memory from its versions:

| Part | Answers | Median | Largest | Sum, MB | Compressed, MB | Distinct | Distinct, MB |
|---|---|---|---|---|---|---|---|
| The agent's prompt | 772 | 2,931 | 4,845 | 2.67 | 1.73 | 4 | 0.008 |
| The app's sections | 772 | 7,348 | 9,176 | 6.06 | 3.26 | 5 | 0.036 |
| The skills list | 549 | 1,814 | 1,814 | 1.00 | 0.74 | 1 | 0.002 |
| The memory with its day | 726 | 4,516 | 20,323 | 7.55 | 4.79 | 164 | 2.066 |
| The chat's instructions | 87 | 518 | 1,091 | 0.06 | 0.06 | 3 | 0.002 |
| A chat's own system prompt | 32 | 18,640 | 18,690 | 0.60 | 0.33 | 2 | 0.037 |
| Tool definitions (17 or 18 tools for the main agents) | 804 | 15,398 | 16,503 | 12.08 | 5.20 | 9 | 0.128 |
| MCP section and tools | not found | | | | | | |

Per year [I]:

| | 13.4 answers per day | 18.8 per day |
|---|---|---|
| Full text, without MCP | 116 MB | 163 MB |
| Full text, with 38 kB of MCP (compressed like the other tools, 43 %) | about 197 MB | about 277 MB |
| Each text once | about 13 MB | about 18 MB |
| Each text once, the memory as a reference to its version | about 3.5 MB | about 5 MB |

New texts of the app per release and changes of the MCP servers add about 1 to 2 MB per year to the last two rows.

### Distinct memories (measurement 2)

723 answers had a memory; 46 had no memory tools and 35 came before the memory's first version.

| # | Finding | Label | Source |
|---|---|---|---|
| E10 | They saw 146 distinct memory texts, 162 with the day in the text. Per text: 5.0 answers on average, median 2, at most 109. 49 texts were seen by one answer only. | [V] by replay | P4 |
| E11 | The shared vault: 140 texts for 463 answers (3.3 per text). Agent A's own vault: 6 texts for 260 answers (43 per text). | [V] by replay | P4 |
| E12 | 517 of the shared vault's 657 versions were never in a prompt at an answer's start: the nightly job and the review write several in a row. | [V] by replay | P4 |

### Rebuild of what is stored (measurement 3)

| # | Finding | Label | Source |
|---|---|---|---|
| E13 | Snapshots: all 61 equal the version current at `taken_at`, as the code showed it for the device. | [V] | P3 |
| E14 | Notes: 30 of 30 `memory` texts equal the version current at the message's time exactly. For one, the next version came within 30 s. | [V] | P3 |
| E15 | All these columns are UTC. The server's zone is UTC and the code writes UTC. With `taken_at` moved by 1 or 2 hours only 25 to 45 of 61 match, with the notes' times moved by an hour 0 to 5 of 30. | [V] | P3, `backend/database/db.py::save_memory_snapshot` |
| E17 | Order the versions by `id`, not by `created_at`: 20 versions of the nightly job carry a time 1 to 139 ms before the version with the smaller id. | [V] | P4 |

### Rebuild of what past answers saw (measurement 4)

The rules: until the release of 2026-11-14 every answer took the memory fresh. Since then a chat takes a snapshot at its first answer, after 30 minutes without an answer, and when the vault or family mode changes. A side chat with its parent's agent uses its parent's snapshot, by the time of the parent's last answer.

| # | Finding | Label | Source |
|---|---|---|---|
| E18 | Since then 582 answers used 198 snapshots in 36 chats: median 3 per chat, at most 26. 162 were taken after a pause, 36 as the first. | [V] by replay | P4 |
| E19 | 485 of the 582 answers (83 %) had a snapshot that a later answer overwrote. Only 24 (4 %) still have their own row. | [V] by replay | P4 |
| E20 | Requests without an answer overwrite it too: the token indicator and the shown system prompt of manual editing build the prompt and store a new snapshot after a pause. 31 of the 36 rows of chats with answers since then are from such a request, 23 of them with another text than the last answers saw. The other 25 rows belong to chats without such answers. | [V] | P4, `backend/api/messages.py::context_size`, `::get_system_prompt`, `::_memory_prompt` |
| E21 | The replay is checked by the notes: each names what changed since the memory the model had. 29 of 30 come out word for word, 19 of them for snapshots that no longer exist. In the last one the snapshot was taken again while the first answer after a pause was still being written. | [V] the count, [I] the cause | P4 |
| E22 | Certainty over the 723 answers with a memory: 396 (54.8 %) one version and one text; 226 (31.3 %) one version, whose text depends on a setting of the device; 101 (14.0 %) with another doubt, below. | [V] | P4 |
| E23 | Before snapshots 135 of 141 answers are certain; the other 6 had a new version within 20 s. | [V] | P4 |
| E25 | 149 answers in 8 chats carry the vault of an agent that was created after them, and their chats name that agent. The saves made from these chats show another agent and the shared vault. The replay used that one. | [V] | P4 |
| E26 | `personas` has no versions. For 734 of the 758 answers whose agent still exists, its row changed after the answer (any column counts); for 46 no agent is stored. | [V] | P8 |

The 101 answers with another doubt (a few have two): the chat was a side chat, or had become one of its own by then, and the two readings give different versions, 51; the chat has its own system prompt now (its text is stored, but not since when), 32; a new version within 20 s, 12; a pause of almost exactly 30 minutes, 8.

### Where the lines come from (measurement 5)

| # | Finding | Label | Source |
|---|---|---|---|
| E27 | Shared vault, 61 lines (without 5 headings). First version with the line word for word: nightly job 43 (no chat stored), review 10 and agent 4 (both with their chat), user 4. So 14 of 61 lines (23 %) name a chat directly. | [V] | P5 |
| E28 | Agent A's vault, 26 lines: user 19, agent 7 (with chat), nightly job 0. 27 % name a chat. | [V] | P5 |
| E29 | For 39 of the 43 lines of the nightly job, the version just before has a similar line (ratio at least 0.6; median 0.88). | [V] | P5 |
| E30 | Those chains end at the review 24 times, at the agent 5, at the nightly job itself 12, at the user 2. So 43 of 61 lines (70 %) lead to a chat. With 0.5 it is 74 %, with 0.8 51 %. | [V] | P5 |
| E31 | Similarity is hardly needed: in all 193 versions of the nightly job that exchange one line for one, the new line stands in the old one's place, since each tool call is one version. Taking that as the rewording gives 47 of 61 lines (77 %). | [V] | P5, `backend/services/knowledge_base.py::memory_replace` |
| E32 | Followed through every author's rewordings to the first wording: 53 of 61 lines (87 %) name at least one chat, 24 of them several (at most 10). Median 5 wordings, at most 26. The other 8: 7 lines the nightly job added, 1 from the user. | [V] | P5b |
| E33 | The threshold of 0.6 misses real rewordings: 11 % of the nightly job's, 29 % of the review's and 45 % of the agent's are below it. Wrong hits are rare: 1 of 60. | [V] | P5b |
| E34 | For lines the nightly job wrote itself, the chats that had messages since its last run with changes are a short list: median 2, at most 8, exactly one in 11 of 24 nights. | [V] | P8 |
| E35 | Time in plain Python, versions loaded: origin of all lines 41 ms; with one-for-one rewordings followed 82 ms; the full history of all lines 162 ms. Comparing with every line of the version before, instead of only the ones that went, takes 9 s and finds the same. | [V] | P5, P5b |

Not followed: a line that was removed because its content was merged into another one. The nightly job removed a line without a new one in 37 versions, so some lines have more sources than their chain shows.

### Loading the versions (measurement 6)

| # | Finding | Label | Source |
|---|---|---|---|
| E36 | All 657 versions (10.9 million characters, 6.9 MB compressed): 51 ms median, 61 ms at most, 7 runs with a new connection each, psycopg2 over localhost. The other vault's 28: 1.7 ms. | [V] | P5 |
| E37 | One version by time: 2.4 ms. The replay over all answers: 7 ms once the versions are loaded. | [V] | P5, P8 |

## Probe log

**Environment.** Postgres 16.15 in a local container, reached from the host. The database copy was read with `default_transaction_read_only=on` in every session. Python from the repository's `.venv`, psycopg2, the app's own functions imported (`build_system_prompt`, `with_skills`, `with_memory`, `tools_for_groups`, `skill_tools`, `render_prompt`, `visible`, `change_note`). The app wasn't started and no model was called. The scripts printed counts, lengths and scores only.

**Setup.** `CREATE DATABASE llm_chat_ward_probe` for the size tables. Nothing else was created.

| Step | What it did | Result |
|---|---|---|
| Queries | `show timezone`; answers, copies, versions, snapshots and notes counted; `\d` of the tables | UTC; 866 answers from 2026-10-31 to 2026-12-30, 107 of them copies 1 to 3 ms after their original; 657 and 28 versions of the memory; 61 snapshots, 30 notes; default compression pglz |
| P3 | Compared each snapshot and note with the version current at its time: as it is and as the code shows it; again with the times moved by hours | E13 to E15. The version before a snapshot was at least 264 s old. The snapshot's day equals the date of `taken_at` in every zone tried, so the memory's zone can't be told from it |
| P4, first run | Replayed the rules with `messages.memory_vault` as stored | 172 answers seemed to come before their memory's first version, 3 notes didn't fit, 12 earlier versions were copies |
| P4c | Checked the vault and the agent of answers against the agents' creation and the chats' saves | E25 |
| P4, second run | The same with the vault corrected, copies left out, side chats on their parent's snapshot and their parent's notes counted | E10 to E12, E17 to E23; 1 note doesn't fit |
| P5, P5b | First version of each line; rewordings followed with several thresholds, with one-for-one exchanges, and to the first wording; load times | E27 to E33, E35 to E37 |
| P1 | Built the parts of all 804 answers; stored them once in full (one row per answer) and once by SHA-256 (`texts`, plus one row per part or one JSONB per answer), with pglz and lz4; `VACUUM FULL`, `pg_total_relation_size`, `pg_column_size` | E1 to E6, E9 |
| P1b | Mapped each answer to the release tag before it and counted the versions of `prompts.py` and `tools.py` | E7 |
| P7 | Compared input tokens of answers with one model call, no attachments and little history with the characters of the known parts | E8. |
| P8, P9 | Chats per night; agents changed after an answer; size on disk; the 5 snapshot rows taken before their chat's last answer ended | E6, E26, E34, E37. Of the 5 rows 3 match the replay, 1 chat has its own system prompt, 1 had stopped being a side chat |

The first run of P8's night count gave 5 nights without any chat, because it left out the chats whose vault was changed later (E25). Corrected: none.

**Teardown.** `DROP DATABASE llm_chat_ward_probe`; a count in `pg_database` gives 0. The copy still has 3,389 messages and 1,241 versions of notes. The scripts are in the session's scratch folder, not in the repository.

## Claims checked

| Claim (brief or note) | Holds? | Label | Source |
|---|---|---|---|
| About 866 answers in two months | Yes, but 107 are copies in chats that were side chats. With earlier versions, models wrote 804 of the stored ones | [V] | queries, P4 |
| 657 versions of up to 20,000 characters | Yes, the longest has 19,997 | [V] | queries |
| Which version an answer had "can be rebuilt by time, roughly" (`docs/agent_clinic.md`) | Better than roughly: one certain version for 86 % | [V] | E21, E22 |
| A chat keeps one snapshot, overwritten when it is taken again | Yes, and also by requests that lead to no answer | [V] | E20 |

## Fit to our constraints

Storing each text once needs one table of texts and one reference per answer in the Postgres that is there; at 13 to 20 MB per year it needs no clean-up job and barely changes the nightly backup. The memory's versions are already complete and exact, so the reconstruction for old answers needs no new data and takes milliseconds.

## Not found

- The MCP servers' tool definitions and instructions of past answers: not in the database, the docs or the code. Only the estimate of E8.
- When a chat got its own system prompt, or stopped being a side chat: no times stored.
- Earlier texts of the agents' prompts and of the skills: no versions.
- Deleted answers. The replay can't see them; one within 30 minutes before an answer would shift a snapshot.
- How the 149 answers of E25 got their present vault: `Database::join_memory` only fills empty ones, so probably by hand in the database.

## Recommendation

1. **Store each text once under its hash.** Full texts would add three quarters of today's database in two months once MCP is counted.
2. **For the memory, store the version's id and the snapshot's day,** and the text by hash only if the record must survive the deletion of the note. The memory is 90 % of the distinct text, and its versions hold it already. Keep the day out of the hashed text.
3. **Store the agent's id and the vault with each answer.** They cost a few bytes, and their absence, not the versions, is what makes old answers uncertain.
4. **Write the record where the answer is made** (stream-generate), not in `prompt_memory()`: that also runs for requests without an answer.
5. **For old answers, show the rebuilt memory with its certainty:** "this version" for 86 %. Don't rebuild their agent's prompt; show the present one, labelled as such.
6. **Compute the origin of lines when it is asked for,** no table needed. Follow one-for-one exchanges first and similarity only among the lines that went. Where a chain ends at the nightly job, name the chats of that night as candidates.
7. **Let the nightly job name its chats from now on.** That covers the lines no chain can explain.

## New questions

- Should the record outlive the memory's versions? If a user deletes a note, a stored copy of the text would keep it.
- MCP definitions: is one text per server better than one for all? A server that is unreachable for one answer would otherwise give a new text of about 38 kB.
- Should a copied answer (a side chat made a conversation) point to its original's record?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| An answer is stored only when it ends. While the first answer after a pause is being written, the token indicator or the shown system prompt still sees the pause and takes a new snapshot, so the next answer's prompt can differ from the one just sent and the provider's cache is lost. One case in the data fits. | [V] code, [I] the case | `backend/services/memory_snapshot.py::_refresh_reason`, `backend/api/messages.py::context_size` |
| A side chat takes its parent's snapshot again at every answer while the parent has been quiet for 30 minutes, since only the parent's answers count. | [V] code | `backend/api/messages.py::_memory_prompt`, `backend/database/db.py::last_answer_time` |
| Statistics over `messages` count copied answers twice: 107 of 866. | [V] | queries |

## Confidence

High for the sizes, the match of stored snapshots and notes, the origins and the times: all measured, and the replay was checked against 30 independent notes. Medium for the MCP share, from 16 answers and an assumed 4 characters per token, and so for the yearly totals that include it. Medium for the 86 %, since deleted answers can't be seen. All of it is one user's instance.
