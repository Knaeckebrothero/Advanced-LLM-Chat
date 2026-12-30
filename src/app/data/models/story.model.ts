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
  scriptVersion: string;  // Changes with it (IStorySceneChange.base)
  lines: IStoryLine[];
  parts: IStoryPart[];
  duration?: number | null;  // Seconds of what is ready
  characters: number;
  audio: string;  // Changes with the audio
  canUndo: boolean;
  chatChanged: boolean;  // The chat was changed since it was written
  gone: boolean;  // Its messages were deleted
}

/** A scene an answer of the builder changed; its number and title are from then. */
export interface IChangedScene {
  id: number;
  number: number;
  title: string;
  how: 'changed' | 'new' | 'gone';
}

/** What was changed since a change, and has to be asked about before that is taken back. */
export interface IStorySince {
  scenes: string[];  // Their titles
  texts: ('title' | 'notes')[];
  all: boolean;  // It is everything the change made: keeping it leaves nothing to go back
  whole: boolean;  // Scenes came or went since as well: all of the story goes back, or nothing
}

/** What an answer of the builder changed, to take it back or bring it back. */
export interface IStoryChange {
  id: number;
  messageId?: number | null;  // The answer; null: new messages of the chat, or the answer was replaced
  takenBack: boolean;
  title: boolean;
  notes: boolean;
  scenes: IChangedScene[];
  since: IStorySince;
}

export interface IStory {
  conversationId: string;
  title: string;
  style: StoryStyle;
  modelId?: number | null;  // null: the conversation's model
  player?: string | null;
  notes?: string | null;
  notesVersion: string;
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
  changes: IStoryChange[];  // Oldest first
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
  base?: string;  // With script: the scriptVersion that was changed, refused (409) if it is another one by now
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
