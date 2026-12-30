import { fakeAsync, flushMicrotasks, tick } from '@angular/core/testing';
import { IStory, IStoryScene } from '../data/models/story.model';
import { ListenService } from './listen.service';

/** An audio element without sound: the test says how far it is. */
class FakeAudio extends EventTarget {
  src = '';
  currentTime = 0;
  playbackRate = 1;
  ended = false;
  seeking = false;
  paused = true;

  removeAttribute(): void { this.src = ''; }

  async play(): Promise<void> {
    this.paused = this.ended = false;
    this.dispatchEvent(new Event('play'));
  }

  pause(): void {
    if (this.paused) return;
    this.paused = true;
    this.dispatchEvent(new Event('pause'));
  }

  at(time: number): void {
    this.currentTime = time;
    this.dispatchEvent(new Event('timeupdate'));
  }

  end(): void {
    this.paused = this.ended = true;
    this.dispatchEvent(new Event('pause'));
    this.dispatchEvent(new Event('ended'));
  }
}

/** Listening to the story of a chat (docs/stories.md, "Listening"): its scenes as one file. */
describe('ListenService', () => {
  let api: jasmine.SpyObj<any>;
  let audio: FakeAudio;
  let files: Blob[];
  let onServer: IStory | null;
  let version = 0;
  let service: ListenService;

  /** A scene with this many seconds to hear, none without. */
  const scene = (id: number, status: IStoryScene['status'], duration: number | null = null, more: Partial<IStoryScene> = {}): IStoryScene => ({
    id, number: id, title: `Scene ${id}`, place: 'The stage', happens: '', goesOn: false, status, script: 'Narrator: Lights.', scriptVersion: '',
    lines: [{ speaker: 'Narrator', text: 'Lights.', start: 0 }], parts: [], duration, characters: 7, audio: 'a1',
    canUndo: false, chatChanged: false, gone: false, ...more
  });
  const story = (running: boolean, ...scenes: IStoryScene[]): IStory => ({
    conversationId: 'c1', title: 'Theatre', style: 'free', notesVersion: '', changes: [], marks: [], running, scenes, leftOut: '', newMessages: 0, messages: 9,
    unjoined: 0, hasVoices: true, missing: { characters: 0, seconds: 0 }, seconds: 0, castVersion: 'c', version: `v${++version}`
  });
  const create = () => new ListenService(api, { rate: 1, startsPlaying: () => undefined } as any);
  /** The seconds of the file that plays. */
  const fileLength = () => files[files.length - 1].size / 16000;

  beforeEach(() => {
    localStorage.removeItem('listen');
    files = [];
    audio = new FakeAudio();
    spyOn(window, 'Audio').and.returnValue(audio as any);
    spyOn(URL, 'createObjectURL').and.callFake(blob => `blob:${files.push(blob as Blob)}`);
    spyOn(URL, 'revokeObjectURL');
    api = jasmine.createSpyObj('ApiService', ['getStory', 'getStoryAudio']);
    api.getStory.and.callFake(async (_: string, known?: string) => onServer && onServer.version === known ? 'same' : onServer);
    api.getStoryAudio.and.callFake(async () => new Blob([new Uint8Array(160000)]));  // Ten seconds
    service = create();
  });
  afterEach(() => {
    service.close();
    localStorage.removeItem('listen');
  });

  it('plays all scenes as one file, without those that have no audio', fakeAsync(() => {
    service.start(story(false, scene(1, 'written'), scene(2, 'voiced', 10), scene(3, 'voiced', 10), scene(4, 'voiced', 10)));
    expect(audio.src).toContain('data:');  // In the tap, so that Safari lets it play later
    expect(service.playing).toBeFalse();
    flushMicrotasks();
    expect(service.playing).toBeTrue();
    expect(files.length).toBe(1);
    expect(fileLength()).toBe(30);
    expect(service.total).toBe(30);

    audio.at(14);
    expect(service.current?.id).toBe(3);
    expect(service.offset).toBe(4);
    expect(service.played).toBe(14);
    service.step(1);
    expect(audio.currentTime).toBe(20);
    service.skip(-10);
    expect(service.current?.id).toBe(3);
    service.seek(2);
    expect(audio.currentTime).toBe(2);
    expect(files.length).toBe(1);

    audio.at(29.9);
    audio.end();
    expect(service.playing).toBeFalse();
    expect(service.waiting).toBeFalse();
    service.toggle();  // From the start again
    expect(service.current?.id).toBe(2);
    expect(service.playing).toBeTrue();
  }));

  it('plays from a line of a scene on', fakeAsync(() => {
    const told = story(false, scene(1, 'voiced', 10), scene(2, 'voiced', 10));
    service.start(told, 2, 6);
    flushMicrotasks();
    expect(service.current?.id).toBe(2);
    expect(audio.currentTime).toBe(6);
    expect(fileLength()).toBe(10);  // It begins with that scene
    service.start(told, 1, 3);
    flushMicrotasks();
    expect(service.played).toBe(3);
    expect(service.playing).toBeTrue();
  }));

  it('takes new scenes in where a scene ends, and asks no longer once all are made', fakeAsync(() => {
    onServer = story(true, scene(1, 'voiced', 10), scene(2, 'voicing'), scene(3, 'voicing'));
    service.start(onServer);
    flushMicrotasks();
    expect(service.playing).toBeTrue();
    expect(fileLength()).toBe(10);

    onServer = story(false, scene(1, 'voiced', 10), scene(2, 'voiced', 10), scene(3, 'voiced', 10));
    tick(3000);
    audio.at(8);
    expect(files.length).toBe(1);  // Not in the middle of a scene
    audio.at(9.9);
    audio.end();
    expect(files.length).toBe(2);
    expect(fileLength()).toBe(20);  // The second and the third
    expect(service.current?.id).toBe(2);
    expect(service.playing).toBeTrue();
    const asked = api.getStory.calls.count();
    tick(20000);
    expect(api.getStory.calls.count()).toBe(asked);
  }));

  it('waits for a scene that is being voiced, and goes on without one that stays silent', fakeAsync(() => {
    onServer = story(true, scene(1, 'voiced', 10), scene(2, 'voicing'), scene(3, 'voicing'));
    service.start(onServer);
    flushMicrotasks();
    audio.at(9.9);
    audio.end();
    expect(service.waiting).toBeTrue();
    expect(service.current?.id).toBe(2);

    onServer = story(false, scene(1, 'voiced', 10), scene(2, 'written'), scene(3, 'voiced', 10));
    tick(3000);
    expect(service.current?.id).toBe(3);
    expect(service.playing).toBeTrue();

    // Nothing more comes: it doesn't wait for ever
    service.close();
    onServer = story(true, scene(1, 'voicing'));
    service.start(onServer);
    flushMicrotasks();
    expect(service.waiting).toBeTrue();
    onServer = story(false, scene(1, 'written'));
    tick(3000);
    expect(service.waiting).toBeFalse();
  }));

  it('plays the new audio of a scene that was changed', fakeAsync(() => {
    service.start(story(false, scene(1, 'voiced', 10), scene(2, 'voiced', 10)));
    flushMicrotasks();
    audio.at(4);
    service.pause();
    service.update(story(false, scene(1, 'voiced', 10), scene(2, 'voiced', 10, { audio: 'a2' })));
    flushMicrotasks();
    expect(api.getStoryAudio).toHaveBeenCalledWith('c1', 2, 'a2');
    service.toggle();
    flushMicrotasks();
    expect(files.length).toBe(2);
    expect(service.played).toBe(4);
    expect(service.playing).toBeTrue();
  }));

  it('comes back to the place after the app was closed, without playing on its own', fakeAsync(() => {
    onServer = story(false, scene(1, 'voiced', 10), scene(2, 'voiced', 10));
    service.start(onServer);
    flushMicrotasks();
    audio.at(13);
    service.pause();

    service.close(true);
    expect(service.story).toBeNull();
    const later = create();
    expect(later.known).toBe('c1');
    void later.restore();
    flushMicrotasks();
    expect(later.story?.title).toBe('Theatre');
    expect(later.current?.id).toBe(2);
    expect(later.played).toBe(13);
    expect(later.playing).toBeFalse();
    later.toggle();
    expect(later.playing).toBeTrue();
    expect(audio.currentTime).toBe(3);  // The file begins with the scene
    expect(fileLength()).toBe(10);

    later.step(-1);
    later.step(-1);
    flushMicrotasks();
    expect(later.current?.id).toBe(1);
    expect(later.playing).toBeTrue();
    expect(fileLength()).toBe(20);
    later.close();
    expect(localStorage.getItem('listen')).toBeNull();

    // A story that was deleted meanwhile doesn't come back
    localStorage.setItem('listen', JSON.stringify({ conversationId: 'c1', sceneId: 2, offset: 3 }));
    onServer = null;
    void later.restore();
    flushMicrotasks();
    expect(later.known).toBeNull();
  }));

  it('goes to a line in the new audio of a scene that became another one while it plays', async () => {
    onServer = story(false, scene(1, 'voiced', 10));
    service.start(onServer);
    await new Promise(done => setTimeout(done));
    expect(files.length).toBe(1);
    service.goTo(1, 4);  // The same audio: only another place in it
    expect(audio.currentTime).toBe(4);
    expect(files.length).toBe(1);
    service.start(story(false, scene(1, 'voiced', 10, { audio: 'a2' })), 1, 5);
    await new Promise(done => setTimeout(done));
    expect(files.length).toBe(2);
    expect(service.offset).toBe(5);
    expect(service.playing).toBeTrue();
  });
});
