# Model providers and model catalog

Strategy for where Advanced LLM Chat gets its models from, and how models are configured and picked in the app. Written on 2026-10-30. It is based on the provider research in `docs/research/eu_inference_providers_for_open_models.md`; prices are from that date and change often.

## Principles

1. **Usability first, privacy preferred.** The app is for testing models and chatting. If a model is only reasonably available from a non-EU provider, or only through a subscription, use that provider rather than going without the model.
2. **Privacy is shown, not enforced.** Every provider gets a privacy tier, and the model picker shows it. You then know, for example, not to share personal information with a model added through the DeepSeek API.
3. **Prefer EU, then trusted non-EU, then the vendor's own API.** A model is added through the best source that is easy to use. That means pay-as-you-go, no monthly plans and no sales contact.
4. **Models are data, not code.** Providers and models live in a database catalog that can be edited in the app and imported or exported as JSON. Nothing is hard-coded or tied to environment variables.

## Privacy tiers

| Tier | Meaning | Providers |
|---|---|---|
| `local` | Runs in the homelab; data never leaves | llama.cpp / vLLM on the homelab GPU |
| `eu` | EU company, EU processing, no training, zero or short retention | Scaleway, Cortecs (with Sovereign Cloud + ZDR), OVHcloud, Berget AI, Mistral (paid with the training opt-out) |
| `trusted` | Non-EU (mostly US) company, no training, retention zero or limited to abuse monitoring when configured | OpenRouter (with ZDR and `data_collection: deny`), DeepInfra, Fireworks, Cerebras, Groq, Anthropic API, OpenAI API |
| `untrusted` | May keep data long-term or train on it, or sits in a jurisdiction where GDPR rights are hard to enforce | DeepSeek, Moonshot (Kimi), Z.ai and MiniMax first-party APIs; Together and OpenRouter on default settings |

- **In the UI:** the picker shows the tier as a badge. Starting a chat with an `untrusted` model shows a short notice: "This provider may store or train on your messages. Don't share personal information."
- **Assigning tiers:** the tier is set per provider when it is added, so the picker never has to guess. A model can override it, for example an OpenRouter model pinned to EU hosts.
- **Re-check:** the `trusted` tier depends on account settings (ZDR switches, opt-outs), so check them when adding the provider.

## Fallback matrix

For each model, use the first column that works. Fall back when the model isn't listed, or when getting it would need a subscription or sales contact.

| Model | 1. EU, pay-as-you-go | 2. EU router | 3. Trusted non-EU | 4. Vendor API (test-only, `untrusted`) |
|---|---|---|---|---|
| Kimi K3.1 Pro | none yet (weights due 4 Nov) | Cortecs, once EU hosts serve it | OpenRouter / DeepInfra / Fireworks, once weights are out | **Moonshot API**, the only source today ($2 / $10) |
| Kimi K3 | none without a plan (Berget needs €25/month) | **Cortecs** (≈€2.69 / €13.46) | DeepInfra ($2.85 / $14.25), OpenRouter | Moonshot API |
| DeepSeek V4.1 Flash | **Scaleway** (€0.60 / €1.80) | Cortecs | DeepInfra, OpenRouter | not DeepSeek's API (data in China, trains on it) |
| GLM-5.3 | **Scaleway** (€1.80 / €5.50; text only) | Cortecs, Mistral | DeepInfra, OpenRouter | Z.ai API ($1.40 / $4.40) |
| GLM-5.3-Flash | (Berget needs a plan) | **Cortecs** | OpenRouter, Fireworks | Z.ai API |
| Qwen3.8-27B / 3.6-35B-A3B | **Homelab** (`local`), then Scaleway or OVH | Cortecs | DeepInfra | – |
| MiniMax M3.1 Flash | – | **Cortecs** (via TensorX) | OpenRouter | MiniMax API |
| Mistral Large 4 | **Mistral API** (paid, training opt-out on) | Cortecs | OpenRouter | (Mistral is the vendor) |
| gpt-oss-120b / 20b | **OVHcloud** (€0.08 / €0.40). Not Scaleway: no tool calls there. | Cortecs | Cerebras or Groq (very fast), DeepInfra | – |
| Gemma 4 | **Homelab**, then Scaleway | Cortecs | DeepInfra, OpenRouter | – |
| Claude | – | – | **Anthropic API** (existing credits; native SDK) | – |
| GPT-5.x | – | – | **OpenAI API** (existing key) | – |

