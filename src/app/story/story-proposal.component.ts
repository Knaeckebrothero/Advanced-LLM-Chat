import { Component, EventEmitter, Input, Output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { IStoryProposal } from '../data/models/story.model';
import { about } from './story-text';

/**
 * In the builder's chat: voices it wants to have made that cost more than it may spend without
 * asking (docs/stories.md, "What the builder may spend"). Nothing is made before the yes.
 */
@Component({
  selector: 'app-story-proposal',
  standalone: true,
  imports: [MatButtonModule, TranslateModule],
  template: `
    <strong>{{ 'story.proposal.title' | translate }}</strong>
    @if (proposal.scenes.length) {
      <p>{{ (proposal.scenes.length === 1 ? 'story.proposal.scene' : 'story.proposal.scenes') | translate: { scenes: proposal.scenes.join(', ') } }}</p>
    }
    @for (line of proposal.lines; track $index) {
      <p>{{ 'story.proposal.line' | translate: { scene: line.scene } }} <q>{{ line.text }}</q></p>
    }
    <p class="takes">{{ takes }}</p>
    <div>
      <button mat-flat-button color="primary" type="button" [disabled]="busy" (click)="answered.emit(true)">{{ 'story.main.voices' | translate }}</button>
      <button mat-stroked-button type="button" [disabled]="busy" (click)="answered.emit(false)">{{ 'story.proposal.no' | translate }}</button>
    </div>
  `,
  styles: [`
    :host {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin: 4px 0 12px 52px; // Below the text of the answer, beside its avatar
      padding: 12px 14px;
      border: 1px solid var(--theme-primary);
      border-radius: 14px;
      color: var(--theme-text);
      font-size: 14px;
      line-height: 1.5;
    }

    p {
      margin: 0;
      overflow-wrap: anywhere;
    }

    .takes {
      color: var(--theme-text-secondary);
    }

    div {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 6px;
    }

    button {
      min-height: 40px;
      --mdc-outlined-button-label-text-color: var(--theme-text);
    }

    @media (max-width: 768px) {
      :host {
        margin-left: 0; // The avatar is above the text there
      }
    }
  `]
})
export class StoryProposalComponent {
  @Input({ required: true }) proposal!: IStoryProposal;
  @Input() busy = false;
  @Output() answered = new EventEmitter<boolean>();

  constructor(private translate: TranslateService) {}

  /** How much audio it is, and what that takes. */
  get takes(): string {
    const { seconds, credits } = this.proposal;
    const say = (key: string, params: object) => this.translate.instant(`story.proposal.${key}`, params) as string;
    return [
      seconds < 60 ? say('seconds', { seconds: Math.max(1, seconds) }) : say('minutes', { minutes: Math.round(seconds / 60) }),
      credits ? this.translate.instant('story.again.price', { credits: about(credits, this.translate.currentLang) }) : ''
    ].filter(Boolean).join(' · ');
  }
}
