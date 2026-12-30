import { SimpleChange } from '@angular/core';
import { IStory, IStoryPart, IStoryScene } from '../data/models/story.model';
import { StoryListenComponent } from './story-listen.component';

/** The last step of a story (docs/stories.md, "Listening"): its text beside the audio, and the player. */
describe('StoryListenComponent', () => {
  let view: StoryListenComponent;
  let listen: any;
  let page: any;
  let marks: any;

  const part = (key: string, first: number, last: number, status: IStoryPart['status']): IStoryPart =>
    ({ key, first, last, status, characters: 9, again: false, cuttable: true, takes: [] });
  const scene = (id: number, duration: number | null, more: Partial<IStoryScene> = {}): IStoryScene => ({
    id, number: id, title: `Scene ${id}`, place: '', happens: '', goesOn: false, status: duration ? 'voiced' : 'written', script: 'x', scriptVersion: '',
    lines: [{ speaker: 'Narrator', text: 'Dusk.', start: duration ? 0 : null }, { speaker: 'Ann', text: '[soft] Hi.', start: duration ? 4 : null }],
    parts: [part(`k${id}`, 0, 1, duration ? 'ready' : 'none')], duration, characters: 7, audio: 'a',
    canUndo: false, chatChanged: false, gone: false, ...more
  });
  const show = (...scenes: IStoryScene[]) => {
    view.story = {
      conversationId: 'c1', title: 'Play: one/two', style: 'free', running: false, scenes, leftOut: '', newMessages: 0, messages: 9,
      unjoined: 0, hasVoices: true, missing: { characters: 0, seconds: 0 }, seconds: 0, version: 'v'
    } as IStory;
    view.ngOnChanges({ story: new SimpleChange(null, view.story, true) });
  };
  const slide = (value: number) => ({ target: { value: String(value) } }) as unknown as Event;

  beforeEach(() => {
    listen = {
      conversationId: null, story: null, playing: false, waiting: false, offset: 0, played: 0, current: null, scenes: [], index: -1,
      start: jasmine.createSpy('start'), seek: jasmine.createSpy('seek'), toggle: jasmine.createSpy('toggle')
    };
    marks = { open: [], at: () => undefined, change: jasmine.createSpy('change'), remove: jasmine.createSpy('remove') };
    marks.get = (id: number) => marks.open.find((mark: any) => mark.id === id);
    page = { marks, uncut: new Set(), markHeard: jasmine.createSpy('markHeard') };
    view = new StoryListenComponent(listen, { rate: 1 } as any, page);
  });

  it('knows where each scene begins, and what the story skips', () => {
    show(scene(1, 10), scene(2, null), scene(3, 20, {
      parts: [part('a', 0, 0, 'ready'), part('b', 1, 1, 'refused')]
    }));
    expect(view.total).toBe(30);
    expect(view.scenes.map(heard => heard.start)).toEqual([0, 10, 10]);
    expect(view.scenes.map(heard => heard.lines.map(line => line.silent))).toEqual([[false, false], [true, true], [false, true]]);
  });

  it('starts this story from a line or a place, also while another one plays', () => {
    show(scene(1, 10), scene(2, null), scene(3, 20));
    listen.conversationId = 'other';
    listen.story = {};
    listen.played = 99;
    expect(view.played).toBe(0);
    view.toggle();
    expect(listen.start).toHaveBeenCalledWith(view.story);
    view.playFrom(view.story.scenes[2], 4);
    expect(listen.start).toHaveBeenCalledWith(view.story, 3, 4);
    view.seek(slide(12));
    expect(listen.start).toHaveBeenCalledWith(view.story, 3, 2);
    listen.start.calls.reset();
    view.playFrom(view.story.scenes[1], 0);  // Nothing to hear
    expect(listen.start).not.toHaveBeenCalled();
  });

  it('marks the line that is read, and says where the slider is while it is held', () => {
    show(scene(1, 10), scene(3, 20));
    Object.assign(listen, { conversationId: 'c1', story: view.story, playing: true, current: view.story.scenes[0], offset: 5, played: 5 });
    view.ngDoCheck();
    expect([view.sceneId, view.line]).toEqual([1, 1]);
    view.drag(slide(15));
    expect(view.played).toBe(15);
    expect(view.current?.id).toBe(3);
    view.seek(slide(15));
    expect(listen.seek).toHaveBeenCalledOnceWith(15);
    expect(view.played).toBe(5);
  });

  it('opens the menu of a line that is tapped, and closes it with another tap on it', () => {
    show(scene(1, 10), scene(2, null));
    const [first, second] = view.story.scenes;
    view.tap(first, 1, 4);
    expect(listen.start).toHaveBeenCalledOnceWith(view.story, 1, 4);
    expect(view.isPicked(first, 1)).toBeTrue();
    Object.assign(listen, { conversationId: 'c1', story: view.story, playing: true, current: first, offset: 5 });
    view.ngDoCheck();
    view.tap(first, 1, 4);
    expect(view.picked).toBeNull();
    view.tap(second, 0, null);  // Nothing to hear, but it can be edited
    expect(view.isPicked(second, 0)).toBeTrue();
    expect(listen.start).toHaveBeenCalledTimes(1);
  });

  it('shows what was marked for a moment, and moves it to a line without a mark', () => {
    jasmine.clock().install();
    show(scene(1, 10), scene(2, 10));
    const [first, second] = view.story.scenes;
    marks.open = [{ id: 7, scene: 1, line: 0 }, { id: 8, scene: 1, line: 1 }];
    page.markHeard.and.returnValue(7);
    view.mark();
    expect(view.stripped?.words).toBe('Dusk.');
    expect(view.beside(first, 0, -1)).toBeUndefined();
    view.shift(view.stripped!, 1);
    expect(marks.change).toHaveBeenCalledOnceWith('c1', 7, second, 0, null);
    jasmine.clock().tick(6000);
    view.because(view.stripped!, 'loud');
    expect(marks.change).toHaveBeenCalledWith('c1', 7, first, 0, 'loud');
    jasmine.clock().tick(1300);
    expect(view.strip).toBe(7);
    jasmine.clock().tick(200);
    expect(view.strip).toBeNull();
    jasmine.clock().uninstall();
  });

  it('forgets that a line has a new take once it was heard to its end', () => {
    show(scene(1, 10));
    marks.at = (_: number, line: number) => line === 0 ? { id: 7, scene: 1, line, changed: 'take' } : undefined;
    const at = (offset: number, playing = true) => {
      Object.assign(listen, { conversationId: 'c1', story: view.story, playing, current: view.story.scenes[0], offset });
      view.ngDoCheck();
    };
    at(1);
    view.playFrom(view.story.scenes[0], 4);  // Gone on by hand
    at(5);
    expect(marks.remove).not.toHaveBeenCalled();
    view.playFrom(view.story.scenes[0], 0);
    at(1);
    at(5);
    expect(marks.remove).toHaveBeenCalledOnceWith('c1', 7);
    marks.at = (_: number, line: number) => line === 1 ? { id: 8, scene: 1, line, changed: 'take' } : undefined;
    at(9);
    expect(marks.remove).toHaveBeenCalledTimes(1);
    at(10, false);  // The last line of the story
    expect(marks.remove).toHaveBeenCalledWith('c1', 8);
  });
});
