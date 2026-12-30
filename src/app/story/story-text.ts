import { HttpErrorResponse } from '@angular/common/http';
import { isNarrator, shownLines } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { ISpeechScript, ISpeechVoice } from '../data/models/speech.model';
import { IStory, IStoryScene } from '../data/models/story.model';

/** The errors of a story the app has a text for (backend/services/story/runs.py): keys under story.errors. */
const ERRORS = [
  'refused', 'cut_off', 'too_long', 'nothing', 'gone', 'interrupted', 'refused_often', 'quota', 'key', 'voice', 'unavailable'
];

export function errorKey(code: string): string {
  return `story.errors.${ERRORS.includes(code) ? code : 'failed'}`;
}

/** Everybody who says something in the story but the narrator, in the order they come up. */
export function speakersOf(story: IStory): string[] {
  return [...new Set(story.scenes.flatMap(scene => scene.lines.map(line => line.speaker)))].filter(name => !isNarrator(name));
}

/** The scene's script as the player shows it: a character has the same color in every scene of the story. */
export function sceneScript(scene: IStoryScene, story: IStory): ISpeechScript {
  return { mode: 'roleplay', lines: scene.lines, voices: {}, speakers: speakersOf(story) };
}

/** The color the scripts have for somebody, 0 for the narrator. */
export function speakerColor(story: IStory, speaker: string): number {
  return shownLines({ mode: 'roleplay', lines: [{ speaker, text: '' }], voices: {}, speakers: speakersOf(story) })[0].color;
}

/** "Jessica - Playful, Bright, Warm", as ElevenLabs names its voices: the name, and what it says about it. */
export function voiceName({ name, description }: ISpeechVoice): { name: string; about: string } {
  const [short, ...rest] = name.split(/\s+[-–—]\s+/);
  return { name: short, about: rest.join(' - ') || description };
}

/** The code the server gave for why a request failed, also if it was to answer with a file. */
export async function codeOf(error: unknown): Promise<string> {
  if (!(error instanceof HttpErrorResponse)) return '';
  try {
    const body = error.error instanceof Blob ? JSON.parse(await error.error.text()) : error.error;
    return typeof body?.detail === 'string' && /^[a-z_]+$/.test(body.detail) ? body.detail : '';
  } catch {
    return '';
  }
}

/** A number that is only roughly known: "11,200". */
export function about(value: number, language: string): string {
  return (value > 1000 ? Math.round(value / 100) * 100 : value).toLocaleString(language);
}
