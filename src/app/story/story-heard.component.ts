import { Component, Input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule } from '@ngx-translate/core';
import { IStory } from '../data/models/story.model';
import { ListenService } from '../services/listen.service';
import { StoryHost } from './story-host';
import { wordsOf } from './story-places';

/** The player in a row, at the top of the builder where that lies over the page: the line that is heard. */
@Component({
  selector: 'app-story-heard',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, TranslateModule],
  template: `
    @if (page.heard; as heard) {
      <button mat-icon-button type="button" (click)="toggle()"
        [attr.aria-label]="(listen.playing || listen.waiting ? 'speech.pause' : 'speech.play') | translate">
        <mat-icon>{{ listen.playing || listen.waiting ? 'pause' : 'play_arrow' }}</mat-icon>
      </button>
      <span>{{ 'story.place.line' | translate: { number: heard.scene.number, line: heard.line + 1 } }}: {{ words(heard.scene.lines[heard.line]) }}</span>
    }
  `,
  styles: [`
    :host {
      display: flex;
      flex: none;
      align-items: center;
      gap: 4px;
      padding: 2px 12px 2px 6px;
      border-bottom: 1px solid var(--theme-border);
      font-size: 14px;
      color: var(--theme-text-secondary);
    }

    :host:empty,
    :host:not(:has(button)) {
      display: none;
    }

    button {
      flex: none;
      color: var(--theme-text);
    }

    span {
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
  `]
})
export class StoryHeardComponent {
  @Input({ required: true }) story!: IStory;
  readonly words = wordsOf;

  constructor(readonly listen: ListenService, readonly page: StoryHost) {}

  toggle(): void {
    if (this.listen.conversationId === this.story.conversationId) this.listen.toggle();
    else this.listen.start(this.story);
  }
}
