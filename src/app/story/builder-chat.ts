import { STORY_LINK } from '../chat-ui/chat-ui-message/answer-parts';
import { uploadPending } from '../chat-ui/composer-files';
import { IStoryPlace } from '../data/models/story.model';
import { FilePreview } from '../data/objects/file-preview';
import { Message } from '../data/objects/message';
import { MessageWithSyncStatus } from '../repositories/message.repository';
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
          save: async message => {
            this.put([message]);
            // Where its links lead is kept with it: they stay right when lines are added before them
            if (message.isAgent() && !message.story && message.content.content.includes(STORY_LINK)) {
              this.load().catch(error => console.warn('Could not load where the links lead:', error));
            }
            return message;
          },
          removeLocally: async (_, ids) => this.remove(...ids)
        },
        conversationRepository: {
          recordMessage: async () => undefined,
          syncConversation: async () => this.load(),
          refreshMessages: async () => void await this.load()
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

  /**
   * Send a message and have it answered. One the server doesn't take stays, marked "Not sent".
   * @param place What in the story it is about.
   */
  async send(text: string, files: FilePreview[] = [], place: IStoryPlace | null = null): Promise<void> {
    const api = this.deps.apiService;
    await this.answers.stopped;
    await uploadPending(files, api);
    const message: MessageWithSyncStatus = Message.createText(
      { id: Message.localId(), conversationId: this.id, roleName: 'user', time: new Date(), story: place && { place } }, text, files);
    message.syncStatus = 'pending';
    this.put([message]);
    try {
      const { id, time } = await api.sendMessage(message, place);
      message.id = id;
      message.time = new Date(time * 1000);
      message.syncStatus = 'synced';
    } catch (error) {
      message.syncStatus = 'failed';
      throw error;
    }
    this.answers.start(this.id);
  }

  /** A new version of an answer (with modelId: by that model, with an instruction: written with it). */
  regenerate(message: Message, modelId?: number, instruction: string | null = null): void {
    if (this.answers.isStreaming$.value) return;
    if (message.isLocal) this.remove(message.id);
    this.answers.start(this.id, { modelId, instruction, regenerate: message.isLocal ? undefined : message });
  }

  async delete(id: number): Promise<void> {
    if (!this.messages.find(message => message.id === id)?.isLocal) await this.deps.apiService.deleteMessage(this.id, id);
    this.remove(id);
  }

  async switchAlternative(id: number, position: number): Promise<void> {
    this.put([await this.deps.apiService.switchAlternative(this.id, id, position)]);
  }

  async deleteAlternative(id: number): Promise<void> {
    this.put([await this.deps.apiService.deleteAlternative(this.id, id)]);
  }

  async rate(message: Message, rating: number | null): Promise<void> {
    await this.deps.apiService.rateMessage(message.id, this.id, rating);
    message.rating = rating;
  }

  stop(): void {
    void this.answers.cancel();
  }

  /** The next message waits for the answer's end (or no longer does), so the builder waits for nothing else. */
  messageWaits(waits: boolean): void {
    this.deps.streamingService.messageWaits(this.id, waits)
      // It is sent all the same, only later
      .catch(error => console.warn('Could not tell the builder that a message waits:', error));
  }

  /** The page closes: the answer goes on on the server. */
  close(): void {
    this.closed = true;
    this.answers.leave();
  }

  private remove(...ids: number[]): void {
    this.messages = this.messages.filter(message => !ids.includes(message.id));
  }

  private put<T extends Message>(messages: T[]): T[] {
    const byId = new Map(this.messages.map(message => [message.id, message as Message]));
    messages.forEach(message => byId.set(message.id, message));
    this.messages = [...byId.values()].sort(Message.compare);
    return messages;
  }
}
