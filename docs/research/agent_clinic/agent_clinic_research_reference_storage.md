# Storing what each answer was told: reference report (Q5)

- **Question:** How is it done well to store, for every LLM answer, the exact prompt parts, tool definitions and model settings in PostgreSQL 16 when most of the text repeats from answer to answer: content-addressed texts under a hash, what to hash, garbage collection of unreferenced texts, compression, growth, and the fields established standards record per LLM call?
- **Lens:** Reference
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 38e8355 (code read with `git show`, not the working tree)
- **Searched:** PostgreSQL 16 docs and the `REL_16_STABLE` source; OpenTelemetry GenAI semantic conventions (`main` @ 753c589 of 2026-12-29, and release v0.1.0 of 2026-11-21) and their Python upload hook; docs and source of Langfuse, LangSmith, MLflow, Phoenix, OpenInference, LiteLLM and `llm`; Git docs; Docker Distribution docs; GitLab container registry spec; RFC 8785, RFC 1951; Debian/PGDG build rules; LiteLLM and `llm` issues; `backend/llm/prompts.py`, `backend/llm/openai_chat.py`, `backend/llm/anthropic_chat.py`, `docs/agent_clinic.md`. Nothing was run against a database.

## Answer

The proposal is sound and has direct precedent: the OpenTelemetry GenAI conventions allow content-derived identifiers "to deduplicate repeated content, such as system instructions or tool definitions", OpenTelemetry's Python upload hook does exactly that with SHA-256, and the `llm` tool stores prompt texts once under their SHA-256 with ordered join tables per call [P]. Done well in Postgres 16 it means: a `text` column keyed by the 32-byte SHA-256 (`bytea`) of its UTF-8 bytes, `INSERT … ON CONFLICT DO NOTHING`, and an ordered join table with real foreign keys, all in one short transaction [P for the mechanisms, I for the combination]. Hash and store the exact text that was sent, not a canonical form, because key order reaches the model and its cache [P]. Postgres compresses each value on its own and never deduplicates across rows [P], but at some thousands of answers even plain per-row storage would only be a few hundred MB, so deduplication is worth it for identity ("same prompt as that answer") and small dumps, not for capacity [I]. Collect garbage with one `DELETE … WHERE NOT EXISTS` plus a grace period; the foreign key turns the known race into an error instead of a dangling reference [P/I]. Keep a hash over the whole system prompt and over the whole request, since the history can be edited later [I].

## Evidence

