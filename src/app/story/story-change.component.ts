import { Component, EventEmitter, Input, OnChanges, Output } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { isNarrator } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { IStory, IStoryChange } from '../data/models/story.model';

// So many scenes are named, of more only the number
const NAMED = 3;

/**
 * Under an answer of the builder: what it changed in the story, each to be shown on the page, and
 * the way back (docs/stories.md, "Taking something back").
 */
@Component({
  selector: 'app-story-change',
  standalone: true,
  imports: [MatIconModule, TranslateModule],
  template: `
    <mat-icon aria-hidden="true">{{ change.takenBack ? 'undo' : 'edit_note' }}</mat-icon>
    <p>
      {{ (change.takenBack ? 'story.builder.takenBack' : 'story.builder.changed') | translate }}&ngsp;
      @for (one of items; track $index; let last = $last) {
        <span>@if (one.shows) {<button type="button" (click)="shown.emit(one.shows)">{{ one.text }}</button>} @else {{{ one.text }}}{{ one.how }}@if (!last) {,&ngsp;}</span>
      }
    </p>
    <button type="button" class="back" [disabled]="busy" (click)="turned.emit()">{{ (change.takenBack ? 'story.builder.bringBack' : 'story.undo') | translate }}</button>
  `,
  styles: [`
    :host {
      display: flex;
      align-items: flex-start;
      gap: 8px;
      margin: 0 0 8px 52px; // Below the text of the answer, beside its avatar
      padding: 6px 6px 6px 10px;
      border: 1px solid var(--theme-border);
      border-radius: 10px;
      color: var(--theme-text-secondary);
      font-size: 13px;
      line-height: 1.5;
    }

    mat-icon {
      flex: none;
      width: 18px;
      height: 18px;
      margin-top: 7px;
      font-size: 18px;
    }

    p {
      flex: 1;
      min-width: 0;
      margin: 6px 0;
      overflow-wrap: anywhere;
    }

    button {
      padding: 0;
      border: 0;
      border-radius: 4px;
      background: transparent;
      color: var(--theme-link);
      font: inherit;
      text-align: start;
      cursor: pointer;

      &:focus-visible {
        outline: 2px solid var(--theme-primary);
        outline-offset: 2px;
      }

      &:hover {
        text-decoration: underline;
      }

      &:disabled {
        opacity: 0.5;
        cursor: default;
        text-decoration: none;
      }
    }

    .back {
      flex: none;
      min-height: 32px;
      padding: 0 8px;
      font-weight: 600;
    }

    @media (max-width: 768px) {
      :host {
        margin-left: 0; // The avatar is above the text there
      }

      .back {
        min-height: 40px;
      }

      p,
      mat-icon {
        margin-top: 10px;
      }
    }
  `]
})
export class StoryChangeComponent implements OnChanges {
  @Input({ required: true }) change!: IStoryChange;
  @Input({ required: true }) story!: IStory;
  @Input() busy = false;

  /** Show a scene (its id), the notes or the voices on the page. */
  @Output() shown = new EventEmitter<number | 'notes' | 'voices'>();
  /** Take it back, or bring it back. */
  @Output() turned = new EventEmitter<void>();

  /** What it changed, as it is said; shows: what a tap on it shows on the page. */
  items: { text: string; how: string; shows: number | 'notes' | 'voices' | null }[] = [];

  constructor(private translate: TranslateService) {}

  ngOnChanges(): void {
    const { scenes, notes, voices, title } = this.change;
    const say = (key: string, params = {}) => this.translate.instant(key, params) as string;
    this.items = scenes.slice(0, NAMED).map(({ id, number, title: name, how }) => ({
      text: `${number}. ${name}`, how: how === 'changed' ? '' : ` (${say(`story.builder.${how}`)})`,
      shows: this.story.scenes.some(one => one.id === id) ? id : null
    }));
    const more = scenes.length - NAMED;
    if (more > 0) this.items.push({ text: say('story.builder.more', { count: more }), how: '', shows: null });
    if (voices.length) {
      const names = voices.map(name => isNarrator(name) ? say('speech.narrator') : name).join(', ');
      this.items.push({ text: say('story.builder.voicesOf', { names }), how: '', shows: 'voices' });
    }
    if (notes) this.items.push({ text: say('story.notes'), how: '', shows: 'notes' });
    if (title) this.items.push({ text: say('story.builder.titleOf'), how: '', shows: null });
  }
}
