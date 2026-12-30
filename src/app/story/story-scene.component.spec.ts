import { ElementRef, SimpleChange } from '@angular/core';
import { IStory, IStoryScene, IStorySceneChange } from '../data/models/story.model';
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
    card = new StorySceneComponent({} as any, new ElementRef(document.createElement('div')), {} as any);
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

/** A line that is tapped: it is heard, and its menu opens. */
describe('StorySceneComponent, its lines', () => {
  let card: StorySceneComponent;
  const uncut = new Set<string>();

  beforeEach(() => {
    uncut.clear();
    card = new StorySceneComponent({} as any, new ElementRef(document.createElement('div')), { uncut, marks: { open: [{ scene: 1 }, { scene: 2 }] } } as any);
    const line = (start: number | null) => ({ speaker: 'Ann', text: '[soft] Good evening.', start });
    card.scene = {
      id: 1, script: 'x', scriptVersion: 'v', lines: [line(0), line(3), line(6), line(null)],
      parts: [{ key: 'a', first: 0, last: 0, status: 'ready', cuttable: true, takes: [] }, { key: 'b', first: 1, last: 2, status: 'ready', cuttable: true, takes: [] }]
    } as unknown as IStoryScene;
    card.story = { scenes: [card.scene] } as IStory;
    card.ngOnChanges({ scene: new SimpleChange(undefined, card.scene, true) });
  });
  const tap = (index: number) => card.tap(card.groups[0].lines[index].line, index);

  it('plays from the line, and closes its menu with a tap on the one that is read', () => {
    const heard: number[] = [];
    card.listen.subscribe(start => heard.push(start));
    tap(1);
    expect([card.picked, ...heard]).toEqual([1, 3]);
    tap(1);  // Not read yet: again from its start
    expect([card.picked, ...heard]).toEqual([1, 3, 3]);
    card.line = 1;
    tap(1);
    expect([card.picked, ...heard]).toEqual([-1, 3, 3]);
    tap(3);  // Nothing to hear
    expect([card.picked, ...heard]).toEqual([3, 3, 3]);
    tap(3);
    expect(card.picked).toBe(-1);
  });

  it('shows which lines are spoken together, and counts its marks', () => {
    tap(1);
    expect([0, 1, 2, 3].map(index => card.isTogether(index))).toEqual([false, false, false, false]);
    uncut.add('b');
    expect([0, 1, 2, 3].map(index => card.isTogether(index))).toEqual([false, true, true, false]);
    expect(card.marks).toBe(1);
  });
});