### Content-addressed texts in Postgres

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | The SHA-2 functions are built in and return `bytea`; `md5` returns hex `text`. So the database can check a stored hash itself. | [P] | https://www.postgresql.org/docs/16/functions-binarystring.html |
| E2 | `bytea` costs 1 or 4 bytes plus the data, so a SHA-256 takes 33 bytes as `bytea` and 65 as hex text. At 40,000 references that is about 1.3 MB: a matter of cleanliness, not of size. | [P] sizes, [I] sum | https://www.postgresql.org/docs/16/datatype-binary.html |
| E3 | Git chose SHA-256 as its successor hash: 256 bits is "long enough to match common security practice; not excessively long", with good implementations widely available. | [P] | https://git-scm.com/docs/hash-function-transition |
| E4 | `llm` hashes prompt fragments and tool definitions with SHA-256 and messages with 16-byte BLAKE2b, prefixed `b2:` "so any future change to it will be detectable". Phoenix keeps the first 16 bytes of a SHA-256 for dataset examples. | [P] | https://llm.datasette.io/en/stable/logging.html, https://github.com/simonw/llm/blob/main/llm/utils.py, https://github.com/Arize-ai/phoenix/blob/main/src/phoenix/utilities/content_hashing.py |
| E5 | Pitfall 1, reading after a conflict: `RETURNING` gives only rows that were really inserted, so a skipped row returns nothing. In Read Committed the insert can also be skipped because of a row its snapshot doesn't see. | [P] | https://www.postgresql.org/docs/16/sql-insert.html, https://www.postgresql.org/docs/16/transaction-iso.html |
| E6 | This pitfall disappears when the hash is the primary key: the caller knows the key already. A serial id would need a read back (as in `llm`'s `ensure_fragment`) and burns a sequence value per conflict. | [I]; sequence [P] | https://github.com/simonw/llm/blob/main/llm/utils.py, https://www.postgresql.org/docs/16/functions-sequence.html |
| E7 | Pitfall 2, bloat: `DO NOTHING` checks for a conflict before it writes, which "avoids leaving behind a lot of canceled speculative insertions". A row that exists leaves no dead tuple; only two inserts at the same moment do. | [P] | https://github.com/postgres/postgres/blob/REL_16_STABLE/src/backend/executor/nodeModifyTable.c |
| E8 | Pitfall 3, waiting: an insert waits for an uncommitted transaction that inserted the same key. Transactions that take several rows in a different order can deadlock; the docs advise a consistent order and no long open transactions. | [P] | https://www.postgresql.org/docs/16/index-unique-checks.html, https://www.postgresql.org/docs/16/explicit-locking.html |
| E9 | Pitfall 4, concurrent delete: `DO NOTHING` takes no lock on the row it found (it returns after a visibility check), so a cleanup can delete that row before the reference is written. | [I] from the source | https://github.com/postgres/postgres/blob/REL_16_STABLE/src/backend/executor/nodeModifyTable.c |
| E10 | A foreign key closes the dangerous half. Inserting a reference runs `SELECT 1 … FOR KEY SHARE` on the text, which blocks its deletion; `DELETE` takes `FOR UPDATE` and its check looks for new references too. The result is an error in one of the two transactions, never a dangling reference. | [P] parts, [I] conclusion | https://github.com/postgres/postgres/blob/REL_16_STABLE/src/backend/utils/adt/ri_triggers.c, https://www.postgresql.org/docs/16/explicit-locking.html |
| E11 | Foreign keys reference columns, not elements inside an array or JSONB. The docs call searching for array elements a possible "sign of database misdesign" and recommend a separate table with one row per item. | [P]; JSONB [I] | https://www.postgresql.org/docs/16/ddl-constraints.html, https://www.postgresql.org/docs/16/arrays.html |
| E12 | The referencing column is not indexed automatically, and deleting a text scans the referencing table for it: index the hash column of the join table. | [P] | https://www.postgresql.org/docs/16/ddl-constraints.html |
| E13 | `text` can't hold the character with code zero, and `jsonb` also rejects `\u0000`. | [P] | https://www.postgresql.org/docs/16/datatype-character.html, https://www.postgresql.org/docs/16/datatype-json.html |

### Garbage collection elsewhere

| # | Finding | Label | Source |
|---|---|---|---|
| E14 | Git keeps unreachable objects for two weeks (`gc.pruneExpire`). Running at the same time as a writer it may delete an object the writer "is using but hasn't created a reference to". Two mitigations: keep whatever is newer than the date, and renew the time of an object that is written again. Git says itself that they "fall short of a complete solution". | [P] | https://git-scm.com/docs/git-gc |
| E15 | Docker's registry marks and sweeps, and must be read-only or stopped meanwhile; an upload during the run can lose layers and leave a corrupted image. | [P] | https://distribution.github.io/distribution/about/garbage-collection/ |
| E16 | GitLab moved this into Postgres: triggers put candidates into a review table with `review_after` (one day by default), workers take them with `FOR UPDATE SKIP LOCKED`. It describes the same race as E9 for blobs and chose not to add locks for it: it poses no "integrity risks" and leads at worst to a retried push. | [P] | https://gitlab.com/gitlab-org/container-registry/-/blob/master/docs/spec/gitlab/online-garbage-collection.md |
| E17 | GitLab uses `DO UPDATE` instead of `DO NOTHING` where the insert must push back a pending deletion, and orders such upserts, to avoid deadlocks between transactions that take the same rows in a different order. | [P] | same document |
| E18 | Not collecting at all is a real choice: `llm` "does not currently delete message rows at all; garbage collection of unreachable messages is deliberately left as future work", since removing shared rows "would silently corrupt" another thread. | [P] | https://llm.datasette.io/en/stable/logging.html |
| E19 | A trap of deduplication with retention: Langfuse warns against expiring its media bucket, since references break and later uploads of the same file fail, "since file upload status is tracked by hash in Postgres". | [P] | https://langfuse.com/self-hosting/configuration/scaling |

### TOAST, compression, size

| # | Finding | Label | Source |
|---|---|---|---|
| E20 | TOAST starts when a row is wider than about 2 kB; values are compressed first, then moved out of line in chunks of about 2,000 bytes. A pointer takes 18 bytes. | [P] | https://www.postgresql.org/docs/16/storage-toast.html |
| E21 | Methods in 16 are `pglz` (the default) and `lz4` (if built in), per column or through `default_toast_compression`. Changing it affects new values only. | [P] | https://www.postgresql.org/docs/16/runtime-config-client.html, https://www.postgresql.org/docs/16/sql-altertable.html |
| E22 | `pglz` keeps a compressed value only if it saves at least 25 %, and gives up if the first 1 kB doesn't compress. | [P] | https://github.com/postgres/postgres/blob/REL_16_STABLE/src/common/pg_lzcompress.c |
| E23 | **No deduplication across rows.** Saving a value picks an unused id in the TOAST table and writes all its chunks; nothing compares contents. Only an `UPDATE` that leaves the column alone keeps the old value. | [P] | https://github.com/postgres/postgres/blob/REL_16_STABLE/src/backend/access/common/toast_internals.c, https://www.postgresql.org/docs/16/storage-toast.html |
| E24 | The same in practice: a LiteLLM operator measured that about 65 % of every log row (4,180 of 6,307 bytes) was a copy of the same static JSON, about 760 MB a day at 185,000 requests; 19.0 of 26.3 GB were TOAST. | [P] (the operator's report) | https://github.com/BerriAI/litellm/issues/41499 |
| E25 | `lz4` is available in the image: `pgvector/pgvector` builds on the official `postgres` image, which installs the PGDG packages, which are configured `--with-lz4` since version 14. | [P] links, [I] chain | https://github.com/pgvector/pgvector/blob/master/Dockerfile, https://github.com/docker-library/postgres/blob/master/16/bookworm/Dockerfile, https://salsa.debian.org/postgresql/postgresql-common/-/blob/master/server/postgresql.mk |
| E26 | `pg_dump -Fc` compresses with gzip by default; 16 also has `lz4` and `zstd`, the latter with a `long` mode. Deflate only finds repeats within 32 kB, so gzip can't collapse a 60 kB prompt that repeats row after row. | [P]; conclusion [I] | https://www.postgresql.org/docs/16/app-pgdump.html, https://www.rfc-editor.org/rfc/rfc1951 |

**What it would cost** [I], with assumed sizes in the brief's range: 5,000 answers, each with 5 kB agent prompt, 10 kB app, skill and server sections, 20 kB memory and 30 kB tools.

| | Raw text | At half size through compression |
|---|---|---|
| Plain, all texts in every row | 325 MB | about 160 MB |
| Deduplicated: 50 agent prompts, 200 other sections, 100 tool lists, 8 new memory texts a day for a year | 64 MB, of which 58 MB memory | about 32 MB |
| Deduplicated, worst case: every answer has a new memory text | 105 MB | about 53 MB |

The join table adds about 6 MB (8 parts per answer, 150 bytes each with its indexes). "Half" is an assumption; the TOAST docs report about half for HTML pages. The memory decides the growth.

### What to hash

| # | Finding | Label | Source |
|---|---|---|---|
| E27 | RFC 8785 (JCS) sorts object keys recursively by UTF-16 code units, keeps array order, removes whitespace and writes numbers as ECMAScript does. Input must be I-JSON: no duplicate keys, numbers within IEEE 754 doubles, no lone surrogates. Unicode is not normalized. | [P] | https://www.rfc-editor.org/rfc/rfc8785 |
| E28 | Key order is not neutral for a model request. Anthropic's cache needs "100 percent identical prompt segments", and its docs tell users to check that keys in `tool_use` blocks have a stable order, since changing order breaks caches. OpenAI says to preserve "tool definitions, ordering, and schemas". | [P] | https://platform.claude.com/docs/en/build-with-claude/prompt-caching, https://platform.openai.com/docs/guides/prompt-caching |
| E29 | `llm` hashes a tool's name, description and schema "preserving key order". | [P] | https://github.com/simonw/llm/blob/main/llm/models.py |
| E30 | OpenTelemetry's upload hook names the tool file by a hash with sorted keys but writes the file in the original order. Two lists that differ only in key order therefore share one file, with the order of whichever came first. | [P] code, [I] consequence | https://github.com/open-telemetry/opentelemetry-python-genai/blob/main/util/opentelemetry-util-genai/src/opentelemetry/util/genai/_upload/completion_hook.py |
| E31 | The same hook hashes the parts of the system instructions joined with a line break, so `["a\nb"]` and `["a", "b"]` get the same name: a hash over joined parts doesn't identify the split. | [P] code, [I] consequence | same file |
| E32 | `json` keeps the exact input text; `jsonb` loses whitespace, key order and duplicate keys. | [P] | https://www.postgresql.org/docs/16/datatype-json.html |

### Parts that join to exactly what was sent

| # | Finding | Label | Source |
|---|---|---|---|
| E33 | `llm` hashes the resolved content but stores references: a text is a list of fragment ids and literal pieces, and reading it "concatenates the fragment content and the literal back together, reproducing the exact text that was hashed". The literals carry the separators. | [P] | https://llm.datasette.io/en/stable/logging.html |
| E34 | Its `LogStore.verify()` rebuilds every message and hashes it again. The reason given: a bug or a deleted fragment would otherwise go unnoticed. | [P] | https://github.com/simonw/llm/blob/main/llm/logs.py |
| E35 | Each message's hash includes its parent's, so one hash proves the whole history up to it. Images count by the SHA-256 of their bytes with their media type. | [P] | https://llm.datasette.io/en/stable/logging.html |

### What standards and tools record per call

The GenAI conventions moved to a repository of their own; everything in them still has the status *Development* [P] (https://github.com/open-telemetry/semantic-conventions-genai).

| # | Finding | Label | Source |
|---|---|---|---|
| E36 | OpenTelemetry's inference span. **Request:** `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `.temperature`, `.top_p`, `.top_k`, `.max_tokens`, `.frequency_penalty`, `.presence_penalty`, `.seed`, `.stop_sequences`, `.reasoning.level` ("the exact string value sent to the provider"), `.service_tier`, `.stream`, `.previous_response.id`; `server.address`. **Response:** `gen_ai.response.model`, `.id`, `.finish_reasons`, `.service_tier`, time to the first chunk, token usage with cache reads, cache writes and reasoning. **Context:** `gen_ai.conversation.id`, `gen_ai.conversation.compacted`, `gen_ai.prompt.name`, `gen_ai.prompt.version`. **Content, opt-in:** `gen_ai.system_instructions`, `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.tool.definitions`. | [P] | https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/registry/spans/gen_ai.client.inference.md |
| E37 | Content is off by default, as it is "sensitive" and "often large". For production, OpenTelemetry recommends storing it outside the telemetry and recording references: `gen_ai.system_instructions_ref`, `gen_ai.tool.definitions_ref`, `gen_ai.input.messages_ref`, `gen_ai.output.messages_ref` (new in v0.1.0). | [P] | https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/README.md, https://github.com/open-telemetry/semantic-conventions-genai/blob/main/CHANGELOG.md |
| E38 | "Implementations MAY use content-derived identifiers to deduplicate repeated content, such as system instructions or tool definitions." Already in v0.1.0. The Python hook does so for these two; inputs and outputs get a random name each. | [P] | same README; the hook of E30 |
| E39 | `gen_ai.system_instructions` is a list of parts, each with a type and content. No attribute says where a part comes from (agent, memory, skill). | [P] | https://github.com/open-telemetry/semantic-conventions-genai/blob/main/model/gen-ai/gen-ai-system-instructions.json |
| E40 | Langfuse stores per observation: the full `input` and `output` (ZSTD), `model_parameters`, the model's name, usage, cost, `tool_definitions` as a map, the app's `release` and `version`, and `prompt_id`, `prompt_name`, `prompt_version` as a link to a prompt of its registry. Input is stored in full next to the link. | [P] | https://github.com/langfuse/langfuse/blob/main/packages/shared/clickhouse/migrations/canonical/0039_create_events_full.up.sql, https://langfuse.com/docs/prompt-management/features/link-to-traces |
| E41 | Langfuse's large inputs: since v4.2.0 an option moves values above 2 MiB to object storage and leaves a reference; tables read from a copy with truncated texts. | [P] | https://langfuse.com/self-hosting/configuration/scaling, https://langfuse.com/self-hosting/upgrade/upgrade-guides/upgrade-v3-to-v4 |
| E42 | Self-hosted LangSmith keeps inputs, outputs, manifests and extras in blob storage, which is required since v0.18. Its prompts are versioned by commits with a hash. | [P] | https://docs.langchain.com/langsmith/self-host-blob-storage, https://docs.langchain.com/langsmith/prompt-engineering-concepts |
| E43 | MLflow stores each span's full content as one `Text` column in SQL and links prompts as a JSON list of name and version. Old payloads can be moved to an archive, which can't be undone and ends full-text search on them. | [P] | https://github.com/mlflow/mlflow/blob/master/mlflow/store/tracking/dbmodels/models.py, https://github.com/mlflow/mlflow/blob/master/mlflow/tracing/constant.py, https://github.com/mlflow/mlflow/blob/master/docs/docs/genai/tracing/observe-with-traces/archive-traces.mdx |
| E44 | Phoenix (SQLite or Postgres) keeps a span's attributes in one JSON column per span and keeps everything by default. A prompt version is one row with template, invocation parameters, tools, response format, provider and model. | [P] | https://github.com/Arize-ai/phoenix/blob/main/src/phoenix/db/models.py, https://github.com/Arize-ai/phoenix/blob/main/docs/phoenix/settings/data-retention.mdx |
| E45 | OpenInference (Phoenix's conventions) records `llm.invocation_parameters` as one JSON string, `llm.tools`, `llm.input_messages`, and the requested and the answering model separately. Its stated aim: traces must carry "enough context to reproduce — or at least explain — a particular execution". | [P] | https://github.com/Arize-ai/openinference/blob/main/spec/spans/llm.md, https://github.com/Arize-ai/openinference/blob/main/spec/README.md |
| E46 | `llm`, the closest relative (one user, one SQL database), has per call: model, resolved model, options, tokens, duration, the raw response, `turn_fragments` (call, fragment, order, kind `prompt` or `system`) and `turn_tools`. | [P] | https://llm.datasette.io/en/stable/logging.html |

### Incidents and regrets

| # | Finding | Label | Source |
|---|---|---|---|
| E47 | **The whole history per call grows with the square of the conversation.** A LiteLLM operator found one session of 4,561 turns holding 5.2 GB in one column, with a single value of 7.7 MB; it was also stored without the redaction applied elsewhere. | [P] (the operator's report) | https://github.com/BerriAI/litellm/issues/49878 |
| E48 | **Retention came afterwards.** LiteLLM's docs now have a page on limiting its log tables by age and by size, and explain that deleting rows doesn't shrink the files. An operator asks for it after "deleting millions of rows without a corresponding reduction in allocated storage". | [P] | https://docs.litellm.ai/docs/proxy/spend_logs_deletion, https://github.com/BerriAI/litellm/issues/44589 |
| E49 | Phoenix added a monitor that warns by mail and then blocks writes when its database fills up. | [P] | https://github.com/Arize-ai/phoenix/blob/main/docs/phoenix/release-notes/07-2025/07-07-2025-databse-disk-usage-monitor.mdx |
| E50 | Langfuse ran on Postgres until v3; ingestion exhausted IOPS and queries that scanned large blobs became slow, at "tens of thousands of events per minute". | [P] | https://langfuse.com/resources/engineering/clickhouse-at-agent-scale |
| E51 | **Reading in lists:** an endpoint without paging loaded about 110,000 log rows (371 MB on disk) and got the LiteLLM proxy killed at 4 GiB. | [P] (the operator's report) | https://github.com/BerriAI/litellm/issues/37007 |
| E52 | **Secrets and privacy:** an open DeepSeek database exposed over a million log lines with chat history and API keys in plain text. LiteLLM doesn't store prompts by default and masks strings that look like tokens when it does. | [P] | https://www.wiz.io/blog/wiz-research-uncovers-exposed-deepseek-database-leak, https://docs.litellm.ai/docs/proxy/ui_logs |

## Claims checked

| Claim (`docs/agent_clinic.md`, "History: what to record", 3) | Holds? | Label | Source |
|---|---|---|---|
| The parts and the tool definitions, "each stored once in `prompt_texts` under its hash" | Yes, as a pattern | [P] | E38, E46 |
| "The texts repeat from answer to answer, so this stays small" | Yes, a few dozen MB a year in the example above, nearly all of it the memory. **But not if a part is a whole section:** the memory's section begins with "Today is <day>", so the same memory would be stored again for every new day. | [I]; the day line [V] | `backend/llm/prompts.py::with_memory` |
| The system prompt has parts that can be stored | Not yet as data: the functions take the prompt so far and return a longer string, and the sections are joined with blank lines | [V] | `backend/llm/prompts.py::build_system_prompt`, `with_skills`, `with_mcp_servers`, `with_memory`, `with_instructions` |
| "plus the model's settings" | They exist in one place per API, as the arguments of the SDK call | [V] | `backend/llm/openai_chat.py::stream_turn`, `backend/llm/anthropic_chat.py` |
| "The history itself is already stored" | Only as it is now. The note's own table says that the state before an edit is lost, and the summary once it is replaced | [V] | `docs/agent_clinic.md`, table of what is known about an answer |

## Fit to our constraints

- **Postgres 16 in one container, no new service:** everything here is plain SQL. References point to rows of the same database, so the race of registries (blob in a store, reference in a database) doesn't exist [I].
- **SQLAlchemy Core:** `insert(…).on_conflict_do_nothing(index_elements=["hash"])` from the PostgreSQL dialect; `LargeBinary` is `BYTEA` [P] (https://docs.sqlalchemy.org/en/20/dialects/postgresql.html, https://docs.sqlalchemy.org/en/20/core/type_basics.html).
- **`pg_dump`:** each dump holds each text once. Deleted texts live on in older dumps [I].
- **Some thousands of answers:** neither partitions, nor a review queue, nor object storage are needed. The trouble of E47 to E51 came with far more calls or with the history stored per call [I].
- **Text without NUL:** message contents are `text` already, so the limit of E13 isn't new, but writing the record must never fail an answer [I].

## Not found

- A sentence in the PostgreSQL docs that says outright that TOAST doesn't deduplicate across rows. The source shows it (E23).
- Official figures for the ratio of `pglz` against `lz4` on prose or JSON.
- A standard attribute for where a part of a system prompt comes from (OpenTelemetry, OpenInference).
- A postmortem about deduplicated prompt texts that were deleted while in use. Only the warnings of Git, Docker and GitLab.
- How LangSmith records the prompt commit on a trace: not on the pages read.
- Measured sizes of this app's prompts and tool lists: not measured here, the table uses assumed sizes.

## Recommendation

1. **Tables** (a sketch):

   ```sql
   prompt_texts(hash BYTEA PRIMARY KEY CHECK (octet_length(hash) = 32), content TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())
   message_requests(… the answer and its version …, settings JSONB, system_hash BYTEA, request_hash BYTEA, app_version TEXT, …)
   message_request_parts(… the answer and its version …, ordinal INT, kind TEXT, text_hash BYTEA NOT NULL REFERENCES prompt_texts(hash), PRIMARY KEY (…, ordinal))
   -- and an index on text_hash
   ```

   A join table rather than a JSONB list, because only it can have foreign keys (E10, E11). References to the answer cascade, the one to the text doesn't. No serial id for texts (E6).
2. **Hash:** SHA-256 over the UTF-8 bytes of exactly the stored text, as `bytea`, computed in Python. No canonical form: serialize the tool list once with fixed settings (`ensure_ascii=False`, no `sort_keys`) and store that string as `text`, not `jsonb` (E28, E32). A different key order then gives a second row, which is right, as the model got something different.
3. **The tool list as one text,** not one per tool. It is stable between answers, one row covers it, and 40 tools per answer would make the join table larger than the texts it saves [I]. The page can parse it to show or compare single tools.
4. **Parts that join by plain concatenation.** Have the prompt built from a list of `(kind, text)` whose texts include their own headings and separators, so that the prompt is `"".join(texts)` and no rule for joining has to be remembered (E33). Make the memory's text a part of its own, apart from the line with the day.
5. **Prove it on writing:** compare the joined parts with the prompt that was sent. If they differ, store the whole prompt as one part of kind `whole` and log it. Keep `system_hash` over the whole, and offer a check that rebuilds all prompts, like `verify()` (E34). One query checks the texts: `SELECT … WHERE hash <> sha256(convert_to(content, 'UTF8'))`.
6. **`request_hash` over the messages as sent** (sorted keys are fine here, since it only compares; images by the hash of their file). It doesn't bring back an edited history, but the page can say "as it was" or "has changed since", and a test on a changed history isn't mistaken for the original. Store the summary's text through `prompt_texts` too, as the live one is overwritten. Never store the history per answer (E47).
7. **Settings:** the arguments of the SDK call without `messages`, `tools` and `system`, as sent, in `jsonb`. Beside them what the arguments don't say: provider, the model that answered (`response.model`), the response's id, finish reason, the host for a routed provider, and the app's version. Use OpenTelemetry's names where they fit. Never headers or keys.
8. **Writing:** texts sorted by hash with `DO NOTHING`, then the request and its parts, in one short transaction that isn't open while the answer streams. On a foreign key error, repeat it once. If it still fails, log it and keep the answer.
9. **Collect, but simply.** Without collection the size would be no problem, but a deleted chat would leave its instructions, summary and memory behind, which its owner doesn't expect. One statement, daily or after deleting a chat:

   ```sql
   DELETE FROM prompt_texts t
   WHERE t.created_at < now() - interval '1 day'
     AND NOT EXISTS (SELECT 1 FROM message_request_parts p WHERE p.text_hash = t.hash)
   ```

   Every column that points to a text needs its foreign key, and its place in this query. If the retry of point 8 is unwanted, `ON CONFLICT … DO UPDATE SET last_used = now()` locks the row instead, at the price of a dead tuple per part and answer.
10. **Compression:** the default is enough. `lz4` for the column is optional, for speed rather than size.
11. **Access:** show texts only through an answer the user owns, never by hash. Prompts can hold secrets a user typed or a server's instructions contain, and dumps keep them after deletion: say so in the docs.

## New questions

- What happens to the record of an answer when its versions are switched, so that it stays with its own version?
- Does "What it was told" cover only the first model call of an answer, or every call of the agent loop (the tool list or the images can differ in later calls)?
- Is deleting the texts of a deleted chat wanted, or should a case keep its evidence (its own reference to the texts would do)?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| `llm` 0.32 stores whole conversations as a tree of messages addressed by content, so a fork copies nothing. Side chats and answer versions have the same shape. | [P] | https://llm.datasette.io/en/stable/logging.html |
| `llm`'s `turn_tools` has no order column, so the order of the tools in a call isn't kept. | [P] | same page, SQL schema |
| OpenTelemetry has `gen_ai.conversation.compacted` for a call whose history was summarized. | [P] | the span page of E36 |
| `pg_dump` in 16 can use `--compress=zstd:long`, which may shrink dumps with repeated long texts. | [P] | https://www.postgresql.org/docs/16/app-pgdump.html |

## Confidence

High for the Postgres mechanisms, the state of the OpenTelemetry conventions and the precedents: read in the docs or source of the projects themselves. Medium for the sizes, which are arithmetic on assumed values, and for the behaviour of the race between cleanup and writing, which follows from docs and source but was not run.
