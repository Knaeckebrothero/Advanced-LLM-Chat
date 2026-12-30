import { Component, Input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule } from '@ngx-translate/core';
import { IStoryMark } from '../data/models/story.model';

/** At a marked line: the flag with what is wrong, or that there is another take of it now. */
@Component({
  selector: 'app-story-mark',
  standalone: true,
  imports: [MatIconModule, TranslateModule],
  template: `
    @if (mark.changed) {
      {{ (spoken ? 'story.mark.newTake' : 'story.mark.newText') | translate }}
    } @else {
      @if (mark.reason) { {{ 'story.mark.' + mark.reason | translate }} }
      <mat-icon role="img" [attr.aria-label]="'story.mark.marked' | translate">flag</mat-icon>
    }
  `,
  styles: [`
    :host {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      float: inline-end;
      max-width: 45%;
      min-height: 24px;
      margin-inline-start: 10px;
      font-size: 13px;
      line-height: 1.3;
      color: var(--theme-mark);
    }

    :host(.is-changed) {
      color: var(--theme-primary);
    }

    mat-icon {
      flex: none;
      width: 18px;
      height: 18px;
      font-size: 18px;
    }
  `],
  host: { '[class.is-changed]': '!!mark.changed' }
})
export class StoryMarkComponent {
  @Input({ required: true }) mark!: IStoryMark;
  @Input() spoken = true;  // The line has a voice
}
