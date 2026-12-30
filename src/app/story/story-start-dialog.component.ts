import { AsyncPipe } from '@angular/common';
import { Component, Inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatRadioModule } from '@angular/material/radio';
import { MatSelectModule } from '@angular/material/select';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { describeHttpError } from '../catalog-admin/catalog-admin.utils';
import { IStory, StoryStyle } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { CatalogService } from '../services/catalog.service';
import { SpeechService } from '../services/speech.service';

// What was chosen for the last story, kept in this browser
const KEY = 'story-start';

/** Before a story is made: how close it stays to the chat, who writes it, and what follows the text. */
@Component({
  selector: 'app-story-start-dialog',
  standalone: true,
  imports: [AsyncPipe, FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatRadioModule, MatSelectModule, TranslateModule],
  template: `
    <h2 mat-dialog-title>{{ 'story.make' | translate }}</h2>
    <mat-dialog-content class="start">
      <p>{{ 'story.start.intro' | translate }}</p>

      <h3 id="story-style">{{ 'story.start.style' | translate }}</h3>
      <mat-radio-group class="choices" [(ngModel)]="style" aria-labelledby="story-style">
        @for (option of ['free', 'close']; track option) {
          <mat-radio-button [value]="option">
            <strong>{{ 'story.start.' + option | translate }}</strong>
            <span>{{ 'story.start.' + option + 'Hint' | translate }}</span>
          </mat-radio-button>
        }
      </mat-radio-group>

      <h3 id="story-model">{{ 'story.start.model' | translate }}</h3>
      <mat-form-field appearance="outline" subscriptSizing="dynamic" class="model">
        <mat-select [(ngModel)]="modelId" aria-labelledby="story-model">
          <mat-option [value]="0">{{ 'story.chatModel' | translate }}</mat-option>
          @for (model of catalog.models$ | async; track model.id) {
            <mat-option [value]="model.id">{{ model.displayName }}</mat-option>
          }
        </mat-select>
      </mat-form-field>

      @if (speech.available) {
        <h3 id="story-then">{{ 'story.start.then' | translate }}</h3>
        <mat-radio-group class="choices" [(ngModel)]="voices" aria-labelledby="story-then">
          <mat-radio-button [value]="false">
            <strong>{{ 'story.start.look' | translate }}</strong>
            <span>{{ 'story.start.lookHint' | translate }}</span>
          </mat-radio-button>
          <mat-radio-button [value]="true">
            <strong>{{ 'story.start.voices' | translate }}</strong>
          </mat-radio-button>
        </mat-radio-group>
      }
      @if (error) {
        <p class="error" role="alert">{{ 'story.failed' | translate: { error } }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close>{{ 'catalog.common.cancel' | translate }}</button>
      <button mat-flat-button type="button" color="primary" [disabled]="starting" (click)="start()">{{ 'story.start.start' | translate }}</button>
    </mat-dialog-actions>
  `,
  styles: [`
    .start {
      color: var(--theme-text);

      p {
        margin: 0;
        line-height: 1.5;
      }

      h3 {
        margin: 18px 0 6px;
        font-size: 14px;
        font-weight: 600;
      }

      .error {
        margin-top: 14px;
        color: var(--theme-tier-untrusted);
      }
    }

    .choices {
      display: grid;
      gap: 6px;

      strong,
      span {
        display: block;
        line-height: 1.4;
      }

      strong {
        font-weight: 500;
      }

      span {
        font-size: 13px;
        color: var(--theme-text-secondary);
      }

      mat-radio-button {
        --mdc-form-field-label-text-color: var(--theme-text);
      }
    }

    .model {
      width: 100%;
    }
  `]
})
export class StoryStartDialogComponent {
  style: StoryStyle = 'free';
  modelId = 0;  // 0: the chat's model (a select takes null for nothing chosen)
  voices = false;
  starting = false;
  error: string | null = null;

  constructor(
    @Inject(MAT_DIALOG_DATA) private conversationId: string,
    private dialogRef: MatDialogRef<StoryStartDialogComponent, IStory>,
    readonly catalog: CatalogService,
    readonly speech: SpeechService,
    private api: ApiService,
    private translate: TranslateService
  ) {
    try {
      const last = JSON.parse(localStorage.getItem(KEY) ?? '{}');
      if (last.style === 'close') this.style = 'close';
      if (catalog.getModel(last.modelId)) this.modelId = last.modelId;
    } catch {
      // The defaults
    }
  }

  async start(): Promise<void> {
    this.starting = true;
    this.error = null;
    const { style, voices } = this;
    const modelId = this.modelId || null;
    try {
      const story = await this.api.createStory(this.conversationId, { style, modelId, voices });
      localStorage.setItem(KEY, JSON.stringify({ style, modelId }));
      this.dialogRef.close(story);
    } catch (error) {
      this.error = describeHttpError(error, this.translate);
      this.starting = false;
    }
  }
}
