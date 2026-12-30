import { SimpleChange } from '@angular/core';
import { IStory, IStoryPart, IStoryScene } from '../data/models/story.model';
import { StoryListenComponent } from './story-listen.component';

/** The last step of a story (docs/stories.md, "Listening"): its text beside the audio, and the player. */
describe('StoryListenComponent', () => {
  let view: StoryListenComponent;
  let listen: any;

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
      start: jasmine.createSpy('start'), seek: jasmine.createSpy('seek'), toggle: jasmine.createSpy('toggle'),
      audioOf: jasmine.createSpy('audioOf').and.callFake(async (_: IStory, s: IStoryScene) => new Blob([`<${s.id}>`]))
    };
    view = new StoryListenComponent(listen, { rate: 1 } as any, { open: () => undefined } as any, { instant: (key: string) => key } as any);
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

  it('saves the scenes that are ready as one file', async () => {
    let name = '';
    let saved: Blob | undefined;
    spyOn(URL, 'createObjectURL').and.callFake(blob => { saved = blob as Blob; return 'blob:x'; });
    spyOn(HTMLAnchorElement.prototype, 'click').and.callFake(function (this: HTMLAnchorElement) { name = this.download; });
    show(scene(1, 10), scene(2, null), scene(3, 20));
    await view.download();
    expect(name).toBe('Play one two.mp3');
    expect(await saved!.text()).toBe('<1><3>');
    expect(view.saving).toBeFalse();
  });
});
