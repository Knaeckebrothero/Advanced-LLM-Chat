import { Component, EventEmitter, Input, Output } from '@angular/core';
import { TranslateModule } from '@ngx-translate/core';
import { StoryMarkReason } from '../data/models/story.model';

const REASONS: StoryMarkReason[] = ['loud', 'quiet', 'voice', 'tone', 'words'];

/** What is wrong with a marked line, in a tap. */
@Component({
  selector: 'app-story-reasons',
  standalone: true,
  imports: [TranslateModule],
  template: `
    @for (one of reasons; track one) {
      <button type="button" [attr.aria-pressed]="one === reason" (click)="picked.emit(one === reason ? null : one)">{{ 'story.mark.' + one | translate }}</button>
    }
  `,
  styles: [`
    :host {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }

    button {
      min-height: 40px;
      padding: 0 13px;
      border: 1px solid var(--theme-border);
      border-radius: 20px;
      background: transparent;
      color: var(--theme-text);
      font: inherit;
      font-size: 14px;
      cursor: pointer;
    }

    button[aria-pressed='true'] {
      border-color: var(--theme-mark);
      background: var(--theme-mark);
      color: var(--theme-mark-contrast);
    }

    button:focus-visible {
      outline: 2px solid var(--theme-primary);
      outline-offset: 1px;
    }
  `],
  host: { role: 'group', '[attr.aria-label]': 'label' }
})
export class StoryReasonsComponent {
  @Input() reason: StoryMarkReason | null | undefined = null;
  @Input() label = '';
  @Output() picked = new EventEmitter<StoryMarkReason | null>();
  readonly reasons = REASONS;
}
