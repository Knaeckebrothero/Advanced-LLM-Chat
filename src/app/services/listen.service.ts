import { Injectable } from '@angular/core';
import { ISpeechScript } from '../data/models/speech.model';
import { IStory, IStoryScene } from '../data/models/story.model';
import { sceneScript } from '../story/story-text';
import { SILENCE } from '../utils/silence';
import { ApiService } from './api.service';
import { SpeechService } from './speech.service';

// While the voices are made, how far they are is asked for this often
const POLL_MS = 3000;
// How long the start waits for the scenes that are ready to be loaded, see grown()
const GATHER_MS = 4000;
// Every scene has the same number of bytes per second (backend/services/speech/audio.py)
const BYTES_PER_SECOND = 16000;
// The story that is listened to and where, kept in this browser: a closed app comes back to it
const KEY = 'listen';
const SAVE_MS = 5000;

/** A scene within the file that plays. */
interface IPart {
  sceneId: number;
  key: string;  // The audio it is, see key()
  start: number;
  end: number;
}

/**
 * Listening to the story of a chat (docs/stories.md, "Listening"). The server makes the audio of
 * every scene; this service loads those that are ready and plays them as one file, so that the
 * phone can be locked: iOS starts no second file on its own while it is.
 *
 * The file begins with the scene that plays and has all that were loaded when it was put
 * together. Once more are there, the next one is put together where a scene ends.
 */
@Injectable({ providedIn: 'root' })
export class ListenService {
  conversationId: string | null = null;  // The chat the story is from
  story: IStory | null = null;
  failure: string | null = null;  // Why it can't go on: a key under speech.errors
  playing = false;
  waiting = false;  // Plays as soon as it can: the next scene is loading or being made
  script: ISpeechScript | null = null;  // The current scene's
  offset = 0;  // Seconds into the current scene

  private currentId = 0;  // The scene that is read
  private audio: HTMLAudioElement | null = null;
  private url: string | null = null;
  private parts: IPart[] = [];
  private blobs = new Map<string, Blob>();
  private loading = false;
  private waitingSince = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private savedAt = 0;
  private scriptOf = '';

  constructor(private api: ApiService, private speech: SpeechService) {}

  // What is shown

  /** Scenes with something to hear, and while voices are made also those that get them. */
  get scenes(): IStoryScene[] {
    return this.story?.scenes.filter(scene => scene.status === 'voicing' || isReady(scene)) ?? [];
  }

  /** The voices are being made. */
  get making(): boolean {
    return !!this.story?.running && this.story.scenes.some(scene => scene.status === 'voicing');
  }

  get index(): number {
    return this.scenes.findIndex(scene => scene.id === this.currentId);
  }

  get current(): IStoryScene | null {
    return this.scenes[this.index] ?? null;
  }

  /** Seconds of everything that is ready, and how many of them come before the point that is read. */
  get total(): number {
    return this.scenes.reduce((sum, scene) => sum + this.length(scene), 0);
  }

  get played(): number {
    return this.scenes.slice(0, Math.max(0, this.index)).reduce((sum, scene) => sum + this.length(scene), 0) + this.offset;
  }

  get ready(): number {
    return this.scenes.filter(isReady).length;
  }

  // Opening it

  /** Listen to a story from a scene on, or go on where it was. Call it in a tap. */
  start(story: IStory, sceneId = 0, offset = 0): void {
    if (this.conversationId !== story.conversationId) {
      const stored = this.stored();
      this.close();
      this.conversationId = story.conversationId;
      if (stored?.conversationId === story.conversationId) {
        this.currentId = stored.sceneId;
        this.offset = stored.offset;
      }
    }
    this.update(story);
    if (sceneId) this.goTo(sceneId, offset);
    if (!this.playing) this.play();
    this.save();
  }

  /** After a start of the app: the story it was listening to, paused where it was. */
  async restore(): Promise<void> {
    const stored = this.stored();
    if (this.conversationId || !stored) return;
    const id = this.conversationId = stored.conversationId;
    this.currentId = stored.sceneId;
    this.offset = stored.offset;
    await this.ask();
    if (this.conversationId !== id) return;
    // Offline it comes back another time; a story that is gone doesn't
    if (!this.story?.scenes.some(isReady)) this.close(!this.story);
  }

