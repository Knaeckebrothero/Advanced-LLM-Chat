-- PostgreSQL Schema Definition
-- This file contains the DDL for creating all database tables, indexes, and triggers.

-- name: create_users_table
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT,
    is_guest BOOLEAN DEFAULT FALSE,  -- created per guest login, deleted once its sessions have expired
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    oidc_sub TEXT UNIQUE  -- the OIDC provider's subject id (AUTH_MODE=oidc)
);

-- name: create_conversations_table
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    "userId" INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    participants TEXT,
    "createdAt" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    "lastMessageAt" TIMESTAMP,   -- when the newest message was stored (the sidebar's order), NULL = none yet
    version INTEGER DEFAULT 1,
    "lastModified" BIGINT,
    -- Model catalog selection (NULL = the user's default model, no persona)
    model_id INTEGER,            -- llm_models.id (no FK: models can be deleted, conversations stay)
    persona_id INTEGER,          -- personas.id
    persona_values JSONB,        -- values for the persona's variables: {"style": "pirate"}
    -- Memory review (backend/services/memory_review.py)
    memory_reviewed_until BIGINT,        -- the newest message id the review has read, NULL = none yet
    memory_review_failed_at TIMESTAMP,   -- the last review that failed (retried an hour later), NULL after a success
    hidden BOOLEAN NOT NULL DEFAULT FALSE, -- hidden, hidden in family mode
    hidden_by TEXT,                        -- who set hidden: 'user' (agents leave it alone) or 'agent', NULL = nobody
    system_prompt TEXT,                    -- the conversation's own system prompt (manual editing), NULL = built from its agent, '' = none
    -- Side chats (docs/side_chats.md): the conversation it was forked from, and the message (a position, no FK)
    parent_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
    fork_message_id BIGINT,
    side_chat BOOLEAN NOT NULL DEFAULT FALSE, -- a side chat, until it is made a conversation of its own
    -- The chat with the builder of a conversation's story (docs/stories.md): the conversation the story is from
    story_of TEXT REFERENCES conversations(id) ON DELETE CASCADE
);

-- name: create_messages_table
CREATE TABLE IF NOT EXISTS messages (
    id BIGINT PRIMARY KEY,
    -- NULL for a message that isn't shown (parked_in below), so that nothing that reads a conversation finds it
    "conversationId" TEXT REFERENCES conversations(id) ON DELETE CASCADE,
    "roleName" TEXT NOT NULL,
    content TEXT NOT NULL,
    time BIGINT NOT NULL,
    type TEXT DEFAULT 'text',
    version INTEGER DEFAULT 1,
    "lastModified" BIGINT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    rating INTEGER,
    -- Agent message columns (JSONB strategy)
    -- Note: Agent response text is stored in 'content' column (unified with text messages)
    agent_status TEXT,           -- thinking, responding, complete, error
    agent_steps JSONB,           -- Array of reasoning steps
    agent_error TEXT,            -- Error message if status is 'error'
    -- Which model wrote the message, and what it cost: an answer, or a message of the user that Generate wrote
    -- in their place (docs/generate.md). NULL in all three for one the user wrote
    model_id INTEGER,            -- llm_models.id at the time (NULL for the environment model)
    model_name TEXT,             -- copy of the display name, kept if the model is deleted
    usage JSONB,                 -- {"inputTokens", "outputTokens", "reasoningTokens", "cachedInputTokens", "cost", "currency"}
    instruction TEXT,            -- what the user asked for when they had it written (docs/generate.md), NULL without
    -- The memory the message belongs to, set when it is stored (docs/past_chats.md): NULL none, 0 the shared
    -- knowledge base, else the personas.id of an agent with its own (no FK)
    memory_vault INTEGER,
    -- A message with other versions (message_alternatives): the place of the one shown, NULL = it has none
    alternative_position INTEGER,
    -- The branch of the version shown (docs/answer_versions.md): versions of the same branch share the messages
    -- after them, those of another have their own. NULL = 0, the first
    alternative_branch INTEGER,
    -- A message that follows a version that isn't shown now: its conversation, and the message and branch it
    -- follows. parked_reviewed: the memory review had read it
    parked_in TEXT REFERENCES conversations(id) ON DELETE CASCADE,
    parked_message_id BIGINT REFERENCES messages(id) ON DELETE CASCADE,
    parked_branch INTEGER,
    parked_reviewed BOOLEAN
);

-- name: create_message_tool_records_table
-- The tool record of an answer: the model's tool calls and their results as the model got them,
-- which later answers get back as part of the history (backend/llm/tool_record.py). Only answers
-- that called tools have one. Kept apart from messages, so it never travels with a message list.
CREATE TABLE IF NOT EXISTS message_tool_records (
    message_id BIGINT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    record JSONB NOT NULL        -- messages in the OpenAI format
);
CREATE INDEX IF NOT EXISTS idx_message_tool_records_conversation ON message_tool_records(conversation_id);

-- name: create_message_alternatives_table
-- The versions of a message that are not shown (docs/answer_versions.md). Regenerate and an edit keep the
-- version they replace here, and switching swaps a version with the messages row, which always holds the one
-- shown. A version keeps the columns it had as the message, and its tool record while it is not shown.
CREATE TABLE IF NOT EXISTS message_alternatives (
    message_id BIGINT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,   -- its place among the message's versions, from 1 (the oldest)
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    type TEXT NOT NULL DEFAULT 'agent',
    content TEXT NOT NULL,
    time BIGINT NOT NULL,        -- when it was written (unix seconds)
    rating INTEGER,
    agent_status TEXT,
    agent_steps JSONB,
    agent_error TEXT,
    model_id INTEGER,
    model_name TEXT,
    usage JSONB,
    instruction TEXT,
    tool_record JSONB,           -- its tool calls and results (as in message_tool_records), NULL = none
    branch INTEGER,              -- as messages.alternative_branch
    PRIMARY KEY (message_id, position)
);
CREATE INDEX IF NOT EXISTS idx_message_alternatives_conversation ON message_alternatives(conversation_id);

-- name: create_conversation_summaries_table
-- The summary the model gets instead of a conversation's oldest messages, when they no longer
-- fit its context window (backend/services/conversation_summary.py). Deleted when a message it
-- covers is edited, deleted or inserted.
CREATE TABLE IF NOT EXISTS conversation_summaries (
    conversation_id TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    covers_until BIGINT NOT NULL,    -- id of the newest message it covers (it covers every message up to it)
    message_count INTEGER NOT NULL,  -- how many messages it covers
    content TEXT NOT NULL,           -- the summary (Markdown)
    model_name TEXT,                 -- the model that wrote it
    created_at BIGINT NOT NULL       -- unix seconds
);

-- name: create_conversation_memory_snapshots_table
-- The agent's memory as a conversation's system prompt shows it (backend/services/memory_snapshot.py):
-- taken at its first answer and again after a pause, kept while the conversation goes on, so that every
-- request starts like the one before and the provider's prompt cache keeps working. What changed since
-- goes to the model as a note in the newest user message.
CREATE TABLE IF NOT EXISTS conversation_memory_snapshots (
    conversation_id TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    vault INTEGER NOT NULL,          -- the knowledge base of the memory (0: the user's shared one, else the persona's id)
    family_mode BOOLEAN NOT NULL,    -- taken for a device in family mode, without the hidden lines
    content TEXT NOT NULL,           -- the memory as the prompt shows it ('' = empty)
    day DATE NOT NULL,               -- the day the prompt calls today
    taken_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- name: create_message_memory_notes_table
-- The memory notes the model got with a user message (backend/services/memory_snapshot.py): what changed in
-- the memory since it was told last. A note stays with its message, which goes back with it in every later
-- request, so the history stays as the model saw it (prompt caches, preserved thinking of Claude).
CREATE TABLE IF NOT EXISTS message_memory_notes (
    message_id BIGINT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    note TEXT NOT NULL,              -- as the model got it, at the start of the message
    memory TEXT NOT NULL,            -- the memory as the model knows it from then on
    day DATE NOT NULL                -- the day the note calls today
);
CREATE INDEX IF NOT EXISTS idx_message_memory_notes_conversation ON message_memory_notes(conversation_id);

-- name: create_sessions_table
CREATE TABLE IF NOT EXISTS sessions (
    session_key TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    email TEXT NOT NULL,
    is_guest BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    last_activity TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    csrf_token TEXT,
    auth_method TEXT,  -- guest, mock or oidc (NULL: sessions from before, guest or mock)
    is_admin BOOLEAN DEFAULT FALSE,  -- granted at login (OIDC_ADMIN_ROLE)
    id_token TEXT  -- the OIDC ID token, for logging out at the provider
);

-- name: create_guest_usage_table
CREATE TABLE IF NOT EXISTS guest_usage (
    ip_address TEXT PRIMARY KEY,
    request_count INTEGER NOT NULL,
    last_request_at TIMESTAMP NOT NULL
);

-- name: create_user_settings_table
CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    theme TEXT NOT NULL,
    language TEXT NOT NULL,
    default_model_id INTEGER,    -- llm_models.id for new conversations
    background TEXT DEFAULT 'none',          -- chat background: 'none' | 'aurora' | 'ridges' | 'custom' (image kept in the browser)
    background_dim INTEGER DEFAULT 25,       -- 0-80, % of the theme background color over the image
    background_blur INTEGER DEFAULT 0,       -- 0-20 px
    editing_mode TEXT DEFAULT 'guided',      -- 'guided' (an edited message is answered again) | 'manual' (edit and insert any message)
    memory_model_id INTEGER,                 -- llm_models.id that reviews conversations for the memory, NULL = the chat's model
    auto_hide_prompt TEXT,                   -- what agents hide on their own, in the user's words, NULL = the server's
    default_persona_id INTEGER,              -- personas.id new conversations start with, NULL = none
    speech_prompt_single TEXT,               -- rewrites a message read with one voice, NULL = the default (docs/read_aloud.md)
    speech_prompt_roleplay TEXT,             -- the same for roleplay, NULL = the default
    speech_model_id INTEGER,                 -- llm_models.id that rewrites, NULL = the auxiliary model
    speech_chat_model BOOLEAN,               -- the chat's own model rewrites first, with the whole chat, NULL = no
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_file_description_cache_table
-- Caches vision-generated descriptions to avoid repeated API calls
CREATE TABLE IF NOT EXISTS file_description_cache (
    cache_key VARCHAR(64) PRIMARY KEY,
    file_id TEXT NOT NULL,
    query TEXT,
    description TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_uploaded_files_table
-- The stored files (docs/files.md): what users upload and what tools create (e.g. the images of an MCP
-- server). A file has an owner, who reads it through the files API, and belongs to one conversation,
-- whose agent reads it through the file tools
CREATE TABLE IF NOT EXISTS uploaded_files (
    file_id TEXT PRIMARY KEY,                -- file_<ms>_<hex>, the stored filename without extension
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,  -- NULL: in no conversation (yet)
    message_id BIGINT,                       -- the message it came with: the user's, or the answer a tool made it in
    name TEXT,                               -- "report.pdf" (a name a tool gives is unique in the conversation)
    mime_type TEXT,
    size_bytes BIGINT,
    width INTEGER,                           -- images: pixels
    height INTEGER,
    source TEXT NOT NULL DEFAULT 'upload',   -- 'upload' | 'tool'
    origin TEXT,                             -- a file of a tool: the title of the tool, "Civitai: Run step"
    details TEXT                             -- a file of a tool: the arguments of the call (JSON, cut), e.g. the prompt
);

-- name: create_llm_providers_table
-- One row per API account, seeded from MODEL_CATALOG_FILE. See docs/model_catalog_api.md
CREATE TABLE IF NOT EXISTS llm_providers (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,               -- "Cortecs", "Homelab"
    kind TEXT NOT NULL,                      -- 'openai_compatible' | 'anthropic'
    base_url TEXT,                           -- NULL = the SDK default
    api_key_env TEXT,                        -- name of the environment variable holding the key
    privacy_tier TEXT NOT NULL,              -- 'local' | 'eu' | 'trusted' | 'untrusted'
    currency TEXT NOT NULL DEFAULT 'USD',    -- currency of the model prices: 'USD' | 'EUR'
    reported_cost_unit NUMERIC,              -- one unit of a response's usage.cost in that currency, NULL = not used
    default_headers JSONB,                   -- extra HTTP headers, e.g. OpenRouter's HTTP-Referer
    notes TEXT,                              -- jurisdiction, retention, account settings
    enabled BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_llm_models_table
-- One row per model offered in the picker
CREATE TABLE IF NOT EXISTS llm_models (
    id SERIAL PRIMARY KEY,
    provider_id INTEGER NOT NULL REFERENCES llm_providers(id) ON DELETE CASCADE,
    display_name TEXT NOT NULL,              -- "Kimi K3 (Cortecs)"
    model_id TEXT NOT NULL,                  -- API model name: "kimi-k3"
    description TEXT,
    api TEXT DEFAULT 'chat_completions',     -- 'chat_completions' | 'responses' (OpenAI-compatible providers)
    supports_tools BOOLEAN DEFAULT TRUE,
    supports_vision BOOLEAN DEFAULT FALSE,
    reasoning TEXT DEFAULT 'none',           -- 'none' | 'optional' | 'always'
    reasoning_passback BOOLEAN DEFAULT FALSE, -- send reasoning_content back in tool loops
    max_images INTEGER,                      -- images per request its provider takes, NULL = no limit
    scale_uploads BOOLEAN DEFAULT TRUE,      -- the user's images go to it scaled to 1568 px
    supports_audio BOOLEAN,                  -- it understands recordings, NULL = nobody has said (no default, so the catalog file can)
    context_window INTEGER,
    max_output_tokens INTEGER,
    temperature REAL,                        -- NULL = provider default
    top_p REAL,
    reasoning_effort TEXT,
    extra_body JSONB,                        -- merged into the request body as-is
    privacy_tier TEXT,                       -- NULL = inherit from the provider
    input_price_per_mtok NUMERIC,            -- in the provider's currency
    output_price_per_mtok NUMERIC,
    cached_input_price_per_mtok NUMERIC,     -- input read from the provider's cache, NULL = the input price
    is_auxiliary BOOLEAN DEFAULT FALSE,      -- used for background tasks (titles, speech preprocessing)
    available_to_guests BOOLEAN DEFAULT FALSE,
    enabled BOOLEAN DEFAULT TRUE,
    sort_order INTEGER DEFAULT 0,
    notes TEXT,                              -- smoke test results etc.
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (provider_id, display_name)
);

-- name: create_personas_table
-- A named system prompt with fill-in variables ({{name}}) and a tool selection ("agents" in the UI)
CREATE TABLE IF NOT EXISTS personas (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,               -- "Pirate"
    description TEXT,
    system_prompt TEXT NOT NULL,             -- "Answer like a {{style}}. Today is {{date}}."
    variables JSONB,                         -- [{"name": "style", "label": "Style", "default": "pirate"}]
    tools JSONB,                             -- tool groups, e.g. ["files", "web_search"], NULL = every enabled tool
    available_to_guests BOOLEAN DEFAULT FALSE,
    enabled BOOLEAN DEFAULT TRUE,
    sort_order INTEGER DEFAULT 0,
    own_memory BOOLEAN DEFAULT FALSE,        -- its own knowledge base and memory per user instead of the user's shared one
    auto_memory BOOLEAN NOT NULL DEFAULT TRUE, -- saves on its own: the save rules, the memory review, the nightly consolidation
    mcp_servers JSONB,                       -- slugs of the admin MCP servers it uses (docs/mcp.md), NULL = none
    skills JSONB,                            -- names of its skills (docs/skills.md), NULL = none
    hidden BOOLEAN NOT NULL DEFAULT FALSE,     -- hidden with its chats and its own knowledge base in family mode
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- who created it in the app, NULL = seeded or from before
    public BOOLEAN NOT NULL DEFAULT FALSE,     -- every user's, else only its creator's (one without a creator is everybody's)
    avatar TEXT,                             -- its image: a data URL of a WebP, at most 256 pixels on its longer edge
    speech JSONB,                            -- how its answers are read aloud (docs/read_aloud.md), NULL = one voice, the server's
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_kb_notes_table
-- A user's knowledge base: Markdown notes the agent reads and writes with the kb_* tools, across all
-- of the user's conversations (backend/services/knowledge_base.py, docs/knowledge_base.md). The note
-- "memory" of a knowledge base is the agent's memory, which is part of every answer.
CREATE TABLE IF NOT EXISTS kb_notes (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    vault INTEGER NOT NULL DEFAULT 0,        -- 0: the user's shared knowledge base, else the personas.id of an agent with its own (no FK)
    slug TEXT NOT NULL,                      -- stable id made from the first title, unique per knowledge base: "project-apollo"
    title TEXT NOT NULL,
    description TEXT,                        -- one sentence, shown in lists and search results
    tags TEXT[] NOT NULL DEFAULT '{}',       -- lowercase
    content TEXT NOT NULL,                   -- Markdown, links to other notes as [[slug]]
    status TEXT NOT NULL DEFAULT 'active',   -- 'active' | 'archived' (kb_archive, an update restores it)
    hidden BOOLEAN NOT NULL DEFAULT FALSE,     -- hidden, hidden in family mode
    hidden_by TEXT,                            -- who set hidden: 'user' (agents leave it alone) or 'agent', NULL = nobody
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, vault, slug)
);

-- name: kb_notes_unique_per_vault
-- Knowledge bases from before agents could have their own one: add the vault, make slugs unique per vault
ALTER TABLE kb_notes ADD COLUMN IF NOT EXISTS vault INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS kb_notes_user_id_vault_slug_key ON kb_notes(user_id, vault, slug);
ALTER TABLE kb_notes DROP CONSTRAINT IF EXISTS kb_notes_user_id_slug_key;

-- name: add_memory_columns
-- Databases from before the memory get its columns (the CREATE TABLEs above have them), also without
-- app_init --prod, as the conversations trigger below uses them
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS memory_reviewed_until BIGINT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS memory_review_failed_at TIMESTAMP;
ALTER TABLE personas ADD COLUMN IF NOT EXISTS own_memory BOOLEAN DEFAULT FALSE;
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS memory_model_id INTEGER;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS memory_vault INTEGER;

-- name: add_hidden_columns
-- Databases from before family mode (, the CREATE TABLEs above have the columns)
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS hidden BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE personas ADD COLUMN IF NOT EXISTS hidden BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE kb_notes ADD COLUMN IF NOT EXISTS hidden BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS hidden_by TEXT;
ALTER TABLE kb_notes ADD COLUMN IF NOT EXISTS hidden_by TEXT;
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS auto_hide_prompt TEXT;

-- name: add_message_alternatives
-- Databases from before answers kept their versions (the CREATE TABLE above has the column)
ALTER TABLE messages ADD COLUMN IF NOT EXISTS alternative_position INTEGER;

-- name: add_message_branches
-- Databases from before versions had messages of their own (the CREATE TABLEs above have the columns)
ALTER TABLE messages ALTER COLUMN "conversationId" DROP NOT NULL;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS alternative_branch INTEGER;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS parked_in TEXT REFERENCES conversations(id) ON DELETE CASCADE;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS parked_message_id BIGINT REFERENCES messages(id) ON DELETE CASCADE;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS parked_branch INTEGER;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS parked_reviewed BOOLEAN;
ALTER TABLE message_alternatives ADD COLUMN IF NOT EXISTS branch INTEGER;

-- name: add_message_instruction
-- Databases from before a message could be written with an instruction (the CREATE TABLEs above have it, docs/generate.md)
ALTER TABLE messages ADD COLUMN IF NOT EXISTS instruction TEXT;
ALTER TABLE message_alternatives ADD COLUMN IF NOT EXISTS instruction TEXT;

-- name: add_conversation_system_prompt
-- The conversation's own system prompt, set in manual editing (docs/model_catalog_api.md)
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS system_prompt TEXT;

-- name: add_side_chat_columns
-- Databases from before side chats (the CREATE TABLE above has the columns, docs/side_chats.md)
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS parent_id TEXT REFERENCES conversations(id) ON DELETE SET NULL;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS fork_message_id BIGINT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS side_chat BOOLEAN NOT NULL DEFAULT FALSE;

-- name: add_model_api_column
-- Databases from before models could use the Responses API (the CREATE TABLE above has it, backend/llm/openai_responses.py)
ALTER TABLE llm_models ADD COLUMN IF NOT EXISTS api TEXT DEFAULT 'chat_completions';

-- name: add_model_image_columns
-- Databases from before images stayed in the history (the CREATE TABLE above has them, backend/llm/images.py)
ALTER TABLE llm_models ADD COLUMN IF NOT EXISTS max_images INTEGER;
ALTER TABLE llm_models ADD COLUMN IF NOT EXISTS scale_uploads BOOLEAN DEFAULT TRUE;
ALTER TABLE llm_models ADD COLUMN IF NOT EXISTS supports_audio BOOLEAN;

-- name: add_mcp_columns
-- Databases from before MCP servers (the CREATE TABLE above has it)
ALTER TABLE personas ADD COLUMN IF NOT EXISTS mcp_servers JSONB;

-- name: add_skill_columns
-- Databases from before skills (the CREATE TABLE above has it)
ALTER TABLE personas ADD COLUMN IF NOT EXISTS skills JSONB;

-- name: add_file_columns
-- Databases from before files belonged to a conversation (the CREATE TABLE above has the columns). The run
-- that adds conversation_id links the existing uploads to their conversations (backfill_file_conversations)
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS message_id BIGINT;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS name TEXT;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS mime_type TEXT;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS size_bytes BIGINT;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS width INTEGER;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS height INTEGER;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'upload';
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS origin TEXT;
ALTER TABLE uploaded_files ADD COLUMN IF NOT EXISTS details TEXT;

-- name: add_creator_columns
-- Databases from before agents had a creator and users a default agent (the CREATE TABLEs above have them). The
-- run that adds created_by also turns the sort orders around, as higher numbers come first since then
ALTER TABLE personas ADD COLUMN IF NOT EXISTS created_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS default_persona_id INTEGER;

-- name: add_persona_public
-- Databases from before agents were only their creator's until made public (the CREATE TABLE above has it). The
-- run that adds it makes the existing agents public, except hidden ones with a creator (backfill_persona_public())
ALTER TABLE personas ADD COLUMN IF NOT EXISTS public BOOLEAN NOT NULL DEFAULT FALSE;

-- name: add_persona_avatar
-- Databases from before agents had an image (the CREATE TABLE above has it)
ALTER TABLE personas ADD COLUMN IF NOT EXISTS avatar TEXT;

-- name: add_persona_auto_memory
-- Databases from before an agent could save only when told (the CREATE TABLE above has it, docs/knowledge_base.md)
ALTER TABLE personas ADD COLUMN IF NOT EXISTS auto_memory BOOLEAN NOT NULL DEFAULT TRUE;

-- name: add_speech_columns
-- Databases from before agents had voices (the CREATE TABLEs above have them, docs/read_aloud.md)
ALTER TABLE personas ADD COLUMN IF NOT EXISTS speech JSONB;
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS speech_prompt_single TEXT;
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS speech_prompt_roleplay TEXT;
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS speech_model_id INTEGER;
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS speech_chat_model BOOLEAN;

-- name: create_message_speech_table
-- The speech of messages (docs/read_aloud.md), made by a task of its own. The audio is a file in FILES_DIR
CREATE TABLE IF NOT EXISTS message_speech (
    message_id BIGINT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    status TEXT NOT NULL,        -- 'rewriting' | 'speaking' | 'ready' | 'failed'
    script JSONB,                -- the rewritten text as lines, kept so another try only makes the audio
    provider TEXT,               -- 'elevenlabs' | 'openai' | 'local'
    duration REAL,               -- seconds
    error TEXT,                  -- why it failed, a code the app translates
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_message_speech_conversation ON message_speech(conversation_id);

-- name: create_stories_tables
-- A conversation retold as an audio play (docs/stories.md): one story per conversation, made by a task of its own
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS story_of TEXT REFERENCES conversations(id) ON DELETE CASCADE;
CREATE UNIQUE INDEX IF NOT EXISTS idx_conversations_story_of ON conversations(story_of) WHERE story_of IS NOT NULL;
CREATE TABLE IF NOT EXISTS stories (
    conversation_id TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    style TEXT NOT NULL DEFAULT 'free',  -- 'free' (retold) | 'close' (spoken words stay)
    model_id INTEGER,                    -- llm_models.id that writes it, NULL = the conversation's model
    player TEXT,                         -- the name of the user's character, NULL = not known
    notes TEXT,                          -- what every scene's writer has to know, NULL = not written yet
    cut_until BIGINT,                    -- the newest message that was there when the chat was cut, NULL = not cut yet
    extend BOOLEAN NOT NULL DEFAULT FALSE,     -- the messages since cut_until are to be added
    voices_too BOOLEAN NOT NULL DEFAULT FALSE, -- the voices follow without a look at the text
    running BOOLEAN NOT NULL DEFAULT FALSE,    -- it is being made (without a task: the server was restarted)
    error TEXT,                          -- why it stopped, a code the app translates
    error_detail TEXT,
    agent_spent INTEGER,                 -- credits the builder spent since the user last said yes to a proposal, NULL = none
    proposal JSONB,                      -- voices the builder wants made and may not without a yes, or what the user said to that
    known JSONB,                         -- the story as the builder knows it since its last answer, to tell it what changed (told.py)
    speech JSONB,                        -- its own voices, as personas.speech (backend/services/story/cast.py), NULL = the agent's
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE stories ADD COLUMN IF NOT EXISTS agent_spent INTEGER;
ALTER TABLE stories ADD COLUMN IF NOT EXISTS proposal JSONB;
ALTER TABLE stories ADD COLUMN IF NOT EXISTS known JSONB;
ALTER TABLE stories ADD COLUMN IF NOT EXISTS speech JSONB;
CREATE TABLE IF NOT EXISTS story_scenes (
    id SERIAL PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES stories(conversation_id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    place TEXT NOT NULL DEFAULT '',      -- where and when it plays
    happens TEXT NOT NULL DEFAULT '',    -- in a sentence
    -- The part of the chat it tells: from a paragraph of a message to another one, both with it (no FKs: messages can go)
    first_message BIGINT NOT NULL,
    first_paragraph INTEGER NOT NULL,
    last_message BIGINT NOT NULL,
    last_paragraph INTEGER NOT NULL,
    script TEXT,                         -- the lines, NULL = not written yet
    earlier JSONB,                       -- the script and parts before the last rewrite, to go back to
    source_hash TEXT,                    -- of the chat's text when it was written, to see that the chat was changed
    todo BOOLEAN NOT NULL DEFAULT TRUE,  -- to be written, or written anew
    instruction TEXT,                    -- what to change when it is written anew
    error TEXT,                          -- why it wasn't written, a code the app translates
    error_detail TEXT,                   -- e.g. what the model said instead
    voice BOOLEAN NOT NULL DEFAULT FALSE,-- its voices are to be made
    parts JSONB,                         -- what is sent to the voice service at once, each with its state
    goes_on BOOLEAN,                     -- straight on from the scene before: no introduction, no pause (NULL = not known)
    change INTEGER,                      -- which change made it as it is: a story_versions.id, or another number of its sequence for one by hand, NULL = none
    seam TEXT                            -- to be fitted to the scene before: 'both', only its 'end', only this 'start', NULL = nothing
);
ALTER TABLE story_scenes ADD COLUMN IF NOT EXISTS seam TEXT;
ALTER TABLE story_scenes ADD COLUMN IF NOT EXISTS goes_on BOOLEAN;
ALTER TABLE story_scenes ADD COLUMN IF NOT EXISTS change INTEGER;
CREATE INDEX IF NOT EXISTS idx_story_scenes_conversation ON story_scenes(conversation_id, position);
-- What an answer of the builder changed, to take it back (backend/services/story/versions.py)
CREATE TABLE IF NOT EXISTS story_versions (
    id SERIAL PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES stories(conversation_id) ON DELETE CASCADE,
    message_id BIGINT,                   -- the answer that shows it (no FK: it is stored after its changes), NULL = none
    made_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    other JSONB NOT NULL,                -- the story without the change, or with it once it is taken back
    was JSONB NOT NULL,                  -- the marks of that story: its scenes, each with its change
    left_as JSONB,                       -- the marks of the story as this left it, NULL = the answer is still written
    what JSONB,                          -- what changed, for the user and the builder
    files JSONB NOT NULL,                -- the audio (part keys) the other story needs
    taken_back BOOLEAN NOT NULL DEFAULT FALSE,
    untold BOOLEAN NOT NULL DEFAULT FALSE -- the user took it back or brought it back, which the builder doesn't know yet
);
CREATE INDEX IF NOT EXISTS idx_story_versions_conversation ON story_versions(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_story_versions_message ON story_versions(message_id) WHERE message_id IS NOT NULL;
-- What the voice service made of a text, or that it refused it (backend/services/story/voices.py)
CREATE TABLE IF NOT EXISTS story_takes (
    id SERIAL PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES stories(conversation_id) ON DELETE CASCADE,
    text_key TEXT NOT NULL,              -- the hash of its words and voices
    lines JSONB NOT NULL,                -- the hashes of its lines, to find it in a script
    characters INTEGER NOT NULL,
    status TEXT NOT NULL,                -- 'ready' | 'refused'
    key TEXT,                            -- of its file, as the key of a part (ready)
    duration REAL,                       -- seconds
    starts JSONB,                        -- the second each line begins at, by its place in the text
    request_id TEXT,                     -- of the voice service, to have the text beside it spoken in the same tone
    found JSONB,                         -- what is odd about the audio: long silence, a line far too long
    heard JSONB,                         -- what a model heard in it, by the line's place in the text
    made_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE story_takes ADD COLUMN IF NOT EXISTS key TEXT;
ALTER TABLE story_takes ADD COLUMN IF NOT EXISTS duration REAL;
ALTER TABLE story_takes ADD COLUMN IF NOT EXISTS starts JSONB;
ALTER TABLE story_takes ADD COLUMN IF NOT EXISTS request_id TEXT;
ALTER TABLE story_takes ADD COLUMN IF NOT EXISTS found JSONB;
ALTER TABLE story_takes ADD COLUMN IF NOT EXISTS heard JSONB;
CREATE INDEX IF NOT EXISTS idx_story_takes_conversation ON story_takes(conversation_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_story_takes_refused ON story_takes(conversation_id, text_key) WHERE status = 'refused';
-- What the builder is told with a message of the user, kept with it as message_memory_notes are
CREATE TABLE IF NOT EXISTS message_story_notes (
    message_id BIGINT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    note TEXT NOT NULL                   -- as the model got it, at the start of the message
);
-- The lines the user marked while listening (backend/services/story/marks.py)
CREATE TABLE IF NOT EXISTS story_marks (
    id SERIAL PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES stories(conversation_id) ON DELETE CASCADE,
    scene_id INTEGER NOT NULL REFERENCES story_scenes(id) ON DELETE CASCADE,
    line INTEGER NOT NULL,               -- its number then, from 0
    text TEXT NOT NULL,                  -- its words then, which find it in a changed script
    take TEXT,                           -- when the audio of it was made that was heard, NULL = it had none
    reason TEXT,                         -- 'loud' | 'quiet' | 'voice' | 'tone' | 'words', NULL = none said
    made_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_story_marks_conversation ON story_marks(conversation_id, id);
-- In the chat with the builder: the place in the story a message is about, or where an answer's links lead
CREATE TABLE IF NOT EXISTS message_story_places (
    message_id BIGINT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    place JSONB NOT NULL                 -- {"place": {...}} of the user's, {"links": [...]} of an answer
);

-- name: add_model_price_columns
-- Databases from before the price of cache reads and the providers' own costs (the CREATE TABLEs above have them)
ALTER TABLE llm_models ADD COLUMN IF NOT EXISTS cached_input_price_per_mtok NUMERIC;
ALTER TABLE llm_providers ADD COLUMN IF NOT EXISTS reported_cost_unit NUMERIC;

-- name: create_mcp_servers_table
-- MCP servers (docs/mcp.md): the admins' servers, which agents pick (user_id NULL), and users' own
CREATE TABLE IF NOT EXISTS mcp_servers (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,  -- NULL: an admin server, else the user's own
    slug TEXT NOT NULL,                      -- prefix of its tool names, unique per owner, fixed: "github"
    name TEXT NOT NULL,                      -- "GitHub"
    description TEXT,
    transport TEXT NOT NULL DEFAULT 'http',  -- 'http' (Streamable HTTP) | 'sse' | 'stdio' (admin servers only)
    url TEXT,                                -- http, sse (admin servers may use ${VAR})
    command TEXT,                            -- stdio
    args JSONB,                              -- stdio: ["-y", "@modelcontextprotocol/server-filesystem", "/data"]
    env JSONB,                               -- stdio: {"GITHUB_TOKEN": "${GITHUB_TOKEN}"}
    auth TEXT NOT NULL DEFAULT 'none',       -- 'none' | 'headers' | 'oauth'
    headers JSONB,                           -- admin servers: {"Authorization": "Bearer ${X_TOKEN}"}
    headers_encrypted TEXT,                  -- users' servers: the headers, encrypted with ENCRYPTION_KEY
    oauth_client_id TEXT,                    -- a client registered by hand (else dynamic client registration)
    oauth_client_secret_env TEXT,            -- admin servers: env var with that client's secret
    oauth_scopes TEXT,                       -- space-separated, NULL: what the server asks for
    oauth_client_encrypted TEXT,             -- the client from dynamic client registration (encrypted)
    tools JSONB,                             -- MCP tool names offered to the model, NULL = all
    available_to_guests BOOLEAN DEFAULT FALSE,
    enabled BOOLEAN DEFAULT TRUE,
    sort_order INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS mcp_servers_owner_slug_key ON mcp_servers(coalesce(user_id, 0), slug);

-- name: create_mcp_tokens_table
-- A user's OAuth sign-in to an MCP server, encrypted (access and refresh token, token endpoint, client)
CREATE TABLE IF NOT EXISTS mcp_tokens (
    server_id INTEGER NOT NULL REFERENCES mcp_servers(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tokens_encrypted TEXT NOT NULL,
    expires_at TIMESTAMP,                    -- when the access token expires (UTC), NULL: unknown
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (server_id, user_id)
);

-- name: create_mcp_oauth_flows_table
-- OAuth sign-ins to MCP servers in progress: between the redirect to the provider and its callback
CREATE TABLE IF NOT EXISTS mcp_oauth_flows (
    state TEXT PRIMARY KEY,
    server_id INTEGER NOT NULL REFERENCES mcp_servers(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    flow_encrypted TEXT NOT NULL,            -- PKCE verifier, redirect URI, token endpoint, client, resource
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_mcp_auto_accept_table
-- Confirmations of an MCP server a user accepts without being asked (elicitation, docs/mcp.md):
-- in one conversation, or in every one (conversation_id NULL)
CREATE TABLE IF NOT EXISTS mcp_auto_accept (
    id SERIAL PRIMARY KEY,
    server_id INTEGER NOT NULL REFERENCES mcp_servers(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS mcp_auto_accept_key ON mcp_auto_accept(server_id, user_id, coalesce(conversation_id, ''));

-- name: create_skills_table
-- Texts that tell an agent how to do one kind of work (docs/skills.md): written by admins, attached
-- to agents (personas.skills), loaded by the agent with use_skill when a request needs one
CREATE TABLE IF NOT EXISTS skills (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,               -- "image-generation": lowercase letters, digits and hyphens (SKILL.md)
    description TEXT NOT NULL,               -- what it does and when to use it, all the model sees until it loads it
    content TEXT NOT NULL,                   -- the instructions, Markdown
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_kb_note_revisions_table
-- Every version of a note, written in the same transaction as the note: what it was, who wrote it and where
CREATE TABLE IF NOT EXISTS kb_note_revisions (
    id BIGSERIAL PRIMARY KEY,
    note_id BIGINT NOT NULL REFERENCES kb_notes(id) ON DELETE CASCADE,
    action TEXT NOT NULL,                    -- 'create' | 'update' | 'archive' | 'restore'
    title TEXT NOT NULL,
    description TEXT,
    tags TEXT[] NOT NULL DEFAULT '{}',
    content TEXT NOT NULL,
    status TEXT NOT NULL,
    author TEXT NOT NULL,                    -- 'agent' | 'review' (memory review) | 'dream' (nightly consolidation) | 'user' (the page)
    conversation_id TEXT,                    -- where the agent wrote it (no FK: kept when the conversation is deleted)
    persona_id INTEGER,                      -- personas.id of that conversation's agent at the time (no FK)
    reason TEXT,                             -- why it was archived, or which version was restored
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_memory_dreams_table
-- The nightly consolidation of a knowledge base (backend/services/memory_dream.py): how far it got
CREATE TABLE IF NOT EXISTS memory_dreams (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    vault INTEGER NOT NULL,                  -- as kb_notes.vault: 0 the shared knowledge base, else an agent's id
    dreamed_until BIGINT,                    -- the end of the last period it consolidated (ms, like message ids)
    failed_at TIMESTAMP,                     -- the last run that failed, NULL after a success
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, vault)
);

-- name: create_kb_links_table
-- The notes a note links to ([[slug]] or [text](slug.md)), rebuilt with every write, for the backlinks
CREATE TABLE IF NOT EXISTS kb_links (
    note_id BIGINT NOT NULL REFERENCES kb_notes(id) ON DELETE CASCADE,
    target_slug TEXT NOT NULL,               -- the linked note's slug (it need not exist yet)
    PRIMARY KEY (note_id, target_slug)
);

-- name: create_kb_files_table
-- The files notes keep (docs/knowledge_base.md, "Files"): a stored file (uploaded_files), e.g. an image, under
-- a name of its own in the knowledge base. It stays when its conversation is deleted and goes with its note
CREATE TABLE IF NOT EXISTS kb_files (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    vault INTEGER NOT NULL DEFAULT 0,        -- as kb_notes.vault
    note_id BIGINT NOT NULL REFERENCES kb_notes(id) ON DELETE CASCADE,  -- the note that keeps it
    name TEXT NOT NULL,                      -- "red-fox.png", made from the note's slug, unique in the knowledge base
    file_id TEXT NOT NULL REFERENCES uploaded_files(file_id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- name: create_indexes
CREATE INDEX IF NOT EXISTS idx_conversation_time ON messages("conversationId", time);
CREATE INDEX IF NOT EXISTS idx_messages_parked_in ON messages(parked_in) WHERE parked_in IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_messages_parked_message ON messages(parked_message_id, parked_branch) WHERE parked_message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations("userId");
CREATE INDEX IF NOT EXISTS idx_conversations_parent ON conversations(parent_id) WHERE parent_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_messages_agent_status ON messages(agent_status) WHERE type = 'agent';
CREATE INDEX IF NOT EXISTS idx_cache_file_id ON file_description_cache(file_id);
CREATE INDEX IF NOT EXISTS idx_uploaded_files_user ON uploaded_files(user_id);
CREATE INDEX IF NOT EXISTS idx_uploaded_files_conversation ON uploaded_files(conversation_id);
CREATE INDEX IF NOT EXISTS idx_llm_models_provider ON llm_models(provider_id);
CREATE INDEX IF NOT EXISTS idx_kb_notes_user_updated ON kb_notes(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_kb_note_revisions_note ON kb_note_revisions(note_id);
CREATE INDEX IF NOT EXISTS idx_kb_links_target ON kb_links(target_slug);
CREATE UNIQUE INDEX IF NOT EXISTS idx_kb_files_name ON kb_files(user_id, vault, lower(name));
CREATE INDEX IF NOT EXISTS idx_kb_files_note ON kb_files(note_id);
CREATE INDEX IF NOT EXISTS idx_kb_files_file ON kb_files(file_id);

-- name: create_update_timestamp_function
CREATE OR REPLACE FUNCTION update_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- name: create_update_conversation_timestamp_function
CREATE OR REPLACE FUNCTION update_conversation_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW."updatedAt" = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- name: create_conversations_trigger
-- A new message only moves "lastMessageAt", and a memory review only its own columns: "updatedAt"
-- stays the last change of the conversation itself
DROP TRIGGER IF EXISTS update_conversations_timestamp ON conversations;
CREATE TRIGGER update_conversations_timestamp
    BEFORE UPDATE ON conversations
    FOR EACH ROW
    WHEN (OLD."lastMessageAt" IS NOT DISTINCT FROM NEW."lastMessageAt"
          AND OLD.memory_reviewed_until IS NOT DISTINCT FROM NEW.memory_reviewed_until
          AND OLD.memory_review_failed_at IS NOT DISTINCT FROM NEW.memory_review_failed_at)
    EXECUTE FUNCTION update_conversation_timestamp();

-- name: create_messages_trigger
-- A message that only joins a memory (the memory review, docs/past_chats.md) keeps its updated_at
DROP TRIGGER IF EXISTS update_messages_timestamp ON messages;
CREATE TRIGGER update_messages_timestamp
    BEFORE UPDATE ON messages
    FOR EACH ROW
    WHEN (OLD.memory_vault IS NOT DISTINCT FROM NEW.memory_vault)
    EXECUTE FUNCTION update_timestamp();

-- name: create_user_settings_trigger
DROP TRIGGER IF EXISTS update_user_settings_timestamp ON user_settings;
CREATE TRIGGER update_user_settings_timestamp
    BEFORE UPDATE ON user_settings
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: create_llm_providers_trigger
DROP TRIGGER IF EXISTS update_llm_providers_timestamp ON llm_providers;
CREATE TRIGGER update_llm_providers_timestamp
    BEFORE UPDATE ON llm_providers
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: create_llm_models_trigger
DROP TRIGGER IF EXISTS update_llm_models_timestamp ON llm_models;
CREATE TRIGGER update_llm_models_timestamp
    BEFORE UPDATE ON llm_models
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: create_personas_trigger
DROP TRIGGER IF EXISTS update_personas_timestamp ON personas;
CREATE TRIGGER update_personas_timestamp
    BEFORE UPDATE ON personas
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: create_kb_notes_trigger
DROP TRIGGER IF EXISTS update_kb_notes_timestamp ON kb_notes;
CREATE TRIGGER update_kb_notes_timestamp
    BEFORE UPDATE ON kb_notes
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: create_mcp_servers_trigger
DROP TRIGGER IF EXISTS update_mcp_servers_timestamp ON mcp_servers;
CREATE TRIGGER update_mcp_servers_timestamp
    BEFORE UPDATE ON mcp_servers
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: create_skills_trigger
DROP TRIGGER IF EXISTS update_skills_timestamp ON skills;
CREATE TRIGGER update_skills_timestamp
    BEFORE UPDATE ON skills
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: create_mcp_tokens_trigger
DROP TRIGGER IF EXISTS update_mcp_tokens_timestamp ON mcp_tokens;
CREATE TRIGGER update_mcp_tokens_timestamp
    BEFORE UPDATE ON mcp_tokens
    FOR EACH ROW
    EXECUTE FUNCTION update_timestamp();

-- name: backfill_conversations_last_message_at
-- Conversations from before "lastMessageAt" get the time of their newest message (ids are the server's clock in ms)
UPDATE conversations c
SET "lastMessageAt" = to_timestamp((SELECT max(m.id) FROM messages m WHERE m."conversationId" = c.id) / 1000.0) AT TIME ZONE 'UTC'
WHERE c."lastMessageAt" IS NULL
  AND EXISTS (SELECT 1 FROM messages m WHERE m."conversationId" = c.id);

-- name: create_conversation_memory_vault_function
-- The memory a new message of a conversation belongs to (docs/past_chats.md), from the conversation's agent
-- now. NULL without an agent, for a disabled agent, an agent without the knowledge base, or a guest. The
-- agent's id with its own memory, else 0, the shared knowledge base. The same rule as persona_tool_groups()
-- and persona_vault() in backend/catalog/resolver.py. (No semicolons in these comments: init_tables() splits
-- the statements at them.)
CREATE OR REPLACE FUNCTION conversation_memory_vault(conversation TEXT)
RETURNS INTEGER AS $$
    SELECT CASE
        WHEN u.is_guest OR p.id IS NULL OR p.enabled IS FALSE THEN NULL
        WHEN jsonb_typeof(p.tools) IS DISTINCT FROM 'array' OR NOT (p.tools ? 'knowledge_base') THEN NULL
        WHEN p.own_memory THEN p.id
        ELSE 0
    END
    FROM conversations c
    JOIN users u ON u.id = c."userId"
    LEFT JOIN personas p ON p.id = c.persona_id
    WHERE c.id = conversation
$$ LANGUAGE sql STABLE;

-- name: create_message_memory_vault_trigger
-- Every new message gets its memory, wherever it is stored (sync, insert, import, insert between messages)
CREATE OR REPLACE FUNCTION set_message_memory_vault()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.memory_vault IS NULL THEN
        NEW.memory_vault := conversation_memory_vault(NEW."conversationId");
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS set_messages_memory_vault ON messages;
CREATE TRIGGER set_messages_memory_vault
    BEFORE INSERT ON messages
    FOR EACH ROW
    EXECUTE FUNCTION set_message_memory_vault();

-- name: create_message_search_text_function
-- The text of a message for the search over past chats (docs/past_chats.md). content is plain text, or a
-- JSON object with "content" and "attachments" (a message with attachments), as _parse_content() in
-- backend/services/conversation_history.py reads it. Never fails, since the index below uses it and a
-- failure would keep the message from being stored. Text that starts with "{" but isn't JSON (a pasted
-- snippet) is returned as it is.
CREATE OR REPLACE FUNCTION message_search_text(content TEXT)
RETURNS TEXT AS $$
DECLARE
    parsed JSONB;
BEGIN
    IF content IS NULL OR left(content, 1) <> '{' THEN
        RETURN content;
    END IF;
    BEGIN
        parsed := content::jsonb;
    EXCEPTION WHEN others THEN
        RETURN content;
    END;
    IF jsonb_typeof(parsed) = 'object' AND parsed ? 'content' THEN
        RETURN coalesce(parsed ->> 'content', '');
    END IF;
    RETURN content;
END;
$$ LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE;

-- name: create_message_search_index
-- The trigram index of the search over past chats, for its regular expressions. pg_trgm comes with Postgres
-- and prepare_database() creates it. A server without it gets no index, and the search scans the messages.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
        CREATE INDEX IF NOT EXISTS idx_messages_search_trgm ON messages
            USING gin (message_search_text(content) gin_trgm_ops);
    END IF;
END $$;
