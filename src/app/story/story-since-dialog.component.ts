import { Component, Inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule } from '@angular/material/dialog';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { firstValueFrom } from 'rxjs';
import { IStorySince } from '../data/models/story.model';

/** What becomes of what was changed since: it stays, or goes as well. */
export type SinceChoice = 'keep' | 'take';

const TEXTS = { title: 'story.builder.titleOf', notes: 'story.notes', speech: 'story.cast.title' };

interface SinceQuestion {
  since: IStorySince;
  anew: boolean;  // The answer is written anew after it
}

/** Before a change is taken back, if something of it was changed since. */
@Component({
  selector: 'app-story-since-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule, TranslateModule],
  template: `
    <h2 mat-dialog-title>{{ 'story.since.title' | translate }}</h2>
    <mat-dialog-content class="since">
      @if (names) {
        <p>{{ 'story.since.what' | translate: { names } }}</p>
      }
      <p>{{ (since.whole ? 'story.since.whole' : canKeep ? 'story.since.ask' : 'story.since.all') | translate }}</p>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close>{{ 'catalog.common.cancel' | translate }}</button>
      @if (canKeep) {
        <button mat-stroked-button type="button" mat-dialog-close="keep">{{ 'story.since.keep' | translate }}</button>
      }
      <button mat-flat-button type="button" color="primary" mat-dialog-close="take">{{ (since.whole ? 'story.since.takeAll' : 'story.since.take') | translate }}</button>
    </mat-dialog-actions>
  `,
  styles: [`
    .since p {
      margin: 0 0 10px;
      line-height: 1.5;
      color: var(--theme-text);
      overflow-wrap: anywhere;
    }

    mat-dialog-actions {
      flex-wrap: wrap;
      gap: 8px;
    }
  `]
})
export class StorySinceDialogComponent {
  readonly since: IStorySince;
  readonly names: string;
  readonly canKeep: boolean;

  constructor(@Inject(MAT_DIALOG_DATA) { since, anew }: SinceQuestion, translate: TranslateService) {
    this.since = since;
    this.canKeep = !since.whole && (anew || !since.all);
    this.names = [
      ...since.scenes.map(title => `“${title}”`),
      ...since.texts.map(name => translate.instant(TEXTS[name]))
    ].join(', ');
  }
}

/** Ask what becomes of it; undefined if nothing is to happen. */
export async function askSince(dialog: MatDialog, since: IStorySince, anew: boolean): Promise<SinceChoice | undefined> {
  const ref = dialog.open<StorySinceDialogComponent, SinceQuestion, SinceChoice>(StorySinceDialogComponent, {
    data: { since, anew }, panelClass: 'catalog-dialog-panel', backdropClass: 'custom-backdrop', maxWidth: '95vw', width: '480px'
  });
  return firstValueFrom(ref.afterClosed());
}
