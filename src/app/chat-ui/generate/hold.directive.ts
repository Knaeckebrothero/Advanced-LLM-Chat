import { Directive, EventEmitter, HostListener, OnDestroy, Output } from '@angular/core';

/** How long a button is held until its menu opens (milliseconds). */
const HOLD_MS = 450;
/** Lifting the finger sends a click to what is under it by then, up to this much later. */
const CLICK_AFTER_MS = 350;

/**
 * A button that does one thing when tapped and opens a menu when held (docs/generate.md).
 *
 * `(tapped)`: a tap, a click, Enter or space. `(appHold)`: held, right-clicked, or the arrow keys
 * up and down. The click that ends a hold does nothing; what the menu closes on asks `settling`.
 */
@Directive({ selector: '[appHold]', standalone: true, exportAs: 'appHold' })
export class HoldDirective implements OnDestroy {
  @Output() tapped = new EventEmitter<void>();
  @Output() appHold = new EventEmitter<void>();

  /** The button was held, and the click that ends it can still come. */
  settling = false;

  private holdTimer: ReturnType<typeof setTimeout> | undefined;
  private settleTimer: ReturnType<typeof setTimeout> | undefined;
  private readonly lifted = () => {
    this.forgetLift();
    this.settleTimer = setTimeout(() => this.settling = false, CLICK_AFTER_MS);
  };

  @HostListener('pointerdown', ['$event'])
  press(event: PointerEvent): void {
    if (event.button !== 0) return;
    this.release();
    this.holdTimer = setTimeout(() => this.open(true), HOLD_MS);
  }

  @HostListener('pointerup')
  @HostListener('pointerleave')
  @HostListener('pointercancel')
  release(): void {
    clearTimeout(this.holdTimer);
  }

  @HostListener('contextmenu', ['$event'])
  rightClick(event: MouseEvent): void {
    event.preventDefault();
    this.release();
    // A touch screen's own long press comes on top of the hold
    if (!this.settling) this.open(false);
  }

  @HostListener('keydown', ['$event'])
  key(event: KeyboardEvent): void {
    if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
    event.preventDefault();
    this.open(false);
  }

  @HostListener('click')
  click(): void {
    this.release();
    if (!this.settling) this.tapped.emit();
  }

  ngOnDestroy(): void {
    this.release();
    clearTimeout(this.settleTimer);
    this.forgetLift();
  }

  private open(held: boolean): void {
    if (held) {
      clearTimeout(this.settleTimer);
      this.settling = true;
      window.addEventListener('pointerup', this.lifted);
      window.addEventListener('pointercancel', this.lifted);
    }
    this.appHold.emit();
  }

  private forgetLift(): void {
    window.removeEventListener('pointerup', this.lifted);
    window.removeEventListener('pointercancel', this.lifted);
  }
}
