import { isNarrator } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { ISpeechScript } from '../data/models/speech.model';
import { IStory, IStoryScene } from '../data/models/story.model';

/** The errors of a story the app has a text for (backend/services/story/runs.py): keys under story.errors. */
const ERRORS = [
  'refused', 'cut_off', 'too_long', 'nothing', 'gone', 'interrupted', 'refused_often', 'quota', 'key', 'voice', 'unavailable'
];

export function errorKey(code: string): string {
  return `story.errors.${ERRORS.includes(code) ? code : 'failed'}`;
}

/** The scene's script as the player shows it: a character has the same color in every scene of the story. */
export function sceneScript(scene: IStoryScene, story: IStory): ISpeechScript {
  const speakers = new Set(story.scenes.flatMap(s => s.lines.map(line => line.speaker)).filter(name => !isNarrator(name)));
  return { mode: 'roleplay', lines: scene.lines, voices: {}, speakers: [...speakers] };
}

/** A number that is only roughly known: "11,200". */
export function about(value: number, language: string): string {
  return (value > 1000 ? Math.round(value / 100) * 100 : value).toLocaleString(language);
}
