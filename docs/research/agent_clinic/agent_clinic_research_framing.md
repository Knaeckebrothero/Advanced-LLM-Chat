# Finding out what shaped an agent's answer: framing report (Q7)

- **Question:** Q7. How have others solved this class of problem: being able to find out, weeks or months later, what shaped a particular answer of an AI agent whose instructions and long-term memory keep changing, partly by themselves? What are the alternatives, including the simplest one and doing nothing, and when is each the better choice?
- **Lens:** Framing
- **Date:** 2026-12-30
- **Searched:** arXiv (2026 papers on memory consolidation, provenance and attribution), the source of Dify, LibreChat, Open WebUI, Letta, mem0, Graphiti, A-MEM, LangMem, OpenAI Codex and OpenClaw, the docs of Claude, ChatGPT, Langfuse, Phoenix, MLflow, OpenTelemetry, `llm`, Feast, FHIR, MediaWiki, Reproducible Builds and PostgreSQL, the Google SRE book and Rules of ML, postmortems by Anthropic and OpenAI. The repository and the existing proposal were not opened.

## Answer

Others split the problem into three questions, and no single record answers all of them. **What did the model see?** is answered by recording the inputs at the moment of use. Fields that tried to rebuild them later from versions and times (ML features, wiki pages, workflows) found the rebuilt state differs from the real one. **Where does this line of the memory come from?** is answered by a record made at the moment of writing: who wrote it, from which conversation, and the text before and after. Consolidation by a model loses this unless code, not the model, keeps it. **Did this line cause the habit?** is answered by no record at all, only by an experiment that removes the line and asks again several times. For one developer with one Postgres database and thousands of answers, the best fit is therefore small: per answer, references to the exact texts sent, each distinct text stored once under its hash, with the model and settings; per change of memory, notes or instructions, one append-only row with writer and source. Event sourcing, a provenance graph and an external tracing service cost more and answer little more here. Doing nothing and experimenting with today's state is the better choice as long as the habit still occurs today and nobody needs to know since when, or where a line came from. [P for the parts, I for the combination]

## Evidence

### Recording at the time of use, or rebuilding later

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | Google's Rules of ML, rule 29: "The best way to make sure that you train like you serve is to save the set of features used at serving time". Rule 31 warns that a table joined later "may change"; a daily or hourly snapshot gives only "reasonably close data" and "still doesn't completely resolve" it. YouTube's home page switched to logging at serving time "with significant quality improvements and a reduction in code complexity". | [P] | https://developers.google.com/machine-learning/guides/rules-of-ml |
| E2 | MediaWiki keeps every revision of a page, yet an old revision is shown with the **current** templates and images: "You can only use the current versions of templates and images". Its advice for a permanent copy is to save the rendered HTML. | [P] | https://www.mediawiki.org/wiki/Help:History |
| E3 | The same was reported to MediaWiki as a defect: present versions of templates are transcluded into historical pages. | [P] | https://phabricator.wikimedia.org/T36244 |
| E4 | Feast's point-in-time joins filter by event time only by default, so "a value that was backfilled or corrected after" the moment in question "can still be returned". An extra condition on the creation time is needed. | [P] | https://docs.feast.dev/getting-started/concepts/point-in-time-joins |
| E5 | Fowler on event sourcing: for a faithful replay "the response to every external query needs to be remembered", and changes to the code are a problem of their own. He also says an audit trail can be had "with more regular logging mechanisms", without event sourcing's "odd interface". | [P] | https://www.martinfowler.com/eaaDev/EventSourcing.html |
| E6 | A study of Taverna workflows found that they lose the ability to run again or give the same results "largely due to the volatility of the resources required". The authors recommend preserving a minimal set of auxiliary resources with the workflow. | [P] | https://eprints.lancs.ac.uk/id/eprint/70221/ |
| E7 | Reproducible Builds: all relevant information about the build environment should be "defined as part of the development process or recorded during the build process", as a separate file (`buildinfo`). It is "preferable to reduce this set of attributes". | [P] | https://reproducible-builds.org/docs/recording/ and https://reproducible-builds.org/docs/definition/ |
| E8 | An LLM's answer can't be reproduced bit by bit even at temperature 0: the output depends on the batch size, so on the server's load. The recorded inputs can be the same, the answer needn't be. | [P] | https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/ |

### Who does what today

