import { HttpErrorResponse } from '@angular/common/http';
import { BehaviorSubject, of } from 'rxjs';
import { IStory, IStoryChange } from '../data/models/story.model';
import { Message } from '../data/objects/message';
import { StoryBuilderComponent } from './story-builder.component';

/** What an answer of the builder changed: where it is shown, and the way back. */
describe('StoryBuilderComponent', () => {
  let builder: StoryBuilderComponent;
  let api: jasmine.SpyObj<any>;
  let dialog: jasmine.SpyObj<any>;
  let regenerate: jasmine.Spy;
  const after = { conversationId: 'c1', title: 'After' } as IStory;

  const change = (more: Partial<IStoryChange> = {}): IStoryChange => ({
    id: 7, messageId: 12, takenBack: false, title: false, notes: true, scenes: [], since: { scenes: [], texts: [], all: false, whole: false }, ...more
  });
  const answer = (id: number, position?: number, count?: number) => Message.fromApiResponse({
    id, conversationId: 'b1', roleName: 'Assistant', time: 1, type: 'agent', content: 'Done.', status: 'complete',
    alternativePosition: position, alternativeCount: count
  });
  const choose = (choice?: string) => dialog.open.and.returnValue({ afterClosed: () => of(choice) });

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiService', ['turnStoryBack', 'answerStoryProposal']);
    api.turnStoryBack.and.resolveTo(after);
    dialog = jasmine.createSpyObj('MatDialog', ['open']);
    const catalog = { models$: of([]), personas$: of([]), resolveModel: () => null };
    const translate = { instant: (key: string) => key };
    builder = new StoryBuilderComponent(
      {} as any, api, {} as any, {} as any, jasmine.createSpyObj('MatSnackBar', ['open']), translate as any, dialog, catalog as any,
      { settings$: of(null) } as any
    );
    builder.story = { conversationId: 'c1', changes: [change()] } as unknown as IStory;
    regenerate = jasmine.createSpy('regenerate');
    builder.chat = { regenerate, answers: { isStreaming$: new BehaviorSubject(false) }, close: () => undefined } as any;
  });

  it('shows a change under its answer, not under an earlier version of it', () => {
    expect(builder.changeOf(answer(12))?.id).toBe(7);
    expect(builder.changeOf(answer(12, 2, 2))?.id).toBe(7);
    expect(builder.changeOf(answer(12, 1, 2))).toBeUndefined();
    expect(builder.changeOf(answer(13))).toBeUndefined();
  });

  it('takes a change back at once if nothing of it was changed since', async () => {
    const turned = jasmine.createSpy('turned');
    builder.turned.subscribe(turned);
    expect(await builder.turnBack(change())).toBeTrue();
    expect(api.turnStoryBack).toHaveBeenCalledOnceWith('c1', 7, 'ask');
    expect(turned).toHaveBeenCalledOnceWith(after);
    expect(dialog.open).not.toHaveBeenCalled();
  });

  it('asks what becomes of what was changed since', async () => {
    const since = { scenes: ['The Lamp'], texts: [], all: false, whole: false };
    choose(undefined);
    expect(await builder.turnBack(change({ since }))).toBeFalse();
    expect(api.turnStoryBack).not.toHaveBeenCalled();
    choose('keep');
    expect(await builder.turnBack(change({ since }))).toBeTrue();
    expect(api.turnStoryBack).toHaveBeenCalledOnceWith('c1', 7, 'keep');
  });

  it('leaves the story as it is for a new answer if all was changed since and stays', async () => {
    builder.story.changes = [change({ since: { scenes: [], texts: ['notes'], all: true, whole: false } })];
    choose('keep');
    await builder.regenerateMessage(answer(12));
    expect(api.turnStoryBack).not.toHaveBeenCalled();
    expect(regenerate).toHaveBeenCalledTimes(1);
  });

  it('passes on what the user says to a proposal, and looks again if it is another one', async () => {
    const turned = jasmine.createSpy('turned'), acted = jasmine.createSpy('acted');
    builder.turned.subscribe(turned);
    builder.acted.subscribe(acted);
    const proposal = { id: 4, scenes: [1], lines: [], seconds: 80, credits: 500 };
    api.answerStoryProposal.and.resolveTo(after);
    await builder.answerProposal(proposal, true);
    expect(api.answerStoryProposal).toHaveBeenCalledOnceWith('c1', 4, true);
    expect(turned).toHaveBeenCalledOnceWith(after);
    api.answerStoryProposal.and.rejectWith(new HttpErrorResponse({ status: 409 }));
    await builder.answerProposal(proposal, false);
    expect(acted).toHaveBeenCalledTimes(1);
    expect(builder.answering).toBeFalse();
  });

  it('writes an answer anew only after what it changed was taken back', async () => {
    await builder.regenerateMessage(answer(12), 3);
    expect(api.turnStoryBack).toHaveBeenCalledBefore(regenerate);
    expect(regenerate).toHaveBeenCalledTimes(1);

    // Changed since, and the user doesn't want that
    api.turnStoryBack.calls.reset();
    regenerate.calls.reset();
    choose(undefined);
    builder.story.changes = [change({ since: { scenes: [], texts: ['notes'], all: true, whole: false } })];
    await builder.regenerateMessage(answer(12));
    expect(regenerate).not.toHaveBeenCalled();

    // Changed in this moment
    api.turnStoryBack.and.rejectWith(new HttpErrorResponse({ status: 409 }));
    builder.story.changes = [change()];
    const acted = jasmine.createSpy('acted');
    builder.acted.subscribe(acted);
    await builder.regenerateMessage(answer(12));
    expect(regenerate).not.toHaveBeenCalled();
    expect(acted).toHaveBeenCalled();

    // Taken back already
    builder.story.changes = [change({ takenBack: true })];
    api.turnStoryBack.calls.reset();
    await builder.regenerateMessage(answer(12));
    expect(api.turnStoryBack).not.toHaveBeenCalled();
    expect(regenerate).toHaveBeenCalledTimes(1);
  });
});
