"""
Model catalog API models: providers, models, personas (the "agents" of the UI) and their skills.

The API contract is described in docs/model_catalog_api.md. Providers are
read-only: they come from the server's catalog file (MODEL_CATALOG_FILE), and
their API keys only from environment variables, which responses never contain.
"""

from datetime import datetime
from typing import Any, List, Literal, Optional
from pydantic import BaseModel, Field

from backend.models.common import UtcDatetime

ProviderKind = Literal["openai_compatible", "anthropic"]
PrivacyTier = Literal["local", "eu", "trusted", "untrusted"]
ReasoningMode = Literal["none", "optional", "always"]
# The API an OpenAI-compatible model is called through (backend/llm/types.py MODEL_APIS)
ModelApi = Literal["chat_completions", "responses"]
Currency = Literal["USD", "EUR"]
# Tool groups a persona can use; the keys of backend.llm.tools.TOOL_GROUPS
ToolGroup = Literal[
    "files",
    "web_search",
    "web_fetch",
    "knowledge_graph",
    "knowledge_base",
    "past_chats",
    "auto_hide",
    "user_mcp",
]


# Providers


class ProviderBase(BaseModel):
    """One API account, as defined in the catalog file."""

    name: str
    kind: ProviderKind
    baseUrl: Optional[str] = None  # None = the SDK default
    apiKeyEnv: Optional[str] = None  # Name of the environment variable holding the key
    privacyTier: PrivacyTier
    currency: Currency = "USD"
    # One unit of the usage.cost the provider reports with each response, in that currency (Cortecs:
    # 0.000001); the cost of an answer is then what the provider billed. None = computed from the prices
    reportedCostUnit: Optional[float] = Field(default=None, gt=0)
    defaultHeaders: Optional[dict[str, str]] = None
    notes: Optional[str] = None
    enabled: bool = True


class ProviderOut(ProviderBase):
    id: int
    apiKeySet: bool  # The apiKeyEnv variable is set and not empty
    modelCount: int = 0
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None


class FetchedModel(BaseModel):
    """One entry of a provider's GET /models list."""

    id: str
    ownedBy: Optional[str] = None
    contextWindow: Optional[int] = None
    alreadyAdded: bool = False  # A catalog model of this provider already uses this id


class FetchModelsResponse(BaseModel):
    models: List[FetchedModel]


class ModelTestResult(BaseModel):
    """Result of POST /api/admin/models/{id}/test: one short request to the model."""

    ok: bool
    latencyMs: int
    reply: Optional[str] = None
    error: Optional[str] = None


# Models


class ModelBase(BaseModel):
    """One model offered in the picker."""

    providerId: int
    displayName: str
    modelId: str  # API model name
    description: Optional[str] = None
    api: ModelApi = "chat_completions"  # Only for OpenAI-compatible providers
    supportsTools: bool = True
    supportsVision: bool = False
    supportsAudio: bool = False  # Understands recordings
    reasoning: ReasoningMode = "none"
    reasoningPassback: bool = False
    contextWindow: Optional[int] = None
    maxOutputTokens: Optional[int] = None
    maxImages: Optional[int] = Field(
        default=None, ge=1
    )  # Images per request its provider takes; None = no limit
    scaleUploads: bool = (
        True  # The user's images go to it scaled to 1568 px; False: as uploaded
    )
    temperature: Optional[float] = None
    topP: Optional[float] = None
    reasoningEffort: Optional[str] = None
    extraBody: Optional[dict[str, Any]] = None
    privacyTier: Optional[PrivacyTier] = None  # None = inherit from the provider
    inputPricePerMtok: Optional[float] = None  # In the provider's currency
    outputPricePerMtok: Optional[float] = None
    cachedInputPricePerMtok: Optional[float] = (
        None  # Input read from the provider's cache; None = the input price
    )
    isAuxiliary: bool = False  # Used for titles and speech preprocessing
    availableToGuests: bool = False
    enabled: bool = True
    sortOrder: int = 0  # Higher numbers come first
    notes: Optional[str] = None


class ModelCreate(ModelBase):
    pass