**Starting set (decided 2026-10-30).** Cortecs serves every model of the first lineup with one key, and is cheaper than Scaleway for DeepSeek (€0.18 / €0.55 for V4.1 Flash 1017), so it is the only new account to start with:

| Model | Source | Tier | € per M tokens in / out |
|---|---|---|---|
| DeepSeek V4.1 Flash 1017 | Cortecs | `eu` | 0.18 / 0.55 |
| DeepSeek V4 Pro 0813 | Cortecs | `eu` | 1.80 / 3.59 |
| Mistral Large 4 | Cortecs | `eu` | 0.69 / 2.11 |
| Kimi K3 (K3.1 Pro once EU hosts serve it, expected around 6 Nov) | Cortecs | `eu` | 2.69 / 13.46 |
| Gemma 4 (MoE) | Homelab model router (`MODEL_ROUTER_API`) | `local` | – |
| Claude | Anthropic API, existing credits | `trusted` | – |
| GPT-5.2 | OpenAI API, existing key | `trusted` | – |

GLM and other coding-focused models are left out: they are better tested in the separate agent framework.

**Update 2026-11-12 (models for conversation).** The app is mostly used for conversation, roleplay and philosophizing, so models are now judged on those, not on coding benchmarks:
- **Kimi K3 stays.** It is the first open model in every Arena text category we checked (overall, creative writing and multi-turn), and #4 of 32 on EQ-Bench 4.
- **Kimi K3.1 Pro is left out.** Cortecs serves it as `kimi-k3.1-pro` (€1.83 / €9.16), and it ranks #2 on EQ-Bench Creative Writing v3. But it is no better than K3 in Arena's human votes. Against K3 it lost warmth (93 → 58) and imagination (88 → 54) on AA-PersonalityBench, and it writes more headings and lists. It also thinks longer, so its answers cost more than K3's.
- **GLM-5.3 added** (Cortecs, €0.46 / €1.84). It is close to K3 in Arena (open ranks 3 / 2 / 2), #7 on Creative Writing v3 and the best open model on Longform (81.8). AA-PersonalityBench rates it the warmest and most expressive open model. It costs about a fifth of K3 per answer.
- **Mistral Large 4** is weak at conversation (Arena open ranks 41 / 57 / 33) and stays for being served by Mistral in the EU.

The smoke test passed with and without passback.

**Update 2026-11-13 (cache prices).** Input the provider reads from its cache costs less (Cortecs' `cache_read_cost`, € per M tokens): DeepSeek V4.1 Flash 0.005, DeepSeek V4 Pro 0.449, Mistral Large 4 0.071, GLM-5.3 0.138. Kimi K3 shows none there only because one of its hosts (Nebius) has none: each host has its own price and cache (`/v1/models/kimi-k3?extended=true`: Arkane 0.269, Sference 0.404, Tensorix 0.673). Each request goes to one host, so the cache only hits when the next one lands on the same host: in the dev database Kimi K3 answers with tools had 40% of their input cached on average (0 to 69%), DeepSeek V4.1 Flash 71%. Kimi K3 is therefore pinned to Arkane (cache reads 0.269, 90% hits, the fastest), with Tensorix if Arkane fails, through its `extra_body` (`allowed_providers`, `provider_order: "custom"`; request settings need Allow overwrite in the Cortecs console). The cost of an answer is now what Cortecs reports with each response (`usage.cost`), so it is exact whichever host served it. Claude reads its cache at $0.20 (Opus 5.5), $0.10 (Sonnet 5.5) and $0.01 (Haiku 5.5). The catalog keeps these as `cached_input_price_per_mtok` (`docs/model_catalog_api.md`, "Cost of an answer").

**Update 2026-11-14 (reasoning passed back).** DeepSeek V4.1 Flash, DeepSeek V4 Pro and GLM-5.3 now get their reasoning back like Kimi K3 (`reasoning_passback`), and all four get it back in later turns too, also of answers without tools (`docs/model_catalog_api.md`, "Tool calls of earlier answers"). DeepSeek wants it back whenever a request carries tools, Kimi K3 is trained with it ("Preserved Thinking"), and GLM-5.3's chat template keeps it by default (`clear_thinking: false`; Cortecs' hosts read it without that setting), though its model card recommends `clear_thinking=true` for chat (update of 2026-11-24). Measured per host with the prompt tokens of the same history with and without the reasoning; Mistral Large 4 reads it too, but stays without, since nothing says it was trained for it. On existing installations the switch must be set on the Agents page (seeding never changes an existing model). It is not a saving: the reasoning is resent as input in every later request (mostly from the cache, so about a tenth of the input price), and whether a model then reasons less is not measured.

