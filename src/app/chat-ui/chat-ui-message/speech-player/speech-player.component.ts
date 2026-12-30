import { Component, ElementRef, Input, OnChanges, OnDestroy, ViewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';
import { Message } from '../../../data/objects/message';
import { ISpeech } from '../../../data/models/speech.model';
import { ApiService } from '../../../services/api.service';
import { SpeechService } from '../../../services/speech.service';

/** A message read aloud (docs/read_aloud.md): how far its speech is, then the player. */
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

  audioUrl: string | null = null;
  playing = false;
  currentTime = 0;
  duration = 0;
  loadError = false;
  private loaded: number | null = null;  // madeAt of the audio that is loaded or loading

  constructor(private service: SpeechService, private api: ApiService) {}

  get running(): boolean {
    return this.service.isRunning(this.speech);
  }

  /** The part being spoken now, from 1. */
  get part(): number {
    return Math.min((this.speech?.part ?? 0) + 1, this.speech?.parts ?? 1);
  }

  ngOnChanges(): void {
    const madeAt = this.speech?.status === 'ready' ? this.speech.madeAt : null;
    if (madeAt === this.loaded) return;
    this.release();
    this.loaded = madeAt;
    if (madeAt !== null) void this.loadAudio(madeAt);
  }

  ngOnDestroy(): void {
    this.release();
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
  }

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

  togglePlayback(): void {
    const audio = this.audioRef?.nativeElement;
    if (!audio) return;
    if (this.playing) audio.pause();
    else audio.play().catch(error => console.error('Could not play the speech:', error));
  }

  onPlay(event: Event): void {
    this.playing = true;
    this.service.startsPlaying(event.target as HTMLAudioElement);
  }

  onTimeUpdate(event: Event): void {
    this.currentTime = (event.target as HTMLAudioElement).currentTime;
  }

  onMetadata(event: Event): void {
    const duration = (event.target as HTMLAudioElement).duration;
    if (Number.isFinite(duration)) this.duration = duration;
  }

  seek(event: Event): void {
    const audio = this.audioRef?.nativeElement;
    if (audio) audio.currentTime = Number((event.target as HTMLInputElement).value);
  }

  time(seconds: number): string {
    const whole = Number.isFinite(seconds) ? Math.floor(seconds) : 0;
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
  }
}
