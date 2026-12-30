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
    card = new StorySceneComponent({} as any, new ElementRef(document.createElement('div')));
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
