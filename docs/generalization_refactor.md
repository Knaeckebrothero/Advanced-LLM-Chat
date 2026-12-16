# Generalization refactor (October 2026)

Handover notes for picking the project back up: what was decided, what was done, what was found along the way and what comes next. Written on 2026-10-30, after the cleanup was merged into `develop` (PR #137), updated the same evening after the model catalog work, and on 2026-10-31 after the first release and the homelab deployment (see "Status" below; it is the place to start).

## Goals and agreed plan

The project started in 2023 as a personal chat app for learning how to build AI systems. From 2024 to 2026 it was reused for university projects and, from October 2025, was rebranded as **Fessi**, a waste disposal assistant for Frankfurt University of Applied Sciences. That left the code Fessi-specific and hard to use as a general chat.

Goals:

- Turn this repository back into a **general LLM chat app** for hobby use. It will run in the homelab, for testing open models (Kimi, DeepSeek, GLM, Qwen, …) and the Anthropic API, for chatting, and for experimenting with vector and graph databases.
- Keep adapted versions (Fessi, Küppelsmühle) as **downstream repositories** that merge this one as `upstream`, the way Ubuntu builds on Debian. Domain-specific branding, prompts, tools and data stay out of upstream; upstream offers configuration points instead.

Agreed order of work:

1. Repository setup and downstream repos (done)
2. Clean up and generalize upstream `develop` (done, PR #137)
3. Choose model providers and set the app up as a proper chat app (done on 2026-10-30, see "Status")
4. Deployment to the homelab (done on 2026-10-30 with the Helm chart, see "Status")
5. Merge `develop` into `main`, then deploy and test in production (done: release 0.1.175)

The user explicitly wants providers and setup settled before the deployment and before touching `main`.

## Status on 2026-11-14

Release **0.1.239** (`main` at `cc8b059`, PR #149, branch `release/0.1-family-skills-files`, 2026-11-14) runs in the homelab as two releases: a private one with login and a public demo for guests (see "Homelab deployment"). It brings `main` up to `develop` at `5bc5e03` (the same tree): the search over past chats (item 12), skills (item 13), family mode, images shown whole and placed in answers, the files dialogs, `web_fetch`, the system prompt in manual editing and the memory snapshot. On `main`, `ac7f8be` and `3fbba06` are one commit. `git diff --quiet origin/main <commit>` finds the last released develop commit again (`5bc5e03`). Before it, 0.1.218 (PR #148) was 0.1.210 plus the strict Content Security Policy. "Next steps" items 6–13 describe the work since release 0.1.182; the table below is the history up to then.

**Release 0.1.246** (`main` at `3746664`, PR #150, branch `release/0.1-agents`, 2026-11-14; the same tree as `develop` at `9ed0129`, deployed in the homelab the same day) brings: notes of the knowledge base keep images (`b06c80e`); the settings send what agents hide only when the user edits it (`bb2c57b`); a default agent for new chats in the settings, the shipped agent Assistant, higher sort orders first for models, agents and MCP servers, and agents' creators (`personas.created_by`) (`706afb3`); agents' images (`personas.avatar`, a small WebP the server makes from the picked image, shown on the Agents page, in the agent menus and with the answers). The first start of that release turns the existing sort orders around once and gives creators to existing agents (in the transaction that adds `personas.created_by`, `reverse_sort_orders()`, `backfill_persona_creators()`), so the lists keep their order. **Downstreams:** their catalog files stay valid (version 1 is read with its numbers turned around); write new entries as version 2, higher numbers first.

**Release 0.1.250** (`main` at `9028178`, PR #151, branch `release/0.1-reasoning`, 2026-11-14; the same tree as `develop` at `2448007`, deployed in the homelab the same day, demo first) brings: models with `reasoning_passback` get their reasoning back in later turns too, the reasoning before an answer's text and that of answers without tool calls (`2448007`; `docs/model_catalog_api.md`, "Tool calls of earlier answers", with what each Cortecs host does with it). The catalog file turns it on for DeepSeek V4.1 Flash, DeepSeek V4 Pro and GLM-5.3; existing installations switch it on on the Agents page, since seeding never changes an existing model. No database change. Looked into and left as it is: a reasoning level per chat (the per-model level on the Agents page is enough for the owner; levels and measurements in `docs/model_provider_strategy.md`), and hiding images an agent created but didn't place (they stay small previews above the answer).

**Releases 0.1.254, 0.1.257, 0.1.261 and 0.1.265** (PRs #152 to #155; each deployed in the homelab the same day, demo first): 0.1.254 (2026-11-16, `main` `fd50781` = `develop` `cd55d9b`) brings the steady view, sync by id and editing twice in a row; 0.1.257 (2026-11-22, `main` `d1bb8ab` = `develop` `4dd2dac`) items 15–17 of "Next steps"; 0.1.261 (2026-11-23, branch `release/0.1-background-answers`, `main` `ebbe187`) item 18 (`c331821`) alone. It left out `develop`'s `5279330` (Claude Fable 5.2 and the GPT-6.2 models, committed by another session that morning, the GPT-6.2 ones untested), which 0.1.265 (2026-11-23 evening, branch `release/0.1-fable-spacing`, `main` `35feb3a` = `develop` `eaae1d5`) shipped with the commits after `c331821`: the status notes, the prompt line that asks for unbroken lines with code blocks of text that wrap (`5459603`), and the space between a message's paragraphs (`eaae1d5`). `main`'s tree equals a `develop` commit again, so `git diff --quiet origin/main <commit>` finds the last released one.

**Release 0.1.269** (PR #156, branch `release/0.1-side-chats`, 2026-11-24; `main` `9bfe575` = `develop` `a59bc39`, deployed in the homelab the same day, demo first) brings side chats (item 19 of "Next steps", `7d331e7`, `140a8fe`, `49e73b2`, `a59bc39`) and a smaller history after a summary with overlong messages cut to their start and end (`5edb215`, `HISTORY_MESSAGE_TOKENS`). Three new columns on `conversations` and an index, added by the start itself.

**Release 0.1.273** (PR #157, branch `release/0.1-pin-hosts`, 2026-11-25; `main` `58ca31c` = `develop` `5e066da`, deployed in the homelab the same day, demo first) pins GLM-5.3 to the Cortecs host Tensorix (Mistral if it fails) and Kimi K3 to Arkane alone in the catalog file, with the measurements behind it and the open question of GLM-5.3's `clear_thinking` for chat (`docs/model_provider_strategy.md`, update of 2026-11-24). No code or database change. Existing installations set the pins on the Agents page, since seeding never changes an existing model; the private instance had them set in its database before the release.

**Release 0.1.278** (PR #158, branch `release/0.1-auto-memory`, 2026-11-28; `main` `857ba40` = `develop` `081e20b`, deployed in the homelab the same day, demo first) brings the switch **Saves on its own** for agents (item 20 of "Next steps", `fb445e6`), the status notes of 0.1.273 (`4887817`) and the plan of a weekly check-up of the knowledge base (`081e20b`, `docs/memory_checkup.md`, not built). One new column, `personas.auto_memory` (default true, so every existing agent saves on its own as before), added by the start itself and by the migrate container.

**How releases go now** (main needs linear history and holds rebased copies of develop's commits): branch `release/0.1-<topic>` from `origin/main`, cherry-pick the develop commits after the last released one (`git diff --quiet origin/main <commit>` finds it), check that `git diff develop` is empty, push, open a PR, `gh pr merge <n> --rebase --admin`, cancel the redundant pull_request run. The version is `0.1.<run number>` of the push run on `main`. Wait for the develop build to pass first when the Dockerfiles changed: it is the only build before the release. Then bump both homelab releases, the demo first (see "Homelab deployment").

Earlier (2026-10-31): Release **0.1.175** (`main` at `7492ce8`, PR #138, `develop` at `0a55d68`) runs in the homelab. The commits after `0a55d68` in the table below were pushed to `develop` on 2026-10-31 (directly, with the admin bypass), and a **PR from `develop` into `main`** is open for the next release (0.1.<run number>). It merges cleanly: `main`'s own commits from before release 0.1 change nothing in the result, which is `develop`'s tree. After the merge, the HomeLab's `fleet.yaml` needs the new chart version (see "Next steps").

### Commits since PR #137

| Commit | What |
|---|---|
| `589e7b2`…`b340018` (12 commits) | New LLM runtime on the `openai`/`anthropic` SDKs (LangChain, LangGraph and Replicate removed), the model catalog (providers, models, personas) with admin API, the model picker, and the model and token usage stored per message |
| `1043e47` | Chat background setting (none, Aurora, Sunset, own image kept in the browser; dim and blur) and settings loaded after login |
| `7523e84` | History fills the model's context window instead of the last 20 messages; reasoning effort per model |
| `2359817` | Agents page (`/agents`, admins only) replaces the placeholder; provider keys only from env vars; providers read-only and defined by `catalog/models.json`; seeding never overwrites edits; agents (personas) get a tool selection |
| `0f60505` | One user per guest login and no guest exception in the ownership check; guests rate-limited by the connection's IP (no more api.ipify.org) |
| `cd0982f` | Roboto, Inter and Material Icons bundled from npm instead of loaded from Google |
| `f37eb3c` | New Chat works from the Agents page; long user names are cut off in the sidebar |
| `84a7777` | Uploaded files belong to their uploader (`uploaded_files` table); files API, agent file tool and history only use the user's own files |
| `8def39c` | First visit (or a session that expired while the app was closed) starts a guest session in the chat instead of showing the login page |
| `a8c83a6` | Settings and the first sync wait for the session, so a first visit or a logout no longer lands on the login page by a race |
| `3e32e58` | Login through Keycloak or another OIDC provider (`AUTH_MODE=oidc`), optional bundled Keycloak for docker compose, mock login for development only (`docs/authentication.md`) |
| `0c6bea7` | Database URLs name the psycopg2 driver: SQLAlchemy 2.1 (in images built since `3e32e58`) defaults to psycopg 3, so the backend image couldn't connect |
| `89440e4` | The Keycloak compose file mounts the realm from `helm/advanced-llm-chat/files/` (the file moved there in `0c6bea7`) |
| `ccb1d57` | Compose keeps uploads, the TTS cache and logs on the volume (they were lost with the container), and passes `TAVILY_API_KEY` |
| `2083ec7` | Helm chart `helm/advanced-llm-chat` and releases from `main` (images, chart on GHCR, GitHub release with the chart and a compose bundle). Its first run on `develop` passed all jobs (version 0.1.172, chart and bundle as artifacts) |
| `0a55d68` | Handover notes after the Helm chart |
| `7492ce8` (on `main`) | **Release 0.1** (PR #138 from `release/0.1`, merged with the admin bypass; `03f60c4` merged `main` into `release/0.1` first, keeping the files `main` had edited but `develop` had deleted). The release run published the images and chart as 0.1.175 and the GitHub release `v0.1.175` (chart and compose bundle); the chart and images pull without credentials |
| `b127b7e` | Messages are ordered by the server's clock: the server stamps the time when it stores a message and the chat sorts by server id (see "How the app works now") |
| `25144bf` | GPT-6 Astra replaces GPT-5.2 in the starter catalog, marked without tools (see "Model test results") |
| `dc45f59` | The sidebar banner shows only "LLM Chat"; the Fessi-era robot logo is gone (redesign pending, see "Next steps") |
| `673dca6` | Handover notes after the first release |
| `c826153` | Compact chat on phones: no avatar column, the user's message as a bubble with its actions on tap, a slimmer steps panel with the step count as a badge, the leftover box above the first message removed; the settings dialog scrolls and fits the screen |
| `014e015` | Conversation export (a conversation's menu) and import (Settings), and `scripts/convert_legacy_conversations.py` for the exports of the 2023/24 app (`docs/conversation_file.md`) |

The contract for the runtime, the catalog, agents, tools and the history budget is in `docs/model_catalog_api.md`; provider choices are in `docs/model_provider_strategy.md`.

### How the app works now

- **Models:** `backend/llm/` calls OpenAI-compatible endpoints and Anthropic through the official SDKs. Reasoning text is streamed as a live "Thinking" step; models that need it (Kimi) get their `reasoning_content` back in tool loops; Claude gets its thinking blocks back.
- **Catalog:** providers (base URL, key env var, privacy tier, currency) come only from `catalog/models.json` (`MODEL_CATALOG_FILE`, the default; `${VAR}` in a base URL is filled from the environment). Keys are always read from the env var named in `api_key_env`. Models and agents are seeded once and then edited on the Agents page; `app_init` (and Docker's `db-init` on every start) never overwrites existing models or agents.
- **Agents** (the `personas` table; the UI says "Agent"): a name, description, prompt with `{{variables}}` and a tool selection (`files`, `web_search`, `knowledge_graph`, `knowledge_base`, or null for every tool the server enables except the opt-in `knowledge_base`). No model: the chat's model answers, so models are compared by switching the model in the chat or starting another chat with the same agent.
- **Login** (`AUTH_MODE`, `docs/authentication.md`): `oidc` through Keycloak or another OpenID Connect provider (the backend runs the code flow, no token reaches the browser, logout ends the provider's session too), `mock` for development, `none` (default) for guests only. Users are found by the provider's subject id; a first login links an existing user with the same verified email.
- **Admins** are users with `OIDC_ADMIN_ROLE`, or listed in `ADMIN_EMAILS` (with `oidc` only if the email is verified). Only they see the Agents page; everyone else uses the models and agents in the chat's pickers. Guests only get models and agents marked "available to guests".
- **History** sent to the model: the newest messages that fit the model's `context_window` (estimated at 3 characters per token, minus room for the answer, tool results, system prompt and tool definitions; `DEFAULT_CONTEXT_WINDOW` 32768 for models without one). Since 2026-11-12 an earlier answer that called tools goes back with its tool calls and their results (its tool record, `message_tool_records`), not only its text: `docs/model_catalog_api.md`, "Tool calls of earlier answers". Before, a model asked about an earlier turn found no tool call in its history and denied what it had done (Kimi K3 said it had never looked at two images it had read and described correctly).
- **Guests:** each guest login creates its own user (`users.is_guest`), deleted with its conversations and files by the hourly cleanup once its sessions have expired; a guest's session is renewed only for `GUEST_MAX_HOURS` (24). Since 0.1.210 what guests use is counted per client address (an IPv6 address as its /64), with one counter per kind of request in `guest_usage` (keys `<counter>:<address>`; `backend/security/guest_limits.py`, `docs/authentication.md` "Guests"): answers 5, titles 10, speech 10, uploads 10, stored or changed conversations and messages 200, guest logins 30, each per `GUEST_LIMIT_HOURS` (3) from its last counted request, all settings (`GUEST_MAX_*`). A new endpoint a guest can reach that costs a model call or stores data needs one of these limits. Behind a reverse proxy set `FORWARDED_ALLOW_IPS` to the proxy, never `*` (a client could claim any address). Until 0.1.207 there was one counter of 5 per 3 hours for answers and logins, and several endpoints had none.
- **Message order** (`b127b7e`): order and time come from the server's clock, never the device's. The server stamps a message's time when it stores it, and message ids are its clock in milliseconds. `Message.compare` sorts stored messages by id, then the messages only in the browser (negative ids from `Message.localId()`, e.g. a failed send) by time; the history sent to the model is ordered by id too. Before, the user message carried the device's time and the answer the server's, so a device clock running ahead put answers above their questions (seen with this PC 42 s fast).
- **Files:** only the uploader can read a file (API, agent tool and history). A file belongs to one conversation (`docs/files.md`); **Files of this chat** (a conversation's menu, the composer's attach menu) lists a conversation's files to open and download, and **All files** in the settings those of all conversations, since 2026-11-13. An agent with the opt-in tool group `web_fetch` (since 2026-11-14, "Web addresses" on the Agents page) opens web addresses: a page as text, an image, PDF or audio file saved to the conversation, so it can look at images that a tool's result or the user names only by address. Public addresses only, never for guests (`docs/files.md`, "Web addresses"). A note of the knowledge base keeps a file beyond its conversation (since 2026-11-14, item 14), which is how agents keep images.
- **Knowledge base** (2026-11-03, `docs/knowledge_base.md`): each signed-in user has one, Markdown notes the agent keeps across their conversations with six `kb_*` tools (search, list, read, write, update, archive), adapted from Superhuman Remote Worker without its git repository. Postgres holds the only copy (`kb_notes`, `kb_note_revisions`, `kb_links`). The tool group `knowledge_base` is opt-in: only agents that select it get it, never guests. Since 2026-11-04 the **Knowledge base page** (`/knowledge-base`, sidebar entry for signed-in users) shows the notes: search, tag filters, archive, edit with a version check against the agent's writes, history with restore, delete for good, and an export as an Obsidian vault (one `<slug>.md` per note, YAML properties, times in the browser's time zone). A knowledge base tool's step in the chat links to its note. Since 2026-11-04 it holds the agent's **memory** (the note `memory`, in every answer's prompt, changed line by line with three `memory_*` tools, at most 200 lines), a **memory review** reads quiet conversations and saves what the agent didn't (with the user's memory model from the settings), and an agent with **own memory** gets a knowledge base of its own per user. Embeddings are the next step.
- **Postgres image:** `pgvector/pgvector:pg16` (Debian) instead of `postgres:16-alpine` in the compose files and the chart, so embeddings need no image change. On the first start on it, `prepare_database()` rebuilds the indexes of a database created under Alpine (glibc sorts text differently) and creates the vector extension.
- **Privacy:** the browser only talks to the app's own frontend and backend (no Google Fonts, no IP lookup service).

### Starter catalog (`catalog/models.json`)

| Provider | Models | Context | Effort | Notes |
|---|---|---|---|---|
| Cortecs (EU router, Vienna; account settings to use: Sovereign Cloud and ZDR on, Nebius excluded) | DeepSeek V4.1 Flash, DeepSeek V4 Pro, Mistral Large 4, Kimi K3, GLM-5.3 (added 2026-11-12 for conversation, `docs/model_provider_strategy.md`), GLM-5.4 (added 2026-12-09, pinned to Mistral, its only host) | 512k | high | Prices in EUR from `api.cortecs.ai/v1/models` |
| Homelab router (`${MODEL_ROUTER_API}`) | Gemma 4 MoE (`gemma-4-26b-a4b`) | 128k | – | Auxiliary model (titles, speech preprocessing) and the guest model |
| Anthropic | Claude Fable 5.2 (added 2026-11-23), Opus 5.5, Sonnet 5.5, Haiku 5.5 | 512k | xhigh | Disabled until `ANTHROPIC_API_KEY` is set |
| OpenAI | GPT-6.3 Astra (added 2026-12-15), GPT-6 Astra. GPT-6.2 Astra and GPT-6.2 Sol (added 2026-11-23, GPT-6.2 Sol in place of GPT-5.2) were removed on 2026-12-16, untested: the catalog file only creates models, so databases seeded before keep them (and an older one GPT-5.2) until they are deleted on the Agents page; the dev database's were deleted the same day | 512k (of 1.05M) | xhigh | Without tools (see "Model test results"); per million tokens $8/$40 (6.3 Astra), $10/$50 (6 Astra), above 272k input twice the input and 1.5 times the output price |

Personas: Pirate (all tools) and Translator (no tools).

Skills: `image-generation` and `character-writing`, as `SKILL.md` files in `catalog/skills/` (`docs/skills.md`).

### Decisions made by the user (2026-10-30)

- "Usability first, privacy preferred" for providers.
- Start with the newest DeepSeek, Mistral and Kimi models plus one good general model; no coding-focused models such as GLM (those are tested in the user's agent framework instead).
- Gemma 4 MoE from the homelab router.
- **Context:** 512k for every model that supports it; Gemma stays at 128k.
- **Reasoning effort: the second-highest level per model,** because the top level ("max") tends to overthink. That is xhigh for Claude and GPT-6 Astra (low…max) and high for the others: DeepSeek and Kimi go low/high/max, Mistral only has high.
- **Single-admin setup:** no per-user API keys, billing or private agents; provider keys stay in env vars and the catalog is edited by the admin in the app.
- Agents don't include a model, and there is no side-by-side comparison of agents or models.
- **Login:** Keycloak is optional: bundled (docker compose or the Helm chart), the user's own, or none. Guest logins stay. The homelab deployment is public for guests (the user shows the AI to others) and adds login through the user's existing homelab Keycloak, which stays reachable only at home: the user's phone reaches it through a VPN that is on demand for the homelab's internal domain. Guest mode never contacts Keycloak (checked with a backend whose Keycloak doesn't exist), so visitors only hit a dead end if they press "Log in". The homelab realm allows self-registration, so the deployment sets `OIDC_REQUIRED_ROLE=user`.
- **Deployment:** a Helm chart next to the docker compose files; images and chart are built and published when `develop` is merged into `main`. The chart will replace the current homelab deployment, which still runs old Fessi-era images.
- **Releases:** every merge into `main` is a release `<major>.<minor>.<run number>` (major and minor in `Chart.yaml`): images tagged with the version and `latest`, the chart at `oci://ghcr.io/knaeckebrothero/charts/advanced-llm-chat`, and a GitHub release with the chart and a docker compose bundle.
- **2026-10-30/31:** the old homelab deployment was replaced without keeping its data. GPT-6 Astra replaces GPT-5.2. Messages are ordered the way messengers do it: the server's order and the server's time, never the device's clock.

### Model test results (2026-10-30)

`python -m backend.llm.smoke_test --model <id>` passed for all four Cortecs models and Gemma; every model answered real chats through the app.

- **DeepSeek V4 Pro** doesn't think unless `reasoning_effort` is set (now high).
- **GPT-5.2** defaults to no reasoning and got a test question wrong without it; at high it reasons and is right.
- **Gemma 4** must not get its reasoning back (it repeats tool calls), ignores `reasoning_effort`, thinks about 250 tokens even for titles, and returns its reasoning in the `reasoning` field (vLLM).
- **Cortecs** accepts every effort value and maps a level a model lacks to the next lower one.
- **Homelab router:** about 15% of requests failed with "Backend unavailable: All connection attempts failed", in bursts, and some requests stalled for 60–90 s. Long prompts work (45k tokens tested). This is a router problem to look at, not an app problem. The router also serves Whisper (`whisper-large-v3`), Kokoro TTS (`kokoro`, `tts-1`, `tts-1-hd`), Qwen3 embeddings and rerankers, which the app's voice features (`WHISPER_BASE_URL`, `TTS_BASE_URL`) and a future vector search could use.
- **GPT-6 Astra** (`gpt-6-astra`, official specs: 1.05M context with 922k input, 128k output, effort low…max, knowledge cutoff 2026-04-30): plain chats work. On Chat Completions it always reasons (`reasoning_effort: none` is rejected) and rejects tools together with any `reasoning_effort` (400), so tools with reasoning need the **Responses API**, which the runtime doesn't use. The catalog marks it `supports_tools: false`, so the app sends it no tools. It's disabled in the dev database.
- **Claude Fable 5.2** (`claude-fable-5-2`, 2026-11-23; 1M context, 128k output, $8/$40, cache reads $0.20, needs the organization's 30-day data retention): the smoke test passed (text, streamed tool call, the three-step chain with its thinking blocks passed back, image input).
- **GPT-6.2 Astra and GPT-6.2 Sol** (removed from the catalog file on 2026-12-16 without a test; `gpt-6.2-astra`, `gpt-6.2-sol`, released 2026-11-17; official specs: 1.05M context with 922k input, 128k output, `reasoning_effort: none` rejected): not tested yet, since the OpenAI account had no credits (429 on every call, 2026-11-23). Marked `supports_tools: false` like GPT-6 Astra; their model pages list function calling and Chat Completions without saying whether the two work together with reasoning. Once there are credits: `LLM_PROVIDER=openai OPENAI_MODEL=gpt-6.2-sol REASONING_LEVEL=xhigh python -m backend.llm.smoke_test --env` (the tools check shows whether Chat Completions takes tools with reasoning now; if it does, switch tools on for both).
- **GPT-6.3 Astra** (`gpt-6.3-astra`, released 2026-12-11, listed by `/v1/models` since 2026-12-06; $8/$40, cached $0.40, the same as GPT-6.2 Astra; 1.05M context with 922k input, 128k output, as reported by third-party pages citing OpenAI's): added 2026-12-15, tested 2026-12-16 with a new key (official specs: 1.05M context with 922k input, 128k output, knowledge cutoff 2026-05-18). Text and images work. On Chat Completions it rejects function tools at every reasoning level (400: "Function tools with reasoning_effort are not supported for gpt-6.3-astra in /v1/chat/completions. To use function tools, use /v1/responses or set reasoning_effort to 'none'", but `none` is rejected as well), so it stays `supports_tools: false`; tools need the Responses API ("Next steps", item 2). It takes `reasoning_effort` `low`, `medium`, `high` and `xhigh` (`none`, `minimal` and `max` are rejected; `max` is Responses only), so `xhigh` is the highest it gets here; temperature only 1; no reasoning text in the stream. Earlier answers' tool calls and results in the history (tool records) are accepted without `tools` in the request.
- **The original GPT-4** can't be added: `gpt-4`, `gpt-4-0613`, `gpt-4-turbo` and `gpt-3.5-turbo` answer 404 "deprecated" although `/v1/models` still lists them. `gpt-4o` and `gpt-4.1` still work (the user doesn't want GPT-4o).

### Homelab deployment (2026-11-13)

The HomeLab repository (`~/Repositories/HomeLab`, private) deploys the chart through Fleet. Its `deployments_managed/advanced-llm-chat/README.md` and `deployments_managed/advanced-llm-chat-demo/README.md` have the addresses, setup steps and checks; this repository keeps no homelab addresses.

- **Two releases since 2026-11-12**, so that a bug in the public app can't reach private data:
  - **Private** (namespace `advanced-llm-chat`): login through the homelab Keycloak (`auth.mode: oidc`, `adminRole: admin`, `requiredRole: user`), all of the owner's conversations, notes and memory. Reachable only on the LAN and through the VPN: a Traefik ingress on one address (`/api` to the backend), no Cloudflare Tunnel route, a NetworkPolicy that lets in only Traefik and the namespace's own pods. Bundles `advanced-llm-chat-config` (ExternalSecret from Vault, certificate, NetworkPolicy) and `advanced-llm-chat` (the chart and its values).
  - **Demo** (namespace `advanced-llm-chat-demo`): `auth.mode: none`, guests only, its own empty database, its models and agents from `backend.catalog` in its values (DeepSeek V4.1 Flash and Gemma for guests, two agents). Public through the Cloudflare Tunnel on one address since 2026-11-13: a path rule sends `/api` to the backend, the rest to the frontend (its earlier separate API address is gone). Its secret has only the model and search keys. A NetworkPolicy lets in only the tunnel and lets out only DNS, its own pods, the model router and public addresses: tested from inside the pod, it can't reach the private database or backend, the Kubernetes API or the LAN. `forwardedAllowIps` is the pod network, so the guests' limits count the address Cloudflare reports; `WHISPER_LOCAL_FALLBACK: "false"`.
- **Decided by the owner (2026-11-12):** guests stay (showing the app to anyone is the point of the demo), uploads stay on, DeepSeek stays for guests. The owner accepts the cost and crash risk of guest mode: the provider keys have spending limits and charges are notified.
- **Upgrades:** bump `version:` in both `fleet.yaml` files. Done for 0.1.210 on 2026-11-13: the demo first (its own push, then checked), then a backup of the private database (`pg_dump -Fc` into `~/Backups/`) and the private one. Fleet applies a push in 1–5 minutes; the rollout takes about 3. The backend's init container migrates the database. Catalog changes only arrive with a release, and seeding adds models but never removes them.
- **0.1.210 on Longhorn:** the volumes are xfs, ReadWriteOnce, and the CSI driver's `fsGroupPolicy` is `ReadWriteOnceWithFSType`, so `fsGroup` handed the files the backend had written as root to uid 10001 without a manual step. The row counts matched the backup.
- **Cloudflare:** the tunnel runs cloudflared 2026.10.7 (was 2024.1.5). Check a changed tunnel config before pushing: `cloudflared tunnel --config <file> ingress validate` and `ingress rule <url>` with the same image. Cloudflare's edge caches `.js` files by the origin's headers: until 0.1.207 it kept `assets/env.js` (the API address) for a year, so a browser that had the demo open before 2026-11-13 fails once and works from its second visit. The edge still held `assets/env.js?v=2` and `ngsw-worker.js` under those one-year headers on 2026-11-13 (their content is right), and the zone's Browser Cache TTL turns the origin's `no-cache` into `max-age=14400` for browsers. The page itself, with its CSP header, is not cached.
- **Open for the owner in the Cloudflare dashboard (2026-11-13):** delete the DNS record of the demo's former API address (the tunnel has no route for it any more), purge the cache of the demo's address, and set Browser Cache TTL to "Respect existing headers". Until the purge, a change of the API address or of Angular's service worker would not reach browsers through the edge. I have no access to Cloudflare (its connector failed to connect).
- **0.1.218** (2026-11-13 evening, both releases, the demo first): the strict CSP. Frontend and docs only; an open or installed app switches on its second load (the service worker fetches the new version in the background).
- **0.1.239** (2026-11-14, both releases, the demo first, after a backup of the private database): the migrate container added 11 columns, the tables `skills` and `conversation_memory_snapshots` and the `pg_trgm` extension, gave the private instance's 1629 existing messages the memory of their conversation's agent, and seeded the two starter skills. The row counts matched the backup.
- **0.1.261** (2026-11-23, both releases, the demo first, after a backup of the private database): answers run on without the browser, no database change. The backend pods now get 120 s to stop (`terminationGracePeriodSeconds`; 30 before), so with `Recreate` an upgrade can take up to two minutes longer while an answer is written. Checked on the demo through Cloudflare: a guest closed the app mid-answer, came back, saw what was written meanwhile and the rest streamed in.
- **0.1.265** (2026-11-23 evening, both releases, the demo first, after a backup of the private database): Claude Fable 5.2 and the GPT-6.2 models (the start added the three to the private instance's models; GPT-5.2 stays there, and the GPT-6.2 ones are untested), the prompt line for unbroken lines, and the space between paragraphs. No database change; the row counts matched the backup.
- **0.1.269** (2026-11-24, both releases, the demo first, after a backup of the private database): side chats. The migrate container added `conversations.parent_id`, `fork_message_id` and `side_chat` (tested before on a copy of the private database); the row counts matched the backup. Checked on the demo through Cloudflare as a guest: an answer, a side chat on it that knew the conversation, the badge on the message and the count in the sidebar.
- **0.1.273** (2026-11-25, both releases, the demo first, after a backup of the private database): the hosts pinned in the catalog file. Nothing changes at runtime: the private instance's models had the pins already, the demo's models come from its values. No database change; afterwards the private instance's row counts had only grown and both pins were kept.
- **0.1.278** (2026-11-28, both releases, the demo first, after a backup of the private database): agents that save only when told. The migrate container added `personas.auto_memory` (tested before with `app_init --prod` on a copy of the private database: every agent on, a second run adds nothing); every agent of both releases has it on, and the private instance's row counts matched the backup. The owner turns it off on the Agents page for the agent that needs it.
- **PWA (2026-10-31):** the deployed app is installable (Chromium reports no installability errors with a normal profile; manifest, service worker and icons load) and starts offline from the service worker's cache as "Guest (Offline)". Not tested: Safari on iOS, and the Keycloak login from the installed app (it leaves the app's scope for the backend and Keycloak addresses, so check once on the phone that the session arrives).

### Next steps

1. **Releases:** done up to 0.1.278 (2026-11-28); the procedure is under "Status on 2026-11-14". Ask the user before a release and before a HomeLab push (a push deploys). Still open from the first release plan: import the converted 2023/24 conversations (not recorded as done).
2. **GPT-6.3 Astra and GPT-6 Astra with tools:** a Responses API adapter in `backend/llm/` (tools together with reasoning, its reasoning shown as "Thinking"). Waiting for the user's decision.
3. **Sidebar banner and app icons:** the robot logo is gone; the redesign is open. Options discussed: A, a quiet wordmark; B, a custom SVG mark plus wordmark that also replaces the favicon and PWA icons (still the 2024 cyborg portrait; recommended); C, no brand in the sidebar. Also the name: "LLM Chat" or "Advanced LLM Chat".
4. **Refused guest login:** done on 2026-11-13 (item 11): guest logins have their own limit, so used-up answers no longer refuse the login, the chat shows the limit with its reset time, and the limits are settings (`GUEST_MAX_ANSWERS`, ...).
5. Look at the homelab router's failures.
6. **Knowledge base:** released as **0.1.188** (PR #142, branch `release/0.1-knowledge-base`) and deployed on 2026-11-03 (HomeLab `e56ae66`), together with `f149a60` (own messages aligned left). Production's Postgres now runs `pgvector/pgvector:pg16`: the migrate init container rebuilt the indexes once and created the vector extension, `amcheck` found all 32 btree indexes valid, and the row counts match the backup taken before. Next: create an agent that selects the knowledge base in production and try it; step 2 is embeddings from the homelab's Qwen3 model (`docs/knowledge_base.md`, "Not built yet").
7. **Knowledge base page** (2026-11-04, released in 0.1.194): the page, the `/api/kb` endpoints, the Obsidian export and the link from a chat step to its note (`docs/knowledge_base.md`). It needs no migration (only new code; `restore` is a new value of a text column). Tested with `knowledge_base_test.py` (16 checks, also the API through FastAPI's test client) and live in the browser (desktop and phone width, conflict with an agent's write, export unpacked, a real DeepSeek answer whose step opens the note). The prompt now tells the agent to write down only what the user said or what it found out. Later: importing a vault, `[[links]]` in chat answers as links, a diff in the history.
8. **Summarize on request** (2026-11-04, released in 0.1.194): **Summarize** in a conversation's menu folds all messages so far into the summary now (`POST /api/message/summarize`, see `docs/model_catalog_api.md`), instead of only once the history passes 80% of the window. The menu is translated now, and it reports the outcome in a snackbar: `NotificationService` messages are never shown, since `app-notifications` isn't rendered anywhere (the chat's own failures included; fix or remove it). Tested with `test_summary` (also both endpoints through FastAPI on a fake database: the automatic summary in `stream-generate`, and the new endpoint with merge, 409, 422 and 502) and live in the browser against DeepSeek V4.1 Flash: 18 messages (about 2100 tokens) became about 1000; the next answer got 2 messages (summary and question) and still knew the details. DeepSeek writes 1000 to 1500 tokens however little it is asked for, which is why only the budget's limit rejects a summary on request.
9. **Memory** (2026-11-04; `docs/knowledge_base.md`, "Memory", "Knowledge bases per agent", "Memory review", "Nightly consolidation"). Released as **0.1.194** (PR #143, branch `release/0.1-memory`, together with the knowledge base page, summarize on request, the sidebar order and the UX pass `9213492`) and deployed on 2026-11-04 (HomeLab `f170845`), after a backup of the production database (`~/Backups/advanced-llm-chat-prod-before-memory-2026-11-04.dump`). The migrate container added the six columns, `memory_dreams` and the new unique key cleanly; the CronJob `advanced-llm-chat-memory-dream` runs at 03:30 UTC (`backend.memoryDream.timeZone` not set). Production has no agent with the knowledge base yet: create one on the Agents page to use the memory there. The user wants memory like Claude Code's: a short file that is always in the prompt and points into the notebook, plus the notebook itself, with the instructions coming with the tools rather than from the agent's prompt. Built:
   - **The memory** is the note `memory` of a knowledge base, added to every answer of an agent with the knowledge base (`with_memory()`, after the tool sections, with today's date) and changed with `memory_add`, `memory_replace` and `memory_remove` (dated lines, headings, limits enforced in code). `KB_PROMPT` now explains both layers, when to save and when to look up; `kb_write` nudges to add a pointer line.
   - **Own memory** (`personas.own_memory`, switch on the Agents page with the knowledge base picked): the agent uses the vault with its id (`kb_notes.vault`, unique key now `(user_id, vault, slug)`), so a personal agent (e.g. the planned therapist-like companion) keeps its notes apart. The Knowledge base page has a picker and the memory pinned above the notes.
   - **Memory review** (`backend/services/memory_review.py`): after 15 quiet minutes, a model with tools (the user's **memory model** in the settings, else the chat's) reads the new messages and saves what matters, author `review`; also on request ("Save to memory" in the conversation menu, `POST /api/kb/review`). Columns `conversations.memory_reviewed_until` and `memory_review_failed_at`; the conversations trigger ignores them.
   - Migration: `schema.sql` adds every new column itself (also without `app_init --prod`) and moves the unique key.
   - Tested: `knowledge_base_test.py` (21 checks, the review against the fake model server), `run_all`, the catalog test (183), and live against DeepSeek V4.1 Flash: the review of three earlier test chats wrote two pointer lines and found nothing new in the others; a new chat answered from the memory and saved "Prefers short answers" itself; an agent with own memory kept a sleep goal in its own vault and updated the line a day later instead of adding one. Found and fixed on the way: without a date in the prompt the model made one up for a note, so the memory section now starts with today's date.
   - **Decided by the user (2026-11-04):** no safety rules and no restrictions: the agent stores everything, personal and sensitive topics included (it's the user's own chat on their own cluster), and the prompts say "when in doubt, save it". No guard against web content either (a turn that used web search may write memory).
   - **Nightly consolidation** (`backend/services/memory_dream.py`, author `dream`): a Kubernetes CronJob of the Helm chart (`backend.memoryDream`, default 03:30, `timeZone` also sets `MEMORY_TIME_ZONE`); docker compose doesn't schedule it, by decision (run it by hand with `docker compose exec`). It writes a journal note per week with a section per day, keeps a pointer to it and the patterns it sees in the memory, tidies lines up and merges notes. Table `memory_dreams`. First real run on the dev database: journal W45 with both days, a pointer and a first pattern. Tested in `knowledge_base_test.py` (22 checks).
   - Search over past conversations as a tool: built on 2026-11-13, see item 12.
10. **MCP servers** (2026-11-04, on `develop`, not released yet; `docs/mcp.md`). A release needs `ENCRYPTION_KEY` (the chart generates one; compose and `.env` set it by hand). Agents use the tools of MCP servers. Decided by the user: both kinds, the admins' servers first (picked per agent on the Agents page, tab "MCP servers"; secrets as `${VAR}` from the environment) and users' own servers (MCP servers page `/mcp`, used only by agents that select the opt-in tool group `user_mcp`, never guests); remote HTTP plus stdio for admins; OAuth sign-in from the start. Built:
    - **Client:** the official `mcp` SDK 2.x (`mcp.Client`, speaks the 2026-07-28 protocol and falls back to the initialize handshake), new dependency `httpx2`. `backend/services/mcp/`: `pool.py` keeps one connection per server and user, owned by a task of its own (anyio wants a context left in the task that entered it), closed after `MCP_IDLE_TIMEOUT`; every user gets their own connection and stdio process. `tools.py` wraps the tools as `<slug>__<tool>` in the registry, adds a prompt section with the servers' instructions, and turns a server that fails or wants a sign-in into a step at the start of the answer (metadata `mcpServer`, `authRequired`).
    - **OAuth** (`oauth.py`): the SDK's provider waits for the callback inside one request, so the flow is split: discovery (protected resource and authorization server metadata), the client (configured, registered earlier, or dynamic registration), PKCE and state in `mcp_oauth_flows`; the callback swaps the code (with `resource`, RFC 8707) and stores the tokens encrypted per user; `TokenAuth` refreshes before expiry and after a 401, and a failed refresh deletes the tokens.
    - **Security:** users' header values and all tokens are encrypted with `ENCRYPTION_KEY` (new; the Helm chart generates one and keeps it across upgrades, compose and `.env` need it set). Users' own servers only reach public addresses (`MCP_ALLOW_PRIVATE_URLS`, admins exempt). `${VAR}` only in admin servers and only for names ending in `_KEY`, `_TOKEN`, `_SECRET` or `_API`. stdio needs `MCP_STDIO_ENABLED` (off by default: whoever edits agents could run commands in the backend container; the image has no Node or uv). Non-admins see the agents' OAuth servers without their headers, environment and command.
    - **Also changed:** the tool argument check accepted only a string `type` and crashed on `["string", "null"]` (common in MCP schemas); `ToolError` for failures a tool reports itself; `_answer_context()` is async; catalog file section `mcp_servers` and personas' `mcp_servers`; `ImportResult.mcpServers`.
    - Tested: `mcp_test.py` (13 checks against real SDK servers: HTTP, SSE, stdio, headers, a fake OAuth authorization server), `run_all`, `knowledge_base_test.py` (22), the catalog test (184, updated for the fifth tool group and the new fields). Live in Chrome against local demo servers and DeepSeek V4.1 Flash: an admin server added and tested on the Agents page, an agent with it ("All tools" plus the server) answering with two parallel tool calls; an own server with OAuth added on `/mcp`, signed in through the browser redirect, its tools used through `user_mcp`; after signing out, the answer starts with "Sign-in needed" and a link to `/mcp`. Found live and fixed: the agent dialog only offered MCP servers with "Only these tools" (now with either mode), and the model took its earlier MCP results for made up when the server gave no tools (the prompt now names unavailable servers). Not checked: phone width.
    - Open: asking the user before a tool runs (the agent loop can't pause for an approval yet), images from tool results for vision models, MCP resources and prompts, revoking tokens on sign-out.
11. **Security pass for a public guest demo** (2026-11-13; `docs/authentication.md` "Guests", `docs/files.md` "Limits", the chart's README "Security" and "Upgrading"). Released as **0.1.210** (PR #147, branch `release/0.1-guest-limits`) and deployed the same day to both homelab releases, the demo first: the Longhorn volumes took the non-root backend without a manual step (`fsGroup`), the row counts match the backup from before, and a guest chat on the demo was answered through the new single address. An audit before the owner linked a public demo found no way for a guest to reach another user's data, but several ways to cost money, fill the disk or stop the server. The homelab now runs two releases: a private instance (login, LAN only) and a guests-only demo with its own database, so a bug in the public app can't reach private data. Built:
    - **Guests' limits** (`backend/security/guest_limits.py`): one counter per client address and kind of request in `guest_usage` (the key is `<counter>:<address>`), checked and counted in one SQL statement (`db.count_guest_usage()`), settings `GUEST_MAX_*`, `GUEST_LIMIT_HOURS`. Answers (generate, regenerate, send-and-generate, stream-generate, summarize), titles, speech (only new speech), uploads (per file), stored conversations and messages (`guest_write`: also their size, `GUEST_MAX_REQUEST_KB`, and renames) and guest logins. An IPv6 address counts as its /64. Before, `send-and-generate`, speech, titles and uploads had no limit, and the guest login counted against the answers. A new endpoint that a guest can reach and that costs a model call or stores data needs one of these.
    - **Uploads:** at most 10 files per request, a file's size checked before it is read, all guests' files together at most `GUEST_FILES_MAX_MB` (with their PDF pages and previews, checked before every file). A request body is at most `MAX_REQUEST_MB` (`RequestSizeLimit`, an ASGI middleware inside the CORS middleware; also for bodies sent in chunks). A guest's session is renewed only for `GUEST_MAX_HOURS`, so a guest's data doesn't stay for ever. Conversation names have a length (500).
    - **Files:** PDFs are read in a process of their own with limits (`pdf_worker.py`, `process_pdf_safely()`: 60 s, 512 MB, two at a time, pages scaled to 1754 px, 32 MB of pages per PDF, no settings in its environment). A 5 KB PDF with huge pages took 53 s on the event loop and 10 GB before; now 1 s and nothing in the server. Images are decoded only up to 25 megapixels (camera JPEGs at reduced size); `image_size()` decoded whole PNGs and reads only the header now. The local Whisper model runs in a thread of its own and `WHISPER_LOCAL_FALLBACK=false` keeps a failed API transcription from loading it (set it on a public server). `pdf2image` is gone; `pdftoppm` is called directly.
    - **Logins from the app's own pages only:** the endpoints without a CSRF token (guest and mock login, logout, session refresh) check the `Origin` header against `FRONTEND_URL` and `CORS_ORIGINS`; another site's page could log a visitor out or swap the session for a guest's before. The guest login no longer returns the session key in its body.
    - **Error texts:** guests get a general sentence instead of a provider's or tool's error text (`backend/security/errors.py`, `ToolRegistry.hide_errors`); signed-in users still get the text. Database errors are no longer sent to anyone.
    - **Image and chart:** the backend runs as the user `app` (uid 10001) under `tini`; the entrypoint hands volumes written by root to `app` and drops root (compose), the chart sets security contexts with `fsGroup` (also for the init containers and the memory job) and reduced capabilities for nginx. `backend.forwardedAllowIps` defaults to the private ranges instead of `*`, which let a visitor claim any address and with it fresh limits. Optional NetworkPolicies (`networkPolicy.enabled`, `restrictEgress`).
    - **Frontend:** `assets/env.js` (the backend's address) was served cacheable for a year, also by a CDN in front, so a changed `urls.backend` never reached browsers that had it. nginx now sends `no-cache` for it (and really for `ngsw-worker.js`: the rule for static assets had won), `index.html` loads it as `env.js?v=2` once to get past the old copies, and the app remembers the address in `localStorage` for offline starts.
    - Tested: `guest_limits_test.py` (12 checks through the real app and Postgres), `upload_safety_test.py` (20, also in the image as a non-root user), `run_all`, `mcp_test.py` (18), `knowledge_base_test.py` (22; its order check of two parallel tool calls failed at random and is fixed), the catalog test (184), the chart on a k3d cluster (fresh install, upgrade from a root-owned volume, policies), the image's entrypoint with docker. An independent review of the change found four more problems, all fixed here (the rename endpoint without a limit, storage checked once per upload, dead `pdftoppm` processes, the worker's environment).
    - **Changed for normal use:** every PDF page's longer edge is 1754 px (A4 as before; Letter 1355 × 1754 instead of 1275 × 1650, 16:9 slides smaller, small pages scaled up). PNG, WebP, GIF and progressive JPEG above 25 megapixels get no preview and no model image. While 2 PDFs are read and 4 wait, a further one is stored without text and pages (`MAX_PDF_WAITING`; raise it to prefer waiting). `image_size()` no longer turns a PNG whose EXIF data comes after the pixels. Database errors no longer reach the client as text.
    - **Decided while building it:** `pdftoppm` is called directly (pdf2image never checked its exit code); the worker's limit is `RLIMIT_DATA` with `RLIMIT_AS` as a second line (mapped files such as Fedora's 220 MB locale archive count against `RLIMIT_AS`); no init container for volumes that ignore `fsGroup`, the chart README describes one start as root instead.
    - Open points are in the backlog, "Security and privacy".
12. **Past chats** (2026-11-13, `e30f7a3`, released in 0.1.239; `docs/past_chats.md`). Agents search and read the user's earlier conversations word for word, as claude.ai's chat search does; the memory and notes are summaries, the chats the source. Planned with the user first (`6182c25`). Built:
    - **Opt-in tool group `past_chats`**, only together with `knowledge_base` (`REQUIRED_GROUPS`; the Agents page offers it only then, and `GET /api/admin/tools` says so with `requires`): `chat_search` (SRW's grep with regular expressions, both the candidates and their lines matched in Postgres under a 5 s timeout, `\b` translated, hits newest first and merged per message like `grep -C1`), `chat_list` (by date) and `chat_read` (around a hit, with paging). A step that read a chat has "Open chat".
    - **Decided by the user:** one search tool with regular expressions rather than a word search plus grep (models write them well; the cost is no relevance ranking); no vectors for now; the memory decides which chats an agent sees: own memory only its own chats, the shared memory all shared chats, no knowledge base none; a chat keeps the memory it had, also after its agent is deleted; the current conversation counts, also the part folded into its summary; imported chats get in through "Save to memory" with an agent.
    - **How:** `messages.memory_vault`, set by a trigger when a message is stored, claimed by the memory review for messages without one; a trigram index (`pg_trgm`, created by `prepare_database()`). **Migration:** the first start fills in existing messages once from their conversation's agent as it is now (`backfill_message_memory()`); on the dev database 9 of 220 messages got the shared memory. Production will do the same in the migrate init container; take a backup first as for 0.1.194.
    - **Tested:** `past_chats_test.py` (11 checks against Postgres), `run_all`, `knowledge_base_test.py` (22), `mcp_test.py` (18), `guest_limits_test.py` (12), the catalog test (185), and live with a fresh mock user: DeepSeek V4.1 Flash quoted its own explanation from an earlier chat word for word, answered "what did we talk about today" with `chat_list`, and an agent with own memory and the shared Notebook agent could not find each other's chats; Gemma 4 searched and found the chat but summarized from the hit lines instead of reading it. Found on the way: `init_tables()` splits `schema.sql` at semicolons also in comments (now in `CLAUDE.md`).
    - **Found, not fixed:** Gemma 4 through the homelab router writes its reasoning into the answer text after a tool call ("The user is asking for …"), so it shows in the chat. The dev `.env` has no `MEMORY_TIME_ZONE`, so agents tell times in UTC there (production sets it through `backend.memoryDream.timeZone`). Every `--reload` of the dev backend writes new dev certificates (`backend/main.py` at import), so a browser has to accept them again.
    - **Dev data left from the tests:** the mock user `chats-demo@example.com` (six chats, notes) and the agent "Tagebuch (Test)" (own memory); the Notebook agent has `past_chats` switched on.
    - **Next:** give an agent in production `past_chats` and try it on the real chats, also the imported 2023/24 ones. Later (`docs/past_chats.md`, "Later"): jump to the message from a step, ranking, embeddings if the tests show misses, search for the user in the sidebar.
13. **Skills** (2026-11-13, released in 0.1.239; `docs/skills.md`, planned in `d7d8e27`). Texts in the open `SKILL.md` format that admins attach to agents; the agent sees their descriptions and loads one with `use_skill` when a request needs it. Built:
    - **Storage and admin:** table `skills`, `personas.skills` (names; a rename or delete follows in the agents), `backend/services/skills.py`, the endpoints under `/api/admin/skills` (also `SKILL.md` import with replace, and export), the catalog file's `skills` section. On the Agents page a Skills section (new, edit, enable, import one or more `SKILL.md`, download) and a Skills section in the agent dialog.
    - **In the answer:** `persona_skills()`, `with_skills()` (a section that makes the model check every skill before answering), `skill_tools()` with `use_skill` (names as an enum; also for an agent without tool groups; none for a model without tools); its results are never cut in the history.
    - **Decided by the user:** only admins write skills, users' own later; only on demand and only an agent's own skills, no "always in the prompt"; text only; two starter skills ship by default.
    - **Starter skills** in `catalog/skills/` (the seed file names them with `{"file": ...}`, read only when seeding): `image-generation` (16k characters: model family, checkpoint and LoRAs with AIRs and trigger words, tags or prose per family, negative prompts, settings and sizes per family, Civitai's `get_input_schema`/`whatif`/`run_step` flow, fixes for failures; from Civitai's docs, OpenAPI spec and site code and the model cards) and `character-writing` (9.5k: core, flaws, voice, cards in the V2/V3 format, playing a character). Both came from two research passes, summarised in `docs/skills.md`.
    - **Tested:** `skills_test.py` (5 checks against Postgres), `run_all` (with `test_loaded_skills_are_never_cut`), the catalog test (198 passed; its 4 failures are not about skills: three expect the tool groups from before family mode, one the cached price that was being added at the time), and live: DeepSeek V4.1 Flash loaded `image-generation` as its first step and followed it, then `character-writing` in the same chat without reloading the first, and nothing for small talk. Gemma 4 loaded `character-writing`, and `image-generation` in 1 of 2 runs (0 of 2 before the stricter prompt and a description that starts with "Writes prompts for image models").
    - **Dev data:** the agent "Skills (Test)" (id 10) with both skills, its chat "Anime Elf Forest Prompt Setup", and the two skills imported into the dev database.
    - **Next:** in production attach `image-generation` to an agent that has the Civitai MCP servers, and try a real generation (costs Buzz). Later (`docs/skills.md`): a skill picked by the user in the chat (for models that don't load skills on their own), the eight further skills the research ranked, tests whether skills get loaded.
14. **Images in the knowledge base** (2026-11-14, not released yet; `docs/knowledge_base.md`, "Files"). The user's wish of 2026-11-13: keep images there, the agent finds and shows them later. Built as researched: one note per image whose text says what it shows, found by the notes' text search.
    - **A note keeps files:** `kb_write` and `kb_update` take `files` (names or file IDs of files of the conversation). A kept file is named after its note (`red-fox-in-the-snow.png`), the note's text places it with `![[name]]`, and table `kb_files` points to the stored file, so nothing is copied and the file outlasts its conversation. `kb_search`, `kb_list` and `kb_read` name the files; `read_file` reads a kept file by its name in any conversation; the agent shows one by placing it in its answer by that name, which the chat finds (`metadata.kbFiles` of the answer's steps, else `GET /api/kb/files?conversationId=`).
    - **Page and export:** a note shows its images at their place, the list a small preview, and **Files** under a note takes one away (`DELETE /api/kb/notes/{slug}/files/{name}`). The Obsidian zip has the files in `files/` and is written to a temporary file now.
    - **Decided while building it** (not by the user): the agent writes the description, nothing describes a kept image on its own (a vision model is told to look first, a text-only one gets the vision helper's words through `read_file`); a parameter of the two write tools rather than a tool of its own; a file goes with its note (deleted with it unless a conversation still has it, the agent can only archive); a file is hidden in family mode with its note or its line; the memory review keeps no files.
    - **Migration:** none. `schema.sql` creates `kb_files` at the next start.
    - **Tested:** `knowledge_base_test.py` (30 checks, three new ones for files), `run_all`, `mcp_test.py` (18), `past_chats_test.py` (12), `skills_test.py` (5), the answer-parts spec (12), and live with fresh mock users and the demo image server: DeepSeek V4.1 Flash, Claude Haiku 5.5 and the text-only DeepSeek V4 Pro each looked at a generated image, wrote a note with what it shows and its prompt, tagged it `image`, added a memory line, and in a new chat read the note and showed the image; Kimi K3 did the same with an uploaded picture. Asked for "a lighthouse", DeepSeek and Claude looked at the demo server's placeholder first and asked before keeping it.
    - **Dev data:** the agent "Album (Test)" (id 14: files, knowledge base, the demo server) and the mock users `kb-image-*@example.com` and `kb-upload-kimi-k3@example.com` with their notes.
    - **Not built:** adding a file on the page, a gallery of all kept images, search by an image's looks, a description written without the agent (`docs/knowledge_base.md`, "Not built yet").
15. **Versions of an answer** (2026-11-21, released in 0.1.257; `docs/answer_versions.md`). The user's wish: Regenerate keeps the earlier answer, and `‹ 2/3 ›` switches between the versions, as in many chat apps (researched: SillyTavern, Gemini, Claude, Open WebUI, LibreChat, ChatGPT, which dropped its arrows in 2026 to its users' dismay). Decided by the user: arrows on every answer with versions (switching an older one swaps it in place, no branches), and the server stores stopped answers, all of them. Built:
    - **Storage:** the version shown stays the `messages` row with the answer's id, the others go to `message_alternatives` (with their tool records); `messages.alternative_position`. Every reader of messages sees only the version shown, unchanged.
    - **Regenerate:** stream-generate with `regenerateId` (history and system messages before the answer, the id kept); `POST /api/message/alternatives/switch` and `/delete`; versions in the conversation file. A switch, a new version and an edit delete the message's cached speech (the TTS cache was read before the message, so an edited answer played its old text). `last_answer_time()` reads the newest answer's time instead of its id.
    - **Stopped answers** are stored by the server once the model has begun (the cancellation of the closed stream is caught). An error the server stored stays in the browser too (before, it vanished until the next sync).
    - **Found while testing live:** right after Regenerate the thread could still show the hidden stored answer in the first check, so `placeTurn()` took the turn for an answer that goes on and put the new version at the top of the view; it now waits until the thread shows the list.
    - **Migration:** none by hand: `schema.sql` creates the table and adds the column at the next start (also `app_init --prod`).
    - **Tested:** `answer_versions_test.py` (8 tests), `run_all`, `message_sync_test.py`, `past_chats_test.py`, `knowledge_base_test.py` (its memory snapshot check now expects the answer's time in seconds), `guest_limits_test.py`, `mcp_test.py`, `skills_test.py`; frontend specs (the full suite fails in the same 52 old specs as before); live with DeepSeek V4.1 Flash (regenerate, switch, stop a regeneration midway, delete a version; phone width, dark mode, background image). Dev data: the mock user `versions-demo@example.com`.
    - **Not built:** branches, arrow keys and swipe gestures, regenerating an older answer, the tool record of a stopped answer (`docs/answer_versions.md`, "Later").
16. **Agents are their creator's until made public** (2026-11-22, released in 0.1.257; `docs/model_catalog_api.md`, "Agents are their creator's"). The user's wish: an agent only they see, without hiding it in family mode. Before, **Hidden** did both. The user proposed the design: a **Public** switch, and agents only visible to their creator by default.
    - **Two switches:** `personas.public` decides who sees an agent (`persona_of_another()`), **Hidden** only hides it in family mode. A hidden public agent is everybody's.
    - **Defaults:** agents made in the app start private (the dialog and `PersonaCreate`). A catalog file entry without `public` is public. An agent without a creator (seeded) is everybody's. Turning Public off on one makes the admin who saves it its creator.
    - **Dialog:** **Available to guests** is off and locked while Public is off. The Agents page tags private agents "Only me". The switch shows on every instance, while Hidden needs family mode.
    - **Migration:** none by hand. The start that adds the column makes every existing agent public, except hidden ones with a creator (`backfill_persona_public()`, also in `app_init --prod`), so nothing changes for existing agents. **Downstreams:** admins' new agents start private, so they must turn Public on.
    - **Tested:** the catalog test (257 passed; its section on hidden agents rewritten for `public`, with the import and the backfill), `skills_test.py`, `mcp_test.py`, `knowledge_base_test.py`, `past_chats_test.py` and `guest_limits_test.py`. Live in the dev app: a new agent is only its creator's, the switch makes it everybody's, and the guests switch locks.
17. **Long messages of your own and a photo with a long text** (2026-11-22, released in 0.1.257; `docs/files.md`, "Never cropped"; `CLAUDE.md`, Message System). The user's wish: a photo with a long text made the text a column as narrow as the photo, and the message very long. Researched: WhatsApp cuts a long caption with "Read more", Telegram limits captions to 1,024 characters, Signal Desktop cuts messages at 800 characters, Open WebUI and ChatGPT show the image on its own above the text's bubble, ChatGPT and Claude Code fold long prompts. Built, as the user chose:
    - **Fold:** your own messages show ten lines and **Read more** (three lines of slack); **Show less** keeps the button under the pointer. All your long messages, with or without a photo; never answers.
    - **Photo with more than a caption** (over 200 characters): the photo stands on its own above the bubble of its text, also with a background image (the name "You" on a frosted backing) and on phones (the message is a grid there, the bubble a layer behind the rows after the photo). A caption keeps the bubble as wide as the photo.
    - **Where the view stands:** a message taller than 60 % of the view (40 % before) shows only its last lines, so a folded message stands whole at the top while its answer is written.
    - **Tested:** live in the dev app at desktop and phone width, with and without a background image (`fold-demo@example.com`, the conversation "Read more demo"); sending a long message with DeepSeek V4.1 Flash; `tsc` and the build.
18. **Answers run on without the browser** (2026-11-23, released in 0.1.261; `docs/background_answers.md`). The user's wish: answers take up to two minutes, and on the phone the app had to stay open, or the answer stopped (since 2026-11-21 it was at least stored up to there). Decided by the user: only Stop stops an answer, for guests too, a grace period of about two minutes for redeploys, no notification when an answer is done. Researched first (LibreChat, the Vercel AI SDK, OpenAI's background mode, an Open WebUI advisory, iOS service workers). Built:
    - **Server:** an answer is a task of its own (`backend/services/answer_runs.py`) whose numbered events any number of streams follow; `GET /api/message/stream/{id}` follows it again (merged events, `runId` and `after` for what a browser missed, 204 for nothing); `POST /api/message/stop`; 409 for a second answer in a conversation; deleting a conversation stops its answer; the shutdown waits `ANSWER_SHUTDOWN_WAIT` (100 s), the chart's `backend.terminationGracePeriodSeconds` is 120 and compose's `stop_grace_period` 2m.
    - **Browser:** follows the open conversation's answer when it opens, when the app comes back and with the minute's sync; follows a broken stream again from its last event (after 0, 2, 5, 10 s, once visible) and a stalled one (45 s without the server's pings); lets go of it when another conversation or a new chat opens (before, the streaming answer showed in whatever conversation was open); Stop calls the server. The answer requests bypass the service worker (`ngsw-bypass`).
    - **Found while testing live:** at a shutdown, uvicorn waits for open streams without a limit, and sse-starlette's hook that would end them comes too late (uvicorn takes the signals before it imports the app). So an answer longer than the grace period would have been killed before it was stored. Now the app notes the exit signal itself (`watch_exit_signals()`), waits for the running answers while their streams stay open, then stops them, and `start_backend.py` gives uvicorn a limit (`timeout_graceful_shutdown`, the wait + 10 s).
    - **Migration:** none.
    - **Tested:** `background_answers_test.py` (10 tests), `answer_versions_test.py` (its stops now use Stop), `guest_limits_test.py` (an event's block starts with its `id:` now), `run_all`, `message_sync_test.py`, `mcp_test.py`, `skills_test.py`, `knowledge_base_test.py`, `past_chats_test.py`; frontend specs (the same 52 old specs fail as without the change); live at Android phone width with DeepSeek V4.1 Flash (closing the page mid-answer and coming back, a broken stream whose text then equals the stored one, leaving for a new chat and back, Stop after coming back, Regenerate across leaving and coming back, SIGTERM to the dev backend mid-answer: the browser got the answer to its end, then the server stopped). Dev data: the mock user `background-demo@example.com`.
    - **Not built:** keeping answers through a server that dies (killed, out of memory), several backend replicas (runs in Postgres or Redis), a notification when an answer is done.
19. **Side chats** (2026-11-24, released in 0.1.269 the same day; `docs/side_chats.md`). The user's wish: ask about something in an answer, or make an image or a script, on the side, without it entering the conversation (like Codex's `/side` and `/fork`, Claude Code's `/btw`, Cursor's side chat, ChatGPT's "Branch in new chat"; researched). Decided by the user: the whole conversation up to the message as context, the same agent, nothing goes back into the main conversation, side chats are kept and linked to their message (no marks in the text), making one a conversation copies the messages, they survive the deletion of their message, deleting a conversation asks whether to keep its side chats or delete them with it. A search in the sidebar comes separately, afterwards. Mockups first (a claude.ai design canvas, the owner approved them). Built:
    - **Server:** columns `parent_id`, `fork_message_id`, `side_chat` (`schema.sql` adds them itself); the history builder puts the parent's messages up to the fork first (chosen by id), with the parent's summary only if it covers no later message, the parent's system messages and memory snapshot; no summary of its own; the files of the parent up to the fork; `POST /api/conversation/{id}/promote` copies messages, tool records, versions and files (hard links, new ids); `DELETE ...?sideChats=keep|delete`; hidden with its parent; export with its context; past chats name the parent.
    - **Browser:** the answer following moved out of `ChatStateService` into `AnswerFollower` (unchanged), so the main chat and the side chat answer at once; `MessageHost` lets the panel reuse the message component; `SideChatService`, `SideChatPanelComponent`, the badge, the button on the chat, the sidebar count, menu entry and delete dialog, "Forked from" divider, English and German texts.
    - **Migration:** none beyond the new columns.
    - **Tested:** `side_chats_test.py` (11 tests); `run_all` (its fake database got `get_fork`), `answer_versions_test.py`, `background_answers_test.py`, `past_chats_test.py`, `knowledge_base_test.py`, `message_sync_test.py`, `mcp_test.py`, `skills_test.py`, `guest_limits_test.py` all pass; live in the dev app at desktop and phone width (docs/side_chats.md, "Tests").
    - **Open:** the "Ask on the side" shortcut on selected text; the rest of "Not built" in the doc.
20. **Agents that save only when told** (2026-11-27, released in 0.1.278; `docs/knowledge_base.md`, "Saving on its own"). Found while moving one of the owner's story worlds from two character agents with the shared memory to a new agent with its own memory: the built-in save rules ("when in doubt, save it"), the memory review and the nightly consolidation (journal, patterns about the user) had filled the shared knowledge base with scene logs and lines about the player, whatever the agents' prompts said. Decided with the owner: a switch per agent, **Saves on its own** (`personas.auto_memory`), on by default, so the Assistant works as before. Off: the prompt says to save only when its instructions say so or the user asks (`KB_SAVE_WHEN_TOLD`, and the past chats section without its save line); the review runs no model, its chats' messages only join its memory (`db.join_memory()`, status `joined`, the menu's button "Make searchable for <agent>"); the nightly consolidation leaves its chats out. The owner saves a scene through a side chat forked from its last message, where the agent proposes and writes canon after a yes. With the switch on the prompt is unchanged byte for byte (prompt caches).
    - **Moving chats to another memory:** a chat the shared memory's review read once stays in the shared memory, also after its agent is changed (by design, `docs/past_chats.md`), so an agent with its own memory can't search it. Only chats that never had a memory (imported, never reviewed) join through the button. On the private instance most of the old chats of that world were reviewed into the shared memory, so they move with a one-off SQL update in the migration (the messages' `memory_vault`, the conversations' agent); a "move a chat to another memory" feature was left for later, since chats keep their memory on purpose.
    - **Tested:** `knowledge_base_test.py` (`test_saves_only_when_told`), `run_all` (`test_prompt_of_an_agent_that_saves_only_when_told`), `skills_test.py` (the catalog file's `auto_memory`), `catalog_api_test.py` (250 checks, against a backend on its own database); `past_chats_test.py`, `side_chats_test.py`, `answer_versions_test.py`, `background_answers_test.py`, `message_sync_test.py`, `mcp_test.py` pass. Live in the dev app: the switch in the agent dialog, the button and its messages for a chat without a memory and one of the shared memory.

## Repositories

| Role | GitHub | Visibility | Local path | Starting point |
|---|---|---|---|---|
| Upstream (general) | `Knaeckebrothero/Advanced-LLM-Chat` | public | `~/Repositories/Advanced-LLM-Chat` | – |
| Fessi | `Knaeckebrothero/Fessi` | public | `~/Repositories/Fessi` | upstream `develop` at `e2763d4` |
| Küppelsmühle | `Knaeckebrothero/Kueppelsmuehle-Chat` | private | `~/Repositories/Kueppelsmuehle-Chat` | old upstream `develop` at `ee52e41` |

- Both downstream clones have an `upstream` remote pointing at Advanced-LLM-Chat. Its push URL is set to `DISABLE`, so nothing gets pushed upstream by accident; `git remote set-url --push upstream <url>` undoes that. They also have `checkout.defaultRemote=origin`, because `develop` exists on both remotes.
- **GitHub Actions are disabled** in both downstream repositories until their workflows are adapted. If they were enabled, the gh-pages job would fail without a `DEPLOY_GH_PAGES` secret, and the Docker images are named after the repository.
- To pull upstream changes into a downstream repo: `git fetch upstream && git merge upstream/develop`.
- As of 2026-10-30, Fessi is 5 commits and Küppelsmühle 7 commits behind upstream `develop`. Merging upstream into Fessi will *remove* the waste disposal parts there, because the generalization commits delete them. That merge is where Fessi has to re-add its layer through the new configuration points (see "For downstream projects").
- The Küppelsmühle repo holds a client's system prompt, which is why it is private. It added its own `AGENT_PROFILE` (`waste` / `knowledge`) and `SYSTEM_PROMPT_FILE` settings in `backend/config.py` and `agent.py`, so expect conflicts there when it merges upstream.
- The **barcode scanner** (`feature/barcode-scanner`, product lookup tool) is a Fessi-only feature. It was created upstream by mistake, merged into Fessi `develop` as `58a3ad8`, and deleted from upstream. That branch also carried `multimodal_support_implementation.md` (a vision/audio-on-GPU plan) and `review.md`. Both now exist only in Fessi; the multimodal plan is general and could be copied back into upstream `docs/`.
- `Advanced-LLM-Chat-demo` used to be a git worktree of this repo on `demo/kueppelsmuehle` (15 commits that had never been pushed). The commits now live in the Küppelsmühle repo, and the worktree and local branch were removed.

### Branch policy

**Never delete the legacy branches** (`backup/*`, old feature branches, branches whose remote is gone). They contain the earliest versions of the app, which the user may want to bring back or host one day. Leftovers from this refactor that can be deleted once the user agrees:

- `feature/generalize-chat`, locally and on GitHub. It was merged by rebase, so its commit IDs differ from `develop`'s.
- `feature/graphite-teal-theme`, local only. It points at the same commit as `feature/generalize-chat`.

### GitHub rules and CI

- The ruleset **"Main & develop"** applies to the default branch, `main` and `develop`. It blocks deletion and force pushes, requires linear history, and requires PRs with 2 approvals (`merge` or `rebase` only). It also requires CodeQL and Copilot code review. The ruleset **"Backup-and-Deployment-Protection"** protects `backup-**-**-****` and `gh-pages`.
- As the sole maintainer, the user can't satisfy the approvals, so PRs are merged with the admin bypass when asked: `gh pr merge <n> --rebase --admin`. Rebase keeps the linear history.
- Since PR #137 the user prefers committing **directly to `develop`** (no feature branches or PRs) and pushing with the admin bypass; GitHub logs these pushes as "Bypassed rule violations". Merging into `main` stays a separate step the user asks for.
- On every push to `develop` and `main`, `docker-build.yml` builds `ghcr.io/knaeckebrothero/advanced-llm-chat-{frontend,backend}`. Images from `develop` are tagged `develop-latest`, `develop` and `sha-<commit>`; a merge into `main` is a release (version tag and `latest`, plus the chart and the GitHub release; CLAUDE.md, "Kubernetes and releases"). On pull requests it builds without pushing.
- `deploy-gh-pages.yml` deploys `develop` to https://knaeckebrothero.github.io/Advanced-LLM-Chat/. It uses the `DEPLOY_GH_PAGES` secret and takes its base path from the repository name.
- After the merge of PR #137, both workflows passed on `develop` (`a45a68d`). The backend image takes about 9.5 minutes, the frontend about 2.5.
- Release 0.1 (PR #138, `7492ce8`) brought `main` up to `develop` at `0a55d68`. The branch `release/0.1` is kept. Before that, `main` was 90 commits behind and had 10 of its own (2 March 2026 edits to `backend_mockup.py`, which `develop` had deleted and the release keeps deleted, a 2024 `LICENSE.txt` edit and 7 PR merge commits). Later releases: a PR from a `release/<major>.<minor>` branch (or `develop`) into `main`, merged with `gh pr merge <n> --admin` when the user asks.

## What changed in PR #137

Merged on 2026-10-30 by rebase. Commits on `develop`:

| Commit | Change |
|---|---|
| `0fc3bb3` | Move the planning documents and `GitFlow.pdf` into `docs/` |
| `7570f80` | Rename the project back to Advanced LLM Chat and make Neo4j optional |
| `f80f62a` | Remove the university and recycling branding from the frontend |
| `8fc325e` | Rewrite the README for the general project |
| `a45a68d` | Switch to the Graphite & Teal color theme |

### Naming

| Thing | Before | After |
|---|---|---|
| Display name | Fessi / Recycling Bot | Advanced LLM Chat (sidebar: "LLM Chat") |
| npm package, Angular project | `fessi`, `Fessi` | `advanced-llm-chat` |
| Build output | `dist/fessi/browser` | `dist/advanced-llm-chat/browser` |
| Postgres database / user / dev password | `fessi_chat` / `fessi` / `fessi_dev_password` | `llm_chat` / `llm_chat` / `llm_chat_dev_password` |
| Neo4j dev password | `fessi_neo4j_dev` | `llm_chat_neo4j_dev` |
| Containers | `fessi-*` | `llm-chat-*` (postgres, neo4j, db-init, frontend, backend) |
| Docker `PROJECT_FOLDER` | `fessi` | `advanced-llm-chat` |
| gh-pages base path | `/Fessi/` | `/${{ github.event.repository.name }}/` (works unchanged in forks) |

### Backend

- **Agent** (`backend/services/agent.py`): `FessiAgent` is now `ChatAgent` and `create_fessi_agent()` is now `create_agent()`. The German waste disposal prompt was replaced by a general English one ("respond in the user's language") that keeps the file access instructions. The `GRAPH_PROMPT` section is only added when Neo4j is enabled.
- **Neo4j is optional and off by default.** The settings in `backend/config.py`:
  - `NEO4J_ENABLED` (default `false`): registers the graph tools and adds the graph prompt section.
  - `NEO4J_SEED_FILE`: optional Cypher file used to seed an empty graph; relative paths are resolved from the repo root.
  - `NEO4J_MAX_RESULTS` (default `25`): the maximum number of rows a graph tool returns.
  - The waste-specific `NEO4J_REQUIRE_DISPOSAL_METHOD` was removed.
- **Graph tools** (`backend/services/tools/neo4j_tools.py`): the five waste tools were replaced by three read-only tools that work with any schema.
  - `get_graph_schema`: node and relationship counts, the properties per label (via `db.schema.nodeTypeProperties()`) and the relationship patterns.
  - `search_graph`: case-insensitive text search over all string properties and string lists. It uses `IS :: STRING` / `IS :: LIST<STRING NOT NULL>`, which needs Neo4j 5.9 or later (compose uses 5.15).
  - `query_graph`: runs agent-written Cypher.
  - Results are capped at `NEO4J_MAX_RESULTS` with a `truncated` flag. Strings over 2000 characters and lists over 50 items (for example embeddings) are shortened, and Neo4j temporal types are turned into strings.
  - The agent shows the tools as "Inspecting / Searching / Querying Knowledge Graph", translated in `src/assets/i18n/{de,en}.json`.
- **`Neo4jDatabase.query_read()`** (`backend/database/neo4j_db.py`) runs queries with `session.execute_read`, so Neo4j rejects any write (`Neo.ClientError.Statement.AccessMode`). The waste-specific query methods were removed.
- **`neo4j_init.py`** seeds from `--seed-file` or `NEO4J_SEED_FILE` instead of the bundled `neo4j_seed.cypher` (deleted; Fessi still has it). The check for waste labels was replaced by a summary of what the graph contains.
- **`app_init.py`** skips Neo4j unless `NEO4J_ENABLED=true` and passes the seed file through.
- Removed the unused duplicate `backend/services/neo4j_service.py`.
- The seed SQL welcome message now reads "Welcome to Advanced LLM Chat! How can I help you today?".

### Docker and CI

- The `neo4j` service is behind the compose profile `graph`. `db-init` depends on it with `required: false`, and the backend and `db-init` receive `NEO4J_ENABLED`. To use the graph in Docker, set `NEO4J_ENABLED=true` and `COMPOSE_PROFILES=graph`, or use `docker compose --profile graph up`.
- The same change exists in three places: `docker/docker-compose.yml`, `docker/docker-compose.prod.yml`, and the compose file that `docker-build.yml` writes as a heredoc.

### Frontend

- Removed the Frankfurt UAS logo from the chat view. The `isDarkMode` code in `chat-ui.component.ts` was kept on purpose, so Fessi can put its logo back easily.
- The sidebar text changed from "Recycling Bot" to "LLM Chat", and the recycling symbol was cut out of the robot SVGs (`robo_light_modev2.svg`, `robot_dark_new.svg`).
- The `/metrics` page's "Recycling Bot kann Fehler machen…" is now a translated "AI can make mistakes. Check important information."
- **Original icons restored.** Rachid swapped the original cyborg-portrait icons for a recycling robot in `c46586a` (2025-10-31); all 112 Android, iOS and Windows 11 icons were restored from `c46586a^`. The original favicon was only the default Angular logo, so a new favicon was generated from the cyborg icon.
- Deleted 9 unused university and recycling assets (`fra_*` logos, `logo-recyclingbot.png`, unused robot variants).

### Theme: Graphite & Teal

The user chose this palette from a theme lab (https://claude.ai/artifact/LdJwaDCduDhSP4e7coseNd). The lab compares Classic (the original 2023–2025 palette: Abbey `#474B51`, Bali Hai `#8E9BAC`, Edward `#99A5A6`, Cloud `#C9C6C1`, Charcoal `#343A40`), Violet (the December 2025 theme), Graphite & Teal, Ember and a custom accent.

| Token | Light | Dark |
|---|---|---|
| background | `#eef3f3` | `#111518` |
| surface | `#ffffff` | `#181e21` |
| text | `#162024` | `#e3e8ea` |
| text-secondary | `#566a70` | `#8fa0a7` |
| primary | `#0e7468` | `#2cb5a5` |
| secondary | `#127d70` | `#5ccfc1` |
| primary-contrast | `#ffffff` | `#062421` (dark text on the light teal) |
| border | `#d3dede` | `#263035` |
| link | `#0e6e63` | `#6fd6ca` |
| code-bg | `#f2f6f6` | `#1d2528` |
| avatars | `#227a86→#17806f`, `#0e7468→#178f80` | same as light (white icons stay readable) |

- Every key text/background pair passes WCAG AA in both modes. Text is about 14:1, and buttons, links and muted text are at least 5:1.
- The Angular Material palettes now take their text color from the theme's `primary-contrast` (`_themes.scss`). Before, white or black was hard-coded, which would have put white on light teal in dark mode.
- The thought-step icon uses the assistant avatar gradient instead of a hard-coded violet. The login skip button uses `primary-contrast` instead of white.
- The browser `theme-color` has separate light and dark values. The PWA manifest uses `theme_color #0E7468` and `background_color #111518`.
- The purple and blue triangle backgrounds were removed (`'background-image': none`).
- Colors live in `src/styles/themes/_theme-config.scss` and are applied through the mixin in `_themes.scss` on `.theme-light` / `.theme-dark`.

### Documentation

- The README was rewritten for the general project. It covers features, Docker and local setup, configuration, the knowledge graph, architecture, downstream projects, Git Flow and acknowledgments (credit to Rachid Yagubi and TillCa for the 2025 UI redesign). The license is **CC BY 4.0**; the old README wrongly said MIT.
- `CLAUDE.md` describes the general project and the rule to keep domain-specific code out of upstream.
- In `docker/README.md` only the names were updated; the rest is still outdated.

## Local development setup

Status on 2026-10-30. Everything runs from `develop`.

1. `.venv` (Python 3.13) had been missing `langchain-community` and `tavily-python`; `pip install -r requirements.txt` fixed that and `pip check` is clean.
2. `.env`: only `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` were changed, to the `llm_chat` values. The old file was backed up in the session scratchpad, which is temporary; its only differences were the `fessi` values. `.env` uses `LLM_PROVIDER=openai` with `OPENAI_MODEL=gpt-5.2-2025-12-11` and a working OpenAI key.
3. Postgres: `cd docker && docker compose up -d postgres` starts the container `llm-chat-postgres` on port 5432.
4. `python backend/app_init.py --seed` creates the tables, test users and a welcome conversation, and skips Neo4j because it is disabled. Test users: `test@example.com`, `admin@example.com`, `demo@example.com`, via mock login.
5. Backend: `python start_backend.py --reload` → https://localhost:8443 (API docs at `/api/docs`).
6. Frontend: `npm start` → https://localhost:4200.
7. In a browser, accept the certificate at https://localhost:8443 first, then open :4200. The two use different self-signed certificates (see "Known issues").

Since the catalog work (evening of 2026-10-30):

- `.env` needs `AUTH_MODE=mock` for the email login (the default is `none` since `3e32e58`).
- `.env` also has `CORTECS_API_KEY`, `MODEL_ROUTER_API`, `MODEL_ROUTER_KEY` and `ADMIN_EMAILS` (the user's own address). `ANTHROPIC_API_KEY` isn't set yet, so the Claude models are disabled. The router address is private: it stays in `.env` and never goes into the repository.
- **Changes to `.env` need a backend restart:** `--reload` only watches `.py` files, and the keys are read from the process environment.
- **Reseed after editing `catalog/models.json`:** `python backend/app_init.py --prod` updates providers and adds missing models and agents. Existing models and agents keep their database values, so change those on the Agents page or with SQL.
- **`ng serve` needs a restart** after `angular.json` changes (e.g. the bundled fonts).
- **Tests:**
  - offline runtime tests: `python -m backend.llm.tests.run_all` (27 pass);
  - catalog end to end: `backend/catalog/tests/catalog_api_test.py` (188 pass, 181 with `--skip-network`) on its own database `llm_chat_catalog_test` and a backend on port 8445 with `AUTH_MODE=mock`, see its docstring;
  - login end to end: `backend/security/tests/oidc_test.py` (62 pass) against the bundled Keycloak and a backend with `AUTH_MODE=oidc` on `llm_chat_auth_test`, see its docstring;
  - model smoke test: `python -m backend.llm.smoke_test --model <id>`;
  - frontend: `npx tsc --noEmit -p tsconfig.app.json`, `npm run build`, and the unit tests (57 of 89 fail since `a8c83a6`, all of them failing before; compare the failing spec names, not just the count).
- **Chart checks:** `helm lint helm/advanced-llm-chat`, `helm template` with different values, and `kubeconform -strict` on the output (helm 3.20, kubeconform and k3d are installed). For a real install, a throwaway k3d cluster with its own kubeconfig (`k3d cluster create <name> -p "18080:80@loadbalancer" --kubeconfig-update-default=false --kubeconfig-switch-context=false`) and `localhost:18080` / `keycloak.localhost:18080` as the addresses. On this machine k3d nodes can't pull from Docker Hub (EOF), and `k3d image import` silently skips multi-platform images: import with `docker save --platform linux/amd64 <image> | docker exec -i <node> ctr -n k8s.io images import -`. The backend image is 3.6 GB (PyTorch for local Whisper) and pulls at about 1.5 MB/s here; for chart tests, an image built from `requirements.txt` without `openai-whisper` works (Whisper is imported lazily).
- **Browser checks:** the Playwright MCP browser hung on start on 2026-10-30; a headless script with the cached `playwright-core` and `~/.cache/ms-playwright/chromium_headless_shell-1217` worked. Keycloak's login form: `#username`, `#password`, `#kc-login`. For installability checks use a persistent profile (`launchPersistentContext`; a normal context reports "in-incognito") and the full `chromium-1217` build; Playwright's offline mode doesn't stop the service worker's own requests, so test offline with `--host-resolver-rules=MAP * ~NOTFOUND`. To test clock skew, `context.clock.install({ time: Date.now() + 5 * 60 * 1000 })` runs the page's clock ahead.
- **Checks against the production deployment** from home use the home connection's guest quota (5 guest logins or answers per 3 hours): every fresh browser profile or script is a new guest login. Keep them few; the 429's detail gives the reset time, and a 429 doesn't count.
- **This PC's clock** was 42 s fast on 2026-10-31: chrony runs but has never synced, because its only sources (the gateway and one from DHCP) don't answer. That clock skew is how the message order bug showed up.
- **Browser checks as an admin:** mock-login with an `@example.invalid` address and start a backend with that address added to `ADMIN_EMAILS` in the process environment (`load_dotenv` doesn't override variables that are already set).
- **Dev database:** test users from the sessions were deleted. Still there: the seed users (`guest@guest.local` as user 0, `test@`, `admin@`, `demo@example.com`), the user's account, and three users named `test`, `testsetst` and `tetse` (probably the user's own test logins). Two uploads from December 2025 (`file_1766482527957_…`, `file_1766482575933_…`) have no owner, because no message refers to them, so nobody can read them.

Checks that passed:

- **End to end:** API calls (guest login, create a conversation, send a message, stream the agent) and a real browser run, with the reply streamed back from `gpt-5.2`.
- **Graph tools against a throwaway Neo4j 5.15:** seeding from a file, schema, text search in strings and lists, value shortening, truncation flag, and `CREATE` / `DETACH DELETE` rejected with the counts unchanged.
- **Builds and tests:** `tsc` and the production build pass. Unit tests have 58 of 88 failing, the same 58 as on `develop` before the change, so nothing regressed.

## Known issues and findings (backlog)

Updated on 2026-11-13. Resolved in 0.1.210: the session token in the guest login's body, the barely limited guest logins, and the other findings of the security audit of 2026-11-12 (item 11). Resolved after it (2026-11-13, `66ee14f`): the Content Security Policy allowed inline scripts and `eval`; it is `script-src 'self'` now (the theme script is `assets/theme-init.js`, Angular's inline loader of the stylesheet is off: `inlineCritical: false`). Inline styles stay allowed, since Angular adds them. Resolved since PR #137: the LangChain dependency (gone with the new runtime), the Placeholder Component and `/metrics` page (removed), the guest and file access problems, and the mock login (development only since `3e32e58`; see "Status").

**Security and privacy:**

- **Session expiring while the app is open:** the next request gets a 401 and `AuthInterceptor` sends the user to the login page; a guest could get a new guest session instead. (At startup this is fixed: a missing or expired session starts a guest session in the chat.)
- Files belong to users, not to conversations (see `docs/attachment_rework.md`). Deleting a conversation leaves its TTS cache on disk.
- The guest isolation and file ownership end-to-end checks from 2026-10-30 only existed as scratch scripts. They are worth adding to the backend tests.
- **Tool calls per answer aren't limited:** an answer has at most `AGENT_MAX_STEPS` (10) model calls, but each can ask for any number of tool calls at once, and an answer counts once against the guests' limit. A guest's answer can run many web searches (Tavily) or image readings (vision model).
- **Guests read the agents' prompts:** `/api/personas` returns the system prompts of the agents available to guests.
- **Session keys** (and CSRF tokens) are stored unhashed in `sessions`.
- **The PDF worker is limited, not locked in:** it runs as the server's user, can read `FILES_DIR` and reach the network. It gets none of the server's settings since 0.1.210.
- **Local Whisper** (when the fallback is on): no time limit, `ffmpeg` runs on the uploaded file in the server, and an empty API transcript (silence) also starts it.
- **Heavy but legitimate PDFs are near the limits:** 20 pages of 600-dpi JPEG 2000 scans took 32 s locally and 51 s in the image, with 435 MB. The pod's CPU limit was not tested; two workers share the pod's CPU with the server.
- **Leftovers:** if the server is killed while it reads a PDF, the worker's directory `<file ID>_pdf_<hex>` stays in `FILES_DIR` until the file is deleted. `get_file_path()` lists the whole files directory on every lookup.
- **Pillow opens every format it knows** for previews; an allow-list would make that smaller.
- **Forwarded addresses:** with the chart's default `forwardedAllowIps` (the private ranges), a visitor on a private address (an install on a LAN) can still claim another address behind a proxy that appends to `X-Forwarded-For`; set the proxy's own address there. Networks in `FORWARDED_ALLOW_IPS` need a recent uvicorn (tested with 0.40 and 0.54), but `requirements.txt` allows `>=0.24.0`: raise the lower bound once it's clear which version added them.
- **`networkPolicy.restrictEgress`:** IPv4 only; a cluster with NodeLocal DNSCache needs an extra rule.
- **Postgres and Keycloak pods** run as their images do (no security context from the chart).
- **Not reviewed:** the security audit of 2026-11-12 read the code before the files of a conversation, MCP elicitation and the tool records; those commits were not reviewed for security, and the review of 2026-11-13 covered only the hardening change.

**Model catalog and runtime:**

- **Homelab router failures:** about 15% of requests fail with "Backend unavailable" and some stall for 60–90 s (router side).
- **Removing a provider:** a provider deleted from `catalog/models.json` stays in the database, because seeding only warns and the API has no delete. Removing it takes SQL.
- **Unused columns:** `llm_providers.api_key_encrypted` and `personas.default_model_id` are left over in existing databases. They are harmless; drop them by hand if wanted.
- **Long context costs money:** every answer resends the history, up to the context window. A 400k-token history costs about €1.08 of input per Kimi K3 answer. Provider caching helps where it exists. Since 2026-11-12 the history also carries the tool calls and results of earlier answers, so tool-heavy conversations grow faster (a result is cut at `HISTORY_TOOL_RESULT_CHARS`, 20000, in later turns).
- **Patchy cache hits through Cortecs:** Kimi K3 read 43% to 69% of an answer's input from the cache on 2026-11-12, and sometimes only the system prompt and tool definitions (about 6,600 tokens), although consecutive requests matched word for word (the offline tests check that, and Claude read 99%). Probably the gateway spreads requests over machines with separate caches. Not looked into.
- **A stopped answer has no tool record:** when the user stops an answer, the browser keeps what it has (`cancelStreaming()`), and since 2026-11-21 the server stores its text too (`docs/answer_versions.md`, "Stopped answers"). But `run_agent()` gives the tool record only at its end, so later answers get that answer's text, not its tool calls, also when a tool had already run (a paid generation, say).
- **Civitai's browse server hides mature images:** its `search_images` returns only safe-rated images, also with a key whose account allows more (the REST API behind it leaves them out unless `nsfw=X` is passed, and the tool has no such parameter). An account whose posts are all mature looks empty, and an agent concludes there are no images. Images of its results come only as web addresses, which the agent can't look at.
- **Cautious token estimate:** 3 characters per token means a 512k window carries roughly 330k real tokens of English history. Raising it to 4 uses more of the window but risks overflow on tokenizers that count more tokens.
- **Claude Haiku 5.5** costs five times more above 100k prompt tokens. The cost display uses the lower price.
- **Voice settings follow the chat model's server:** `WHISPER_BASE_URL` and `TTS_BASE_URL` default to `OPENAI_BASE_URL`. The homelab router serves Whisper and Kokoro, which could be used instead.

**Frontend:**

- **Unit tests:** 57 of 89 fail, mostly `NullInjectorError: No provider for HttpClient` in component specs. `projects/ngx-agent-chat/tsconfig.spec.json` also errors with "No inputs were found".
- **Unsent messages:** a message of the user's that the server didn't take (it wasn't reachable, or refused it) stays in the browser only, with its negative local id, below the stored messages. Nothing answers it (the server would answer the conversation without it) and nothing sends it later (no outbox): the chat marks it "Not sent" with **Send again** (`ChatStateService.resendMessage()`: stored now, so it moves to the end, then answered), and it can be deleted. The sync never drops it. Before 2026-11-12 the answer started anyway, and a regenerated error notice answered without the message, which then sat below the newer answers unmarked.
- **Notifications aren't shown:** nothing displays `NotificationService` messages or the chat's `error$`, so their error texts ("Failed to regenerate message", ...) never reach the user.
- **Error notice of a failed answer:** if an answer fails before the server starts it, the error notice exists only in the browser and sorts last. If the user sends another message instead of regenerating, the notice stays below the newer messages until it is deleted (the sync keeps messages only the browser has).
- **Console errors:**
  - `ExpressionChangedAfterItHasBeenCheckedError` (NG0100) in the chat input field;
  - `assets/env.js` 404 in development.
- **Bundle size:** the production bundle is 1.39 MB, over the 1 MB budget (a warning, not an error).
- **Dead code:** the `status-bar` component (not rendered, uses old `$color-*` variables from `_variables.scss`).
- **UI nits seen in screenshots:** a horizontal scrollbar at the bottom of the sidebar, and "(2 steps)" wrapping in the thought-process header.
- `projects/ngx-agent-chat` is an empty library scaffold from March 2026; to be decided during the chat refactor.

**Setup and Docker:**

- **Unpinned requirements:** `requirements.txt` only has lower bounds, so every image build that reinstalls packages can pick up breaking releases (SQLAlchemy 2.1 broke the database URL, fixed in `0c6bea7`). A lock file or upper bounds would make builds repeatable.
- **`docker compose exec backend`** runs as root since the image has its own user; use `-u app` for commands that write files (`docker/README.md`). `gcc` and `libpq-dev` are still in the runtime image.
- **Large backend image:** 3.6 GB, almost all of it PyTorch for `openai-whisper` (local transcription, off by default). An image without it, or a separate variant with it, would be about a tenth of the size.

- **Dev certificates:** they are regenerated on *every* backend start, by `start_backend.py` and again by importing `backend/main.py`. The backend and the Angular dev server therefore use different certificates, and trusting `devcerts/ca.pem` never lasts. They should only be generated when missing.
- `schema.sql` starts with a comment-only statement, which logs a harmless "can't execute an empty query" warning at startup.
- **Two compose files:** dev (builds the images) and prod (pulls them) still duplicate most settings. The CI's heredoc copy is gone: releases bundle the prod file (`.github/scripts/compose-bundle.sh`).
- **Uploads in Docker:** until the Helm chart work, `FILES_DIR` (`./files`) wasn't on the mounted volume in the compose files, so uploads were lost with the container. The compose files and the chart now put files, the TTS cache and logs on the volume. Deployments that set `FILES_DIR=./files` themselves (the old homelab deployment) have the same problem.
- The old `helm/fessi` chart only ever existed as ignored files (`.gitignore` ignores `*.yaml`); a leftover copy may still be on disk locally. The repository's chart is `helm/advanced-llm-chat`, excepted from that rule.
- The provider research (report and the five sets of notes) lives in `docs/research/`.

## Ideas discussed for later

- **Model setup:** done (model catalog, model picker per conversation, model and usage stored per message; see "Status").
- **Knowledge storage:** a setting for a graph database, a vector database or both. The graph tools could become memory or knowledge-base tools, which would need write tools. pgvector code exists in the Küppelsmühle repo (`backend/knowledge/`). First step done: the per-user knowledge base (`docs/knowledge_base.md`). Its tables are named `kb_*` and its code isn't in a `backend/knowledge/` package, so it doesn't collide with Küppelsmühle's `knowledge_chunks` and `search_knowledge`.
- **Themes:** separate palette from mode (palette × light/dark/auto), maybe a custom accent color. Check how much CSS each Angular Material theme adds before adding many palettes.
- **Custom background image:** done (`1043e47`). Unlike the first idea, an own image stays in the browser (IndexedDB) and isn't uploaded; only the choice, dim and blur sync.
- **Other appearance settings:** font size, chat column width.
- **Images in the knowledge base:** built on 2026-11-14 ("Next steps", item 14). What the research of 2026-11-13 found (five agents), for the record:
  - **One note per image:** the note holds a description written by a vision model when the image is stored (plus text found in it, tags, and for a generated image its prompt and settings) and embeds the image. The agent finds it with the search tools it has. Almost no AI product searches images by their looks; they turn an image into text at ingest or ignore it, and at a few thousand images text search is the best-supported choice. Image embeddings (SigLIP 2, Qwen3-VL-Embedding) can follow for "looks like" searches.
  - **Ownership:** a file belongs to one conversation today (`docs/files.md`); a knowledge base image must belong to the user (and to the vault, for agents with their own memory).
  - **Showing and looking:** the same Markdown image as in a conversation (`![[image.png]]` already works in the chat), with the knowledge base as a second place to find the file. Search returns descriptions; the image itself goes to the model only on request (about 300 to 1,600 tokens per image), showing it to the user costs none.
  - **Export:** the image files in the zip and `![[image.png|300]]` in the notes open in Obsidian as they are.
  - **To decide:** a description makes an image findable by keyword, so it has to be treated like the image itself. Descriptions can be wrong, so the agent should look before it claims a detail. Orphaned files need a rule (an image with a note is never one).
- **More for images, seen in other products** (same research): a view of how an image was made (prompt, model, seed: stored in `uploaded_files.details`), versions of one image as swipes, a gallery across conversations, a running tool shown in the answer with its elapsed time (and an MCP server's progress messages, which the app ignores so far), moving between a conversation's images in the preview. A placeholder in the shape of the coming image was dropped: nothing tells the app that an MCP tool will return an image.
- **Configuration point for downstream:** a `SYSTEM_PROMPT_FILE` setting (Küppelsmühle already has one) would let Fessi supply its prompt without code changes. Agents may cover this now: a downstream repo can ship its prompt as an agent in its own catalog file.
- **Weekly check-up of the knowledge base** (2026-11-27, planned, not built; `docs/memory_checkup.md`): the owner's idea of a weekly pass over the whole knowledge base that proposes what to consolidate or change, with research of what others do (Anthropic's dreaming, Karpathy's wiki lint, Letta, Claude Code's Auto Dream, Graphiti) and the decisions still open.
- **Homelab router services:** use its Whisper and Kokoro for voice, and its Qwen3 embeddings and reranker for a vector search (pgvector code exists in the Küppelsmühle repo).

## For downstream projects (Fessi)

When Fessi merges upstream, it can re-add its layer through configuration instead of code where possible:

- **Waste graph data:** keep `neo4j_seed.cypher` in the Fessi repo and set `NEO4J_ENABLED=true` plus `NEO4J_SEED_FILE`.
- **Waste-specific tools:** add them next to the generic graph tools, or rely on `query_graph`.
- **Prompt:** Fessi's prompt can be an agent (persona) in Fessi's own catalog file. As the default prompt it still needs a code change in `backend/llm/prompts.py` (the old `agent.py` is gone), until a `SYSTEM_PROMPT_FILE` setting exists.
- **Merge size:** upstream changed a lot since Fessi forked (`e2763d4`): the new runtime without LangChain, the model catalog, agents, guest users and file ownership. Expect a large merge.
- **Branding:** the university logo and Fessi icons; the hook for the logo's dark-mode variant (`isDarkMode`) is still in place.

## Model providers (decided on 2026-10-30)

*Historical record of the provider decision. What was actually set up is in "Status" (Cortecs, the homelab router, Anthropic, OpenAI); Scaleway and Berget AI weren't set up yet. The "App changes needed" below were done in the new runtime, except the separate voice base URLs.*

The user wants inference providers for open models (Kimi, DeepSeek, GLM, Qwen, gpt-oss, Mistral, …), with a strong preference for **European companies and EU data centers with good privacy**: GDPR, a DPA, no training on prompts, little or no retention. The user would rather avoid aggregators like OpenRouter, whose routing makes privacy unclear. The user also has Anthropic API credits, and Anthropic is already supported natively.

Hard technical requirement: an OpenAI-compatible chat completions API with **streaming and tool calling** (at the time the agent used LangChain `ChatOpenAI` with `bind_tools`; it now uses the `openai` SDK directly). Vision is a plus.

A research run on 2026-10-30 covers five areas. The notes go to `docs/research/eu_inference_providers_notes/` and the final report to `docs/research/eu_inference_providers_for_open_models.md`.

1. European clouds: Scaleway, OVHcloud, IONOS, STACKIT, Open Telekom Cloud, Infomaniak, …
2. European AI inference companies and EU routers: Nebius, Mistral, Regolo, Berget AI, Cortecs, Nscale, …
3. Big clouds with EU regions (Bedrock, Azure, Vertex) and US inference specialists (Together, Fireworks, DeepInfra, Groq, Cerebras, …) as a fallback
4. The model makers' own APIs (Moonshot, DeepSeek, Z.ai, Alibaba, MiniMax) under GDPR, plus OpenRouter's privacy controls
5. Which open models are current, including the actual name of what the user called "Kimi K3.1", and what the homelab could self-host

### Research results (report: `docs/research/eu_inference_providers_for_open_models.md`)

Recommended setup. Every provider here is reached through the existing OpenAI-compatible path.

| Role | Provider | Base URL | Start with |
|---|---|---|---|
| Primary | **Scaleway Generative APIs** (Paris; zero retention by default; states it is not subject to the CLOUD Act; first 1M tokens free; parallel tool calls) | `https://api.scaleway.ai/v1` | `deepseek-v4.1-flash` (€0.60/€1.80), `glm-5.3` (€1.80/€5.50, text only), `qwen3.8-27b`, `qwen3.6-35b-a3b` |
| Kimi | **Berget AI** (Stockholm; DPA of 22 Oct 2026: no stored prompts, metadata-only logs; €5 trial, then a €25/month plan whose credits stay valid 12 months) | `https://api.berget.ai/v1` | `moonshotai/Kimi-K3` (€3/€15), upgrading to `Kimi-K3.1-Pro` on 6 Nov |
| Everything else | **Cortecs** router (Vienna) with Sovereign Cloud and ZDR on, **Nebius excluded** | `https://api.cortecs.ai/v1` | MiniMax M3.1 Flash, Mistral Large 4, Qwen3.8-2.4T |
| Baseline (optional) | OVHcloud AI Endpoints | `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1` | gpt-oss-120b (€0.08/€0.40). Scaleway's gpt-oss can't use tools through Chat Completions. |
| Local | `llama-server --jinja` (try Vulkan on RDNA4) or AMD's `rocm/vllm` image | homelab | Qwen3.6-35B-A3B, Qwen3.8-27B, Gemma 4 (fit a 24 GB card) |

**Avoid:**
- The DeepSeek, Moonshot and MiniMax first-party APIs. DeepSeek stores data in China and trains on it; Moonshot may use content to improve its services.
- Nebius without ZDR, and Together with its default settings (it stores prompts).
- Bedrock `global.*` profiles, and Vertex or Azure for open models.
- OpenRouter: EU processing needs its Business plan, and it puts a US company in the data path.
- Mistral free-tier keys.
- IONOS (commercial use only) and T-Systems (€1,000/month minimum).
- Llama 4: its license reportedly excludes EU users.

**Models:** "Kimi K3.1" is **Kimi K3.1 Pro**. It has been on Moonshot's own API only since 23 Oct, and its weights are due by 4 Nov. Kimi K3 is the newest open Kimi. The other current open models to test:

- DeepSeek V4.1 Flash 1017 (MIT)
- GLM-5.3 and GLM-5.3-Flash
- Qwen3.8-27B
- MiniMax M3.1 Flash
- Mistral Large 4 (weights since 29 Oct)
- gpt-oss-120b/20b
- Gemma 4

Estimated hobby cost (5M input + 1M output tokens a month): about €5 (DeepSeek), €15 (GLM-5.3), €30 (Kimi K3).

**App changes needed before testing models seriously:**

- **Keep the reasoning text.** `ChatOpenAI` (langchain-openai 1.1.12) drops `reasoning_content`. Kimi K3/K3.1, and Qwen3.8 with `preserve_thinking`, need it sent back unchanged during tool loops. Fix: a small `ChatOpenAI` subclass that keeps `reasoning_content` in `additional_kwargs` and writes it back on outgoing assistant messages. That would also let the UI show the model's thinking.
- **Per-model reasoning effort.** The `Reasoning: <level>` prompt prefix only works for gpt-oss, but every custom base URL counts as "openai". Kimi defaults to `reasoning_effort: max`, which drives up cost. Test which `reasoning_effort` values each provider accepts, and whether `temperature=0` works with thinking models.
- **Separate base URLs for voice.** `WHISPER_BASE_URL` and `TTS_BASE_URL` default to `OPENAI_BASE_URL`, so switching to an EU host redirects voice too. Point them somewhere else, or use `USE_LOCAL_WHISPER=true`.
- **Vision model.** GLM-5.3 is text-only, so set `VISION_MODEL` to a vision-capable model such as `qwen3.8-27b`.
- **Test before trusting.** Test streaming with tools bound per provider (only T-Systems documents streamed tool calls). Treat model IDs as configuration refreshed from `/v1/models`, because catalogs change weekly. The report closes with a table of 10 smoke tests.

**Follow-up decisions (2026-10-30):** the user set the rule "usability first, privacy preferred". EU providers come first. If a model isn't listed there, or is only available with a subscription (e.g. Berget's €25/month plan), fall back to OpenRouter or US companies. Even the vendor's own API is acceptable for test-only use.

Models will come from a **database catalog**: providers with an API key and a privacy tier, models with their settings, personas. Users pick from it with a **model picker** that shows the privacy tier. This brings back the 2024 JSON config idea (commit `307b612`).

The fallback matrix, catalog schema, the runtime design and the order of work are in **`docs/model_provider_strategy.md`**.

LangChain was checked. Even the newest `langchain-openai` (1.7.3) does not keep `reasoning_content` by design, and `ChatDeepSeek` only reads it. The proposal is to replace LangChain/LangGraph with a thin layer over the `openai` and `anthropic` SDKs (`backend/llm/`).

Next steps (see the strategy doc for details):

1. Pick providers (done: Scaleway, Cortecs, OpenRouter with ZDR, Anthropic, OpenAI, Moonshot for K3.1 Pro only, homelab later).
2. Design the provider and model configuration and the model picker (done).
3. Set up and test (done for Cortecs, the homelab router and OpenAI; Anthropic waits for its key).
4. Deploy to the homelab.
5. Merge into `main`.

Homelab context: the Kubernetes setup lives in `~/Repositories/HomeLab` (GitHub `Kubernetes-Cluster-Project`). The machine already runs an AMD ROCm GPU for voice models, and a local k3d cluster and registry are in use for other projects.
