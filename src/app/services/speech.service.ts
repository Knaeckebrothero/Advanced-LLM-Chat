import { Injectable } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { Message } from '../data/objects/message';
import { ISpeech } from '../data/models/speech.model';
import { ApiService } from './api.service';

// While speech is made, its state is asked for this often
const POLL_MS = 3000;
// A conversation's list is asked for again after this long (another device may have made speech)
const FRESH_MS = 60000;
// The messages whose player is shown, kept in this browser: a closed app comes back to them
const OPEN_KEY = 'speech-open';
const MAX_OPEN = 50;
const RATE_KEY = 'speech-rate';
const SCRIPT_KEY = 'speech-script';

/**
 * Reading messages aloud (docs/read_aloud.md). The server makes the speech on its own, so the app
 * can be closed meanwhile; this service knows how far it is, for the messages that are shown.
 *
 * A conversation's list is loaded when one of its messages first asks, again after a minute and
 * when the app comes back, and every few seconds while something is being made.
 */
@Injectable({ providedIn: 'root' })
export class SpeechService {
  /** The server can read aloud (false: no provider is set up). */
  available = true;
  /** How fast speech plays, and whether the script is shown below the players: kept in this browser. */
  rate = Number(this.stored(RATE_KEY)) || 1;
  scriptOpen = this.stored(SCRIPT_KEY) === 'true';

  private lists = new Map<string, Map<number, ISpeech>>();
  private loadedAt = new Map<string, number>();
  private loading = new Set<string>();
  // Counts what changed here, so an answer that was on its way meanwhile doesn't undo it
  private changes = 0;
  private timers = new Map<string, ReturnType<typeof setTimeout>>();
  // Why the server didn't take a request, by message
  private refused = new Map<number, string>();
  private open = new Set<number>(this.storedOpen());
  // Asked for since the app started: it starts to play once it is ready
  private waiting = new Set<number>();
  private playing: HTMLAudioElement | null = null;

