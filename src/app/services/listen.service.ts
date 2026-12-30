import { Injectable } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { IListenSection, IListenState, ISpeechScript } from '../data/models/speech.model';
import { SILENCE } from '../utils/silence';
import { ApiService } from './api.service';
import { SpeechService } from './speech.service';

// While sections are made, how far they are is asked for this often
const POLL_MS = 3000;
// How long the start waits for the sections that are ready to be loaded, see grown()
const GATHER_MS = 4000;
// Every speech has the same number of bytes per second (backend/services/speech/audio.py)
const BYTES_PER_SECOND = 16000;
// The chat that is listened to and where, kept in this browser: a closed app comes back to it
const KEY = 'listen';
const SAVE_MS = 5000;

/** The chat that is listened to. */
export interface IListenedChat {
  conversationId: string;
  name: string;
  first: number;  // The message it begins with, 0: the first one
}

/** A section within the file that plays. */
interface IPart {
  messageId: number;
  start: number;
  end: number;
}

/**
 * Listening to a whole chat (docs/read_aloud.md, "A whole chat"). The server makes the speech of
 * every message; this service loads those that are ready and plays them as one file, so that the
 * phone can be locked: iOS starts no second file on its own while it is.
 *
 * The file begins with the section that plays and has all that were loaded when it was put
 * together. Once more are there, the next one is put together where a section ends.
 */
@Injectable({ providedIn: 'root' })
export class ListenService {
  chat: IListenedChat | null = null;
  state: IListenState | null = null;
  failure: string | null = null;  // Why it can't go on: a key under speech.errors
  playing = false;
  waiting = false;  // Plays as soon as it can: the next section is loading or being made
  script: ISpeechScript | null = null;  // The current section's
  offset = 0;  // Seconds into the current section

  private currentId = 0;  // The message that is read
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

  /** The messages that are read: while they are made all of them, else the ready ones. */
  get sections(): IListenSection[] {
    return this.state?.sections.filter(section => this.state!.making ? !section.leftOut : section.status === 'ready') ?? [];
  }

  get index(): number {
    return this.sections.findIndex(section => section.messageId === this.currentId);
  }

  get current(): IListenSection | null {
    return this.sections[this.index] ?? null;
  }

  /** Seconds of everything that is ready, and how many of them come before the point that is read. */
  get total(): number {
    return this.sections.reduce((sum, section) => sum + this.length(section), 0);
  }

  get played(): number {
    return this.sections.slice(0, Math.max(0, this.index)).reduce((sum, section) => sum + this.length(section), 0) + this.offset;
  }

  get ready(): number {
    return this.sections.filter(section => section.status === 'ready').length;
  }

  get leftOut(): number {
    // Notes to the storyteller have nothing to read: only what should have been read counts
    return this.state?.sections.filter(section => section.leftOut && section.error !== 'empty').length ?? 0;
  }

  // Opening it

  /** Listen to a chat; make: also have the server make what is missing. Call it in a tap. */
  async start(chat: IListenedChat, make: boolean): Promise<void> {
    this.close();
    this.chat = chat;
    this.unlock();
    this.wait();
    await this.ask(() => make
      ? this.api.startListening(chat.conversationId, chat.first)
      : this.api.getListenState(chat.conversationId, chat.first));
    if (this.chat !== chat) return;
    this.save();
    void this.load();
  }

  /** After a start of the app: the chat it was listening to, paused where it was. */
  async restore(): Promise<void> {
    const stored = this.stored();
    if (this.chat || !stored) return;
    const { messageId, offset, ...chat } = stored;
    this.chat = chat;
    this.currentId = messageId;
    this.offset = offset;
    await this.ask(() => this.api.getListenState(chat.conversationId, chat.first));
    if (this.chat !== chat) return;
    if (!this.state) this.close();  // Deleted, or another user's
    else void this.load();
  }

  /** The conversation that is listened to, or was when the app was closed. */
  get conversationId(): string | null {
    return this.chat?.conversationId ?? this.stored()?.conversationId ?? null;
  }

  /** @param keep Remember it and where, for restore(). */
  close(keep = false): void {
    this.pause();
    this.audio?.removeAttribute('src');
    this.replaceUrl(null);
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    this.chat = this.state = this.failure = this.script = null;
    this.parts = [];
    this.blobs.clear();
    this.currentId = this.offset = 0;
    this.scriptOf = '';
    if (!keep) this.store(null);
  }

  /** Have the server make what is missing (after it stopped). */
  async makeRest(): Promise<void> {
    const chat = this.chat;
    if (chat) await this.ask(() => this.api.startListening(chat.conversationId, chat.first));
  }

  /** Make no more; what is ready stays. */
  async stopMaking(): Promise<void> {
    const chat = this.chat;
    if (!chat) return;
    await this.ask(async () => {
      await this.api.stopListening(chat.conversationId);
      return this.api.getListenState(chat.conversationId, chat.first);
    });
  }

  // Playing it

  toggle(): void {
    if (this.playing || this.waiting) this.pause();
    else this.play();
  }

