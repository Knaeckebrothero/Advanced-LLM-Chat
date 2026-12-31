import { HoldDirective } from './hold.directive';

/** What a button that is tapped or held does (docs/generate.md). */
describe('HoldDirective', () => {
  let button: HoldDirective;
  let tapped: jasmine.Spy;
  let held: jasmine.Spy;

  const press = (mouseButton = 0) => button.press({ button: mouseButton } as PointerEvent);
  /** The finger is lifted, over the button or what opened in the meantime. */
  const lift = () => window.dispatchEvent(new PointerEvent('pointerup'));
  const cancelable = () => ({ preventDefault: jasmine.createSpy('preventDefault') });

  beforeEach(() => {
    jasmine.clock().install();
    button = new HoldDirective();
    tapped = jasmine.createSpy('tapped');
    held = jasmine.createSpy('held');
    button.tapped.subscribe(tapped);
    button.appHold.subscribe(held);
  });

  afterEach(() => {
    button.ngOnDestroy();
    jasmine.clock().uninstall();
  });

  it('is tapped by a short press', () => {
    press();
    jasmine.clock().tick(200);
    button.release();
    button.click();
    jasmine.clock().tick(2000);
    expect(tapped).toHaveBeenCalledTimes(1);
    expect(held).not.toHaveBeenCalled();
  });

  it('is tapped by the keyboard, which only sends a click', () => {
    button.click();
    expect(tapped).toHaveBeenCalledTimes(1);
  });

  it('opens its menu while it is still held, and the click that ends the hold does nothing', () => {
    press();
    jasmine.clock().tick(500);
    expect(held).toHaveBeenCalledTimes(1);
    jasmine.clock().tick(3000);
    expect(button.settling).toBeTrue();
    lift();
    button.click();
    expect(tapped).not.toHaveBeenCalled();
    jasmine.clock().tick(400);
    expect(button.settling).toBeFalse();
    button.click();
    expect(tapped).toHaveBeenCalledTimes(1);
  });

  it('is not held when the pointer leaves it, nor by another mouse button', () => {
    press();
    jasmine.clock().tick(200);
    button.release();
    press(2);
    jasmine.clock().tick(2000);
    expect(held).not.toHaveBeenCalled();
  });

  it('opens its menu once for a right click, also when a touch screen sends one for a hold', () => {
    const event = cancelable();
    button.rightClick(event as any);
    expect(event.preventDefault).toHaveBeenCalled();
    expect(held).toHaveBeenCalledTimes(1);

    press();
    jasmine.clock().tick(500);
    button.rightClick(cancelable() as any);
    expect(held).toHaveBeenCalledTimes(2);
  });

  it('opens its menu with the arrow keys up and down', () => {
    for (const key of ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'a']) {
      button.key({ key, ...cancelable() } as any);
    }
    expect(held).toHaveBeenCalledTimes(2);
  });

  it('opens nothing once it is gone', () => {
    press();
    button.ngOnDestroy();
    jasmine.clock().tick(2000);
    expect(held).not.toHaveBeenCalled();
  });
});
