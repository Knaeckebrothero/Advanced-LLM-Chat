import { ElementRef, SimpleChange } from '@angular/core';
import { IStory, IStoryPart, IStoryScene, IStorySceneChange, IStorySpeakAgain } from '../data/models/story.model';
import { StorySceneComponent } from './story-scene.component';

/** Editing a scene that somebody else changes, too. */
describe('StorySceneComponent', () => {
  let card: StorySceneComponent;
  let sent: IStorySceneChange[];

  const scene = (script: string) => ({ id: 1, script, scriptVersion: `v:${script}`, lines: [], parts: [] }) as unknown as IStoryScene;
  const take = (script: string) => {
    const before = card.scene;
    card.scene = scene(script);
    card.story = { scenes: [card.scene] } as IStory;
    card.ngOnChanges({ scene: new SimpleChange(before, card.scene, !before) });
  };

  beforeEach(() => {
    card = new StorySceneComponent({} as any, new ElementRef(document.createElement('div')), { currentLang: 'en' } as any);
    sent = [];
    card.changed.subscribe(change => sent.push(change));
    take('Ann: Hi.');
    card.edit();
    card.draft = 'Ann: Hello. ';
  });

  it('keeps the draft until the scene has it', () => {
    card.save();
    expect(sent).toEqual([{ script: 'Ann: Hello. ', base: 'v:Ann: Hi.' }]);
    expect(card.editing).toBeTrue();
    take('Ann: Hello.');
    expect(card.editing).toBeFalse();
  });

  it('says so when the scene becomes another one meanwhile, and saves over the one it showed', () => {
    expect(card.outdated).toBeFalse();
    take('Ann: Good evening.');
    expect(card.outdated).toBeTrue();
    expect(card.draft).toBe('Ann: Hello. ');
    card.save();
    expect(sent).toEqual([{ script: 'Ann: Hello. ', base: 'v:Ann: Good evening.' }]);
    // Refused, as it was changed once more: the draft is still there
    take('Ann: Good night.');
    expect(card.editing && card.outdated).toBeTrue();
  });
});

/** A line's voice once more, and the takes there are of it. */
describe('StorySceneComponent, speaking again', () => {
  let card: StorySceneComponent;
  const part = (key: string, first: number, last: number, more: Partial<IStoryPart> = {}): IStoryPart =>
    ({ key, first, last, status: 'ready', characters: 1000, again: false, cuttable: true, takes: [{ key }], ...more });
  const line = (start: number) => ({ speaker: 'Ann', text: '[soft] Good evening.', start });
  const show = (...parts: IStoryPart[]) => {
    const before = card.scene;
    card.scene = { id: 1, script: 'x', scriptVersion: 'v', lines: [line(0), line(3), line(6), line(9)], parts } as unknown as IStoryScene;
    card.story = { scenes: [card.scene], creditsPerCharacter: 0.4 } as IStory;
    card.ngOnChanges({ scene: new SimpleChange(before, card.scene, !before) });
  };
  const tap = (index: number) => card.play(card.groups[0].lines[index].line, index);

  beforeEach(() => card = new StorySceneComponent({} as any, new ElementRef(document.createElement('div')), { currentLang: 'en' } as any));

  it('offers it below the line that was tapped, for what the line costs', () => {
    const heard: number[] = [], asked: IStorySpeakAgain[] = [];
    card.listen.subscribe(start => heard.push(start));
    card.again.subscribe(again => asked.push(again));
    show(part('a', 0, 3));
    const all = card.partOf(1)!;
    expect(card.isBelow(all, 1)).toBeFalse();
    tap(1);
    expect(heard).toEqual([3]);
    expect([0, 1, 2, 3].map(index => card.isBelow(all, index))).toEqual([false, true, false, false]);
    expect(card.price(all, 1)).toBe('8');
    card.speakAgain(all, 1);
    expect(asked).toEqual([{ line: 1, base: 'v', whole: false }]);
  });

  it('offers all lines of the part if none can be cut out', () => {
    const asked: IStorySpeakAgain[] = [];
    card.again.subscribe(again => asked.push(again));
    show(part('a', 0, 0), part('b', 1, 3));
    tap(2);
    expect(card.isTogether(1)).toBeFalse();
    card.cannotCut(2);  // As the server says
    const together = card.partOf(2)!;
    expect([0, 1, 2, 3].map(index => card.isTogether(index))).toEqual([false, true, true, true]);
    expect(card.price(together, 2)).toBe('400');
    card.speakAgain(together, 2);
    expect(asked).toEqual([{ line: 2, base: 'v', whole: true }]);
    show(part('c', 0, 3, { cuttable: false }));
    expect(card.isWhole(card.partOf(0)!)).toBeTrue();
  });

  it('goes from take to take', () => {
    const changes: IStorySceneChange[] = [];
    card.changed.subscribe(change => changes.push(change));
    const takes = [{ key: 'a' }, { key: 'b' }];
    show(part('b', 0, 0, { takes }));
    const now = card.partOf(0)!;
    expect(card.takeOf(now)).toBe(1);
    card.pickTake(now, 1);
    expect(changes).toEqual([]);
    card.pickTake(now, -1);
    expect(changes).toEqual([{ take: { part: 'b', take: 'a' } }]);
  });

  it('says without a tap that a line is being spoken, or was not', () => {
    show(part('a', 0, 1, { again: true }), part('b', 2, 2, { error: 'refused' }), part('c', 3, 3));
    expect([0, 1, 2, 3].map(index => card.isBelow(card.partOf(index)!, index))).toEqual([false, true, true, false]);
  });
});
