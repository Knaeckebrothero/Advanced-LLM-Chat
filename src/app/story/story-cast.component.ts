import { Component, EventEmitter, Input, OnChanges, OnDestroy, Output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { describeHttpError } from '../catalog-admin/catalog-admin.utils';
import { ISpeechVoice } from '../data/models/speech.model';
import { IStory, IStoryCast, IStoryCastChange, IStoryCastMember, IStoryVoicePrice } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { ListenService } from '../services/listen.service';
import { VoiceSampler } from '../utils/voice-sampler';
import { about, speakerColor, voiceName } from './story-text';
import { askForVoice } from './story-voice-dialog.component';

/**
 * Who speaks in the story with which voice (docs/stories.md, "The cast"): each with a sample of the
 * voice, and another one to pick.
 */
@Component({
  selector: 'app-story-cast',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatProgressSpinnerModule, TranslateModule],
  templateUrl: './story-cast.component.html',
  styleUrls: ['./story-cast.component.scss']
})
export class StoryCastComponent implements OnChanges, OnDestroy {
  @Input({ required: true }) story!: IStory;
  @Input() busy = false;
  @Output() changed = new EventEmitter<IStoryCastChange>();
  /** The agent's voices are to speak again. */
  @Output() forgotten = new EventEmitter<void>();

  cast: IStoryCast | null = null;
  error = '';
  agentsPrice: IStoryVoicePrice | null = null;  // Of the agent's voices, once it is known
  readonly nameOf = voiceName;
  readonly sampler = new VoiceSampler();
  private asked = '';  // The version of the cast that was asked for last

  constructor(
    private api: ApiService,
    private translate: TranslateService,
    private dialog: MatDialog,
    private listen: ListenService
  ) {}

  ngOnChanges(): void {
    if (this.story.castVersion !== this.asked) void this.load();
  }

  ngOnDestroy(): void {
    this.sampler.close();
  }

  async load(): Promise<void> {
    const { conversationId, castVersion } = this.story;
    this.asked = castVersion;
    this.error = '';
    try {
      const cast = await this.api.getStoryCast(conversationId);
      if (this.asked !== castVersion) return;
      this.cast = cast;
      this.agentsPrice = null;
      if (!cast.own) return;
      const price = await this.api.getStoryVoicePrice(conversationId);
      if (this.asked === castVersion) this.agentsPrice = price;
    } catch (error) {
      if (this.asked === castVersion && !this.cast) this.error = describeHttpError(error, this.translate);
      console.warn('The cast of the story is not known:', error);
    }
  }

  voiceOf(member: IStoryCastMember): ISpeechVoice | undefined {
    return this.cast?.voices.find(voice => voice.id === member.voice);
  }

  colorOf(member: IStoryCastMember): number {
    return speakerColor(this.story, member.name);
  }

  /** What it costs to go back to the agent's voices, '' if nothing or if that isn't known. */
  get agentsCredits(): string {
    const credits = this.agentsPrice?.credits;
    return credits ? about(credits, this.translate.currentLang) : '';
  }

  async playSample(member: IStoryCastMember): Promise<void> {
    this.listen.pause();
    this.error = '';
    const error = await this.sampler.play(member.voice, () => this.api.getStoryVoiceSample(this.story.conversationId, member.voice));
    if (error) this.error = describeHttpError(error, this.translate);
  }

  async pick(member: IStoryCastMember): Promise<void> {
    this.sampler.stop();
    this.listen.pause();
    const change = await askForVoice(this.dialog, { story: this.story, cast: this.cast!, member });
    if (change) this.changed.emit(change);
  }
}
