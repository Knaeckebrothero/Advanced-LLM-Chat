/**
 * Message Data Models
 *
 * These interfaces define the shape of message data throughout the application.
 * They serve as the single source of truth and mirror the backend Pydantic models.
 */

import { IFilePreview } from './file.model';
import { IMessageUsage } from './catalog.model';
import { IMessageStory } from './story.model';

// ============================================================================
// Core Types
// ============================================================================

export type MessageType = 'text' | 'agent';
export type AgentStepType = 'thought' | 'tool_call' | 'tool_result' | 'observation';
export type AgentStatus = 'thinking' | 'responding' | 'complete' | 'error';
export type SyncStatus = 'pending' | 'synced' | 'error' | 'local-only';

/**
 * Display mode for agent steps UI
 * - unified: All steps in one collapsible dropdown (Gemini-style)
 * - grouped: Steps grouped by type in separate dropdowns (Claude-style)
 * - expanded: All steps visible, no dropdowns (debug view)
 */
export type AgentDisplayMode = 'unified' | 'grouped' | 'expanded';

// ============================================================================
// Message Metadata (shared by all message types)
// ============================================================================

export interface IMessageMetadata {
  id: number;
  conversationId: string;
  roleName: string;
  time: Date;
  version?: number;
  lastModified?: number;
  rating?: number | null;
  syncStatus?: SyncStatus;
  // A message with other versions (docs/answer_versions.md); null or missing for one without
  alternatives?: IMessageAlternatives | null;
  // Only on the first message of a page the server sent: the message before it, null for none. Not stored
  previous?: { id: number; version: number } | null;
  // In the chat with a story's builder: what the message points at in the story
  story?: IMessageStory | null;
}

/** Which version of a message is shown (1 for the first) and how many there are. */
export interface IMessageAlternatives {
  position: number;
  count: number;
  /**
   * Only if a version has messages of its own after it: for each version how many, null for one
   * that shares the messages with the version shown.
   */
  tails?: (number | null)[];
}

// ============================================================================
// Content Types (discriminated union)
// ============================================================================

/**
 * Which catalog model wrote a message (modelId null = the environment model), what it used, and the
 * user's instruction it wrote it with (docs/generate.md).
 */
export interface IWrittenByModel {
  modelId?: number | null;
  modelName?: string | null;
  usage?: IMessageUsage | null;
  instruction?: string | null;
}

/** A text message. One of the user with a modelName was written by that model in their place. */
export interface ITextContent extends IWrittenByModel {
  type: 'text';
  content: string;
  attachments?: IFilePreview[];
  // Only while a model writes it, never stored
  status?: AgentStatus;
  error?: string;
}

export interface IAgentStep {
  id: string;
  type: AgentStepType;
  title: string;
  content: string;
  timestamp: number;
  duration?: number;
  callId?: string;
  metadata?: Record<string, unknown>;
}

export interface IAgentContent extends IWrittenByModel {
  type: 'agent';
  steps: IAgentStep[];
  content: string;  // Response text (unified with ITextContent)
  status: AgentStatus;
  error?: string;
}

export type IMessageContent = ITextContent | IAgentContent;

// ============================================================================
// Complete Message Interface
// ============================================================================

export interface IMessage<T extends IMessageContent = IMessageContent> {
  metadata: IMessageMetadata;
  content: T;
}

// Convenience type aliases
export type ITextMessage = IMessage<ITextContent>;
export type IAgentMessage = IMessage<IAgentContent>;
