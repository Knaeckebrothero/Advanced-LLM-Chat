/**
 * Settings Data Models
 * Mirrors backend/models/settings.py
 */

export interface IAppSettings {
  theme: string;
  language: string;
  defaultModelId?: number | null;  // Catalog model for new conversations
  background?: 'none' | 'aurora' | 'ridges' | 'custom';  // Chat background
  backgroundDim?: number;   // 0-80 %
  backgroundBlur?: number;  // 0-20 px
  editingMode?: 'guided' | 'manual';  // How messages are edited
  memoryModelId?: number | null;  // Model that reviews conversations for the memory (null = the conversation's)
  defaultPersonaId?: number | null;  // Agent new conversations start with (null = none)
  // Read aloud (docs/read_aloud.md): the user's rules to rewrite a message by (null = the default
  // ones) and the model that rewrites (null = the auxiliary model), after the chat's own model with
  // speechChatModel, which knows the whole chat
  speechPromptSingle?: string | null;
  speechPromptRoleplay?: string | null;
  speechModelId?: number | null;
  speechChatModel?: boolean | null;
}

export interface IAppSettingsWithMeta extends IAppSettings {
  lastUpdated: number;
}

// Extended settings for frontend-specific options
export interface IUserSettings extends IAppSettings {
  // LLM settings
  selectedModel?: string;
  temperature?: number;
  topP?: number;
  systemPrompt?: string;

  // UI settings
  sidebarCollapsed?: boolean;
  messageDisplayMode?: 'compact' | 'comfortable';

  // Recording settings
  isHoldToRecord?: boolean;
  maxRecordingDuration?: number;
}
