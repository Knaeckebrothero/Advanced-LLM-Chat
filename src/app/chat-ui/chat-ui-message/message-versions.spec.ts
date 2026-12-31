import { of } from 'rxjs';
import { Message } from '../../data/objects/message';
import { ChatUiMessageComponent } from './chat-ui-message.component';

/**
 * The versions of a message under it (docs/answer_versions.md): what an edit makes of it, where the
 * arrows lead, and when deleting a version is asked first. The component on its own, with the chat
 * it asks played by a spy.
 */
describe('ChatUiMessageComponent - versions of a message', () => {
  let chat: any;
  let dialog: any;
  let editingMode: 'guided' | 'manual';
  let confirmed: boolean;

  const message = (extra: object = {}) => Message.fromApiResponse({
    id: 1794741599458, conversationId: 'c', roleName: 'user', content: 'Hello', time: 1794741599, type: 'text',
    version: 1, ...extra
  });
  const versions = (position: number, tails: (number | null)[] | null, count = tails!.length) =>
    message({ alternativePosition: position, alternativeCount: count, alternativeTails: tails });

  /** The component of a message that is followed by this many. */
  const show = (shown: Message, following: number) => {
    chat.countMessagesAfter.and.returnValue(following);
    const none = null as any;
    // Texts are their key with the values in it
    const translate = { instant: (key: string, values?: object) => values ? `${key} ${JSON.stringify(values)}` : key } as any;
    const component = new ChatUiMessageComponent(
      none, chat, dialog, none, { getCurrentSettings: () => ({ editingMode }) } as any, none,
      { models$: of([]) } as any, translate, none, none, none, none, none);
    component.message = shown;
    return component;
  };
  /** Save this text in the open edit field. */
  const save = async (component: ChatUiMessageComponent, text: string) => {
    component.editing = true;
    component.editableDiv = { nativeElement: { innerText: text } as HTMLDivElement };
    await component.doneEditing();
    expect(component.editing).toBeFalse();
  };

  beforeEach(() => {
    editingMode = 'guided';
    confirmed = true;
    chat = jasmine.createSpyObj('MessageHost', [
      'countMessagesAfter', 'patchMessage', 'resendEditedMessage', 'deleteAlternative', 'deleteMessage', 'switchAlternative']);
    ['patchMessage', 'resendEditedMessage', 'deleteAlternative', 'switchAlternative'].forEach(name => chat[name].and.resolveTo());
    chat.isStreaming = false;
    chat.canEdit = true;
    dialog = { open: jasmine.createSpy('open').and.callFake(() => ({ afterClosed: () => of(confirmed) })) };
  });

  it('answers an edited message again in guided editing, and only saves it in manual editing', async () => {
    await save(show(message(), 3), 'Hello there\n');
    expect(chat.resendEditedMessage).toHaveBeenCalledOnceWith(1794741599458, 'Hello there');
    expect(chat.patchMessage).not.toHaveBeenCalled();

    editingMode = 'manual';
    await save(show(message(), 3), 'Hello you');
    expect(chat.patchMessage).toHaveBeenCalledOnceWith(1794741599458, 'Hello you');
    expect(chat.resendEditedMessage).toHaveBeenCalledTimes(1);
  });

  it('only closes the edit field for the same text and for none', async () => {
    await save(show(message(), 3), ' Hello\n');
    await save(show(message(), 3), '  \n');
    expect(chat.resendEditedMessage).not.toHaveBeenCalled();
  });

  it('says what saving does, and where the messages after it stay', () => {
    expect(show(message(), 0).editNote).toBe('message.editNote.guided {"version":2}');
    expect(show(message(), 1).editNote)
      .toBe('message.editNote.guided {"version":2} message.editNote.guidedAfterOne {"count":1,"shown":1}');
    expect(show(versions(2, [4, null, 1]), 5).editNote)
      .toBe('message.editNote.guided {"version":4} message.editNote.guidedAfter {"count":5,"shown":2}');
    editingMode = 'manual';
    expect(show(message(), 5).editNote)
      .toBe('message.editNote.manual {"version":2} message.editNote.manualAfter {"count":5,"shown":1}');
  });

  it('names the version an arrow leads to, with the messages only that one has', () => {
    const forked = show(versions(2, [5, null, 1, 0, null]), 2);
    expect(forked.forked).toBeTrue();
    expect(forked.versionTitle(1)).toBe('message.versionWith {"version":1,"count":5}');
    expect(forked.versionTitle(3)).toBe('message.versionWithOne {"version":3,"count":1}');
    expect(forked.versionTitle(4)).toContain('message.version {"version":4');
    expect(forked.versionTitle(5)).toContain('message.version {"version":5');
    expect(forked.versionTitle(0)).toBe('message.previousVersion');
    expect(forked.versionTitle(6)).toBe('message.nextVersion');

    const inPlace = show(versions(1, null, 2), 2);
    expect(inPlace.forked).toBeFalse();
    expect(inPlace.versionTitle(2)).toContain('message.version {"version":2');
  });

  const deleted = async (shown: Message, following: number) => {
    show(shown, following).deleteMessage();
    await new Promise(resolve => setTimeout(resolve));
  };

  it('deletes a version at once when no messages go with it', async () => {
    await deleted(versions(1, null, 2), 4);         // In place: the versions share what follows
    await deleted(versions(2, [3, null, null]), 4);  // Version 3 shares what follows version 2
    await deleted(versions(2, [3, null]), 0);        // Nothing follows
    expect(dialog.open).not.toHaveBeenCalled();
    expect(chat.deleteAlternative).toHaveBeenCalledTimes(3);
    expect(chat.deleteMessage).not.toHaveBeenCalled();
  });

  it('asks before messages go with a version', async () => {
    confirmed = false;
    await deleted(versions(2, [3, null]), 4);
    expect(chat.deleteAlternative).not.toHaveBeenCalled();
    const { data } = dialog.open.calls.mostRecent().args[1];
    expect(data.title).toBe('message.deleteVersionTitle {"version":2}');
    expect(data.message).toBe('message.deleteVersionText {"count":4} message.deleteVersionThen {"version":1}');
    expect(data.confirmLabel).toBe('message.deleteVersionConfirm {"count":4}');

    confirmed = true;
    await deleted(versions(1, [null, 3]), 1);
    expect(dialog.open.calls.mostRecent().args[1].data.message)
      .toBe('message.deleteVersionTextOne {"count":1} message.deleteVersionThenNext');
    expect(chat.deleteAlternative).toHaveBeenCalledTimes(1);
  });

  it('deletes a message without other versions as before', async () => {
    await deleted(message(), 4);
    expect(chat.deleteMessage).toHaveBeenCalledOnceWith(1794741599458);
    expect(dialog.open).not.toHaveBeenCalled();
  });

  it('regenerates the newest answer, and in manual editing every stored message', () => {
    const answer = (extra: object = {}) => message({ type: 'agent', roleName: 'Assistant', status: 'complete', ...extra });
    const allowed = (shown: Message, newest: boolean) => {
      const component = show(shown, newest ? 0 : 3);
      component.isLastAiMessage = newest;
      return component.canRegenerate;
    };
    expect([allowed(answer(), true), allowed(answer(), false), allowed(message(), true)]).toEqual([true, false, false]);

    editingMode = 'manual';
    expect([allowed(answer(), false), allowed(message(), false)]).toEqual([true, true]);
    expect(allowed(message({ roleName: 'system' }), false)).toBeFalse();
    expect(allowed(message({ id: -5 }), false)).toBeFalse();
    chat.canEdit = false;  // A side chat
    expect([allowed(answer(), true), allowed(answer(), false), allowed(message(), false)]).toEqual([true, false, false]);
    chat.canEdit = chat.isStreaming = true;
    expect(allowed(answer(), true)).toBeFalse();
  });

  it('says what regenerating does', () => {
    expect(show(message(), 0).regenerateNote).toBe('message.editNote.manual {"version":2}');
    editingMode = 'manual';
    expect(show(versions(2, null, 2), 2).regenerateNote)
      .toBe('message.editNote.manual {"version":3} message.editNote.manualAfter {"count":2,"shown":2}');
  });

  it('says who wrote a message of the user, and what an answer was told', () => {
    const written = { modelId: 3, modelName: 'Kimi', instruction: 'asks for the price' };
    const wish = 'generate.instruction {"instruction":"asks for the price"}';
    const by = 'catalog.message.writtenBy {"model":"Kimi"}';
    expect(show(message(written), 0).writtenNote).toBe(`${by} · ${wish}`);
    expect(show(message({ ...written, instruction: null }), 0).writtenNote).toBe(by);
    expect(show(message(), 0).writtenNote).toBeNull();
    const answer = { type: 'agent', roleName: 'Assistant', status: 'complete' };
    expect(show(message({ ...answer, ...written }), 0).writtenNote).toBe(wish);
    expect(show(message({ ...answer, ...written, instruction: null }), 0).writtenNote).toBeNull();
  });
});
