import { Subject } from 'rxjs';
import { Message } from '../data/objects/message';
import { AnswerFollower, AnswerOptions } from './answer-follower';
import { AnswerRequest, StreamEvent } from './streaming.service';

/** Messages a follower follows that aren't the next answer (docs/generate.md). */
describe('AnswerFollower - generated messages', () => {
  const MINE = 1794741599458;
  let follower: AnswerFollower;
  let events: Subject<StreamEvent>;
  let request: AnswerRequest;
  let messages: jasmine.SpyObj<any>;
  let conversations: jasmine.SpyObj<any>;
  let notices: jasmine.SpyObj<any>;
  let hooks: any;
  let stored: Message[];

  const text = (id: number, roleName = 'user', extra: object = {}) => Message.fromApiResponse({
    id, conversationId: 'c', roleName, content: 'Hello', time: 1794741599, type: 'text', version: 1, ...extra
  });
  const answer = (id: number, extra: object = {}) => text(id, 'Assistant', {
    type: 'agent', content: 'Hi', status: 'complete', steps: [{ id: 'old', type: 'tool_call', title: 'Looked', content: '' }], ...extra
  });
  const settled = () => new Promise(resolve => setTimeout(resolve));
  const begin = (options: AnswerOptions) => follower.start('c', options);
  const started = (extra: object) => events.next({
    type: 'message_start',
    data: { messageId: MINE, conversationId: 'c', roleName: 'user', time: 1794741600, type: 'text', modelId: 3, modelName: 'Kimi', runId: 'r', ...extra }
  } as StreamEvent);
  const written = (words: string) => events.next({ type: 'token', data: words } as StreamEvent);
  const shown = () => follower.streamingMessage$.getValue();

  beforeEach(() => {
    events = new Subject();
    stored = [];
    const streaming = jasmine.createSpyObj('StreamingService', ['streamAgentResponse', 'followAgentResponse', 'stopAgentResponse']);
    streaming.streamAgentResponse.and.callFake((_: string, sent: AnswerRequest) => {
      request = sent;
      return events;
    });
    streaming.stopAgentResponse.and.resolveTo(true);
    messages = jasmine.createSpyObj('MessageRepository', ['save', 'removeLocally']);
    messages.save.and.resolveTo();
    conversations = jasmine.createSpyObj('ConversationRepository', ['recordMessage', 'syncConversation', 'refreshMessages']);
    conversations.recordMessage.and.resolveTo();
    notices = jasmine.createSpyObj('NotificationService', ['showError', 'showSuccess', 'showInfo']);
    hooks = {
      storedMessages: async () => stored, canFollow: () => true,
      onStored: jasmine.createSpy('onStored'), onFailed: jasmine.createSpy('onFailed')
    };
    follower = new AnswerFollower({
      streamingService: streaming, messageRepository: messages, conversationRepository: conversations,
      apiService: { getConversationMessages: async () => [] } as any, notificationService: notices,
      translate: { instant: (key: string) => key } as any
    }, hooks);
    spyOn(console, 'error');
  });

  it("writes the user's message as one of theirs, and stores it as the server cleaned it", async () => {
    begin({ asUser: true, instruction: 'asks' });
    expect(request).toEqual({ asUser: true, instruction: 'asks', regenerateId: undefined });
    expect([shown()!.roleName, shown()!.isText(), shown()!.isBeingWritten]).toEqual(['user', true, true]);

    started({ instruction: 'asks' });
    written('`How');
    written(' much?`');
    expect(shown()!.content.content).toBe('`How much?`');
    events.next({ type: 'done', data: { messageId: MINE, version: 1, content: 'How much?' } } as StreamEvent);
    events.complete();
    await settled();

    const [saved, skipSync] = messages.save.calls.mostRecent().args;
    expect(skipSync).toBeTrue();
    expect([saved.id, saved.content.content, saved.content.modelName, saved.content.instruction])
      .toEqual([MINE, 'How much?', 'Kimi', 'asks']);
    expect('status' in saved.content).toBeFalse();
    expect(hooks.onStored).toHaveBeenCalledOnceWith(saved);
    expect(shown()).toBeNull();
    // It is the user's message, no answer that just came
    expect(notices.showSuccess).not.toHaveBeenCalled();
  });

  it("leaves nothing behind when the user's message couldn't be written", async () => {
    begin({ asUser: true });
    started({});
    events.next({ type: 'error', data: { error: 'Too long' } } as StreamEvent);
    events.complete();
    await settled();
    expect(messages.save).not.toHaveBeenCalled();
    expect(hooks.onFailed).toHaveBeenCalledOnceWith('Too long');
    expect(follower.isStreaming$.getValue()).toBeFalse();
  });

  it("keeps the attachments of a message that is written again, and its id", () => {
    const attachments = [{ id: 'f1', name: 'photo.jpg' }];
    const mine = text(MINE, 'user', { attachments });
    begin({ regenerate: mine, instruction: 'shorter' });
    expect(request.regenerateId).toBe(MINE);
    expect(shown()!.id).toBe(MINE);
    expect((shown()!.content as any).attachments).toEqual((mine.content as any).attachments);
  });

  it('keeps what was written when it is stopped, and nothing before the first word', async () => {
    begin({ asUser: true });
    started({});
    await follower.cancel();
    expect(messages.save).not.toHaveBeenCalled();

    begin({ asUser: true });
    started({});
    written('How');
    await follower.cancel();
    const [saved] = messages.save.calls.mostRecent().args;
    expect([saved.roleName, saved.content.content, saved.content.status]).toEqual(['user', 'How', undefined]);
  });

  it('counts neither a note nor the steps of the answer before as begun when it is stopped', async () => {
    begin({ regenerate: answer(MINE), instruction: 'shorter' });
    started({ type: 'agent', roleName: 'Assistant' });
    events.next({ type: 'step', data: { id: 'old', type: 'tool_call', title: 'Looked', content: '' } } as StreamEvent);
    events.next({ type: 'step', data: { id: 'note', type: 'observation', title: 'Asked to write it again', content: '' } } as StreamEvent);
    await follower.cancel();
    expect(messages.save).not.toHaveBeenCalled();

    begin({ regenerate: answer(MINE), instruction: 'shorter' });
    started({ type: 'agent', roleName: 'Assistant' });
    events.next({ type: 'step', data: { id: 'new', type: 'thought', title: 'Thinking', content: 'Hm' } } as StreamEvent);
    await follower.cancel();
    expect(messages.save).toHaveBeenCalledTimes(1);
  });

  it('shows an answer that never began as failed at the end of the chat, not in the middle of it', async () => {
    stored = [answer(MINE)];
    begin({ regenerate: stored[0] });
    events.error(new Error('Offline'));
    await settled();
    expect(messages.save.calls.mostRecent().args[0].isLocal).toBeTrue();
    expect(hooks.onFailed).not.toHaveBeenCalled();

    messages.save.calls.reset();
    events = new Subject();
    stored = [answer(MINE), text(MINE + 5)];
    begin({ regenerate: stored[0] });
    events.error(new Error('Offline'));
    await settled();
    expect(messages.save).not.toHaveBeenCalled();
    expect(hooks.onFailed).toHaveBeenCalledOnceWith('Offline');
    expect(shown()).toBeNull();
  });

  it("shows a message of the user in its place when it is followed again", async () => {
    stored = [text(MINE), answer(MINE + 5)];
    (follower as any).deps.streamingService.followAgentResponse.and.returnValue(events);
    await follower.follow('c');
    expect(shown()).toBeNull();
    started({ instruction: 'shorter' });
    written('Hi');
    expect([shown()!.id, shown()!.roleName, shown()!.isText()]).toEqual([MINE, 'user', true]);
  });
});
