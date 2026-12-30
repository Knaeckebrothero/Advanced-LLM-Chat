import {
  AfterViewChecked, Component, ElementRef, EventEmitter, Input, OnDestroy, OnInit, Output, ViewChild
} from '@angular/core';
import { AsyncPipe, NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { MarkdownComponent } from 'ngx-markdown';
import { Subscription } from 'rxjs';
import { describeHttpError } from '../catalog-admin/catalog-admin.utils';
import { AgentContent, Message } from '../data/objects/message';
import { IStory } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { NotificationService } from '../services/notification.service';
import { StreamingService } from '../services/streaming.service';
import { BuilderChat } from './builder-chat';

/** A tool the builder used, as its answer shows it. */
interface IDone {
  id: string;
  text: string;
  running: boolean;
}

// The builder's tools (backend/services/tools/story_tools.py) by the titles their steps have
const TOOLS: Record<string, string> = {
  'Read the story': 'read', 'Write scenes': 'write', 'Edit a scene': 'edit', 'Change the story': 'change', 'Make the voices': 'voice'
};

/** The chat with the story's builder, beside the story: it changes it with its tools as the user asks. */
@Component({
  selector: 'app-story-builder',
  standalone: true,
  imports: [AsyncPipe, FormsModule, MarkdownComponent, MatButtonModule, MatIconModule, MatProgressSpinnerModule, NgTemplateOutlet, TranslateModule],
  templateUrl: './story-builder.component.html',
  styleUrls: ['./story-builder.component.scss']
})
export class StoryBuilderComponent implements OnInit, AfterViewChecked, OnDestroy {
  @Input({ required: true }) story!: IStory;
  @Output() closed = new EventEmitter<void>();
  /** The builder did something: the story may be another one. */
  @Output() acted = new EventEmitter<void>();
  @ViewChild('talk') private talk?: ElementRef<HTMLElement>;

  chat: BuilderChat | null = null;
  text = '';
  sending = false;
  error: string | null = null;

  private subscriptions = new Subscription();
  private opening: Promise<BuilderChat> | null = null;
  private atEnd = true;  // The view follows the newest message until the user scrolls up
  private results = 0;
  private destroyed = false;
  // The app comes back: a locked phone cuts the stream of an answer
  private onVisible = () => {
    if (!document.hidden) this.chat?.load().catch(error => console.warn('Could not load the chat with the builder:', error));
  };

  constructor(
    private api: ApiService,
    private streaming: StreamingService,
    private notifications: NotificationService,
    private translate: TranslateService
  ) {}

  ngOnInit(): void {
    document.addEventListener('visibilitychange', this.onVisible);
    this.connect().catch(error => this.error = describeHttpError(error, this.translate));
  }

  ngAfterViewChecked(): void {
    const talk = this.talk?.nativeElement;
    if (talk && this.atEnd) talk.scrollTop = talk.scrollHeight;
  }

  ngOnDestroy(): void {
    this.destroyed = true;
    document.removeEventListener('visibilitychange', this.onVisible);
    this.subscriptions.unsubscribe();
    this.chat?.close();
  }

  /** An answer is being written. */
  get answering(): boolean {
    return this.chat?.answers.isStreaming$.value ?? false;
  }

  get messages(): Message[] {
    const writing = this.chat?.answers.streamingMessage$.value;
    return this.chat?.messages.filter(message => message.id !== writing?.id) ?? [];
  }

  /** What the builder found, before anybody said something: made here, no model is asked for it. */
  get hello(): string[] {
    const { scenes, leftOut } = this.story;
    if (!scenes.length) return [this.translate.instant('story.builder.helloSoon')];
    const lines = [this.translate.instant(scenes.length === 1 ? 'story.builder.helloOne' : 'story.builder.hello', { count: scenes.length })];
    if (leftOut) lines.push(this.translate.instant('story.builder.helloLeftOut', { messages: leftOut }));
    lines.push(this.translate.instant('story.builder.helloAsk'));
    return lines;
  }

  /** Things to tap instead of typing them. */
  get ideas(): string[] {
    if (this.answering || this.sending) return [];
    const say = (key: string, params = {}) => this.translate.instant(`story.builder.${key}`, params) as string;
    if (this.story.scenes.some(scene => scene.parts.some(part => part.status === 'refused'))) {
      return [say('ideaReword'), say('ideaNarrate')];
    }
    const written = this.story.scenes.filter(scene => scene.script);
    if (this.messages.length || this.story.running || !written.length) return [];
    const longest = written.reduce((a, b) => b.characters > a.characters ? b : a);
    return [say('ideaShorter', { title: longest.title }), ...(written.length > 2 ? [say('ideaMerge')] : [])];
  }

  /** Say something to the builder. */
  async send(text = this.text): Promise<void> {
    text = text.trim();
    if (!text || this.sending || this.answering) return;
    this.sending = true;
    this.error = null;
    this.atEnd = true;
    this.text = '';
    try {
      const chat = await this.connect();
      await chat.send(text, this.story.modelId ?? undefined);
    } catch (error) {
      console.error('The builder did not get the message:', error);
      this.error = describeHttpError(error, this.translate);
      this.text ||= text;  // To send it again
    } finally {
      this.sending = false;
    }
  }

  onKey(event: KeyboardEvent): void {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    void this.send();
  }

  onScroll(): void {
    const talk = this.talk!.nativeElement;
    this.atEnd = talk.scrollHeight - talk.scrollTop - talk.clientHeight < 40;
  }

  words(message: Message): string {
    return message.isText() || message.isAgent() ? message.content.content : '';
  }

  /** What the builder did for an answer. */
  done(message: Message): IDone[] {
    if (!message.isAgent()) return [];
    const { steps, status } = message.content as AgentContent;
    const finished = new Set(steps.filter(step => step.type === 'tool_result').map(step => step.callId));
    const over = status === 'complete' || status === 'error';
    return steps.filter(step => step.type === 'tool_call' && TOOLS[step.title]).map(step => {
      const running = !over && !finished.has(step.callId);
      const scenes = numbersOf(step.content);
      const key = `story.builder.${running ? 'doing' : 'did'}.${TOOLS[step.title]}`;
      const text = this.translate.instant(key) as string;
      return { id: step.id, running, text: scenes ? `${text}: ${this.translate.instant('story.builder.scenes', { scenes })}` : text };
    });
  }

  failure(message: Message): string | null {
    return message.isAgent() && message.content.status === 'error' ? message.content.error ?? '' : null;
  }

  trackById(_: number, message: Message): number {
    return message.id;
  }

  /** The builder's chat, opened once. */
  private connect(): Promise<BuilderChat> {
    this.opening ??= this.open().catch(error => {
      this.opening = null;
      throw error;
    });
    return this.opening;
  }

  private async open(): Promise<BuilderChat> {
    const chat = new BuilderChat(await this.api.getStoryBuilder(this.story.conversationId), {
      streamingService: this.streaming, apiService: this.api, notificationService: this.notifications, translate: this.translate
    });
    if (this.destroyed) {
      chat.close();
      return chat;
    }
    this.chat = chat;
    this.subscriptions.add(chat.answers.streamingMessage$.subscribe(message => {
      const results = message?.content.steps.filter(step => step.type === 'tool_call' || step.type === 'tool_result').length ?? 0;
      if (results !== this.results) this.acted.emit();
      this.results = results;
    }));
    await chat.load();
    return chat;
  }
}

/** The scenes a tool was called with: "2" or "2, 3". */
function numbersOf(content: string): string {
  try {
    const { scene, scenes } = JSON.parse(content);
    if (typeof scene === 'number') return String(scene);
    return Array.isArray(scenes) && scenes.every(n => typeof n === 'number') ? scenes.join(', ') : '';
  } catch {
    return '';
  }
}
