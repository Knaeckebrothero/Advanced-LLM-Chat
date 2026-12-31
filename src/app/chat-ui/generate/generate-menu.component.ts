import { Component, EventEmitter, Input, Output, ViewChild } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule } from '@ngx-translate/core';
import { WishFieldComponent } from './wish-field.component';

/** Whose turn it is in a conversation: who writes the message that Generate would write. */
export type Speaker = 'user' | 'agent';

/** What Generate is to write: whose message, and what it should say. */
export interface GenerateRequest {
  speaker: Speaker;
  instruction: string | null;
}

/** The menu of Generate: what the message should say, and whose it is (docs/generate.md). */
@Component({
  selector: 'app-generate-menu',
  standalone: true,
  imports: [MatIconModule, TranslateModule, WishFieldComponent],
  template: `
    <div class="generate-menu" role="dialog" [attr.aria-label]="'generate.menu' | translate">
      <app-wish-field [label]="'generate.wish' | translate" [example]="'generate.wishExample' | translate"
                      (entered)="write(next)"></app-wish-field>
      <div class="generate-menu__sides">
        <button type="button" class="generate-menu__button" [class.generate-menu__button--primary]="next === 'user'"
                (click)="write('user')">
          <mat-icon aria-hidden="true">person</mat-icon>
          <span>{{ 'generate.asMe' | translate }}</span>
        </button>
        <button type="button" class="generate-menu__button" [class.generate-menu__button--primary]="next === 'agent'"
                (click)="write('agent')">
          <mat-icon aria-hidden="true">smart_toy</mat-icon>
          <span>{{ 'generate.asAgent' | translate: { name: agentName || ('message.insertAssistant' | translate) } }}</span>
        </button>
      </div>
    </div>
  `,
  styleUrls: ['./menu.scss']
})
export class GenerateMenuComponent {
  /** Who a tap on Generate writes as: that button stands out, and Enter picks it. */
  @Input() next: Speaker = 'agent';
  @Input() agentName: string | null = null;
  @Output() generate = new EventEmitter<GenerateRequest>();
  @ViewChild(WishFieldComponent) private wish!: WishFieldComponent;

  write(speaker: Speaker): void {
    this.generate.emit({ speaker, instruction: this.wish.instruction });
  }
}
