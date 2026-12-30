import { IStory, IStoryLine, IStoryLink, IStoryPart, IStoryPlace, IStoryScene } from '../data/models/story.model';
import { isReady } from '../services/listen.service';

/** The lines of a story somebody points at (docs/stories.md, "Marks and places"; backend/services/story/marks.py). */

/** A line of a scene, null for the scene itself. */
export interface ILinePlace {
  scene: IStoryScene;
  line: number | null;
}

/** Whoever says "this one" as a line begins means the one before: hearing and tapping take this many seconds. */
const LATE = 0.9;
// A line that is over at once wasn't heard
const HEARD = 0.1;

/** A line in words, as the server looks for it: "Mara: [dry] Ninety steps." */
export function saidIn(line: IStoryLine): string {
  return `${line.speaker}: ${line.text}`;
}

/** What is spoken of a line: without its audio tags. */
export function wordsOf(line: IStoryLine): string {
  return line.text.replace(/\[[^[\]\n]{1,80}\]\s*/g, '').trim() || line.text;
}

/** Where a line is now, the nearest that says the same; -1 if no line does. */
export function findLine(scene: IStoryScene, line: number, said: string): number {
  return scene.lines.reduce((found, one, index) =>
    saidIn(one) === said && (found < 0 || Math.abs(index - line) < Math.abs(found - line)) ? index : found, -1);
}

/**
 * Where a link of an answer leads, "3:14" to a scene and a line of it: to what it was tied to when
 * the answer was written, and before that to what has these numbers now. Null if that is gone.
 */
export function linkTarget(story: IStory, links: IStoryLink[] | undefined, link: string): ILinePlace | null {
  const tied = links?.find(one => one.link === link);
  if (tied) return placeTarget(story, tied);
  const [number, line] = link.split(':').map(Number);
  const scene = story.scenes[number - 1];
  return scene ? { scene, line: line && line <= scene.lines.length ? line - 1 : null } : null;
}

/** Where a place is now: its words if they are still said, else its number. Null if its scene is gone. */
export function placeTarget(story: IStory, place: Pick<IStoryPlace, 'scene' | 'line' | 'text'>): ILinePlace | null {
  const scene = story.scenes.find(one => one.id === place.scene);
  if (!scene) return null;
  if (place.line === undefined) return { scene, line: null };
  const line = findLine(scene, place.line, place.text ?? '');
  return { scene, line: line >= 0 ? line : place.line < scene.lines.length ? place.line : null };
}

/** A line that can be heard, and its second in its scene. */
export interface IHeardLine {
  scene: IStoryScene;
  line: number;
  start: number;
}

const heard = new WeakMap<IStory, IHeardLine[]>();

/** The lines that can be heard, in the order of the story. */
export function heardLines(story: IStory): IHeardLine[] {
  let all = heard.get(story);
  if (!all) {
    all = story.scenes.filter(isReady).flatMap(scene => {
      const lines = scene.lines.flatMap(({ start }, line) => typeof start === 'number' ? [{ scene, line, start }] : []);
      return lines.filter(({ start }, index) => (lines[index + 1]?.start ?? Infinity) - start > HEARD);
    });
    heard.set(story, all);
  }
  return all;
}

/** The line that is heard at a second of a scene; null if nothing of it is. */
export function lineHeard(story: IStory, sceneId: number, offset: number): IHeardLine | null {
  return heardLines(story).filter(one => one.scene.id === sceneId && one.start <= offset + 0.05).pop() ?? null;
}

/**
 * The line somebody means who says "this one" while it plays: as a line begins, the one before.
 * @param rate How fast it plays: at double speed the line before is gone twice as fast.
 * @param from Where the user last went to: what comes before that wasn't heard.
 */
export function lineMeant(
  story: IStory, sceneId: number, offset: number, rate: number, from: { sceneId: number; offset: number } | null
): IHeardLine | null {
  const now = lineHeard(story, sceneId, offset);
  if (!now || offset - now.start >= LATE * rate) return now;
  if (from?.sceneId === sceneId && from.offset >= now.start - 0.05) return now;
  const lines = heardLines(story);
  return lines[lines.indexOf(now) - 1] ?? now;
}

/** A place as a message to the builder takes it along. */
export function placeAt({ scene, line }: ILinePlace, how: IStoryPlace['how']): IStoryPlace {
  return {
    scene: scene.id, number: scene.number, title: scene.title, how,
    ...(line !== null && scene.lines[line] && { line, text: saidIn(scene.lines[line]) })
  };
}

// What a line is spoken with

/** The part a line was spoken in, if it has a voice. */
export function partOf(scene: IStoryScene, line: number): IStoryPart | undefined {
  return scene.parts.find(part => part.status === 'ready' && part.first <= line && line <= part.last);
}

/** A part whose lines can only be spoken again together. uncut: those that turned out to be. */
export function isWhole(part: IStoryPart, uncut: ReadonlySet<string>): boolean {
  return part.first < part.last && (!part.cuttable || uncut.has(part.key));
}

/** Something is said below a line: it was tapped, or it is the last one of a part that is spoken again, or wasn't. */
export function saysBelow(scene: IStoryScene, line: number, picked: boolean): boolean {
  const part = partOf(scene, line);
  return picked || !!part && (part.again || !!part.error) && line === part.last;
}
