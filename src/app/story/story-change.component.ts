import { Component, EventEmitter, Input, Output } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule } from '@ngx-translate/core';
import { IChangedScene, IStory, IStoryChange } from '../data/models/story.model';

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
      @for (scene of named; track $index; let last = $last) {
        <span>@if (isThere(scene)) {<button type="button" (click)="shown.emit(scene.id)">{{ scene.number }}. {{ scene.title }}</button>} @else {{{ scene.number }}. {{ scene.title }}}@if (scene.how !== 'changed') { ({{ 'story.builder.' + scene.how | translate }})}@if (!last || more || change.notes || change.title) {,&ngsp;}</span>
      }
      @if (more) {
        <span>{{ 'story.builder.more' | translate: { count: more } }}@if (change.notes || change.title) {,&ngsp;}</span>
      }
      @if (change.notes) {
        <span><button type="button" (click)="shown.emit('notes')">{{ 'story.notes' | translate }}</button>@if (change.title) {,&ngsp;}</span>
      }
      @if (change.title) {
        <span>{{ 'story.builder.titleOf' | translate }}</span>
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
export class StoryChangeComponent {
  @Input({ required: true }) change!: IStoryChange;
  @Input({ required: true }) story!: IStory;
  @Input() busy = false;

  /** Show a scene (its id) or the notes on the page. */
  @Output() shown = new EventEmitter<number | 'notes'>();
  /** Take it back, or bring it back. */
  @Output() turned = new EventEmitter<void>();

  get named(): IChangedScene[] {
    return this.change.scenes.slice(0, NAMED);
  }

  get more(): number {
    return this.change.scenes.length - this.named.length;
  }

  isThere(scene: IChangedScene): boolean {
    return this.story.scenes.some(one => one.id === scene.id);
  }
}
