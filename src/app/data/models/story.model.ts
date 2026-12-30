import { IConversationSelection } from './catalog.model';
import { ISpeechVoice } from './speech.model';

/** A chat retold as an audio play, scene by scene (docs/stories.md, backend/api/stories.py). */

/** A line of a scene's script; the text with its audio tags: "[teasing] Come in." */
export interface IStoryLine {
  speaker: string;
  text: string;
  start?: number | null;  // The second of the scene's audio it begins at
}

/** What the voice service once made of a part's text. */
export interface IStoryTake {
  key: string;
  duration?: number | null;
}

/** What goes to the voice service at once. */
export interface IStoryPart {
  key: string;
  first: number;  // Its lines, from 0
  last: number;
  status: 'none' | 'ready' | 'failed' | 'refused' | 'left_out';
  error?: string | null;  // Also of one that is ready: why there is no other take of it
  characters: number;
  again: boolean;  // It is spoken again, and this take plays until then
  cuttable: boolean;  // Its lines can probably be spoken again one by one
  takes: IStoryTake[];  // Oldest first; the one with the part's key plays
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
  texts: ('title' | 'notes' | 'speech')[];  // speech: the voices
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
  voices: string[];  // Who speaks with another voice, or in another way
  scenes: IChangedScene[];
  since: IStorySince;
}

/** Voices the builder wants to have made, for more credits than it may spend without asking. */
export interface IStoryProposal {
  id: number;
  scenes: number[];  // The numbers of the scenes whose missing voices it is about
  lines: { scene: number; line: number; text: string }[];  // To be spoken again
  seconds: number;
  credits?: number | null;
}

/** What can be wrong with a marked line. */
export type StoryMarkReason = 'loud' | 'quiet' | 'voice' | 'tone' | 'words';

/** A line the user marked while listening. */
export interface IStoryMark {
  id: number;  // Below 0 until the server has it
  scene: number;  // The scene's id
  line: number;  // Where the line is now, from 0
  reason?: StoryMarkReason | null;
  changed?: 'text' | 'take' | null;  // The line isn't what was marked any more
}

/** A line to mark, or where an existing mark (id) goes. */
export interface IStoryMarkLine {
  scene: number;
  line: number;
  text: string;  // Its words, which find it in a script that was changed (saidIn())
  reason: StoryMarkReason | null;
  id?: number;
}

/** The place in the story a message to the builder is about. */
export interface IStoryPlace {
  scene?: number;  // The scene's id; missing if only the marks are given
  number?: number;
  title?: string;
  line?: number;  // From 0; missing for the whole scene
  text?: string;  // Its words
  how?: 'playing' | 'paused' | 'asked';
  marks?: number;  // How many marked lines go with the message
}

/** Where a link of the builder's answer led when it was written: "3:14" to a scene and a line of it. */
export interface IStoryLink {
  link: string;
  scene: number;  // The scene's id
  line?: number;
  text?: string;
}

/** What a message in the chat with the builder points at. */
export interface IMessageStory {
  place?: IStoryPlace;  // Of the user's
  links?: IStoryLink[];  // Of an answer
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
  creditsPerCharacter?: number | null;  // About, null if the voice service doesn't count in credits
  proposal?: IStoryProposal | null;  // Waits for a yes or no
  seconds: number;  // Of what is ready
  changes: IStoryChange[];  // Oldest first
  marks: IStoryMark[];  // Oldest first, one per line
  castVersion: string;  // Changes with who speaks and their voices (IStoryCast)
  version: string;
}

/** Somebody who speaks in the story. */
export interface IStoryCastMember {
  name: string;
  role: 'narrator' | 'player' | 'character';
  voice: string;  // A voice's id
  manner?: string | null;  // How they speak, for who writes the scenes
  chosen: boolean;  // For this story, and not by its agent
  scenes: number[];  // The numbers of the scenes they speak in
  lines: number;
  trial: { scene: number; line: number; text: string };  // What a voice for them can be tried with
}

/** Who speaks in the story with which voice, and the voices to pick from. */
export interface IStoryCast {
  version: string;  // IStory.castVersion
  provider: string;  // The voice service's name
  characters: IStoryCastMember[];  // The narrator first, then who says most
  voices: ISpeechVoice[];
  own: boolean;  // The story has voices of its own, and not its agent's
}

export interface IStoryCastChange {
  name: string;
  voice?: string;
  manner?: string;  // '' for none
}

/** What has to be spoken anew with another voice. */
export interface IStoryVoicePrice {
  characters: number;
  scenes: number;  // In how many of them
  seconds: number;
  credits?: number | null;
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
  edit?: { line: number; text: string; speak: boolean };  // Other words in one line; speak: with its voice
  // With script and edit: the scriptVersion that was changed, refused (409) if it is another one by now
  base?: string;
  rewrite?: string;  // What should be different
  undo?: boolean;
  leaveOut?: string;  // The key of a refused part
  takeBack?: string;
  take?: { part: string; take: string };  // The keys of the take that plays and of the one that is to
}

/** A line that is to be spoken once more. */
export interface IStorySpeakAgain {
  line: number;  // From 0
  base: string;  // The scriptVersion it was seen in
  whole: boolean;  // Everything that was spoken with it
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
