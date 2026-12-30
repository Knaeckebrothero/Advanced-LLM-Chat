import { HttpErrorResponse } from '@angular/common/http';
import { fakeAsync, flushMicrotasks, tick } from '@angular/core/testing';
import { Message } from '../data/objects/message';
import { ISpeech } from '../data/models/speech.model';
import { SpeechService } from './speech.service';

/** Reading aloud (docs/read_aloud.md): what the browser knows of the speech the server makes. */
describe('SpeechService', () => {
  const message = { id: 7, conversationId: 'c1' } as Message;
  let api: jasmine.SpyObj<any>;
  let onServer: ISpeech[];

  const speech = (status: ISpeech['status'], more: Partial<ISpeech> = {}): ISpeech =>
    ({ messageId: 7, status, part: 0, parts: 0, elapsed: 0, madeAt: 1, ...more });
  const create = () => new SpeechService(api);

  beforeEach(() => {
    localStorage.removeItem('speech-open');
    onServer = [];
    api = jasmine.createSpyObj('ApiService', ['getSpeech', 'startSpeech', 'deleteSpeech']);
    api.getSpeech.and.callFake(async () => ({ available: true, speech: [...onServer] }));
    api.startSpeech.and.callFake(async () => (onServer = [speech('rewriting')])[0]);
    api.deleteSpeech.and.callFake(async () => { onServer = []; });
  });
  afterEach(() => localStorage.removeItem('speech-open'));

  it('makes the speech, follows it while it is made and stops asking once it is ready', fakeAsync(() => {
    const service = create();
    void service.toggle(message);
    flushMicrotasks();
    expect(service.isRunning(service.of(message))).toBeTrue();
    expect(service.isShown(message)).toBeTrue();

    onServer = [speech('speaking', { part: 1, parts: 3 })];
    tick(3000);
    expect(service.of(message)?.part).toBe(1);

    onServer = [speech('ready', { madeAt: 2 })];
    tick(3000);
    expect(service.of(message)?.status).toBe('ready');
    expect(service.takeAutoplay(7)).toBeTrue();
    expect(service.takeAutoplay(7)).toBeFalse();
    const asked = api.getSpeech.calls.count();
    tick(20000);
    expect(api.getSpeech.calls.count()).toBe(asked);
  }));

  it('shows the player again after the app was closed, without playing on its own', fakeAsync(() => {
    void create().toggle(message);
    flushMicrotasks();
    onServer = [speech('ready')];
    const later = create();
    later.of(message);
    flushMicrotasks();
    expect(later.isShown(message)).toBeTrue();
    expect(later.takeAutoplay(7)).toBeFalse();

    // Closed: stays away, and the next tap plays what is there
    void later.toggle(message);
    expect(later.isShown(message)).toBeFalse();
    void later.toggle(message);
    flushMicrotasks();
    expect(later.isShown(message)).toBeTrue();
    expect(later.takeAutoplay(7)).toBeTrue();
    expect(api.startSpeech).toHaveBeenCalledTimes(1);
    tick(3000);
  }));

  it('does not show speech nobody asked for on this device', fakeAsync(() => {
    onServer = [speech('ready')];
    const service = create();
    service.of(message);
    flushMicrotasks();
    expect(service.of(message)?.status).toBe('ready');
    expect(service.isShown(message)).toBeFalse();
  }));

  it('is not misled by a list that was on its way when the speech was started', fakeAsync(() => {
    let answer!: (list: unknown) => void;
    api.getSpeech.and.returnValue(new Promise(resolve => answer = resolve));
    const service = create();
    service.of(message);
    void service.toggle(message);
    flushMicrotasks();
    answer({ available: true, speech: [] });
    flushMicrotasks();
    expect(service.isRunning(service.of(message))).toBeTrue();
    onServer = [];
    void service.stop(message);
    flushMicrotasks();
    tick(3000);
  }));

  it('says why the server refused, and forgets it when closed', fakeAsync(() => {
    const service = create();
    const cases: [number, unknown, string][] = [
      [400, { detail: 'too_long' }, 'too_long'], [429, { detail: 'Too many requests' }, 'limit'],
      [0, null, 'offline'], [500, { detail: 'x' }, 'failed']
    ];
    for (const [status, error, reason] of cases) {
      api.startSpeech.and.rejectWith(new HttpErrorResponse({ status, error }));
      void service.make(message);
      flushMicrotasks();
      expect(service.failure(message)).toBe(reason);
      expect(service.isShown(message)).toBeTrue();
      service.close(message);
      expect(service.isShown(message)).toBeFalse();
    }
  }));

  it('stops the speech and forgets the one of a changed text', fakeAsync(() => {
    const service = create();
    void service.toggle(message);
    flushMicrotasks();
    void service.stop(message);
    flushMicrotasks();
    expect(api.deleteSpeech).toHaveBeenCalledWith('c1', 7);
    expect(service.isShown(message)).toBeFalse();
    expect(service.of(message)).toBeNull();

    onServer = [speech('ready')];
    service.changed(message);
    onServer = [];
    service.of(message);
    flushMicrotasks();
    expect(service.of(message)).toBeNull();
    tick(3000);
  }));

  it('asks for nothing for messages the server does not have', () => {
    const service = create();
    expect(service.of({ id: -5, conversationId: 'c1' } as Message)).toBeNull();
    expect(service.of({ id: 5, conversationId: '0' } as Message)).toBeNull();
    expect(api.getSpeech).not.toHaveBeenCalled();
  });
});