  constructor(private api: ApiService) {
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) this.loadedAt.clear();
    });
  }

  /** The speech of a message; null without one. */
  of(message: Message): ISpeech | null {
    const conversationId = message.conversationId;
    if (!conversationId || conversationId === '0' || !message.id || message.id < 0) return null;
    if (Date.now() - (this.loadedAt.get(conversationId) ?? 0) > FRESH_MS) void this.load(conversationId);
    return this.lists.get(conversationId)?.get(message.id) ?? null;
  }

  /** Why the last request for a message failed: a key under speech.errors. */
  failure(message: Message): string | null {
    const speech = this.of(message);
    return this.refused.get(message.id!) ?? (speech?.status === 'failed' ? speech.error || 'failed' : null);
  }

  isRunning(speech: ISpeech | null): boolean {
    return speech?.status === 'rewriting' || speech?.status === 'speaking';
  }

  /** The player is shown: speech is being made, or it was asked for and not closed since. */
  isShown(message: Message): boolean {
    const speech = this.of(message);
    // While a whole chat is made, its messages don't open their players one after the other
    return (this.isRunning(speech) && !speech!.forChat) || this.refused.has(message.id!) || (!!speech && this.open.has(message.id!));
  }

  /** A tap on "read aloud": shows the player, and makes the speech if there is none; closes it again. */
  async toggle(message: Message): Promise<void> {
    if (this.isShown(message)) {
      this.close(message);
    } else if (this.of(message)?.status === 'ready') {
      this.waiting.add(message.id!);
      this.setOpen(message.id!, true);
    } else {
      await this.make(message);
    }
  }

  /** Make the speech; again: in place of the one there is. */
  async make(message: Message, again = false): Promise<void> {
    const id = message.id!;
    this.refused.delete(id);
    this.waiting.add(id);
    this.setOpen(id, true);
    try {
      this.put(message.conversationId, await this.api.startSpeech(message.conversationId, id, again));
    } catch (error) {
      this.refused.set(id, this.reason(error));
      this.waiting.delete(id);
    }
  }

  /** Stop making the speech. */
  async stop(message: Message): Promise<void> {
    this.close(message);
    try {
      await this.api.deleteSpeech(message.conversationId, message.id!);
      this.lists.get(message.conversationId)?.delete(message.id!);
      this.changes++;
    } catch (error) {
      this.refused.set(message.id!, this.reason(error));
    }
  }

  close(message: Message): void {
    this.refused.delete(message.id!);
    this.waiting.delete(message.id!);
    this.setOpen(message.id!, false);
  }

  /** The message has another text: the server deleted its speech. */
  changed(message: Message): void {
    this.close(message);
    this.changes++;
    this.lists.get(message.conversationId)?.delete(message.id!);
    this.loadedAt.delete(message.conversationId);
  }

  /** Whether the speech was asked for since the app started and is to play now; only once. */
  takeAutoplay(messageId: number): boolean {
    return this.waiting.delete(messageId);
  }

  /** An audio starts to play: the one before it pauses. */
  startsPlaying(audio: HTMLAudioElement): void {
    if (this.playing && this.playing !== audio) this.playing.pause();
    this.playing = audio;
  }

  setRate(rate: number): void {
    this.rate = rate;
    this.store(RATE_KEY, String(rate));
  }

  setScriptOpen(open: boolean): void {
    this.scriptOpen = open;
    this.store(SCRIPT_KEY, String(open));
  }

  private put(conversationId: string, speech: ISpeech): void {
    let list = this.lists.get(conversationId);
    if (!list) this.lists.set(conversationId, list = new Map());
    list.set(speech.messageId, speech);
    this.changes++;
    this.poll(conversationId);
  }

  private async load(conversationId: string): Promise<void> {
    if (this.loading.has(conversationId)) return;
    this.loading.add(conversationId);
    this.loadedAt.set(conversationId, Date.now());
    const changes = this.changes;
    try {
      const { available, speech } = await this.api.getSpeech(conversationId);
      this.available = available;
      if (this.changes === changes) {
        this.lists.set(conversationId, new Map(speech.map(entry => [entry.messageId, entry])));
      } else {
        this.loadedAt.delete(conversationId);  // Out of date already: asked for again
      }
    } catch (error) {
      console.warn('Could not load the speech of the conversation:', error);
    } finally {
      this.loading.delete(conversationId);
      this.poll(conversationId);
    }
  }

  /** Ask again in a moment while speech of the conversation is being made. */
  private poll(conversationId: string): void {
    const running = [...(this.lists.get(conversationId)?.values() ?? [])].some(speech => this.isRunning(speech));
    if (!running || this.timers.has(conversationId)) return;
    this.timers.set(conversationId, setTimeout(() => {
      this.timers.delete(conversationId);
      // A hidden page doesn't ask; it does once it is seen again
      if (document.hidden) this.poll(conversationId);
      else void this.load(conversationId);
    }, POLL_MS));
  }

  private reason(error: unknown): string {
    if (!(error instanceof HttpErrorResponse)) return 'failed';
    if (error.status === 0) return 'offline';
    if (error.status === 429) return 'limit';
    const detail = error.error?.detail;
    return error.status === 400 && typeof detail === 'string' && /^[a-z_]+$/.test(detail) ? detail : 'failed';
  }

  private setOpen(messageId: number, open: boolean): void {
    this.open.delete(messageId);
    if (open) this.open.add(messageId);
    this.store(OPEN_KEY, JSON.stringify([...this.open].slice(-MAX_OPEN)));
  }

  private store(key: string, value: string): void {
    try {
      localStorage.setItem(key, value);
    } catch {
      // Without storage it is only known until the app is closed
    }
  }

  private stored(key: string): string | null {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  }

  private storedOpen(): number[] {
    try {
      const stored = JSON.parse(this.stored(OPEN_KEY) ?? '[]');
      return Array.isArray(stored) ? stored.filter(id => typeof id === 'number') : [];
    } catch {
      return [];
    }
  }
}