| # | Finding | Label | Source |
|---|---|---|---|
| E9 | **Full request with each answer:** Dify writes the prompt messages the model got into the JSON column `messages.message` of its database, next to the answer. | [P] | https://github.com/langgenius/dify/blob/main/api/core/app/task_pipeline/easy_ui_based_generate_task_pipeline.py and https://github.com/langgenius/dify/blob/main/api/models/model.py |
| E10 | **Full request, each text once:** the command line tool `llm` logs every prompt to SQLite by default. In August 2026 it moved to content-addressed tables: rows are identified by a hash, so "identical content is stored exactly once", and each model call points at the chain it was sent. The reason given: to "avoid logging all of that duplicate JSON for every turn"; the store is "modeled after Git". | [P] | https://llm.datasette.io/en/stable/logging.html and https://simonwillison.net/2026/Aug/4/new-release-of-llm/ |
| E11 | **Versions of the instructions:** LibreChat saves a copy of an agent's state at every update, in an "unbounded" array inside the agent, which its queries leave out because it is heavy. I found no field for the agent's version in the message schema. | [P] | https://github.com/danny-avila/LibreChat/blob/main/packages/data-schemas/src/methods/agent.ts and https://github.com/danny-avila/LibreChat/blob/main/packages/data-schemas/src/schema/message.ts |
| E11b | **Start state plus changes:** LibreChat also stores what the model knew from its context (memory, tools, files) as an "anchor" at the start of a stretch of a conversation, and with each user message the net changes since then: memory entries added, changed and removed. The reason is the provider's cache (the same bytes on every later turn), but the effect is a record of the memory each answer saw. | [P] for the design, [I] for the effect | https://github.com/danny-avila/LibreChat/blob/main/packages/api/src/agents/turnContext/ledger.ts and https://github.com/danny-avila/LibreChat/blob/main/packages/api/src/agents/turnContext/memory.ts |
| E12 | Open WebUI added a prompt history table in January 2026: a full snapshot per version, the parent version, the user and a commit message. | [P] | https://github.com/open-webui/open-webui/blob/main/backend/open_webui/migrations/versions/374d2f66af06_add_prompt_history_table.py |
| E13 | **Tracing tools:** Langfuse links a prompt version to a generation and shows it there; MLflow's prompt versions are immutable. Both cover prompts that are managed in the tool. | [P] | https://langfuse.com/docs/prompt-management/features/link-to-traces and https://mlflow.org/docs/latest/genai/prompt-registry/ |
| E14 | Self-hosted Langfuse needs Postgres, ClickHouse, Redis and blob storage. Listed minimums: web 4 GiB, worker 4 GiB, Postgres 4 GiB, Redis 1.5 GiB, ClickHouse 8 GiB. Postgres alone is not supported ("No"). | [P] | https://langfuse.com/self-hosting/configuration/scaling and https://langfuse.com/resources/engineering/self-host-langfuse-small-team-and-byo-clickhouse |
| E15 | Phoenix runs as one service on SQLite or PostgreSQL and keeps data forever by default. Its license is Elastic License 2.0. | [P] | https://arize.com/docs/phoenix/self-hosting/architecture, https://arize.com/docs/phoenix/settings/data-retention, https://arize.com/docs/phoenix/self-hosting/license |
| E16 | OpenTelemetry's GenAI conventions don't record instructions, inputs or outputs by default, since they are sensitive and "often large". For production they recommend to store the content elsewhere and record references (`gen_ai.system_instructions_ref`, `gen_ai.tool.definitions_ref`). There are attributes for a prompt's name and version. | [P] | https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/README.md and https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/registry/spans/gen_ai.client.inference.md |
| E17 | Langfuse began with one container and Postgres, "incredibly simple to run and self-host, but … incredibly hard to scale". It moved its traces out of Postgres when large customers sent it tens of thousands of events per minute. | [P] | https://langfuse.com/blog/2024-12-langfuse-v3-infrastructure-evolution |
| E18 | OpenTelemetry's conventions for feature flags record with an evaluation the variant, the reason and "the version of the ruleset used". | [P] | https://opentelemetry.io/docs/specs/semconv/feature-flags/feature-flags-events/ |
| E19 | Microsoft on event sourcing: it is complex and costly to migrate to or from; "for most systems and most parts of a system, traditional data management is sufficient". It names "application configuration" as a case for plain tables. | [P] | https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing |
| E20 | FHIR keeps two records apart: **Provenance** says how a version of a record was made, **AuditEvent** covers its use. Any past version can be read by its id. Its Provenance is based on W3C PROV. | [P] | https://hl7.org/fhir/provenance.html, https://hl7.org/fhir/http.html, https://www.w3.org/TR/prov-dm/ |
| E21 | PostgreSQL 18 added temporal constraints (`WITHOUT OVERLAPS`, `PERIOD`), not automatic history. An extension (`temporal_tables`) archives old rows by trigger, for the system period only. On version 16, history needs a trigger, the extension or an insert by the app. | [P]; last sentence [I] | https://www.postgresql.org/docs/18/release-18.html and https://github.com/arkhipov/temporal_tables |