  play(): void {
    if (!this.chat) return;
    this.failure = null;
    if (this.index === this.sections.length - 1 && this.offset >= this.length(this.current!) - 0.2) this.goToFirst();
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
    if (this.chat) this.save();
  }

  /** Go to a second of the whole chat. */
  seek(time: number): void {
    for (const section of this.sections.filter(s => s.status === 'ready')) {
      const length = this.length(section);
      if (time < length) return this.goTo(section.messageId, time);
      time -= length;
    }
  }

  skip(seconds: number): void {
    this.seek(Math.max(0, Math.min(this.played + seconds, this.total - 0.5)));
  }

  /** The message before or after; back first goes to the beginning of the one that is read. */
  step(by: 1 | -1): void {
    if (by < 0 && this.offset > 3) return this.goTo(this.currentId, 0);
    const next = this.sections[this.index + by];
    if (next?.status === 'ready') this.goTo(next.messageId, 0);
    else if (by < 0) this.goTo(this.currentId, 0);
  }

  goTo(messageId: number, offset: number): void {
    const plays = this.playing || this.waiting;
    const part = this.partOf(messageId);
    this.currentId = messageId;
    this.offset = offset;
    void this.loadScript();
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

  private async ask(request: () => Promise<IListenState>): Promise<void> {
    const chat = this.chat;
    try {
      const state = await request();
      if (this.chat !== chat) return;
      this.take(state);
      this.failure = null;
    } catch (error) {
      console.error('Listening to the chat failed:', error);
      if (this.chat !== chat) return;
      this.waiting = false;
      this.failure = this.reason(error);
    }
    this.poll();
  }

  /** How far the sections are. If the one that is up isn't read after all, it goes on with the next. */
  private take(state: IListenState): void {
    this.state = state;
    if (this.playing || this.current) return;
    const next = this.after(this.currentId);
    if (next) {
      this.currentId = next.messageId;
      this.offset = 0;
      this.parts = [];
    } else {
      this.waiting = false;
    }
  }

  private poll(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    const chat = this.chat;
    if (!chat || !this.state?.making) return;
    this.timer = setTimeout(async () => {
      // Without a look at it nobody needs to know, unless it plays on in the background
      if (!document.hidden || this.playing || this.waiting) {
        try {
          const state = await this.api.getListenState(chat.conversationId, chat.first);
          if (this.chat !== chat) return;
          this.take(state);
          void this.load();
        } catch (error) {
          console.warn('Could not ask how far the chat is:', error);  // Again in a moment
        }
      }
      if (this.chat === chat) this.poll();
    }, POLL_MS);
  }

  /** Load the sections that are ready, one after the other from the current one on. */
  private async load(): Promise<void> {
    void this.loadScript();
    if (this.loading) return;
    const chat = this.chat;
    this.loading = true;
    try {
      let next: IListenSection | null;
      while (this.chat === chat && chat && (next = this.nextToLoad())) {
        const blob = await this.api.getSpeechAudio(chat.conversationId, next.messageId, next.madeAt);
        if (this.chat !== chat) break;
        this.blobs.set(this.key(next), blob);
        this.grown();
      }
    } catch (error) {
      console.error('Could not load the speech of the chat:', error);
      // What is there plays on. Only one who waits for this section has to know
      if (this.chat === chat && this.waiting) {
        this.waiting = false;
        this.failure = 'load';
      }
    } finally {
      this.loading = false;
    }
    if (this.chat === chat) this.grown();
    else if (this.chat) void this.load();  // Another chat was opened meanwhile
  }

  /** The first section from the current one on that is ready and not loaded; none after a gap. */
  private nextToLoad(): IListenSection | null {
    for (const section of this.sections.slice(Math.max(0, this.index))) {
      if (section.status !== 'ready') return null;
      if (!this.blob(section)) return section;
    }
    return null;
  }

  /**
   * A section was loaded, or all of them are: start, if it waits for that. It starts with all that
   * are ready, if that doesn't take long, since a locked phone plays only this file to its end.
   */
  private grown(): void {
    if (!this.waiting || !this.blob(this.current)) return;
    if (!this.nextToLoad() || Date.now() - this.waitingSince > GATHER_MS) this.playFrom(this.currentId, this.offset);
  }

  private async loadScript(): Promise<void> {
    const chat = this.chat;
    const section = this.current;
    if (!chat) return;
    if (section?.status !== 'ready') {  // Not the one before it while this one is made
      this.script = null;
      this.scriptOf = '';
      return;
    }
    const key = this.key(section);
    if (this.scriptOf === key) return;
    this.scriptOf = key;
    try {
      const script = await this.api.getSpeechScript(chat.conversationId, section.messageId);
      if (this.scriptOf === key) this.script = script;
    } catch (error) {
      console.error('Could not load the script:', error);
      if (this.scriptOf === key) this.scriptOf = '';
    }
  }

  // The file

  private playFrom(messageId: number, offset: number): void {
    const audio = this.element();
    this.parts = [];
    const files: Blob[] = [];
    let start = 0;
    for (const section of this.sections.slice(this.sections.findIndex(s => s.messageId === messageId))) {
      const blob = this.blob(section);
      if (!blob) break;
      const end = start + blob.size / BYTES_PER_SECOND;
      this.parts.push({ messageId: section.messageId, start, end });
      files.push(blob);
      start = end;
    }
    this.currentId = messageId;
    this.offset = offset;
    this.replaceUrl(URL.createObjectURL(new Blob(files, { type: 'audio/mpeg' })));
    audio.src = this.url!;
    if (offset > 0) audio.currentTime = offset;
    void this.loadScript();
    this.playElement();
  }

  /** More sections are loaded than the file has. */
  private outdated(): boolean {
    const last = this.parts[this.parts.length - 1];
    return !!last && !!this.blob(this.after(last.messageId));
  }

  private playElement(): void {
    this.waiting = false;
    const audio = this.element();
    audio.playbackRate = this.speech.rate;
    this.speech.startsPlaying(audio);
    audio.play().catch(error => {
      // A new file before this one began, or a browser that wants another tap
      if (error?.name !== 'AbortError') console.warn('Could not play the chat:', error);
    });
    this.updateMediaSession();
  }

  private onTime(): void {
    const audio = this.audio;
    // A file that was just opened is at 0 until it has gone to its place
    if (!audio || audio.ended || audio.seeking || !this.parts.length || this.waiting) return;
    const time = audio.currentTime;
    const part = this.parts.find(p => time < p.end) ?? this.parts[this.parts.length - 1];
    const isNext = part.messageId !== this.currentId;
    this.currentId = part.messageId;
    this.offset = time - part.start;
    if (isNext) {
      // Where a section ends nobody hears that another file goes on. Not in the background, where it may not
      if (this.playing && !document.hidden && this.outdated()) return this.playFrom(part.messageId, 0);
      void this.loadScript();
      this.updateMediaSession();
    }
    if (isNext || Date.now() - this.savedAt > SAVE_MS) this.save();
  }

  private onEnded(): void {
    this.playing = false;
    const next = this.after(this.currentId);
    if (next && this.blob(next)) {
      this.playFrom(next.messageId, 0);
    } else if (next && (next.status === 'ready' || this.state?.making)) {
      this.currentId = next.messageId;
      this.offset = 0;
      this.wait();
      void this.load();
    } else {
      this.offset = this.length(this.current!);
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
    if (!session || !this.chat) return;
    session.metadata = new MediaMetadata({
      title: this.chat.name, artist: `${this.index + 1} / ${this.sections.length}`
    });
    const handlers: [MediaSessionAction, () => void][] = [
      ['play', () => this.play()], ['pause', () => this.pause()],
      ['previoustrack', () => this.step(-1)], ['nexttrack', () => this.step(1)]
    ];
    handlers.forEach(([action, handler]) => session.setActionHandler(action, handler));
  }

  // Small things

  private goToFirst(): void {
    this.currentId = this.sections[0]?.messageId ?? 0;
    this.offset = 0;
    this.parts = [];
  }

  private after(messageId: number): IListenSection | null {
    return this.sections.find(section => section.messageId > messageId) ?? null;
  }

  private partOf(messageId: number): IPart | null {
    return this.parts.find(part => part.messageId === messageId) ?? null;
  }

  private length(section: IListenSection): number {
    return section.status === 'ready' ? section.duration ?? 0 : 0;
  }

  private key(section: IListenSection): string {
    return `${section.messageId}/${section.madeAt}`;
  }

  private blob(section: IListenSection | null): Blob | null {
    return section ? this.blobs.get(this.key(section)) ?? null : null;
  }

  private replaceUrl(url: string | null): void {
    if (this.url) URL.revokeObjectURL(this.url);
    this.url = url;
  }

  private reason(error: unknown): string {
    if (!(error instanceof HttpErrorResponse)) return 'failed';
    if (error.status === 0) return 'offline';
    const detail = error.error?.detail;
    return error.status === 400 && typeof detail === 'string' && /^[a-z_]+$/.test(detail) ? detail : 'failed';
  }

  private save(): void {
    this.savedAt = Date.now();
    if (this.chat && this.state) this.store({ ...this.chat, messageId: this.currentId, offset: Math.round(this.offset) });
  }

  private store(value: object | null): void {
    try {
      if (value) localStorage.setItem(KEY, JSON.stringify(value));
      else localStorage.removeItem(KEY);
    } catch {
      // Without storage it is only known until the app is closed
    }
  }

  private stored(): (IListenedChat & { messageId: number; offset: number }) | null {
    try {
      const stored = JSON.parse(localStorage.getItem(KEY) ?? 'null');
      return typeof stored?.conversationId === 'string' ? {
        conversationId: stored.conversationId, name: String(stored.name ?? ''), first: Number(stored.first) || 0,
        messageId: Number(stored.messageId) || 0, offset: Number(stored.offset) || 0
      } : null;
    } catch {
      return null;
    }
  }
}