  /** The conversation whose story is listened to, or was when the app was closed. */
  get known(): string | null {
    return this.conversationId ?? this.stored()?.conversationId ?? null;
  }

  /** The story as the server has it now, if it is the one that is listened to. */
  update(story: IStory): void {
    if (this.conversationId !== story.conversationId) return;
    this.take(story);
    this.poll();
    void this.load();
  }

  /** @param keep Remember it and where, for restore(). */
  close(keep = false): void {
    this.pause();
    this.audio?.removeAttribute('src');
    this.replaceUrl(null);
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    this.conversationId = this.story = this.failure = this.script = null;
    this.parts = [];
    this.blobs.clear();
    this.currentId = this.offset = 0;
    this.scriptOf = '';
    if (!keep) this.store(null);
  }

  // Playing it

  toggle(): void {
    if (this.playing || this.waiting) this.pause();
    else this.play();
  }

  play(): void {
    if (!this.current) return;
    this.failure = null;
    if (this.index === this.scenes.length - 1 && this.offset >= this.length(this.current) - 0.2) this.goToFirst();
    const part = this.partOf(this.currentId);
    if (part && !this.outdated()) {
      this.playElement();
    } else if (this.blob(this.current)) {
      this.playFrom(this.currentId, this.offset);
    } else {
      this.unlock();
      this.wait();
      void this.load();
    }
  }

  pause(): void {
    this.waiting = false;
    this.audio?.pause();
    if (this.conversationId) this.save();
  }

  /** Go to a second of the whole story. */
  seek(time: number): void {
    for (const scene of this.scenes.filter(isReady)) {
      const length = this.length(scene);
      if (time < length) return this.goTo(scene.id, time);
      time -= length;
    }
  }

  skip(seconds: number): void {
    this.seek(Math.max(0, Math.min(this.played + seconds, this.total - 0.5)));
  }

  /** The scene before or after; back first goes to the beginning of the one that is read. */
  step(by: 1 | -1): void {
    if (by < 0 && this.offset > 3) return this.goTo(this.currentId, 0);
    const next = this.scenes[this.index + by];
    if (next && isReady(next)) this.goTo(next.id, 0);
    else if (by < 0) this.goTo(this.currentId, 0);
  }

  goTo(sceneId: number, offset: number): void {
    const plays = this.playing || this.waiting;
    const part = this.partOf(sceneId);
    this.currentId = sceneId;
    this.offset = offset;
    this.loadScript();
    if (part && this.audio) {
      this.audio.currentTime = part.start + offset;
    } else {
      this.audio?.pause();
      this.parts = [];
      if (plays) this.play();
    }
    this.save();
  }

  nextRate(rate: number): void {
    this.speech.setRate(rate);
    if (this.audio) this.audio.playbackRate = rate;
  }

  // The server

  private async ask(): Promise<void> {
    const id = this.conversationId;
    if (!id) return;
    try {
      const story = await this.api.getStory(id, this.story?.version);
      if (this.conversationId !== id) return;
      if (story === null) return this.close();
      this.failure = null;
      if (story !== 'same') this.take(story);
    } catch (error) {
      if (this.conversationId !== id) return;
      console.warn('Could not ask how far the story is:', error);  // Again in a moment
    }
    this.poll();
    void this.load();
  }

  /** How far the scenes are. If the one that is up isn't read after all, it goes on with the next. */
  private take(story: IStory): void {
    const before = this.story?.scenes.find(scene => scene.id === this.currentId);
    this.story = story;
    if (this.current) return;
    if (this.playing) this.audio?.pause();
    const next = this.scenes.find(scene => scene.number > (before?.number ?? 0)) ?? (this.waiting ? null : this.scenes[0]);
    if (next) {
      this.currentId = next.id;
      this.offset = 0;
      this.parts = [];
    } else {
      this.waiting = false;
    }
  }

  private poll(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (!this.conversationId || !this.making) return;
    this.timer = setTimeout(() => {
      // Without a look at it nobody needs to know, unless it plays on in the background
      if (!document.hidden || this.playing || this.waiting) void this.ask();
      else this.poll();
    }, POLL_MS);
  }

