import { IStory, IStoryScene } from '../data/models/story.model';
import { findLine, heardLines, lineHeard, lineMeant, linkTarget, placeAt } from './story-places';

/** Which line somebody points at (docs/stories.md, "Marks and places"). */
describe('Places in a story', () => {
  const line = (text: string, start: number | null = null) => ({ speaker: 'Ann', text, start });
  const scene = (id: number, number: number, ...lines: ReturnType<typeof line>[]): IStoryScene =>
    ({ id, number, title: `S${id}`, status: 'voiced', duration: 20, lines, parts: [] }) as unknown as IStoryScene;
  const story = (...scenes: IStoryScene[]) => ({ scenes }) as IStory;
  // The third line of the first scene is over at once, the fourth has no voice
  const told = story(
    scene(11, 1, line('One.', 0), line('Two.', 5), line('Three.', 9.95), line('Four.', 10), line('Five.')),
    scene(12, 2, line('Six.', 0), line('Six.', 4))
  );
  const meant = (id: number, offset: number, rate = 1, from: { sceneId: number; offset: number } | null = null) => {
    const found = lineMeant(told, id, offset, rate, from);
    return found && [found.scene.id, found.line];
  };

  it('knows what can be heard', () => {
    expect(heardLines(told).map(one => [one.scene.id, one.line])).toEqual([[11, 0], [11, 1], [11, 3], [12, 0], [12, 1]]);
    expect(lineHeard(told, 11, 7)?.line).toBe(1);
    expect(lineHeard(told, 13, 7)).toBeNull();
  });

  it('means the line before as a line begins', () => {
    expect(meant(11, 5.5)).toEqual([11, 0]);
    expect(meant(11, 6)).toEqual([11, 1]);
    expect(meant(11, 10.3)).toEqual([11, 1]);  // Not the one nobody heard
    expect(meant(12, 0.4)).toEqual([11, 3]);  // Over the end of a scene
    expect(meant(11, 0.4)).toEqual([11, 0]);  // There is none before
    expect(meant(11, 6.2, 1.5)).toEqual([11, 0]);
  });

  it('means no line from before where the user went to', () => {
    expect(meant(11, 5.5, 1, { sceneId: 11, offset: 5 })).toEqual([11, 1]);
    expect(meant(11, 5.5, 1, { sceneId: 11, offset: 2 })).toEqual([11, 0]);
    expect(meant(12, 0.4, 1, { sceneId: 11, offset: 5 })).toEqual([11, 3]);
  });

  it('finds a line by its words, the nearest that says them', () => {
    expect(findLine(told.scenes[1], 1, 'Ann: Six.')).toBe(1);
    expect(findLine(told.scenes[0], 0, 'Ann: Four.')).toBe(3);
    expect(findLine(told.scenes[0], 0, 'Ann: Seven.')).toBe(-1);
  });

  it('follows a link to where it led when it was written', () => {
    const links = [{ link: '1:2', scene: 12, line: 0, text: 'Ann: Six.' }, { link: '2:9', scene: 11, line: 9, text: 'Ann: Gone.' }, { link: '3', scene: 99 }];
    expect(linkTarget(told, links, '1:2')).toEqual({ scene: told.scenes[1], line: 0 });
    expect(linkTarget(told, links, '2:9')).toEqual({ scene: told.scenes[0], line: null });
    expect(linkTarget(told, links, '3')).toBeNull();
    // Not tied yet: as they are numbered now
    expect(linkTarget(told, undefined, '2:2')).toEqual({ scene: told.scenes[1], line: 1 });
    expect(linkTarget(told, undefined, '2')).toEqual({ scene: told.scenes[1], line: null });
    expect(linkTarget(told, undefined, '7:1')).toBeNull();
  });

  it('takes a place along with its words', () => {
    expect(placeAt({ scene: told.scenes[0], line: 1 }, 'playing')).toEqual({ scene: 11, number: 1, title: 'S11', how: 'playing', line: 1, text: 'Ann: Two.' });
    expect(placeAt({ scene: told.scenes[0], line: null }, 'asked')).toEqual({ scene: 11, number: 1, title: 'S11', how: 'asked' });
  });
});