### Memories a model rewrites

| # | Finding | Label | Source |
|---|---|---|---|
| E22 | A survey of persistent agent state: "provenance is usually the first casualty of consolidation, because summarization collapses many sourced episodes into one unsourced summary". It also names a conflict: an append-only record "makes a genuine forget request hard to honor". | [P] | https://arxiv.org/abs/2606.30306 |
| E23 | IBM on a deployed memory pipeline: consolidation "silently dropped any provenance not on the list", and a second bug counted sources twice when the model repeated an index. Their fix is an invariant with a regression test, checked by code; what the model fails to cover is carried through word for word. | [P] | https://arxiv.org/abs/2611.26361 |
| E24 | AuthMem-Bench: in 48 of 49 combinations of memory instructions (in the style of mem0, LangMem, Graphiti, Letta and others) and models, consolidation kept a claim but lost who had said it. A label stored beside the memory fixed the resulting wrong actions (16.9 % to 0.0 %). | [P] | https://arxiv.org/abs/2608.01679 |
| E25 | "Useful Memories Become Faulty When Continuously Updated by LLMs": as a model keeps rewriting its memory, its use rises, then falls, partly below having no memory. A control that only kept the raw episodes stayed competitive. Advice: keep raw episodes as evidence and don't consolidate after every interaction. Measured on task benchmarks, not on chat. | [P] | https://arxiv.org/abs/2605.12978 |
| E26 | A source review of six memory systems (mem0, Graphiti, Letta, GraphRAG, Cognee, LangMem): of those that merge, none records which two entries were fused, so no merge can be undone from the store. | [P] | https://arxiv.org/abs/2612.15556 |
| E27 | **Letta** (old server): a table `block_history` with the full text, a sequence number and the actor. According to E26's authors nothing outside the tests ever wrote to it. **Letta** (now): memory as Markdown files in git, every edit a commit; history and diffs can be read in the app. The commit after a merge doesn't link old and new entries. | [P] | https://github.com/letta-ai/letta/blob/0.16.8/letta/orm/block_history.py, https://docs.letta.com/concepts/memfs, https://arxiv.org/abs/2612.15556 |
| E28 | **mem0**: a history per memory with old text, new text and event. The hosted API also returns the messages that led to the change (`input`). The open source table has `actor_id` and `role` but no reference to a message. | [P] | https://docs.mem0.ai/api-reference/memory/history-memory and https://github.com/mem0ai/mem0/blob/main/mem0/memory/storage.py |
| E29 | **Zep/Graphiti**: raw messages are kept as episodes, every derived fact lists its episodes, and facts are closed with a date instead of deleted (two time lines). The founder calls building the graph and its provenance expensive. | [P] | https://arxiv.org/abs/2501.13956, https://github.com/getzep/graphiti/blob/main/graphiti_core/edges.py, https://ai.engineer/talks/H7puB0RwJMM-citation-needed-provenance-llm-built-knowledge |
| E30 | The same talk on file-based memory: after an agent changes lines in a file, "understanding why those changes occurred and which sources justified them becomes hard". Files work well for desktop use; the objection is about scale. | [P] (the talk's write-up) | https://ai.engineer/talks/H7puB0RwJMM-citation-needed-provenance-llm-built-knowledge |
| E31 | **A-MEM**: notes have a field `evolution_history`. In `memory_system.py` it is loaded and saved, but I found no line that adds to it, while the code that "evolves" a neighbour overwrites its tags and context. | [P] | https://github.com/agiresearch/A-mem/blob/main/agentic_memory/memory_system.py |
| E32 | **Codex**: a first step summarizes each session into a file with its id, a second merges them into `MEMORY.md`. If the model used memory, it must end its answer with a citation of the lines and session ids; the usage count decides what is kept. Git serves only to find changes; its baseline is reset after each run, on purpose, so deleted text isn't kept. | [P] | https://github.com/openai/codex/blob/main/codex-rs/memories/README.md and https://github.com/openai/codex/blob/main/codex-rs/ext/memories/templates/memories/read_path.md |
| E33 | **ChatGPT** shows "Sources" under an answer (past chat, saved memory, custom instruction, file) and warns that they "may not show every factor that shaped a response". A version history of saved memories is mentioned, not explained. | [P] | https://help.openai.com/en/articles/8590148-memory-faq |
| E34 | **Claude's API**: every change makes an immutable memory version that names the session. Versions are kept 30 days, longer for the recent ones of a live memory. A "dream" (consolidation) never changes its input but writes a second store to review. | [P] | https://platform.claude.com/docs/en/managed-agents/memory and https://platform.claude.com/docs/en/managed-agents/dreams |
| E35 | **Claude's app**: a background review merges duplicates and moves outdated lines under a History heading in the same note. Removed lines are kept up to 30 days. | [P] | https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context |
| E36 | **OpenClaw**, a self-hosted assistant with a `MEMORY.md` and a nightly job, had the closest design: the model returned decisions instead of new text, each promoted entry carried a `Source: path#Lx-Ly`, a rewrite that lost too many old entries was refused, and the previous file was kept. | [P] | https://github.com/openclaw/openclaw/blob/v2026.12.15/docs/concepts/dreaming.md |
| E37 | OpenClaw removed that nightly job in December 2026. In one audited workspace, 30 nights and 2,974 candidate appearances led to no recorded promotion; the maintainers name overlapping mechanisms and upkeep as reasons and stress that it is one workspace. Source markers on entries stay, since deleting by session needs them. | [P] | https://github.com/openclaw/openclaw/issues/213463, https://github.com/openclaw/openclaw/pull/222218, https://docs.openclaw.ai/concepts/memory-provenance |
| E38 | OpenClaw lists what its source markers can't cover: handwritten notes, the agent's own direct edits, older entries, and paraphrases. | [P] | https://docs.openclaw.ai/concepts/memory-provenance |

### Clinical notes and wikis on text that is copied and reworded

| # | Finding | Label | Source |
|---|---|---|---|
| E39 | Copy and paste in patient records: 66 to 90 % of clinicians use it routinely. The recommendation is to keep the origin (date, record, author) "readily available", for instance on hover or in a separate log, not shown by default. The same paper calls the evidence of direct risk to patients "sparse" and warns that marking copied text may slow a system and be switched off by users. | [P] | https://pmc.ncbi.nlm.nih.gov/articles/PMC5373750/ |
| E40 | WikiWho works out who added, removed or restored each word of a wiki page **afterwards**, from nothing but the full revisions, with a reported accuracy of 95 %. | [P] | https://www.mediawiki.org/wiki/WikiWho and https://arxiv.org/abs/1703.08244 |

### What people use when they debug

| # | Finding | Label | Source |
|---|---|---|---|
| E41 | Anthropic's postmortem of April 2026 is the closest real case: users complained about habits (forgetful, repetitive, less capable). The causes were a changed default setting (reasoning effort), a bug in how old thinking was dropped from requests, and one line in the system prompt. Overlapping changes "looked like broad, inconsistent degradation". | [P] | https://www.anthropic.com/engineering/april-23-postmortem |
| E42 | The prompt line was found by ablation, "removing lines from the system prompt to understand the impact of each line", with a broader set of tests; the earlier tests had shown nothing. The post credits users who sent specific, reproducible examples, and announces tooling to make prompt changes "easier to review and audit". | [P] | https://www.anthropic.com/engineering/april-23-postmortem |
| E43 | Google's SRE book lists "What touched it last" as a step of troubleshooting and asks for logs of configuration changes at all layers, marked on the graphs. About 70 % of outages come from changes to a live system. | [P] | https://sre.google/sre-book/effective-troubleshooting/ and https://sre.google/sre-book/introduction/ |
| E44 | Interviews with 19 practitioners: 17 describe a gap between seeing a problem and knowing what to change, partly since prompt, model, settings and retrieval could each be the cause. "Which dials do I change?" | [P] | https://arxiv.org/abs/2604.16304 |
| E45 | MemUse studied recorded runs: 51 to 80 % of the relevant memories that were delivered went unused. Judging this needs the exact text the agent received, compared with what it could already see. | [P] | https://arxiv.org/abs/2611.01718 |
| E46 | MemTrace: failures of a memory often begin at an earlier write and surface much later, so a flat log is hard to read. The best automatic method named the right operation in 46 % of the cases. On a part of the test set, giving a method the source messages raised it from 44 to 54 %. | [P] | https://arxiv.org/abs/2605.28732 |
| E47 | Models are poor witnesses: reasoning models often mention a hint they used in less than 20 % of the cases. | [P] | https://arxiv.org/abs/2505.05410 |
| E48 | ContextCite finds which parts of a context led to an answer by removing random parts; in its example 32 variants are enough for 98 sentences. It needs the context and the probabilities of the answer's tokens. | [P] | https://arxiv.org/abs/2409.00729 |
| E49 | Noise is large: in IBM's runs about 32 of 168 tasks changed their outcome between identical configurations. In a study of multi-agent failures only 68 % came back on a rerun. | [P] | https://arxiv.org/abs/2611.26361 and https://arxiv.org/abs/2608.25920 |
| E50 | Only 21.9 % of 1,262 prompt changes in open repositories were documented in the commit message. | [P] | https://arxiv.org/abs/2412.17298 |
| E51 | Setting an agent's description back didn't bring its old behaviour back while the memory gathered meanwhile stayed: about two thirds of the shift remained. One small experiment that its author calls preliminary. | [P] | https://arxiv.org/abs/2604.14717 |

## The families of solutions

| Family | Answers | Can't answer | Cost here [I] | Typical failure | Better choice when |
|---|---|---|---|---|---|
| **1. Nothing, experiment with today's state** | Does the present state cause the habit? Which line? | Since when; where a line came from; anything about a state that is gone | None to build; model calls per question | Noise taken for an effect (E49) | The habit still occurs, questions are rare, a fix matters more than an explanation |
| **2. A daily copy of memory and instructions** | Roughly what the state was, and what changed between days | The exact state of one answer; who wrote a line | One job, one table | "Reasonably close" (E1); several changes a day blur | As a first step, or if the state changes less than daily |
| **3. Full request with each answer** (Dify, `llm`, tracing tools) | Exactly what the model saw, also what assembly, trimming or a bug did to it | Why a line exists; whether it had an effect | Simple code; the most storage; images and files need references | Volume, sensitive text kept twice, nobody reads it (E16, E17) | Few answers, or when assembly is complex and changes often |
| **3b. The same, each distinct text once by hash** (`llm` since August 2026) | As 3 | As 3 | A table of texts and a few references per answer | Texts that hold a date or time are never the same twice; deletion must check for other references | The fixed parts are long and repeat, as here |
| **3c. Start state plus changes, kept with the chat** (LibreChat, E11b) | As 3, for the parts it tracks | As 3; the built-in text and settings, unless tracked too | Low if the app already does this for the provider's cache, otherwise a redesign of the prompt | One missed change makes everything after it wrong | The prompt is kept stable for the cache anyway |
| **4. Version every input, rebuild by time** (Feast, LibreChat's agent versions, temporal tables) | What was valid at a time, who changed it | What was really sent, if anything between store and model differs: caching, trimming, code, settings (E1 to E5) | Versions per table, plus code to rebuild that must stay right for every past release | Unversioned parts slip in, as with wiki templates (E2) | Many consumers of the same inputs, inputs far too large to record |
| **5. Event sourcing** | Everything in the log, with intent | Changes of code and external answers, unless also kept (E5) | A redesign; hard to add later (E5, E19) | The pattern takes over the whole app | Payments, ledgers, or when state must be replayed under other rules |
| **6. Git** (Letta, prompts in a repository) | What changed, when, by which commit; diffs for free | Which answer used it, unless the commit is stored with the answer; which lines were merged (E27) | A second store beside Postgres with its own backup and access rules | The two stores drift apart | The memory is already files; the app's built-in instructions, which are in git anyway |
| **7. An external tracing tool** | As 3, with a finished view, search and costs | Where memory lines come from; versions of texts it doesn't manage | One more service (Phoenix) or six components (Langfuse, E14) | A second copy of private chats; a tool nobody opens | Many model calls per answer, a team, or evaluation across versions |
| **8. Provenance graph, bitemporal facts** (Zep, PROV, FHIR) | Which sources support a fact, when it held, what a deletion affects | Whether it had an effect | Facts instead of prose; extraction by a model for every message; every merge must combine sources (E29) | Links lost in a merge (E26), a heavy apparatus for little use (E37) | Facts from sources of different trust, deletion duties, many users |

What each kind of record answers [I, from the table above]:

| Question | Record at the answer | Record at the change | Experiment |
|---|---|---|---|
| What did the model see? | yes | no | no |
| What changed between a good and a bad answer? | yes | adds who and when | no |
| Where does this line come from? | no | yes | no |
| Since when does the habit exist? | yes, with the stored chats | helps | no |
| Did this line cause it? | names candidates | names candidates | yes |

## What comparable fields learned

- **Record what was used, not only what existed.** ML serving (E1) and Reproducible Builds (E7) came to the same rule. Where every input is versioned but one is forgotten, the old state looks right and is wrong (E2). That is worse than a gap, as nobody notices [I].
- **Use and making are two records.** FHIR separates them (E20). For an agent: which memory an answer used, and how that memory came to be.
- **Line histories can be worked out later from full texts** (E40), so storing complete versions is enough and no per-line bookkeeping is needed at the start. Limit: this follows words. A line that a model rewords counts as new, and only the change's own record says which run wrote it and which lines vanished in the same step [I].
- **Show the origin on demand, not all the time** (E39).
- **The aim is the same inputs, not the same answer** (E8). Bit-identical results, the goal of Reproducible Builds, don't carry over.
- **Retention is a decision.** Hosted products keep old memory versions about 30 days (E34, E35). For questions asked after months that is too short.

## The minimal version

Facts that speak for it: the causes people really found were settings, assembly bugs and prompt lines (E41), the first question is what changed last (E43), and judging a memory's use needs the exact text (E45). No study was found that measured which recorded fields people open when they ask about an old answer, so the choice of fields is inferred. [I]

1. **With each answer:** references to the fixed texts as they were sent (built-in and own instructions, memory, tool descriptions), the exact model, the settings as sent, and the app's version. The chat itself is stored already. What was cut or summarized should be told from the record, too.
2. **With each change of memory, notes and instructions:** one row that is never changed: the full text after it, the writer (person, agent in a chat, review, nightly job), the source (conversation, message or run) and the time. Code fills these fields, not the model (E23, E24, E50).
3. **Later, on demand:** a comparison of two answers' inputs, the history of one line, and a way to ask again without a line, several times.

Size, rough: with 40 kB of fixed text, 5,000 answers take about 200 MB if every answer keeps its own copy. If each distinct text is stored once, five changes a day of a 20 kB memory make about 37 MB a year. Both fit into one Postgres. Hashing is a convenience at this scale, not a need. [I, with assumed sizes, before compression]

The record can't be made afterwards: every week without it is a week that stays unexplained. The views can wait, the writing can't. [I]

## When recording is the wrong investment

- **The habit is there today.** Removing lines from today's prompt finds the cause without any history, as Anthropic did (E42).
- **The model itself has the habit.** In the same postmortem verbosity was a trait of the new model, and the prompt line was the attempt to correct it (E41). A test with empty memory and a bare prompt shows this directly [I].
- **The mechanism that makes the mess isn't worth keeping.** OpenClaw had sources, saved copies and checks around its nightly job and removed the job (E36, E37). E25 suggests that rewriting less often may help more than explaining the rewriting. Both are evidence to test this, not proof for a chat with one main user.
- **Nobody will look.** Letta's undo table was never filled (E27), A-MEM's history field neither (E31). P15 in E44: "We're collecting data without a plan for what we're going to do with it."
- **The text must be forgotten.** An append-only record keeps what a user deletes (E22). A way to delete from the history has to be part of it.

## Fit to our constraints

- **One developer, PostgreSQL 16:** two or three plain tables and an insert at two kinds of places (an answer, a change). No extension and no trigger needed, though a trigger would also catch writers that forget the insert. [I]
- **No additional service unless it pays:** Langfuse doesn't pay here (E14). Phoenix would run on the existing Postgres (E15), but it answers only what the model saw, not where memory lines come from.
- **Memory of about 200 lines:** small enough to store in full at every change. Storing differences, facts or a graph saves nothing worth the code. [I]
- **A nightly job that merges lines:** the weak spot of every system looked at (E22 to E26). A line's exact parents after a merge can't be known for certain. The honest offer is: written by this run, from this earlier version and these conversations; these lines vanished in the same step. [I]
- **A record per answer also covers prompt caching:** if the app keeps the text sent stable during a chat, the memory the model saw is older than the newest one, and a lookup by time would name the wrong version. [I]

## Not found

- A study that measured which recorded data people use when they investigate an old answer of an LLM. Searched: arXiv, ACM, vendor blogs. E44, E45 and practitioners' advice are the nearest.
- Any product that shows, for an old answer, both the exact memory the model saw and the origin of its lines. ChatGPT (E33) and Codex (E32) come closest, but ChatGPT says its list may be incomplete and Codex relies on the model's own word. LibreChat stores what the memory was (E11b); a view of it for past answers was not looked for.
- A published error rate for merges of memory entries (also the conclusion of E26).
- Evidence on consolidated memories in personal chat or roleplay. E25 and E45 measured tasks.
- How ChatGPT's version history of saved memories works.
- The often quoted share of 80 % broken Taverna workflows, in a primary source I could open.

## Recommendation

1. Build family **3b** for answers and an **append-only record of changes** with writer and source. Leave out event sourcing, git as a second store, a provenance graph and a tracing service.
2. Never answer "what did the model see" from versions and times. Store the reference with the answer, at the point where the request is final.
3. Record settings, the exact model and the app's version from the first day. In the best documented case two of three causes were there, not in the texts (E41).
4. Let code stamp the source on what the review and the nightly job write. Don't rely on the model to carry markers through a merge; if it should, check it in code (E23, E36).
5. Keep the version before each nightly run, and look at whether the job helps: fewer rewrites may remove more trouble than a perfect history (E25, E37).
6. Treat the record as a source of suspects. Before a line is blamed, ask again without it, several times, and compare with several runs that keep it (E42, E45, E47, E49).
7. When something is taken back, take back what it left in memory, too (E51).
8. Start with the writing, then use it by hand for a few real cases, and build a page only for the questions that came up.
9. Decide how long versions are kept and how a user's deletion reaches them before the first row is written.

Doing nothing stays a fair choice if the owner's questions turn out to be "why does it do this now". The step up is cheap, and it only works forward, which is the main reason not to wait.

## New questions

- Where exactly is a request final, and which parts change after the prompt is built (trimming, summaries, provider conversion)? A record made earlier would miss them.
- Do the built-in texts hold anything that differs in every request, such as the time? It would defeat storing each text once.
- How many repeated answers does it take to tell an effect from noise for a habit of style, and who judges it?
- Does the nightly merging do more good than harm for this memory? It could be tried on copies of past versions.
- What must happen to stored versions when a user deletes a chat or a memory?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| Consolidation prompts that ask for a short, tidy list lose most of the value: with one model, 12 rules gave +2.9 points of task completion, the full 191 gave +9.5. | [P] | https://arxiv.org/abs/2611.26361 |
| How often a memory was confirmed says it is common, not that it is right; a rule with much support made results worse. | [P] | https://arxiv.org/abs/2611.26361 |
| Consolidation can turn something the agent read or guessed into something "the user said", which matters for how firmly it acts on it. | [P] | https://arxiv.org/abs/2608.01679 |
| Letting the consolidating model return decisions (add, merge, replace) and having code apply them makes each step recordable. | [P] for the design, [I] for the benefit | https://github.com/openclaw/openclaw/blob/v2026.12.15/docs/concepts/dreaming.md |
| OpenAI's review of a sycophantic model says user memory made it worse in some cases, without evidence that it does so broadly. | [P] | https://openai.com/index/expanding-on-sycophancy/ |

## Confidence

Medium to high. High that inputs should be recorded at the time of use, that consolidation loses sources and that records don't prove causes: several independent primary sources agree. Medium for the minimal set of fields and for leaving out the larger families, since that is inferred from the constraints and no study of actual use was found. Many of the 2026 papers are preprints, several by authors who sell or build memory systems, and they measure tasks rather than conversation. The source code was read on its main branch at the end of December 2026 unless a version is named, and none of the systems was run. The harness had put the repository's general project instructions (not the proposal) into the context; no finding rests on them.
