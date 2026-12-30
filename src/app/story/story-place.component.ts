import { Component, Input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule } from '@ngx-translate/core';
import { IStoryPlace } from '../data/models/story.model';

/** What a message to the builder is about: "Scene 2, line 6", or how many marks go with it. */
@Component({
  selector: 'app-story-place',
  standalone: true,
  imports: [MatIconModule, TranslateModule],
  template: `
    @if (place.number) {
      <mat-icon aria-hidden="true">place</mat-icon>
      <span>{{ (place.line === undefined ? 'story.place.scene' : 'story.place.line') | translate: { number: place.number, line: (place.line ?? 0) + 1 } }}</span>
    }
    @if (place.marks) {
      <mat-icon aria-hidden="true" class="is-mark">flag</mat-icon>
      <span>{{ (place.marks === 1 ? 'story.mark.one' : 'story.mark.some') | translate: { count: place.marks } }}</span>
    }
  `,
  styles: [`
    :host {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      font-size: 13px;
      line-height: 1.4;
      font-variant-numeric: tabular-nums;
      color: var(--theme-text-secondary);
    }

    mat-icon {
      flex: none;
      width: 16px;
      height: 16px;
      font-size: 16px;
    }

    .is-mark {
      color: var(--theme-mark);
    }
  `]
})
export class StoryPlaceComponent {
  @Input({ required: true }) place!: IStoryPlace;
}