**Update 2026-11-14 (reasoning levels).** All three open models take `reasoning_effort` `low`, `high` and `max` (DeepSeek also `none`, which turns thinking off; Kimi K3 and GLM-5.3 always think). Defaults: DeepSeek `high`, Kimi K3 and GLM-5.3 `max`; Moonshot says a switch of level within a conversation breaks its prompt cache. Measured through Cortecs with one philosophical question (reasoning tokens, seconds, cost of the answer without history): DeepSeek V4.1 Flash none 0 / 4 s, low 0.7–1.9k / 7–11 s, high 1.5–3k / 11–14 s / €0.003, max 7k / 29 s / €0.008; GLM-5.3 low about 10 / 2 s, high 165 / 3 s / €0.004, max 3k / 15 s / €0.02; Kimi K3 (Arkane) low and high alike, 40–400 / 5–10 s / €0.008, max 2.7k / 28 s / €0.04. So at `high` Kimi K3 and GLM-5.3 barely think about a conversational question. Research found: on coding and puzzles `max` is no better than `high` or slightly worse (overthinking, e.g. DeepSeek V4 Flash 38.3% at max against 40.4% at high on GameASG-Bench), while on story writing the higher of two levels scored the same or better in every pair (lechmazur's benchmark; no pair goes beyond xhigh), and thinking on or off moves writing scores by about a point either way (NC Bench). No source compares `max` with `high` for conversation or writing. The owner prefers better answers to faster ones; production runs Kimi K3 and GLM-5.3 at `max` (seen 2026-11-14), the catalog file keeps `high`. A reasoning level per chat was offered and not wanted.

**Update 2026-11-23 (new Claude and OpenAI models).** Claude Fable 5.2 (Anthropic's most capable model, $8 / $40 per M tokens, cache reads $0.20) joins the Claude models. GPT-6.2 Astra ($8 / $40, cached $0.40) is added next to GPT-6 Astra, and GPT-6.2 Sol ($2 / $10, cached $0.10) replaces GPT-5.2. All three at `xhigh`, the second-highest level. Both GPT-6.2 models are marked without tools, like GPT-6 Astra, until the smoke test shows that Chat Completions takes tools together with reasoning (`docs/generalization_refactor.md`, "Model test results").

**Update 2026-11-24 (GLM-5.3 pinned to one host).** In a long conversation GLM-5.3 wrote typos, a leftover heading and a switch into the user's point of view. Unpinned, Cortecs picks a host per request (its default routing is "balanced", by live speed and price): the conversation's ten GLM answers (matched by their reported cost to each host's prices) came from five hosts, Inceptron (fp4), Sference (nvfp4, 4 or 5 answers, not in `eu_native`), Entrim (nvfp4), Arkane and Mistral. Of GLM-5.3's eight Cortecs hosts (`/v1/models/glm-5.3?extended=true`) four are 4-bit (Inceptron fp4; Aki, Sference, Entrim nvfp4), Tensorix states fp8 (the official checkpoint is FP8), Mistral, Arkane and Scaleway state nothing. Artificial Analysis' Endpoint Accuracy Index (BFCL, HLE, AA-LCR against a reference endpoint) gives Scaleway 67% and Z.ai 99%; the other Cortecs hosts aren't measured there. GLM-5.3 is therefore pinned to **Tensorix**, Mistral if it fails (`allowed_providers`, `provider_order: "custom"`; tested 3/3 from the production backend). The worst answer itself came from Mistral, so the host is not the whole cause. Cache: each host keeps its own; the same host hit 99% after 12 and 22 minutes and nothing after 34 (Kimi K3, Arkane) and 50 minutes (GLM-5.3, Mistral).

Open: GLM-5.3's model card says "For chat scenarios, explicitly pass `clear_thinking=true`" (its template then drops the reasoning of answers before the last user message and keeps that of the current answer's tool calls), while `reasoning_passback` sends all earlier reasoning, also of answers another model wrote. Measured with the prompt tokens of the same history with and without ~340 tokens of reasoning: Tensorix honours `chat_template_kwargs: {"clear_thinking": true}` (395 → 59), Arkane accepts and ignores it, Mistral refuses the request (422, `extra_forbidden`). The same model card's sampling is temperature 1.0 with top_p 0.95 (HLE) or 1.0 (others); the app sends neither, so each host uses its default.

**Update 2026-12-09 (GLM-5.4 added).** GLM-5.4 (`glm-5.4`, Z.ai's first model on its Loop Transformer architecture) joins the catalog next to GLM-5.3, through Cortecs at €1.445 / €4.542, cache reads €0.145. Unlike GLM-5.3 it takes images. Cortecs serves it from one host, Mistral (precision not stated; 1M context, 128k output, 96% cache hits), and the catalog pins it there (`allowed_providers: ["mistral"]`), so hosts added later don't spread a conversation over several caches and precisions unnoticed. Measured through Cortecs with the same philosophical question as on 2026-11-14 (reasoning tokens, seconds, cost of the answer without history): `none` 5 / 7 s / €0.0006, `low` 6 / 6 s, `high` 24 / 7 s / €0.0006, `max` 337 / 12 s / €0.002. It thinks at every level, so it is marked `always`, and like GLM-5.3 it barely thinks at `high`; the catalog file keeps `high`, as for the other models. Mistral reads passed-back reasoning, with and without tools (297 more prompt tokens for the same history with its reasoning), so it has `reasoning_passback`. The smoke test passed every check (tools, three-step chains with and without passback, all reasoning levels, temperature, an image). Not yet judged in conversation.

**Update 2026-12-15 (GPT-6.3 Astra added).** GPT-6.3 Astra (`gpt-6.3-astra`, released 2026-12-11) joins the OpenAI models next to GPT-6.2 Astra, at the same prices ($8 / $40, cached $0.40; above 272k input twice the input and 1.5 times the output price), at `xhigh`. It is marked without tools like the other GPT-6 models. Tested on 2026-12-16 with a new key: text and images work, Chat Completions rejects function tools at every reasoning level (tools need the Responses API), and it takes `low` to `xhigh` (`max` is Responses only). Measured with a philosophical question (reasoning tokens, seconds, cost of the answer without history; two tries each): unset 0 / 3 s / $0.004 (so the default is `low` or `medium`), `low` 0 / 4 s, `medium` 0–4 / 4 s, `high` 100–149 / 7–10 s / $0.008–0.010, `xhigh` 201–243 / 9–11 s / $0.012–0.013. So like GLM it thinks little about a conversational question, and the catalog keeps `xhigh`, the highest level Chat Completions accepts. Prompt caching works on its own from the second request; the first writes the prompt to the cache at $10 per M tokens. Not yet judged in conversation.

**Update 2026-12-16 (GPT-6.2 models removed).** GPT-6.2 Astra and GPT-6.2 Sol are no longer needed and left the catalog file untested; GPT-6.3 Astra and GPT-6 Astra stay. Databases seeded before keep them until they are deleted on the Agents page.

**Update 2026-12-16 (GPT-6 models with tools).** GPT-6.3 Astra and GPT-6 Astra now get tools through the Responses API (`backend/llm/openai_responses.py`, the new per-model setting `api: responses`; `docs/model_catalog_api.md`, "Responses API"), since Chat Completions rejects tools together with reasoning on both. On the Responses API they take effort `low` to `max` (the catalog keeps `xhigh`, the second-highest level) and no `temperature`, call tools at every level, take images in tool results, and stream a reasoning summary only now and then (the Thinking step). Their reasoning comes encrypted and goes back to them in later turns too: both models read it (`reasoning.context` defaults to `all_turns`), as OpenAI's current reasoning guide recommends. Prompt caching works with `store: false` (4,810 of 4,813 tokens read from the cache on the second call of a test).

**Update 2026-12-16 (Claude's thinking in later turns).** Claude's thinking blocks now go back in later turns too (preserved thinking, Anthropic's guidance for every Claude model of the catalog), with `drop_block` for blocks whose history changed since; the memory note stays with its message, so a changed memory no longer costs Claude its earlier thinking and most of its cache (`docs/model_catalog_api.md`, "Claude: preserved thinking"). The smoke test's new check `turns` passed on Claude Haiku 5.5, Sonnet 5.5, Opus 5.5 and Fable 5.2 with no block dropped. Claude 5.5 models answered a request to reveal a number picked only in their reasoning with an empty text (likely their reasoning-extraction classifier), so that probe doesn't work for Claude.

Accounts:

- **Cortecs**: turn on Sovereign Cloud and ZDR, and exclude Nebius (`eu`).
- **Homelab model router**: OpenAI-compatible, already running (`local`).
- **Anthropic** and **OpenAI**: direct, with existing credits (`trusted`).
- Later, only if needed: **Scaleway** (direct EU host), **OpenRouter** as the general fallback (with ZDR and `data_collection: deny`, `trusted`, about 5.5% fee on credits), **Moonshot** for models only it serves (`untrusted`).

Not used:

- **Berget:** monthly plan.
- **IONOS:** commercial use only.
- **T-Systems:** €1,000/month minimum.
- **Nebius without ZDR, and Together on default settings:** both keep prompts.
- **DeepSeek's own API.**
- **Llama 4:** its license reportedly excludes EU users.

## The model catalog

This is the 2024 idea brought back. In March 2024 (`307b612`) the frontend-only app imported a JSON file with `settings` (`name`, `apiKey`, `model`, `temperature`, `top_p`, penalties), `agents` (`role` + `prompt`, i.e. personas) and an optional `conversation`. The catalog keeps that split and stores it in PostgreSQL.

### Tables (sketch; match `schema.sql` conventions when implementing)

```sql
-- One row per API account
CREATE TABLE llm_providers (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,                     -- "Scaleway", "OpenRouter (ZDR)"
    kind TEXT NOT NULL,                     -- 'openai_compatible' | 'anthropic'
    base_url TEXT,                          -- https://api.scaleway.ai/v1
    api_key_env TEXT,                       -- name of an env var holding the key
    privacy_tier TEXT NOT NULL,             -- 'local' | 'eu' | 'trusted' | 'untrusted'
    notes TEXT,                             -- jurisdiction, retention, account settings
    default_headers JSONB,                  -- e.g. OpenRouter's HTTP-Referer
    enabled BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- One row per model offered in the picker
CREATE TABLE llm_models (
    id SERIAL PRIMARY KEY,
    provider_id INTEGER NOT NULL REFERENCES llm_providers(id),
    display_name TEXT NOT NULL,             -- "GLM-5.3 (Scaleway)"
    model_id TEXT NOT NULL,                 -- API id: "glm-5.3"
    -- capabilities
    supports_tools BOOLEAN DEFAULT TRUE,
    supports_vision BOOLEAN DEFAULT FALSE,
    reasoning TEXT DEFAULT 'none',          -- 'none' | 'optional' | 'always'
    reasoning_passback BOOLEAN DEFAULT FALSE, -- send reasoning_content back in tool loops (Kimi, Qwen preserve_thinking)
    context_window INTEGER,
    max_output_tokens INTEGER,
    -- default request settings (what the 2024 "settings" held)
    temperature REAL,
    top_p REAL,
    reasoning_effort TEXT,                  -- passed as the provider expects; NULL = provider default
    extra_body JSONB,                       -- provider-specific, e.g. {"provider": {"zdr": true, "only": ["..."]}}
    -- bookkeeping
    privacy_tier TEXT,                      -- NULL = inherit from the provider
    input_price_per_mtok NUMERIC,           -- optional, for cost display
    output_price_per_mtok NUMERIC,
    available_to_guests BOOLEAN DEFAULT FALSE,
    enabled BOOLEAN DEFAULT TRUE,
    sort_order INTEGER DEFAULT 0
);

-- The 2024 "agents": a named system prompt with fill-in variables
CREATE TABLE personas (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,                     -- "Pirate"
    description TEXT,
    system_prompt TEXT NOT NULL,            -- "Answer like a {{style}}. Today is {{date}}."
    variables JSONB,                        -- [{"name": "style", "label": "Style", "default": "pirate"}]
    tools JSONB,                            -- tool groups the persona may use; NULL = all enabled
    available_to_guests BOOLEAN DEFAULT FALSE
);
```

Persona variables are filled in when a persona is picked for a conversation; the values are stored with the conversation. Built-in variables need no input: `{{date}}`, `{{user_name}}` and `{{language}}` (the UI language). The rendered persona prompt is put in front of the general system prompt, so the file access and graph instructions stay.

Plus:

- `conversations.model_id` and `conversations.persona_id`: the current selection, which can be switched mid-conversation.
- On each assistant message, the model that wrote it (`model_id` and a copy of the display name) and its token usage, so answers can be compared and their cost shown.

### Behavior

- **API keys:**
  - A provider names an environment variable (`api_key_env: SCALEWAY_API_KEY`), so keys live in `.env` or Kubernetes secrets.
  - *Revised on 2026-10-30:* the first version also let admins enter keys in the UI, Fernet-encrypted with a `CATALOG_SECRET_KEY`. That was dropped: with a single owner in a homelab, environment variables are enough, and there is no server secret to keep. Keys are never stored or shown; the UI only sees whether the variable is set.
- **Catalog file:**
  - `app_init` seeds the catalog from a JSON file (`MODEL_CATALOG_FILE`, default `catalog/models.json`) that has `providers`, `models` and `personas`, with keys referenced by env var.
  - *Revised on 2026-10-30:* providers are defined only by that file (read-only in the UI); models and personas are created from it once and then edited in the UI, and seeding never overwrites them. Personas ("agents" in the UI) select tool groups instead of a default model.
  - The same format is used for import and export in the settings page, like the 2024 JSON config. Exports never contain keys.
  - A fresh homelab deployment comes up already configured.
- **"Fetch models":** a button per provider calls `GET /v1/models` and offers the IDs as a pick list. EU catalogs change weekly, so model IDs are never typed from memory.
- **Fallback when the catalog is empty:** the backend creates one model from the current `OPENAI_*` / `ANTHROPIC_*` environment variables, so existing setups keep working.
- **Who manages it:** only admins can add models and personas (providers and keys come from the server's configuration). There are no roles today, so start with an `ADMIN_EMAILS` environment variable. Guests only see models marked `available_to_guests`, to protect paid credits.

### Model picker

- **Placement:** a dropdown in the chat view. Models are grouped by provider and show the privacy badge plus small capability icons (tools, vision, thinking).
- **Selection:** it is stored per conversation. New conversations use the user's default model, saved in user settings.
- **Persona:** an optional persona dropdown next to it, which supplies the system prompt.
- **Each assistant message shows which model wrote it** (and optionally its tokens and cost), so models can be compared in one conversation.

## Runtime: replace LangChain with a thin layer of our own

**Findings, checked on 2026-10-30:**

- The installed `langchain-openai` is 1.1.6 and the newest is 1.7.3. Both state in the source that `ChatOpenAI` follows OpenAI's own API only, and that `reasoning_content` and `reasoning_details` are "**not** extracted or preserved". They point to provider packages instead.
- The provider package `ChatDeepSeek` (langchain-deepseek 1.1.1) *reads* `reasoning_content` from responses and streams. It does *not* send it back on assistant messages, which is what Kimi K3/K3.1 (and Qwen with `preserve_thinking`) require during tool loops.
- So no LangChain version handles this for generic OpenAI-compatible providers. Each new model family would need its own workaround.
- The official `openai` Python SDK (`AsyncOpenAI`) keeps unknown fields: `reasoning_content` arrives in `message.model_extra` and in stream-chunk deltas, and extra keys on outgoing messages are sent as-is. Every provider in the matrix except Anthropic speaks this API.
- LangChain usage in the backend is small: 8 files.
  - The agent loop: LangGraph `StateGraph` + `ToolNode`.
  - The `@tool` decorator on three tool modules.
  - Message classes in the history builder.
  - `get_llm()` for the title generator and the TTS preprocessor.
  - `langchain-community`, which the web search tool uses, is being sunset.

**Decision (proposed): drop LangChain and LangGraph** in favor of a small `backend/llm/` package.

- `client.py`: builds an `AsyncOpenAI` client (or an Anthropic client) from a catalog row, applying `base_url`, the key, headers, `reasoning_effort` and `extra_body`.
- `agent_loop.py`, about 150 lines: stream a completion, collect text, reasoning and tool-call deltas, run the requested tools, then append the assistant message with `reasoning_content` when `reasoning_passback` is set (and Anthropic thinking blocks for Claude). Repeat until there are no tool calls or a step limit is reached.
  - It emits the same SSE events as today (`message_start`, `step`, `token`, `done`, `error`), so the frontend doesn't change.
  - The model's thinking becomes visible as `step` events.
- `tools.py`: a small registry of plain async functions with explicit JSON schemas. It covers the file, graph and web search tools; web search calls the Tavily API directly.
- Usage tokens from each response are stored per message.

The cheaper alternative is a roughly 50-line `BaseChatOpenAI` subclass that copies `reasoning_content` in and out. It would keep LangChain but keep fighting its OpenAI-only design with every new model.

## Smoke tests per provider and model

A small backend command, e.g. `python -m backend.llm.smoke_test --model <catalog id>`, should check these. Results can be stored as notes on the model row.

1. Streaming with tools bound: are tool calls assembled correctly from the chunks?
2. A three-step tool chain with and without passing reasoning back (decides `reasoning_passback`).
3. Where the thinking text arrives: a `reasoning_content` field, a `reasoning` field, or `<think>` tags.
4. Which `reasoning_effort` values are accepted, and whether `temperature` is accepted on thinking models.
5. Image input through `image_url`, for models marked vision.

## Before deploying to the homelab

- **Authentication:** login is a mock login by email with no password, so anyone who can reach the app can log in as any user. With API keys and paid models in the catalog, the deployment needs real authentication: the homelab's Keycloak (OIDC), as decided. Until then the app has to sit behind an authenticating proxy or VPN, with the `ADMIN_EMAILS` admin check.
- **Voice settings:** `WHISPER_BASE_URL` and `TTS_BASE_URL` currently default to `OPENAI_BASE_URL`. With a catalog, voice should get its own setting (or a catalog entry), so switching chat models doesn't redirect speech.
- **Vision helper:** `VISION_MODEL` should become a catalog reference, for example Qwen3.8-27B on Scaleway, because GLM-5.3 is text-only.

## Order of work

1. Replace LangChain with `backend/llm/` and keep the SSE protocol; the environment-variable model still works. Test against the current OpenAI setup.
2. Catalog tables, admin API, encrypted keys, catalog file seeding, the `/v1/models` fetch, and the smoke test command.
3. Frontend: catalog management in settings (providers, models, personas, JSON import and export), the model picker with privacy badges, and showing per-message model, tokens and cost.
4. Open the accounts (Scaleway, Cortecs, OpenRouter with ZDR, Moonshot for K3.1 Pro), add the models and run the smoke tests.
5. Authentication and admin hardening, then the homelab deployment, then merge into `main`.

## Decisions (2026-10-30)

1. **Drop LangChain and LangGraph completely**, and build the `backend/llm/` layer described above.
2. **Personas ship in the first version**: name, system prompt with fill-in variables, optional default model.
3. **Guests:** an `available_to_guests` flag on models (and personas) decides what guests can use. No other guest rules for now.
4. **Authentication:** long term, use **Keycloak** (OIDC). The homelab already runs a Keycloak instance the user can log in with, and Keycloak roles would also decide who is admin. How much user management the app has today, and how to integrate Keycloak, will be discussed separately.
   - What exists today: a `users` table with `id`, `email`, `name` and `created_at`, plus sessions, guest usage, the mock login (`/api/auth/mock-login`, email only), the guest login, refresh, logout and `/me`.
   - Until Keycloak is in, catalog management is limited to the emails in `ADMIN_EMAILS`.
