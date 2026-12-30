import { Component, ElementRef, NgZone, OnInit } from '@angular/core';
import { TranslateModule } from '@ngx-translate/core';

/** The panel's width the user set by dragging its edge, kept on this device; none: the default. */
const WIDTH_KEY = 'sideChatPanelWidth';
export const MIN_WIDTH = 300;
// What the page next to the panel keeps at least
const PAGE_MIN_WIDTH = 360;
// One press of an arrow key on the edge
const WIDTH_STEP = 24;

/**
 * The left edge of a chat's panel beside a page (the side chats, a story's builder), dragged like a
 * splitter to change the width of the element it is in: --side-panel-width, which the panel's
 * styles use (side-chat-panel.component.scss). Wide screens only. All panels share the width.
 */
@Component({
  selector: 'app-panel-edge',
  standalone: true,
  imports: [TranslateModule],
  template: `
    <div class="edge" [class.is-resizing]="resizing" role="separator" aria-orientation="vertical" tabindex="0"
      [attr.aria-label]="'sideChat.resize' | translate" [title]="'sideChat.resizeHint' | translate"
      [attr.aria-valuenow]="width" [attr.aria-valuemin]="min"
      (pointerdown)="startResize($event)" (keydown)="onKey($event)" (dblclick)="reset()"></div>
  `,
  styleUrls: ['./panel-edge.component.scss']
})
export class PanelEdgeComponent implements OnInit {
  readonly min = MIN_WIDTH;
  // The width the user set (null: the default), and whether the edge is being dragged
  width: number | null = null;
  resizing = false;

  constructor(private host: ElementRef<HTMLElement>, private zone: NgZone) {}

  ngOnInit(): void {
    const saved = Number(localStorage.getItem(WIDTH_KEY));
    if (saved > 0) this.setWidth(saved);
  }

  private get panel(): HTMLElement {
    return this.host.nativeElement.parentElement!;
  }

  /** Drag the edge: wider to the left, narrower to the right. */
  startResize(event: PointerEvent): void {
    if (event.button !== 0) return;
    event.preventDefault();
    const handle = event.currentTarget as HTMLElement;
    handle.setPointerCapture(event.pointerId);
    const startX = event.clientX;
    const startWidth = this.panel.getBoundingClientRect().width;
    this.resizing = true;
    document.body.classList.add('side-chat-resizing');
    // Outside Angular: a move changes only a style, the page doesn't need to be checked for it
    this.zone.runOutsideAngular(() => {
      const move = (moved: PointerEvent) => this.setWidth(startWidth + startX - moved.clientX);
      const end = () => {
        handle.removeEventListener('pointermove', move);
        handle.removeEventListener('pointerup', end);
        handle.removeEventListener('pointercancel', end);
        document.body.classList.remove('side-chat-resizing');
        this.zone.run(() => {
          this.resizing = false;
          this.save();
        });
      };
      handle.addEventListener('pointermove', move);
      handle.addEventListener('pointerup', end);
      handle.addEventListener('pointercancel', end);
    });
  }

  /** The arrow keys on the focused edge: left widens, right narrows; Home and End go to the limits. */
  onKey(event: KeyboardEvent): void {
    const current = this.panel.getBoundingClientRect().width;
    const widths: Record<string, number> = {
      ArrowLeft: current + WIDTH_STEP, ArrowRight: current - WIDTH_STEP, Home: this.maxWidth(), End: MIN_WIDTH
    };
    if (!(event.key in widths)) return;
    event.preventDefault();
    this.setWidth(widths[event.key]);
    this.save();
  }

  /** Back to the default width (a double-click on the edge). */
  reset(): void {
    this.width = null;
    this.panel.style.removeProperty('--side-panel-width');
    localStorage.removeItem(WIDTH_KEY);
  }

  /** The widest the panel may get: the page next to it keeps PAGE_MIN_WIDTH. */
  private maxWidth(): number {
    const layout = this.panel.parentElement?.getBoundingClientRect().width || window.innerWidth;
    return Math.max(MIN_WIDTH, Math.round(layout - PAGE_MIN_WIDTH));
  }

  private setWidth(width: number): void {
    this.width = Math.round(Math.min(Math.max(width, MIN_WIDTH), this.maxWidth()));
    this.panel.style.setProperty('--side-panel-width', `${this.width}px`);
  }

  private save(): void {
    if (this.width !== null) localStorage.setItem(WIDTH_KEY, String(this.width));
  }
}
