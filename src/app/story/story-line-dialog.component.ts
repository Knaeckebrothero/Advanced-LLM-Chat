import { Component, Inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { firstValueFrom } from 'rxjs';

/** A line that is to have other words. */
interface LineQuestion {
  scene: number;  // Their numbers, from 1
  line: number;
  speaker: string;
  text: string;
  canSpeak: boolean;  // It has a voice, so the new words can get one right away
  price: (text: string) => string;  // About what that costs, '' if that isn't known
}

export interface LineAnswer {
  text: string;
  speak: boolean;
}

/** Edit a single line of a scene, and have it spoken with its new words. */
@Component({
  selector: 'app-story-line-dialog',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatDialogModule, TranslateModule],
  template: `
    <h2 mat-dialog-title>{{ 'story.line.title' | translate: { scene: question.scene, line: question.line } }}</h2>
    <mat-dialog-content>
      <label class="line-edit">
        <strong>{{ question.speaker }}</strong>
        <textarea rows="4" [(ngModel)]="text" cdkFocusInitial spellcheck="true"></textarea>
        <small>{{ 'story.line.hint' | translate }}</small>
      </label>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close>{{ 'catalog.common.cancel' | translate }}</button>
      <button mat-stroked-button type="button" [disabled]="!changed" (click)="save(false)">{{ 'story.save' | translate }}</button>
      @if (question.canSpeak) {
        @let credits = question.price(text);
        <button mat-flat-button type="button" color="primary" [disabled]="!changed" (click)="save(true)">
          {{ (credits ? 'story.line.saveAndSpeakFor' : 'story.line.saveAndSpeak') | translate: { credits } }}
        </button>
      }
    </mat-dialog-actions>
  `,
  styles: [`
    .line-edit {
      display: flex;
      flex-direction: column;
      gap: 8px;
      color: var(--theme-text);
    }

    textarea {
      width: 100%;
      box-sizing: border-box;
      padding: 10px 12px;
      border: 1px solid var(--theme-border);
      border-radius: 12px;
      background: var(--theme-input-bg);
      color: var(--theme-text);
      font: 400 16px/1.5 Roboto, sans-serif;
      resize: vertical;
    }

    textarea:focus-visible {
      outline: 2px solid var(--theme-primary);
      outline-offset: -1px;
    }

    small {
      font-size: 13px;
      line-height: 1.45;
      color: var(--theme-text-secondary);
    }

    mat-dialog-actions {
      flex-wrap: wrap;
      gap: 8px;
    }
  `]
})
export class StoryLineDialogComponent {
  text: string;

  constructor(
    @Inject(MAT_DIALOG_DATA) readonly question: LineQuestion,
    private ref: MatDialogRef<StoryLineDialogComponent, LineAnswer>
  ) {
    this.text = question.text;
  }

  get changed(): boolean {
    return !!this.text.trim() && this.text.trim() !== this.question.text;
  }

  save(speak: boolean): void {
    this.ref.close({ text: this.text.trim(), speak });
  }
}

/** Ask for the new words of a line; undefined if it stays as it is. */
export async function askForLine(dialog: MatDialog, question: LineQuestion): Promise<LineAnswer | undefined> {
  const ref = dialog.open<StoryLineDialogComponent, LineQuestion, LineAnswer>(StoryLineDialogComponent, {
    data: question, panelClass: 'catalog-dialog-panel', backdropClass: 'custom-backdrop', maxWidth: '95vw', width: '520px'
  });
  return firstValueFrom(ref.afterClosed());
}
