import { Component, EventEmitter, Input, OnInit, Output, ViewChild } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule } from '@ngx-translate/core';
import { ModelSelectComponent } from '../../components/catalog/model-select.component';
import { IPublicModel } from '../../data/models/catalog.model';
import { WishFieldComponent } from './wish-field.component';

/** How a message is to be written again: by which model (undefined: the chat's), and what to change. */
export interface RegenerateRequest {
  modelId?: number;
  instruction: string | null;
}

/** The menu of Regenerate: what should change, and which model writes it (docs/generate.md). */
@Component({
  selector: 'app-regenerate-menu',
  standalone: true,
  imports: [MatIconModule, ModelSelectComponent, TranslateModule, WishFieldComponent],
  template: `
    <div class="generate-menu" role="dialog"
         [attr.aria-label]="(ofUser ? 'generate.regenerateMine' : 'generate.regenerateAnswer') | translate">
      <app-wish-field [label]="'generate.change' | translate" [example]="'generate.changeExample' | translate"
                      (entered)="write()"></app-wish-field>
      @if (models.length) {
        <div class="generate-menu__row">
          <span>{{ 'catalog.picker.model' | translate }}</span>
          <app-model-select variant="field" [models]="models" [selectedId]="modelId"
                            (selectedChange)="modelId = $event"></app-model-select>
        </div>
      }
      <p class="generate-menu__note">{{ note }}</p>
      <button type="button" class="generate-menu__button generate-menu__button--primary" (click)="write()">
        <mat-icon aria-hidden="true">refresh</mat-icon>
        <span>{{ 'message.regenerate' | translate }}</span>
      </button>
    </div>
  `,
  styleUrls: ['./menu.scss']
})
export class RegenerateMenuComponent implements OnInit {
  /** The message is one of the user. */
  @Input() ofUser = false;
  @Input() models: IPublicModel[] = [];
  /** The model that answers in the chat: it writes the message unless another one is picked. */
  @Input() chatModelId: number | null = null;
  /** What happens to the message and those after it. */
  @Input() note = '';
  @Output() regenerate = new EventEmitter<RegenerateRequest>();
  @ViewChild(WishFieldComponent) private wish!: WishFieldComponent;

  modelId: number | null = null;

  ngOnInit(): void {
    this.modelId = this.chatModelId;
  }

  write(): void {
    this.regenerate.emit({
      modelId: this.modelId === this.chatModelId ? undefined : this.modelId ?? undefined,
      instruction: this.wish.instruction
    });
  }
}