class ModelUpdate(BaseModel):
    """Partial update; fields left out stay unchanged. Send null to clear an optional field."""

    providerId: Optional[int] = None
    displayName: Optional[str] = None
    modelId: Optional[str] = None
    description: Optional[str] = None
    api: Optional[ModelApi] = None
    supportsTools: Optional[bool] = None
    supportsVision: Optional[bool] = None
    supportsAudio: Optional[bool] = None
    reasoning: Optional[ReasoningMode] = None
    reasoningPassback: Optional[bool] = None
    contextWindow: Optional[int] = None
    maxOutputTokens: Optional[int] = None
    maxImages: Optional[int] = Field(default=None, ge=1)
    scaleUploads: Optional[bool] = None
    temperature: Optional[float] = None
    topP: Optional[float] = None
    reasoningEffort: Optional[str] = None
    extraBody: Optional[dict[str, Any]] = None
    privacyTier: Optional[PrivacyTier] = None
    inputPricePerMtok: Optional[float] = None
    outputPricePerMtok: Optional[float] = None
    cachedInputPricePerMtok: Optional[float] = None
    isAuxiliary: Optional[bool] = None
    availableToGuests: Optional[bool] = None
    enabled: Optional[bool] = None
    sortOrder: Optional[int] = None
    notes: Optional[str] = None


class ModelOut(ModelBase):
    id: int
    providerName: str
    effectivePrivacyTier: PrivacyTier  # The model's tier, else the provider's
    currency: Currency


class PublicModel(BaseModel):
    """A model as the picker sees it (GET /api/models)."""

    id: int
    displayName: str
    description: Optional[str] = None
    providerName: str
    privacyTier: PrivacyTier  # Effective tier
    supportsTools: bool
    supportsVision: bool
    supportsAudio: bool
    reasoning: ReasoningMode
    contextWindow: Optional[int] = None
    inputPricePerMtok: Optional[float] = None
    outputPricePerMtok: Optional[float] = None
    cachedInputPricePerMtok: Optional[float] = None
    currency: Currency


# Personas


class PersonaVariable(BaseModel):
    """A {{name}} placeholder in a persona's system prompt."""

    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    label: str
    default: Optional[str] = None


class SpeechCastMember(BaseModel):
    """A character of a roleplay agent and its voice."""

    name: str = Field(min_length=1, max_length=60)
    voice: Optional[str] = Field(None, max_length=200)  # None = one is picked for it
    # How it speaks ("slow and warm, teasing"), for the model that directs the voices
    manner: Optional[str] = Field(None, max_length=300)


class SpeechUser(BaseModel):
    """The user's character in the story of a chat (docs/stories.md), and its voice."""

    name: Optional[str] = Field(None, max_length=60)  # In roleplay; None = not known
    voice: Optional[str] = Field(None, max_length=200)  # None = one is picked
    manner: Optional[str] = Field(None, max_length=300)


class SpeechVoices(BaseModel):
    """Voices for the characters outside the cast; empty = any of the provider's."""

    female: List[str] = Field([], max_length=20)
    male: List[str] = Field([], max_length=20)


class PersonaSpeech(BaseModel):
    """How an agent's messages are read aloud (docs/read_aloud.md)."""

    mode: Literal["single", "roleplay"] = "single"
    # None = the server's provider and voice (SPEECH_PROVIDER, SPEECH_VOICE)
    provider: Optional[Literal["elevenlabs", "openai", "local"]] = None
    voice: Optional[str] = Field(None, max_length=200)  # In roleplay the narrator's
    cast: List[SpeechCastMember] = Field([], max_length=30)
    otherVoices: SpeechVoices = SpeechVoices()
    user: Optional[SpeechUser] = None  # The user's character in a story


class PersonaBase(BaseModel):
    name: str
    description: Optional[str] = None
    systemPrompt: str  # May use {{variables}} and the built-ins {{date}}, {{user_name}}, {{language}}
    variables: List[PersonaVariable] = []
    tools: Optional[List[ToolGroup]] = (
        None  # None = every tool the server has enabled except opt-in ones, [] = none
    )
    availableToGuests: bool = False
    enabled: bool = True
    sortOrder: int = 0  # Higher numbers come first
    ownMemory: bool = False  # With the knowledge base: its own knowledge base and memory per user, not the shared one
    # With the knowledge base: saves on its own (the save rules, the memory review, the nightly consolidation);
    # off, only when its prompt says so or the user asks (docs/knowledge_base.md, "Saving on its own")
    autoMemory: bool = True
    mcpServers: Optional[List[str]] = (
        None  # Slugs of the admin MCP servers it uses (docs/mcp.md); None = none
    )
    skills: Optional[List[str]] = (
        None  # Names of its skills (docs/skills.md), in this order; None = none
    )
    hidden: bool = (
        False  # Hidden with all its chats and its own knowledge base in family mode
    )
    # Every user's (guests too with availableToGuests); else only its creator's. Catalog files: left out = public
    public: bool = False
    # Its image, a data URL. Sent: any image (at most 10 MB), kept as a WebP of at most 256 pixels
    # (file_store.agent_image()); None = none, the pages show an icon
    avatar: Optional[str] = None
    speech: Optional[PersonaSpeech] = None  # None = one voice, the server's


class PersonaCreate(PersonaBase):
    pass