  /** Load the scenes that are ready, one after the other from the current one on. */
  private async load(): Promise<void> {
    this.loadScript();
    if (this.loading) return;
    const id = this.conversationId;
    this.loading = true;
    try {
      let next: IStoryScene | null;
      while (this.conversationId === id && id && (next = this.nextToLoad())) {
        const blob = await this.api.getStoryAudio(id, next.id, next.audio);
        if (this.conversationId !== id) break;
        this.blobs.set(this.key(next), blob);
        this.grown();
      }
    } catch (error) {
      console.error('Could not load the audio of the story:', error);
      // What is there plays on. Only one who waits for this scene has to know
      if (this.conversationId === id && this.waiting) {
        this.waiting = false;
        this.failure = 'load';
      }
    } finally {
      this.loading = false;
    }
    if (this.conversationId === id) this.grown();
    else if (this.conversationId) void this.load();  // Another story was opened meanwhile
  }

  /** The first scene from the current one on that is ready and not loaded; none after a gap. */
  private nextToLoad(): IStoryScene | null {
    for (const scene of this.scenes.slice(Math.max(0, this.index))) {
      if (!isReady(scene)) return null;
      if (!this.blob(scene)) return scene;
    }
    return null;
  }

  /**
   * A scene was loaded, or all of them are: start, if it waits for that. It starts with all that
   * are ready, if that doesn't take long, since a locked phone plays only this file to its end.
   */
  private grown(): void {
    if (!this.waiting || !this.blob(this.current)) return;
    if (!this.nextToLoad() || Date.now() - this.waitingSince > GATHER_MS) this.playFrom(this.currentId, this.offset);
  }

  /** What the current scene says, not the one's before it while this one is made. */
  private loadScript(): void {
    const scene = this.current;
    const key = scene && isReady(scene) ? this.key(scene) : '';
    if (this.scriptOf === key) return;
    this.scriptOf = key;
    this.script = key ? sceneScript(scene!, this.story!) : null;
  }

  // The file

  private playFrom(sceneId: number, offset: number): void {
    const audio = this.element();
    this.parts = [];
    const files: Blob[] = [];
    let start = 0;
    for (const scene of this.scenes.slice(this.scenes.findIndex(s => s.id === sceneId))) {
      const blob = this.blob(scene);
      if (!blob) break;
      const end = start + blob.size / BYTES_PER_SECOND;
      this.parts.push({ sceneId: scene.id, key: this.key(scene), start, end });
      files.push(blob);
      start = end;
    }
    this.currentId = sceneId;
    this.offset = offset;
    this.replaceUrl(URL.createObjectURL(new Blob(files, { type: 'audio/mpeg' })));
    audio.src = this.url!;
    if (offset > 0) audio.currentTime = offset;
    this.loadScript();
    this.playElement();
  }

  /** The file isn't what there is to hear any more: a scene changed, or more of them are loaded. */
  private outdated(): boolean {
    const from = this.parts.findIndex(part => part.sceneId === this.currentId);
    const last = this.parts[this.parts.length - 1];
    return this.parts.slice(Math.max(0, from)).some(part => {
      const scene = this.scenes.find(s => s.id === part.sceneId);
      return !scene || this.key(scene) !== part.key;
    }) || (!!last && !!this.blob(this.after(last.sceneId)));
  }

  private playElement(): void {
    this.waiting = false;
    const audio = this.element();
    audio.playbackRate = this.speech.rate;
    this.speech.startsPlaying(audio);
    audio.play().catch(error => {
      // A new file before this one began, or a browser that wants another tap
      if (error?.name !== 'AbortError') console.warn('Could not play the story:', error);
    });
    this.updateMediaSession();
  }

  private onTime(): void {
    const audio = this.audio;
    // A file that was just opened is at 0 until it has gone to its place
    if (!audio || audio.ended || audio.seeking || !this.parts.length || this.waiting) return;
    const time = audio.currentTime;
    const part = this.parts.find(p => time < p.end) ?? this.parts[this.parts.length - 1];
    const isNext = part.sceneId !== this.currentId;
    this.currentId = part.sceneId;
    this.offset = time - part.start;
    if (isNext) {
      // Where a scene ends nobody hears that another file goes on. Not in the background, where it may not
      if (this.playing && !document.hidden && this.outdated()) return this.playFrom(part.sceneId, 0);
      this.loadScript();
      this.updateMediaSession();
    }
    if (isNext || Date.now() - this.savedAt > SAVE_MS) this.save();
  }

