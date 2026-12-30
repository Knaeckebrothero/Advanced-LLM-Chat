import { Component, Inject, inject, Injectable, OnInit } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { describeHttpError } from '../../catalog-admin/catalog-admin.utils';
import { IListenState } from '../../data/models/speech.model';
import { ApiService } from '../../services/api.service';
import { IListenedChat, ListenService } from '../../services/listen.service';
import { UIStateService } from '../../services/ui-state.service';

/** Before a chat is listened to: how long it is and what it costs, since a voice service takes money for it. */
@Component({
  selector: 'app-listen-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule, MatIconModule, MatProgressSpinnerModule, TranslateModule],
  template: `
    <h2 mat-dialog-title>{{ (chat.first ? 'listen.titleFrom' : 'listen.title') | translate }}</h2>
    <mat-dialog-content class="listen-content">
      @if (error) {
        <p role="alert">{{ 'listen.loadFailed' | translate: { error } }}</p>
      } @else if (!state) {
        <mat-spinner diameter="28" strokeWidth="3"></mat-spinner>
      } @else if (!count) {
        <p>{{ 'listen.nothing' | translate }}</p>
      } @else {
        <p>{{ 'listen.intro' | translate }}</p>
        <ul class="listen-facts">
          <li>
            <mat-icon aria-hidden="true">chat_bubble_outline</mat-icon>
            {{ (ready ? 'listen.messagesReady' : 'listen.messages') | translate: { count, ready } }}
          </li>
          @if (state.missing.messages) {
            <li>
              <mat-icon aria-hidden="true">schedule</mat-icon>
              {{ 'listen.length' | translate: { minutes } }}
            </li>
            @if (state.missing.credits) {
              <li [class.listen-warning]="tooFew">
                <mat-icon aria-hidden="true">{{ tooFew ? 'warning' : 'toll' }}</mat-icon>
                <span>
                  {{ 'listen.credits' | translate: { credits: number(state.missing.credits) } }}
                  @if (state.creditsLeft !== null && state.creditsLeft !== undefined) {
                    {{ 'listen.creditsLeft' | translate: { left: number(state.creditsLeft) } }}
                  }
                </span>
              </li>
            }
          }
        </ul>
        @if (state.missing.messages) {
          <p class="listen-hint">{{ 'listen.hint' | translate }}</p>
        }
      }
    </mat-dialog-content>
    <mat-dialog-actions class="listen-actions">
      <button mat-button type="button" mat-dialog-close>{{ 'catalog.common.cancel' | translate }}</button>
      @if (state && ready && state.missing.messages) {
        <button mat-stroked-button type="button" (click)="start(false)">{{ 'listen.onlyReady' | translate }}</button>
      }
      <button mat-flat-button type="button" color="primary" cdkFocusInitial [disabled]="!count"
        (click)="start(!!state?.missing?.messages)">{{ 'listen.start' | translate }}</button>
    </mat-dialog-actions>
  `,
  styles: [`
    .listen-content {
      max-width: 440px;
      color: var(--theme-text);
      line-height: 1.5;

      p {
        margin: 0;
      }

      mat-spinner {
        margin: 12px auto;
      }

      ::ng-deep mat-spinner circle {
        stroke: var(--theme-primary);
      }
    }

    .listen-facts {
      display: grid;
      gap: 10px;
      margin: 16px 0;
      padding: 0;
      list-style: none;

      li {
        display: flex;
        gap: 10px;
      }

      mat-icon {
        flex-shrink: 0;
        color: var(--theme-primary);
      }

      .listen-warning,
      .listen-warning mat-icon {
        color: var(--theme-tier-untrusted);
      }
    }

    .listen-hint {
      font-size: 13px;
      color: var(--theme-text-secondary);
    }

    .listen-actions.mat-mdc-dialog-actions {
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 8px;
      padding: 8px 24px 20px;

      button {
        margin: 0;
      }
    }
  `]
})
export class ListenDialogComponent implements OnInit {
  state: IListenState | null = null;
  error: string | null = null;

  constructor(
    @Inject(MAT_DIALOG_DATA) readonly chat: IListenedChat,
    private dialogRef: MatDialogRef<ListenDialogComponent>,
    private api: ApiService,
    private listen: ListenService,
    private uiState: UIStateService,
    private translate: TranslateService
  ) {}

  async ngOnInit(): Promise<void> {
    try {
      this.state = await this.api.getListenState(this.chat.conversationId, this.chat.first, true);
    } catch (error) {
      this.error = describeHttpError(error, this.translate);
    }
  }

  get count(): number {
    return this.state?.sections.filter(section => !section.leftOut).length ?? 0;
  }

  get ready(): number {
    return this.state?.sections.filter(section => section.status === 'ready').length ?? 0;
  }

  get minutes(): number {
    return Math.max(1, Math.round((this.state?.missing.seconds ?? 0) / 60));
  }

  /** The account hasn't enough credits for all of it. */
  get tooFew(): boolean {
    const left = this.state?.creditsLeft;
    return left !== null && left !== undefined && left < (this.state?.missing.credits ?? 0);
  }

  number(value: number): string {
    // Only roughly known: "about 12,300"
    const rounded = value > 1000 ? Math.round(value / 100) * 100 : value;
    return rounded.toLocaleString(this.translate.currentLang);
  }

  /** In the tap on the button, so that Safari lets the audio play. */
  start(make: boolean): void {
    void this.listen.start(this.chat, make);
    // On a phone the sidebar, where its menu is, would cover the bar
    this.uiState.closeSidebarOnMobile();
    this.dialogRef.close();
  }
}

@Injectable({ providedIn: 'root' })
export class ListenDialogService {
  private dialog = inject(MatDialog);

  /** Ask before a chat is read; first: the message it begins with. */
  open(conversationId: string, name: string, first = 0): void {
    this.dialog.open<ListenDialogComponent, IListenedChat>(ListenDialogComponent, {
      data: { conversationId, name, first },
      panelClass: 'catalog-dialog-panel',
      backdropClass: 'custom-backdrop',
      width: '460px',
      maxWidth: 'calc(100vw - 24px)'
    });
  }
}
