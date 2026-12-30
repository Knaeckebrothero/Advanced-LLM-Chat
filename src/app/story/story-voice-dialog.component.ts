import { AfterViewInit, Component, ElementRef, Inject, OnDestroy } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { firstValueFrom } from 'rxjs';
import { describeHttpError } from '../catalog-admin/catalog-admin.utils';
import { ISpeechVoice, VoiceKind } from '../data/models/speech.model';
import { IStory, IStoryCast, IStoryCastChange, IStoryCastMember, IStoryVoicePrice } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { VoiceSampler } from '../utils/voice-sampler';
import { about, codeOf, errorKey, voiceName } from './story-text';

interface VoiceQuestion {
  story: IStory;
  cast: IStoryCast;
  member: IStoryCastMember;
}

const wordsOf = (text: string) => text.toLocaleLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];

/**
 * Pick another voice for somebody in a story (docs/stories.md, "The cast"): listen to samples, hear
 * one with a line of theirs, and see what it takes before anything is changed.
 */
@Component({
  selector: 'app-story-voice-dialog',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatIconModule, MatProgressSpinnerModule, TranslateModule],
  templateUrl: './story-voice-dialog.component.html',
  styleUrls: ['./story-voice-dialog.component.scss']
})
export class StoryVoiceDialogComponent implements AfterViewInit, OnDestroy {
  readonly member: IStoryCastMember;
  readonly kinds: VoiceKind[];
  readonly sampler = new VoiceSampler();
  words = '';
  kind: VoiceKind | null = null;
  voice: string;
  manner: string;
  price: IStoryVoicePrice | null = null;  // Of the picked voice, null while it isn't known
  error = '';
  private others = new Map<string, string[]>();  // Who else speaks with a voice

  constructor(
    @Inject(MAT_DIALOG_DATA) readonly question: VoiceQuestion,
    private ref: MatDialogRef<StoryVoiceDialogComponent, IStoryCastChange>,
    private api: ApiService,
    private translate: TranslateService,
    private host: ElementRef<HTMLElement>
  ) {
    const { cast, member } = question;
    this.member = member;
    this.voice = member.voice;
    this.manner = member.manner ?? '';
    this.kinds = (['female', 'male'] as const).filter(kind => cast.voices.some(voice => voice.kind === kind));
    for (const who of cast.characters) {
      if (who !== member) this.others.set(who.voice, [...this.others.get(who.voice) ?? [], who.name]);
    }
  }

  ngAfterViewInit(): void {
    this.host.nativeElement.querySelector('.is-picked')?.scrollIntoView({ block: 'center' });
  }

  ngOnDestroy(): void {
    this.sampler.close();
  }

  /** Those whose name or description has all the words, or words that begin so. */
  get voices(): ISpeechVoice[] {
    const wanted = wordsOf(this.words);
    return this.question.cast.voices.filter(voice => {
      if (this.kind && voice.kind !== this.kind) return false;
      const has = wordsOf(`${voice.name} ${voice.description}`);
      return wanted.every(word => has.some(one => one.startsWith(word)));
    });
  }

  get picked(): ISpeechVoice | undefined {
    return this.question.cast.voices.find(voice => voice.id === this.voice);
  }

  /** The picked voice's name, short enough for a button. */
  get pickedName(): string {
    return this.picked ? voiceName(this.picked).name : '';
  }

  /** Who else speaks with a voice. */
  speaks(voice: ISpeechVoice): string {
    return (this.others.get(voice.id) ?? []).join(', ');
  }

  get isNew(): boolean {
    return this.voice !== this.member.voice;
  }

  get changed(): boolean {
    return this.isNew || this.manner.trim() !== (this.member.manner ?? '');
  }

  async pick(voice: ISpeechVoice): Promise<void> {
    this.voice = voice.id;
    this.price = null;
    this.error = '';
    if (!this.isNew) return;
    try {
      const price = await this.api.getStoryVoicePrice(this.question.story.conversationId, this.member.name, voice.id);
      if (this.voice === voice.id) this.price = price;
    } catch (error) {
      if (this.voice === voice.id) this.error = this.describe(error);
    }
  }

  /** What the voice takes, before it is theirs. */
  get takes(): string {
    if (!this.isNew || this.error) return '';
    if (!this.price) return this.translate.instant('story.cast.counting');
    const { characters, credits, scenes } = this.price;
    if (!characters) return this.translate.instant('story.cast.free');
    return this.translate.instant(`story.cast.${credits ? 'price' : 'takes'}${scenes === 1 ? 'One' : ''}`, {
      name: this.name, scenes, credits: credits ? about(credits, this.translate.currentLang) : ''
    });
  }

  get name(): string {
    return this.member.role === 'narrator' ? this.translate.instant('speech.narrator') : this.member.name;
  }

  playSample(voice: string): Promise<void> {
    return this.play(voice, () => this.api.getStoryVoiceSample(this.question.story.conversationId, voice));
  }

  /** The key of the trial of a voice, which is loaded, and paid, once. */
  get trialKey(): string {
    return `trial/${this.voice}`;
  }

  /** About what it costs to hear the line, '' if that isn't known or it was paid already. */
  get trialPrice(): string {
    const each = this.question.story.creditsPerCharacter;
    if (!each || this.sampler.has(this.trialKey)) return '';
    return about(Math.max(1, Math.round(this.member.trial.text.length * each)), this.translate.currentLang);
  }

  /** Hear one of their lines with the voice. */
  playTrial(): Promise<void> {
    const { voice } = this, { scene, line } = this.member.trial;
    return this.play(this.trialKey, () => this.api.tryStoryVoice(this.question.story.conversationId, { scene, line, voice }));
  }

  private async play(key: string, load: () => Promise<Blob>): Promise<void> {
    this.error = '';
    const error = await this.sampler.play(key, load);
    if (!error) return;
    const code = await codeOf(error);
    this.error = code === 'refused' ? this.translate.instant('story.cast.refused')
      : code ? this.translate.instant(errorKey(code)) : this.describe(error);
  }

  private describe(error: unknown): string {
    return this.translate.instant('story.failed', { error: describeHttpError(error, this.translate) });
  }

  save(): void {
    const manner = this.manner.trim();
    this.ref.close({
      name: this.member.name, ...(this.isNew && { voice: this.voice }), ...(manner !== (this.member.manner ?? '') && { manner })
    });
  }
}

/** Ask for another voice for somebody; undefined if it stays as it is. */
export async function askForVoice(dialog: MatDialog, question: VoiceQuestion): Promise<IStoryCastChange | undefined> {
  const ref = dialog.open<StoryVoiceDialogComponent, VoiceQuestion, IStoryCastChange>(StoryVoiceDialogComponent, {
    data: question, panelClass: 'catalog-dialog-panel', backdropClass: 'custom-backdrop', maxWidth: '95vw', width: '560px', autoFocus: 'dialog'
  });
  return firstValueFrom(ref.afterClosed());
}