  private onEnded(): void {
    this.playing = false;
    const next = this.after(this.currentId);
    if (next && this.blob(next)) {
      this.playFrom(next.id, 0);
    } else if (next && (isReady(next) || this.making)) {
      this.currentId = next.id;
      this.offset = 0;
      this.wait();
      void this.load();
    } else {
      this.offset = this.current ? this.length(this.current) : 0;
    }
    this.save();
  }

  private element(): HTMLAudioElement {
    if (!this.audio) {
      const audio = this.audio = new Audio();
      audio.addEventListener('play', () => this.playing = !audio.src.startsWith('data:'));
      audio.addEventListener('pause', () => this.playing = false);
      audio.addEventListener('timeupdate', () => this.onTime());
      audio.addEventListener('ended', () => {
        if (!audio.src.startsWith('data:')) this.onEnded();
      });
      // Safari forgets a position that was set before it knew the file
      audio.addEventListener('loadedmetadata', () => {
        audio.playbackRate = this.speech.rate;
        const part = this.partOf(this.currentId);
        if (part && this.offset > 0 && audio.currentTime < 0.1) audio.currentTime = part.start + this.offset;
      });
      audio.addEventListener('error', () => {
        if (audio.src.startsWith('blob:') && this.parts.length) this.failure = 'load';
      });
    }
    return this.audio;
  }

  /** In a tap, before there is anything to play: Safari lets the element play later. */
  private unlock(): void {
    const audio = this.element();
    this.parts = [];
    audio.src = SILENCE;
    audio.play().catch(() => undefined);
  }

  private wait(): void {
    this.waiting = true;
    this.waitingSince = Date.now();
  }

  /** The buttons of a locked phone, a headset or the keyboard. */
  private updateMediaSession(): void {
    const session = navigator.mediaSession;
    if (!session || !this.story) return;
    session.metadata = new MediaMetadata({
      title: this.current?.title || this.story.title, artist: this.story.title
    });
    const handlers: [MediaSessionAction, () => void][] = [
      ['play', () => this.play()], ['pause', () => this.pause()],
      ['previoustrack', () => this.step(-1)], ['nexttrack', () => this.step(1)]
    ];
    handlers.forEach(([action, handler]) => session.setActionHandler(action, handler));
  }

  // Small things

  private goToFirst(): void {
    this.currentId = this.scenes[0]?.id ?? 0;
    this.offset = 0;
    this.parts = [];
  }

  private after(sceneId: number): IStoryScene | null {
    return this.scenes[this.scenes.findIndex(scene => scene.id === sceneId) + 1] ?? null;
  }

  private partOf(sceneId: number): IPart | null {
    return this.parts.find(part => part.sceneId === sceneId) ?? null;
  }

  private length(scene: IStoryScene): number {
    return isReady(scene) ? scene.duration ?? 0 : 0;
  }

  private key(scene: IStoryScene): string {
    return `${scene.id}/${scene.audio}`;
  }

  private blob(scene: IStoryScene | null): Blob | null {
    return scene ? this.blobs.get(this.key(scene)) ?? null : null;
  }

  private replaceUrl(url: string | null): void {
    if (this.url) URL.revokeObjectURL(this.url);
    this.url = url;
  }

  private save(): void {
    this.savedAt = Date.now();
    if (this.story) this.store({ conversationId: this.conversationId, sceneId: this.currentId, offset: Math.round(this.offset) });
  }

  private store(value: object | null): void {
    try {
      if (value) localStorage.setItem(KEY, JSON.stringify(value));
      else localStorage.removeItem(KEY);
    } catch {
      // Without storage it is only known until the app is closed
    }
  }

  private stored(): { conversationId: string; sceneId: number; offset: number } | null {
    try {
      const stored = JSON.parse(localStorage.getItem(KEY) ?? 'null');
      return typeof stored?.conversationId === 'string' ? {
        conversationId: stored.conversationId, sceneId: Number(stored.sceneId) || 0, offset: Number(stored.offset) || 0
      } : null;
    } catch {
      return null;
    }
  }
}

/** Something of the scene can be heard, and nothing of it is being made right now. */
export function isReady(scene: IStoryScene): boolean {
  return !!scene.duration && scene.status !== 'voicing';
}
