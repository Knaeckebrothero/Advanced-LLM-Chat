import { IConversationSelection } from './catalog.model';

/** A chat retold as an audio play, scene by scene (docs/stories.md, backend/api/stories.py). */

/** A line of a scene's script; the text with its audio tags: "[teasing] Come in." */
export interface IStoryLine {
  speaker: string;
  text: string;
  start?: number | null;  // The second of the scene's audio it begins at
}

/** What goes to the voice service at once. */
export interface IStoryPart {
  key: string;
  first: number;  // Its lines, from 0
  last: number;
  status: 'none' | 'ready' | 'failed' | 'refused' | 'left_out';
  error?: string | null;
}

export type StorySceneStatus = 'waiting' | 'writing' | 'written' | 'voicing' | 'voiced';

export interface IStoryScene {
  id: number;
  number: number;
  title: string;
  place: string;
  happens: string;
  goesOn: boolean;  // Straight on from the scene before: no introduction, no pause
  firstMessage?: number | null;  // Numbers of messages in the chat, from 1
  lastMessage?: number | null;
  status: StorySceneStatus;
  error?: string | null;  // Why it wasn't written
  errorDetail?: string | null;  // E.g. what the model said instead
  instruction?: string | null;
  script?: string | null;
  lines: IStoryLine[];
  parts: IStoryPart[];
  duration?: number | null;  // Seconds of what is ready
  characters: number;
  audio: string;  // Changes with the audio
  canUndo: boolean;
  chatChanged: boolean;  // The chat was changed since it was written
  gone: boolean;  // Its messages were deleted
}

export interface IStory {
  conversationId: string;
  title: string;
  style: StoryStyle;
  modelId?: number | null;  // null: the conversation's model
  player?: string | null;
  notes?: string | null;
  running: boolean;
  step?: 'cut' | 'notes' | 'write' | 'join' | 'voices' | null;
  error?: string | null;
  errorDetail?: string | null;
  scenes: IStoryScene[];
  leftOut: string;  // The messages in no scene: "1–3"
  newMessages: number;  // Since the chat was cut
  messages: number;
  unjoined: number;  // Places where two scenes, written at the same time, are still to be joined
  hasVoices: boolean;  // The server has a voice service
  missing: { characters: number; seconds: number; credits?: number | null };  // The voices that aren't there yet
  seconds: number;  // Of what is ready
  version: string;
}

/** 'free' retells the chat, 'close' keeps what is said. */
export type StoryStyle = 'free' | 'close';

export interface IStoryStart {
  style: StoryStyle;
  modelId: number | null;
  voices: boolean;  // Without a look at the text
}

/** One of these. */
export interface IStorySceneChange {
  script?: string;
  rewrite?: string;  // What should be different
  undo?: boolean;
  leaveOut?: string;  // The key of a refused part
  takeBack?: string;
}

/** A message a scene is from, with the part of it that belongs to the scene. */
export interface IStorySource {
  messageId: number;
  number: number;
  byUser: boolean;
  text: string;
  whole: boolean;
}

/** The chat with the story's builder, a conversation of its own with its model and agent (null: none). */
export interface IStoryBuilder extends IConversationSelection {
  conversationId: string;
  name: string;
}
