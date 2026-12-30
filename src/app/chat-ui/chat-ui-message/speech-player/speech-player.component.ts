import { Component, ElementRef, Input, OnChanges, OnDestroy, ViewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';
import { Message } from '../../../data/objects/message';
import { ISpeech, ISpeechScript } from '../../../data/models/speech.model';
import { ApiService } from '../../../services/api.service';
import { SpeechService } from '../../../services/speech.service';
import { IShownLine, isNarrator, lineAt, shownLines } from './speech-script';

const RATES = [1, 1.25, 1.5, 0.75];

/**
 * A message read aloud (docs/read_aloud.md): how far its speech is, then the player. Below it the
 * script, what the model made of the message: it follows the audio, and a tap on a line goes there.
 */
@Component({
  selector: 'app-speech-player',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatProgressSpinnerModule, TranslateModule],
  templateUrl: './speech-player.component.html',
  styleUrls: ['./speech-player.component.scss']
})
export class SpeechPlayerComponent implements OnChanges, OnDestroy {
  @Input({ required: true }) message!: Message;
  @Input() speech: ISpeech | null = null;
  @Input() failure: string | null = null;  // A key under speech.errors

  @ViewChild('audio') private audioRef?: ElementRef<HTMLAudioElement>;
  @ViewChild('linesBox') private linesRef?: ElementRef<HTMLElement>;

  readonly isNarrator = isNarrator;
  audioUrl: string | null = null;
  playing = false;
  currentTime = 0;
  duration = 0;
  loadError = false;
  private loaded: number | null = null;  // madeAt of the audio that is loaded or loading

  // Seconds the making takes so far, counted on here between the server's answers
  elapsed = 0;
  private begun = 0;
  private clock: ReturnType<typeof setInterval> | null = null;

  script: ISpeechScript | null = null;
  lines: IShownLine[] = [];
  voices: { speaker: string; color: number; voice: string }[] = [];
  current = -1;  // The line that is read now
  scriptError = false;
  private scriptOf: number | null = null;  // madeAt of the script that is loaded or loading

  constructor(private service: SpeechService, private api: ApiService) {}

  get running(): boolean {
    return this.service.isRunning(this.speech);
  }

  /** The part being spoken now, from 1. */
  get part(): number {
    return Math.min((this.speech?.part ?? 0) + 1, this.speech?.parts ?? 1);
  }

  /** How much of the audio is made, in percent; null: one part, so it isn't known. */
  get made(): number | null {
    const { part = 0, parts = 0 } = this.speech ?? {};
    return parts > 1 ? Math.round(100 * part / parts) : null;
  }

  get played(): number {
    return this.duration ? Math.min(100, 100 * this.currentTime / this.duration) : 0;
  }

  get rate(): number {
    return this.service.rate;
  }

  get scriptOpen(): boolean {
    return this.service.scriptOpen;
  }

  /** The message is rewritten: there is a script to show. */
  get hasScript(): boolean {
    return this.speech?.status === 'speaking' || this.speech?.status === 'ready';
  }

  ngOnChanges(): void {
    this.updateClock();
    this.updateScript();
    const madeAt = this.speech?.status === 'ready' ? this.speech.madeAt : null;
    if (madeAt === this.loaded) return;
    this.release();
    this.loaded = madeAt;
    if (madeAt !== null) void this.loadAudio(madeAt);
  }

  ngOnDestroy(): void {
    this.release();
    if (this.clock) clearInterval(this.clock);
  }

  private updateClock(): void {
    if (!this.running) {
      if (this.clock) clearInterval(this.clock);
      this.clock = null;
      return;
    }
    this.begun = Date.now() - 1000 * (this.speech?.elapsed ?? 0);
    const tick = () => this.elapsed = Math.max(0, Math.round((Date.now() - this.begun) / 1000));
    tick();
    this.clock ??= setInterval(tick, 1000);
  }

  /** The whole file at once, so a tap on play starts it right away (iOS plays only in a tap). */
  private async loadAudio(madeAt: number): Promise<void> {
    this.loadError = false;
    this.duration = this.speech?.duration ?? 0;
    try {
      const blob = await this.api.getSpeechAudio(this.message.conversationId, this.message.id!, madeAt);
      if (this.loaded !== madeAt) return;
      this.audioUrl = URL.createObjectURL(blob);
      if (this.service.takeAutoplay(this.message.id!)) {
        // Once the element has the file. A browser that wants a tap first refuses: the player is there
        setTimeout(() => this.audioRef?.nativeElement.play().catch(() => undefined));
      }
    } catch (error) {
      console.error('Could not load the speech:', error);
      if (this.loaded === madeAt) this.loadError = true;
    }
  }

