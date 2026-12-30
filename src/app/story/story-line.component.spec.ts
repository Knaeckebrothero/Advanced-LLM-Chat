import { IStory, IStoryPart, IStoryScene } from '../data/models/story.model';
import { StoryLineComponent } from './story-line.component';
import { saysBelow } from './story-places';

/** The menu of a line: its voice once more, and the takes there are of it. */
describe('StoryLineComponent', () => {
  let menu: StoryLineComponent;
  let page: any;
  const part = (key: string, first: number, last: number, more: Partial<IStoryPart> = {}): IStoryPart =>
    ({ key, first, last, status: 'ready', characters: 1000, again: false, cuttable: true, takes: [{ key }], ...more });
  const line = (start: number) => ({ speaker: 'Ann', text: '[soft] Good evening.', start });
  const show = (index: number, ...parts: IStoryPart[]) => {
    menu.scene = { id: 1, script: 'x', scriptVersion: 'v', lines: [line(0), line(3), line(6), line(9)], parts } as unknown as IStoryScene;
    menu.story = { conversationId: 'c1', scenes: [menu.scene], creditsPerCharacter: 0.4 } as IStory;
    menu.index = index;
  };

  beforeEach(() => {
    page = { uncut: new Set<string>(), marks: { at: () => undefined }, speakAgain: jasmine.createSpy('again'), changeScene: jasmine.createSpy('change') };
    menu = new StoryLineComponent(page, { currentLang: 'en' } as any);
  });

  it('offers to speak the line again, for what the line costs', () => {
    show(1, part('a', 0, 3));
    expect(menu.price(menu.part!)).toBe('8');
    menu.speakAgain(menu.part!);
    expect(page.speakAgain).toHaveBeenCalledOnceWith(menu.scene, { line: 1, base: 'v', whole: false });
  });

  it('offers all lines of the part if none can be cut out', () => {
    show(2, part('a', 0, 0), part('b', 1, 3));
    expect(menu.isWhole(menu.part!)).toBeFalse();
    page.uncut.add('b');  // As the server says
    expect(menu.price(menu.part!)).toBe('400');
    menu.speakAgain(menu.part!);
    expect(page.speakAgain).toHaveBeenCalledOnceWith(menu.scene, { line: 2, base: 'v', whole: true });
    show(0, part('c', 0, 3, { cuttable: false }));
    expect(menu.isWhole(menu.part!)).toBeTrue();
  });

  it('goes from take to take', () => {
    show(0, part('b', 0, 0, { takes: [{ key: 'a' }, { key: 'b' }] }));
    expect(menu.takeOf(menu.part!)).toBe(1);
    menu.pickTake(menu.part!, 1);
    expect(page.changeScene).not.toHaveBeenCalled();
    menu.pickTake(menu.part!, -1);
    expect(page.changeScene).toHaveBeenCalledOnceWith(menu.scene, { take: { part: 'b', take: 'a' } });
  });

  it('says without a tap that a line is being spoken, or was not', () => {
    show(0, part('a', 0, 1, { again: true }), part('b', 2, 2, { error: 'refused' }), part('c', 3, 3));
    expect([0, 1, 2, 3].map(index => saysBelow(menu.scene, index, false))).toEqual([false, true, true, false]);
    expect(saysBelow(menu.scene, 0, true)).toBeTrue();
  });

  it('has no mark once the line is another one', () => {
    show(0, part('a', 0, 3));
    page.marks.at = () => ({ id: 1, changed: null });
    expect(menu.mark?.id).toBe(1);
    page.marks.at = () => ({ id: 1, changed: 'take' });
    expect(menu.mark).toBeUndefined();
  });
});
