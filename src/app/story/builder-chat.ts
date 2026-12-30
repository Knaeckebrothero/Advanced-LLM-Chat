import { Message } from '../data/objects/message';
import { AnswerFollower, AnswerFollowerDeps } from '../services/answer-follower';

// How many of the chat's messages are shown, the newest ones
const MESSAGES = 50;  // The server gives no more at once

/** What the chat with a story's builder needs from the app. */
export type BuilderChatDeps = Pick<AnswerFollowerDeps, 'streamingService' | 'apiService' | 'notificationService' | 'translate'>;

/**
 * The chat with the builder of a story (docs/stories.md, "The builder"): a conversation of its own
 * that only the story's page shows. So its messages are kept in memory only, not in this browser's
 * database, whose conversations are those of the sidebar.
 */
export class BuilderChat {
  messages: Message[] = [];
  readonly answers: AnswerFollower;
  private closed = false;

  constructor(readonly id: string, private deps: BuilderChatDeps) {
    this.answers = new AnswerFollower(
      {
        ...deps,
        messageRepository: {
          save: async message => this.put([message])[0],
          removeLocally: async (_, ids) => {
            this.messages = this.messages.filter(message => !ids.includes(message.id));
          }
        },
        conversationRepository: {
          recordMessage: async () => undefined,
          syncConversation: async () => this.load()
        }
      },
      { storedMessages: async () => this.messages, canFollow: () => !this.closed }
    );
  }

  /** The messages the server has, and the answer that is being written, if there is one. */
  async load(): Promise<boolean> {
    const stored = await this.deps.apiService.getConversationMessages(this.id, MESSAGES);
    this.put(stored);
    if (!this.closed) void this.answers.follow(this.id);
    return true;
  }

  /** @param modelId The story's model, undefined for the conversation's. */
  async send(text: string, modelId?: number): Promise<void> {
    const message = Message.createText(
      { id: Message.localId(), conversationId: this.id, roleName: 'user', time: new Date() }, text);
    const { id, time } = await this.deps.apiService.sendMessage(message);
    message.id = id;
    message.time = new Date(time * 1000);
    this.put([message]);
    this.answers.start(this.id, modelId);
  }

  stop(): void {
    void this.answers.cancel();
  }

  /** The page closes: the answer goes on on the server. */
  close(): void {
    this.closed = true;
    this.answers.leave();
  }

  private put<T extends Message>(messages: T[]): T[] {
    const byId = new Map(this.messages.map(message => [message.id, message as Message]));
    messages.forEach(message => byId.set(message.id, message));
    this.messages = [...byId.values()].sort(Message.compare);
    return messages;
  }
}
