import { fakeAsync, flushMicrotasks, tick } from '@angular/core/testing';
import { IListenSection, IListenState } from '../data/models/speech.model';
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

/** Listening to a whole chat (docs/read_aloud.md): the messages' speech as one file. */
describe('ListenService', () => {
  const chat = { conversationId: 'c1', name: 'Theatre', first: 0 };
  let api: jasmine.SpyObj<any>;
  let audio: FakeAudio;
  let files: Blob[];
  let onServer: IListenState;
  let service: ListenService;

  const section = (messageId: number, status: IListenSection['status'], more: Partial<IListenSection> = {}): IListenSection =>
    ({ messageId, byUser: false, status, leftOut: false, madeAt: 1, duration: status === 'ready' ? 10 : null, ...more });
  const state = (making: boolean, ...sections: IListenSection[]): IListenState =>
    ({ making, sections, missing: { messages: 0, seconds: 0 } });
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
    api = jasmine.createSpyObj('ApiService', ['getListenState', 'startListening', 'stopListening', 'getSpeechAudio', 'getSpeechScript']);
    api.getListenState.and.callFake(async () => onServer);
    api.startListening.and.callFake(async () => onServer);
    api.getSpeechAudio.and.callFake(async () => new Blob([new Uint8Array(160000)]));  // Ten seconds
    api.getSpeechScript.and.callFake(async () => ({ mode: 'single', lines: [], voices: {} }));
    service = create();
  });
  afterEach(() => {
    service.close();
    localStorage.removeItem('listen');
  });

  it('plays all sections as one file, without those that are left out', fakeAsync(() => {
    onServer = state(false, section(1, 'failed', { leftOut: true, error: 'empty' }), section(2, 'ready'), section(3, 'ready'), section(4, 'ready'));
    void service.start(chat, false);
    expect(audio.src).toContain('data:');  // In the tap, so that Safari lets it play later
    expect(service.playing).toBeFalse();
    flushMicrotasks();
    expect(service.playing).toBeTrue();
    expect(files.length).toBe(1);
    expect(fileLength()).toBe(30);
    expect(service.total).toBe(30);

    audio.at(14);
    expect(service.current?.messageId).toBe(3);
    expect(service.offset).toBe(4);
    expect(service.played).toBe(14);
    service.step(1);
    expect(audio.currentTime).toBe(20);
    service.skip(-10);
    expect(service.current?.messageId).toBe(3);
    service.seek(2);
    expect(audio.currentTime).toBe(2);
    expect(files.length).toBe(1);

    audio.at(29.9);
    audio.end();
    expect(service.playing).toBeFalse();
    expect(service.waiting).toBeFalse();
    service.toggle();  // From the start again
    expect(service.current?.messageId).toBe(2);
    expect(service.playing).toBeTrue();
  }));

  it('begins with the first section and takes the new ones in where a section ends', fakeAsync(() => {
    onServer = state(true, section(1, 'speaking'), section(2, 'rewriting'), section(3, 'none'));
    void service.start(chat, true);
    flushMicrotasks();
    expect(service.waiting).toBeTrue();
    expect(api.startListening).toHaveBeenCalledWith('c1', 0);

    onServer = state(true, section(1, 'ready'), section(2, 'ready'), section(3, 'speaking'));
    tick(3000);
    expect(service.playing).toBeTrue();
    expect(fileLength()).toBe(20);

    onServer = state(false, section(1, 'ready'), section(2, 'ready'), section(3, 'ready'));
    tick(3000);
    audio.at(8);
    expect(files.length).toBe(1);  // Not in the middle of a section
    audio.at(10.1);
    expect(files.length).toBe(2);
    expect(fileLength()).toBe(20);  // The second and the third
    expect(service.current?.messageId).toBe(2);
    expect(service.playing).toBeTrue();
    const asked = api.getListenState.calls.count();
    tick(20000);
    expect(api.getListenState.calls.count()).toBe(asked);
  }));

  it('waits for a section that is being made, and goes on without one that fails', fakeAsync(() => {
    onServer = state(true, section(1, 'ready'), section(2, 'speaking'), section(3, 'speaking'));
    void service.start(chat, true);
    flushMicrotasks();
    audio.at(9.9);
    audio.end();
    expect(service.waiting).toBeTrue();
    expect(service.current?.messageId).toBe(2);
    expect(service.script).toBeNull();  // Not the first one's any more

    onServer = state(false, section(1, 'ready'), section(2, 'failed', { leftOut: true, error: 'refused' }), section(3, 'ready'));
    tick(3000);
    expect(service.current?.messageId).toBe(3);
    expect(service.playing).toBeTrue();
    expect(service.leftOut).toBe(1);

    // Nothing more comes: it doesn't wait for ever
    service.close();
    onServer = { ...state(true, section(1, 'speaking')) };
    void service.start(chat, true);
    flushMicrotasks();
    onServer = { ...state(false, section(1, 'failed', { error: 'quota' })), error: 'quota' };
    tick(3000);
    expect(service.waiting).toBeFalse();
  }));

  it('comes back to the place after the app was closed, without playing on its own', fakeAsync(() => {
    onServer = state(false, section(1, 'ready'), section(2, 'ready'));
    void service.start(chat, false);
    flushMicrotasks();
    audio.at(13);
    service.pause();

    service.close(true);
    expect(service.chat).toBeNull();
    const later = create();
    expect(later.conversationId).toBe('c1');
    void later.restore();
    flushMicrotasks();
    expect(later.chat?.name).toBe('Theatre');
    expect(later.current?.messageId).toBe(2);
    expect(later.played).toBe(13);
    expect(later.playing).toBeFalse();
    later.toggle();
    expect(later.playing).toBeTrue();
    expect(audio.currentTime).toBe(3);  // The file begins with the section
    expect(fileLength()).toBe(10);

    later.step(-1);
    later.step(-1);
    flushMicrotasks();
    expect(later.current?.messageId).toBe(1);
    expect(later.playing).toBeTrue();
    expect(fileLength()).toBe(20);
    later.close();
    expect(localStorage.getItem('listen')).toBeNull();
  }));
});
