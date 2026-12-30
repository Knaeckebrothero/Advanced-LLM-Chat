/**
 * Reading messages aloud (docs/read_aloud.md). Mirrors backend/api/speech.py and PersonaSpeech
 * in backend/models/catalog.py.
 */

export type SpeechMode = 'single' | 'roleplay';
export type SpeechProviderId = 'elevenlabs' | 'openai' | 'local';
export type VoiceKind = 'female' | 'male';

/** The speech of a message on the server. */
export interface ISpeech {
  messageId: number;
  status: 'rewriting' | 'speaking' | 'ready' | 'failed';
  part: number;   // Parts that are spoken, of `parts`
  parts: number;
  elapsed: number;  // Seconds since it was started, while it is being made
  provider?: string | null;
  duration?: number | null;  // Seconds
  error?: string | null;     // Why it failed: a key under speech.errors
  madeAt: number;  // Changes with the audio
  forChat?: boolean;  // Being made because the whole chat is read
}

/** What is read: the message as the model rewrote it. */
export interface ISpeechScript {
  mode: SpeechMode;
  lines: {
    speaker: string;
    text: string;           // With its audio tags: [whispers] Come in.
    start?: number | null;  // The second of the audio it begins at, if known
  }[];
  voices: Record<string, string>;  // The name of each speaker's voice
}

export interface IConversationSpeech {
  available: boolean;  // Whether the server can read aloud at all
  speech: ISpeech[];
}

/** A message of a chat that is read as a whole. */
export interface IListenSection {
  messageId: number;
  byUser: boolean;
  status: 'none' | ISpeech['status'];
  leftOut: boolean;  // It has no speech and won't get one, see error
  error?: string | null;
  duration?: number | null;
  madeAt: number;
}

/** A chat read as a whole, from a message on (GET /api/conversation/{id}/listen). */
export interface IListenState {
  making: boolean;
  error?: string | null;  // Why the making stopped before the end: a key under speech.errors
  sections: IListenSection[];
  missing: {  // What isn't ready takes, about
    messages: number;
    seconds: number;
    credits?: number | null;  // Of the voice service, if it counts in them
  };
  creditsLeft?: number | null;  // Only for admins
}

/** The default rules of a rewrite prompt, and the format the server adds to any rules. */
export type ISpeechPrompts = Record<SpeechMode, { rules: string; format: string }>;

export interface ISpeechVoice {
  id: string;
  name: string;
  description: string;  // "female, young, american"
  kind?: VoiceKind | null;
}

export interface ISpeechProvider {
  id: SpeechProviderId;
  name: string;
  acts: boolean;  // Acts out audio tags such as [whispers]
  defaultVoice: string;
  voices: ISpeechVoice[];
  error?: string | null;
}

/** What the server can read with (GET /api/admin/speech/voices). */
export interface ISpeechVoices {
  defaultProvider?: string | null;  // Reads for agents without a provider
  defaultVoice?: string | null;
  providers: ISpeechProvider[];
}

/** A character of a roleplay agent. */
export interface ISpeechCastMember {
  name: string;
  voice?: string | null;   // null = one is picked for it
  manner?: string | null;  // How it speaks, for the model that directs the voices
}

/** The user's part when a whole chat is read. */
export interface ISpeechUser {
  name?: string | null;    // Their character's, in roleplay
  voice?: string | null;   // null = one is picked
  manner?: string | null;
}

/** How an agent's messages are read aloud; null = one voice, the server's. */
export interface IPersonaSpeech {
  mode: SpeechMode;
  provider?: SpeechProviderId | null;  // null = the server's
  voice?: string | null;               // In roleplay the narrator's
  cast: ISpeechCastMember[];
  otherVoices: Record<VoiceKind, string[]>;  // For characters outside the cast
  user?: ISpeechUser | null;
}