  private release(): void {
    this.audioRef?.nativeElement.pause();
    if (this.audioUrl) URL.revokeObjectURL(this.audioUrl);
    this.audioUrl = null;
    this.loaded = null;
    this.playing = false;
    this.currentTime = 0;
    this.current = -1;
  }

  // The script

  toggleScript(): void {
    this.service.setScriptOpen(!this.scriptOpen);
    this.updateScript();
    if (this.scriptOpen) setTimeout(() => this.showCurrent());
  }

  /** Load the script when it is shown and there is a new one; the last one stays until then. */
  private updateScript(): void {
    if (!this.hasScript) {
      this.script = null;
      this.lines = [];
      this.scriptOf = null;
    } else if (this.scriptOpen && this.scriptOf !== this.speech!.madeAt) {
      void this.loadScript(this.speech!.madeAt);
    }
  }

  private async loadScript(madeAt: number): Promise<void> {
    this.scriptOf = madeAt;
    this.scriptError = false;
    try {
      const script = await this.api.getSpeechScript(this.message.conversationId, this.message.id!);
      if (this.scriptOf !== madeAt) return;
      this.script = script;
      this.lines = shownLines(script);
      this.voices = [];
      for (const { speaker, color } of this.lines) {
        // "George - Warm, Captivating Storyteller": the name is enough here
        const voice = (script.voices[speaker] ?? '').split(' - ')[0];
        if (voice && !this.voices.some(shown => shown.speaker === speaker)) this.voices.push({ speaker, color, voice });
      }
      this.follow();
    } catch (error) {
      console.error('Could not load the script:', error);
      if (this.scriptOf === madeAt) {
        this.scriptError = !this.script;
        this.scriptOf = null;
      }
    }
  }

  retryScript(): void {
    if (this.speech) void this.loadScript(this.speech.madeAt);
  }

  /** Mark the line that is read now, and keep it in sight while the audio plays. */
  private follow(): void {
    const current = this.audioUrl && (this.playing || this.currentTime > 0) ? lineAt(this.lines, this.currentTime) : -1;
    if (current === this.current) return;
    this.current = current;
    if (this.playing) this.showCurrent();
  }

  /** Scrolls only the script's own box, never the chat. */
  private showCurrent(): void {
    const box = this.linesRef?.nativeElement;
    const line = box?.children[this.current] as HTMLElement | undefined;
    if (!box || !line) return;
    box.scrollTo({ top: line.offsetTop - (box.clientHeight - line.offsetHeight) / 2, behavior: 'smooth' });
  }

  playLine(line: IShownLine): void {
    const audio = this.audioRef?.nativeElement;
    if (!audio || line.start === null) return;
    audio.currentTime = line.start;
    if (!this.playing) this.togglePlayback();
  }

  // Making it

  retry(): void {
    if (this.loadError && this.speech?.status === 'ready') {
      this.loaded = this.speech.madeAt;
      void this.loadAudio(this.speech.madeAt);
    } else {
      void this.service.make(this.message);
    }
  }

  again(): void {
    void this.service.make(this.message, true);
  }

  stop(): void {
    void this.service.stop(this.message);
  }

  close(): void {
    this.service.close(this.message);
  }

  // Playing it

  togglePlayback(): void {
    const audio = this.audioRef?.nativeElement;
    if (!audio) return;
    if (this.playing) audio.pause();
    else audio.play().catch(error => console.error('Could not play the speech:', error));
  }

  onPlay(event: Event): void {
    const audio = event.target as HTMLAudioElement;
    audio.playbackRate = this.rate;
    this.playing = true;
    this.service.startsPlaying(audio);
    this.follow();
  }

  onEnded(): void {
    this.playing = false;
    this.currentTime = 0;
    this.current = -1;
  }

  onTimeUpdate(event: Event): void {
    const audio = event.target as HTMLAudioElement;
    if (audio.ended) return;
    this.currentTime = audio.currentTime;
    this.follow();
  }

  onMetadata(event: Event): void {
    const audio = event.target as HTMLAudioElement;
    if (Number.isFinite(audio.duration)) this.duration = audio.duration;
    audio.playbackRate = this.rate;
  }

  seek(event: Event): void {
    this.goTo(Number((event.target as HTMLInputElement).value));
  }

  skip(seconds: number): void {
    this.goTo(this.currentTime + seconds);
  }

  private goTo(time: number): void {
    const audio = this.audioRef?.nativeElement;
    if (!audio) return;
    audio.currentTime = this.currentTime = Math.max(0, Math.min(time, this.duration - 0.1));
    this.follow();
  }

  nextRate(): void {
    this.service.setRate(RATES[(RATES.indexOf(this.rate) + 1) % RATES.length]);
    const audio = this.audioRef?.nativeElement;
    if (audio) audio.playbackRate = this.rate;
  }

  time(seconds: number): string {
    const whole = Number.isFinite(seconds) ? Math.floor(seconds) : 0;
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
  }
}
