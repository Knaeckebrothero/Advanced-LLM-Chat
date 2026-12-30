import { ISpeechScript } from '../../../data/models/speech.model';

/** A line of the script as the player shows it. */
export interface IShownLine {
  speaker: string;
  named: boolean;  // Begins with the speaker's name: another one spoke before
  color: number;  // The speaker's, from 1; 0 for the narrator
  parts: { text: string; tag: boolean }[];  // Audio tags without their brackets
  start: number | null;  // Where a tap on it goes
}

const NARRATOR = 'Narrator';
const COLORS = 6;

export function isNarrator(speaker: string): boolean {
  return speaker === NARRATOR;
}

/** The script's lines, with a color per speaker in the order they come up. */
export function shownLines(script: ISpeechScript): IShownLine[] {
  const speakers = [...script.speakers ?? []];
  return script.lines.map(({ speaker, text, start }, index) => {
    if (!isNarrator(speaker) && !speakers.includes(speaker)) speakers.push(speaker);
    return {
      speaker,
      named: !isNarrator(speaker) && speaker !== script.lines[index - 1]?.speaker,
      color: isNarrator(speaker) ? 0 : speakers.indexOf(speaker) % COLORS + 1,
      parts: text.split(/(\[[^[\]\n]{1,80}\])/).map(part => part.trim()).filter(part => part).map(part =>
        part.startsWith('[') && part.endsWith(']') ? { text: part.slice(1, -1), tag: true } : { text: part, tag: false }),
      start: start ?? null
    };
  });
}

/**
 * The line that is read at a time, or -1 if that isn't known. Lines without a start of their own
 * were read together with the one before them.
 */
export function lineAt(lines: IShownLine[], time: number): number {
  if (lines.filter(line => line.start !== null).length < 2) return -1;
  let current = -1;
  lines.forEach((line, index) => {
    if (line.start !== null && line.start <= time + 0.05) current = index;
  });
  return current;
}
