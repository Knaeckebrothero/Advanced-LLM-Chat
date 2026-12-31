import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';
import { IPublicModel } from '../../data/models/catalog.model';
import { GenerateMenuComponent, GenerateRequest } from './generate-menu.component';
import { RegenerateMenuComponent, RegenerateRequest } from './regenerate-menu.component';

/** The menus of Generate and Regenerate (docs/generate.md): what they ask for. */
describe('Menus of Generate and Regenerate', () => {
  const type = (fixture: ComponentFixture<unknown>, text: string) => {
    const field: HTMLTextAreaElement = fixture.nativeElement.querySelector('textarea');
    field.value = text;
    field.dispatchEvent(new Event('input'));
    return field;
  };
  const enter = (field: HTMLTextAreaElement, more: KeyboardEventInit = {}) =>
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', cancelable: true, ...more }));
  const buttons = (fixture: ComponentFixture<unknown>): HTMLButtonElement[] =>
    Array.from(fixture.nativeElement.querySelectorAll('.generate-menu__button'));

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [GenerateMenuComponent, RegenerateMenuComponent, TranslateModule.forRoot(), NoopAnimationsModule]
    }).compileComponents();
  });

  describe('Generate', () => {
    let fixture: ComponentFixture<GenerateMenuComponent>;
    let asked: GenerateRequest[];

    beforeEach(() => {
      fixture = TestBed.createComponent(GenerateMenuComponent);
      asked = [];
      fixture.componentInstance.generate.subscribe(request => asked.push(request));
      fixture.componentRef.setInput('next', 'user');
      fixture.detectChanges();
    });

    it('writes for whoever is next with Enter, and stands that button out', () => {
      expect(buttons(fixture).map(b => b.classList.contains('generate-menu__button--primary'))).toEqual([true, false]);
      enter(type(fixture, '  asks for the price\n'));
      expect(asked).toEqual([{ speaker: 'user', instruction: 'asks for the price' }]);

      fixture.componentRef.setInput('next', 'agent');
      fixture.detectChanges();
      expect(buttons(fixture).map(b => b.classList.contains('generate-menu__button--primary'))).toEqual([false, true]);
    });

    it('writes for either side, without an instruction too', () => {
      buttons(fixture).forEach(button => button.click());
      expect(asked).toEqual([{ speaker: 'user', instruction: null }, { speaker: 'agent', instruction: null }]);
    });

    it('leaves Enter to a new line with shift, and to the word that is being composed', () => {
      const field = type(fixture, 'asks');
      enter(field, { shiftKey: true });
      enter(field, { isComposing: true });
      expect(asked).toEqual([]);
    });
  });

  describe('Regenerate', () => {
    const model = (id: number) => ({ id, displayName: `Model ${id}`, providerName: 'P', privacyTier: 'local' }) as IPublicModel;
    let fixture: ComponentFixture<RegenerateMenuComponent>;
    let asked: RegenerateRequest[];

    beforeEach(() => {
      fixture = TestBed.createComponent(RegenerateMenuComponent);
      asked = [];
      fixture.componentInstance.regenerate.subscribe(request => asked.push(request));
      fixture.componentRef.setInput('models', [model(1), model(2)]);
      fixture.componentRef.setInput('chatModelId', 1);
      fixture.componentRef.setInput('note', 'Becomes version 2.');
      fixture.detectChanges();
    });

    it("names no model for the chat's own, so the message is the chat's", () => {
      expect(fixture.nativeElement.querySelector('.generate-menu__note').textContent).toBe('Becomes version 2.');
      buttons(fixture)[0].click();
      expect(asked).toEqual([{ modelId: undefined, instruction: null }]);
    });

    it('writes by the model that was picked, as the instruction says', () => {
      fixture.componentInstance.modelId = 2;
      enter(type(fixture, 'shorter'));
      expect(asked).toEqual([{ modelId: 2, instruction: 'shorter' }]);
    });

    it('has no choice of models without a catalog', () => {
      fixture.componentRef.setInput('models', []);
      fixture.componentRef.setInput('chatModelId', null);
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelector('app-model-select')).toBeNull();
    });
  });
});