class PersonaUpdate(BaseModel):
    """Partial update; fields left out stay unchanged."""

    name: Optional[str] = None
    description: Optional[str] = None
    systemPrompt: Optional[str] = None
    variables: Optional[List[PersonaVariable]] = None
    tools: Optional[List[ToolGroup]] = (
        None  # Send null for every enabled tool (without the opt-in ones)
    )
    availableToGuests: Optional[bool] = None
    enabled: Optional[bool] = None
    sortOrder: Optional[int] = None
    ownMemory: Optional[bool] = None
    autoMemory: Optional[bool] = None
    mcpServers: Optional[List[str]] = None  # Send null or [] for none
    skills: Optional[List[str]] = None  # Send null or [] for none
    hidden: Optional[bool] = None
    public: Optional[bool] = None
    avatar: Optional[str] = None  # Send null to take the image away
    speech: Optional[PersonaSpeech] = None  # Send null for one voice, the server's


class PersonaOut(PersonaBase):
    id: int


class PublicPersona(BaseModel):
    """A persona as the picker sees it (GET /api/personas)."""

    id: int
    name: str
    description: Optional[str] = None
    systemPrompt: str
    variables: List[PersonaVariable] = []
    tools: Optional[List[ToolGroup]] = None
    hidden: bool = False  # The picker leaves it out in family mode
    autoMemory: bool = True  # Saves on its own (the conversation menu names what "Save to memory" does)
    avatar: Optional[str] = None  # Its image, a data URL of a WebP; None = none


class ToolGroupStatus(BaseModel):
    """One entry of GET /api/admin/tools: a tool group and whether the server enables it."""

    id: ToolGroup
    available: bool
    reason: Optional[str] = (
        None  # Why it is unavailable, e.g. "TAVILY_API_KEY is not set"
    )
    optIn: bool = False  # Only for personas that select it, never part of tools null (the knowledge base)
    requires: Optional[ToolGroup] = (
        None  # Works only together with this group (past_chats: knowledge_base)
    )


# Skills (docs/skills.md): the limits of the SKILL.md standard (agentskills.io), the text about 5,000 tokens

SKILL_NAME_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
SKILL_NAME_MAX = 64
SKILL_DESCRIPTION_MAX = 1024
SKILL_CONTENT_MAX = 20000


class SkillBase(BaseModel):
    name: str = Field(
        pattern=SKILL_NAME_PATTERN, max_length=SKILL_NAME_MAX
    )  # "image-generation"
    description: str = Field(
        min_length=1, max_length=SKILL_DESCRIPTION_MAX
    )  # What it does and when to use it
    content: str = Field(
        min_length=1, max_length=SKILL_CONTENT_MAX
    )  # The instructions, Markdown
    enabled: bool = True


class SkillCreate(SkillBase):
    pass


class SkillUpdate(BaseModel):
    """Partial update; fields left out stay unchanged. A new name is also changed in the agents that have it."""

    name: Optional[str] = Field(
        None, pattern=SKILL_NAME_PATTERN, max_length=SKILL_NAME_MAX
    )
    description: Optional[str] = Field(
        None, min_length=1, max_length=SKILL_DESCRIPTION_MAX
    )
    content: Optional[str] = Field(None, min_length=1, max_length=SKILL_CONTENT_MAX)
    enabled: Optional[bool] = None


class SkillAgent(BaseModel):
    """An agent that has a skill."""

    id: int
    name: str


class SkillOut(SkillBase):
    id: int
    agents: List[SkillAgent] = []  # The agents that have it
    createdAt: Optional[UtcDatetime] = None
    updatedAt: Optional[UtcDatetime] = None


class SkillImport(BaseModel):
    """POST /api/admin/skills/import: one SKILL.md file."""

    text: str = Field(
        max_length=200_000
    )  # The whole file: YAML frontmatter (name, description), then the text
    replace: bool = False  # Replace the skill of that name; without it an existing name is a conflict (409)


class SkillImportResult(BaseModel):
    skill: SkillOut
    created: bool  # False: an existing skill was replaced
    ignored: List[
        str
    ] = []  # Frontmatter keys the app doesn't use (license, allowed-tools, ...)


# Import and export


class ImportCounts(BaseModel):
    created: int = 0
    updated: int = 0


class ImportResult(BaseModel):
    """
    Result of POST /api/admin/catalog/import. The file format is in docs/model_catalog_api.md.

    Providers are not imported (they come from the server's catalog file).
    """

    models: ImportCounts
    personas: ImportCounts
    mcpServers: ImportCounts = ImportCounts()  # The admin MCP servers (docs/mcp.md)
    skills: ImportCounts = ImportCounts()  # docs/skills.md
    errors: List[str] = []
