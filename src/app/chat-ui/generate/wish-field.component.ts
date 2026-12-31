import { AfterViewInit, Component, ElementRef, EventEmitter, Input, Output, ViewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { TranslateModule } from '@ngx-translate/core';

/** The server takes no longer instruction (MAX_INSTRUCTION_CHARS in backend/models/message.py). */
const MAX_CHARS = 4000;
let fields = 0;

/** The optional instruction in the menus of Generate and Regenerate (docs/generate.md). */
@Component({
  selector: 'app-wish-field',
  standalone: true,
  imports: [FormsModule, TranslateModule],
  template: `
    <label class="wish-field__label" [for]="id">
      {{ label }} <span class="wish-field__optional">{{ 'generate.optional' | translate }}</span>
    </label>
    <textarea #field class="wish-field__text" rows="2" [id]="id" [maxLength]="maxChars" [placeholder]="example"
              [(ngModel)]="text" (keydown.enter)="onEnter($any($event))"></textarea>
  `,
  styleUrls: ['./wish-field.component.scss']
})
export class WishFieldComponent implements AfterViewInit {
  @Input() label = '';
  @Input() example = '';
  /** Enter, which starts what the menu is for. */
  @Output() entered = new EventEmitter<void>();
  @ViewChild('field') private field!: ElementRef<HTMLTextAreaElement>;

  readonly id = `wish-${++fields}`;
  readonly maxChars = MAX_CHARS;
  text = '';

  /** What was typed, null when it is empty. */
  get instruction(): string | null {
    return this.text.trim() || null;
  }

  ngAfterViewInit(): void {
    // Not on a touch screen, where the keyboard would cover the chat
    if (window.matchMedia?.('(hover: hover) and (pointer: fine)').matches) {
      this.field.nativeElement.focus({ preventScroll: true });
    }
  }

  onEnter(event: KeyboardEvent): void {
    if (event.shiftKey || event.isComposing) return;
    event.preventDefault();
    this.entered.emit();
  }
}
