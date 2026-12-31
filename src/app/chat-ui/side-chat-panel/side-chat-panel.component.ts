import { ChangeDetectorRef, Component, ElementRef, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { Observable, Subscription, combineLatest, firstValueFrom } from 'rxjs';
import { filter, map } from 'rxjs/operators';
import { Conversation } from '../../data/objects/conversation';
import { Message } from '../../data/objects/message';
import { describeHttpError } from '../../catalog-admin/catalog-admin.utils';
import { ChatStateService } from '../../services/chat-state.service';
import { SideChatService, SidePanelState } from '../../services/side-chat.service';
import { MessageHost } from '../message-host';
import { transcriptOf, voiceMessageOf } from '../composer-files';
import { ChatUiInputfieldComponent } from '../chat-ui-inputfield/chat-ui-inputfield.component';
import { FilePreview } from '../../data/objects/file-preview';
import { UIStateService } from '../../services/ui-state.service';
import { IMessageToShow } from '../../data/models/chat-search.model';
import { unfoldMessage } from '../chat-ui-message/chat-ui-message.component';
import { FOUND_FLASH, FOUND_MARKS, FOUND_SETTLES, clearFoundMarks, showFound } from '../found-message';
import { ConversationFilesDialogService } from '../../components/conversation-files/conversation-files-dialog.service';

/** A side chat in the panel's list. */
interface SideChatItem {
  id: string;
  title: string;
  // The start of the message it was forked from, if this browser has it
  from: string;
  fromUser: boolean;
  // When it got its newest message, or was created
  when: Date;
  // One of the side chats of the message whose badge opened the list
  focus: boolean;
}

/** What the panel shows. */
interface PanelView {
  panel: SidePanelState;
  parentName: string;
  items: SideChatItem[];
  // The open side chat
  title: string;
  isNew: boolean;
  forkId: number | null;
  forkFromUser: boolean;
  forkTime: Date | null;
  forkExcerpt: string;
}

/** How long the main chat marks the message a side chat was forked from, after "Forked from". */
const FLASH_MS = 1600;

/**
 * The side chat panel (docs/side_chats.md): next to the chat on wide screens, a sheet over it on a
 * phone. It lists the side chats of the open conversation, or shows one of them: the message it
 * was forked from, its messages (the chat's message component, without editing) and a composer.
 */
@Component({
  selector: 'app-side-chat-panel',
  templateUrl: './side-chat-panel.component.html',
  styleUrls: ['./side-chat-panel.component.scss'],
  // Its messages ask it for what they need (ChatUiMessageComponent)
  providers: [{ provide: MessageHost, useExisting: SideChatPanelComponent }],
  // Files dropped on the panel are its composer's, not the chat's (ChatUiInputfieldComponent.ownDrops)
  host: { 'data-drop-area': '' },
  standalone: false
})
export class SideChatPanelComponent implements MessageHost, OnInit, OnDestroy {
  @ViewChild(ChatUiInputfieldComponent) private composer?: ChatUiInputfieldComponent;
  @ViewChild('body') private body?: ElementRef<HTMLElement>;

  userName = 'user';
  aiName = 'Assistant';
  agentAvatar: string | null = null;
  agentName: string | null = null;

  // Files attached in the composer, sent with the next message
  pendingFiles: FilePreview[] = [];
  sending = false;
  // A voice message waits for its transcript before it is sent
  transcribing = false;
  promoting = false;

  readonly messages$: Observable<Message[]> = this.sideChats.messages$;
  readonly streamingMessage$: Observable<Message | null> = this.sideChats.streamingMessage$;
  readonly isStreaming$: Observable<boolean> = this.sideChats.isStreaming$;
  readonly effectiveModel$ = this.sideChats.effectiveModel$;

  readonly view$: Observable<PanelView | null> = combineLatest([
    this.sideChats.panel$, this.sideChats.sideChats$, this.sideChats.openSideChat$,
    this.chatState.messages$, this.chatState.activeConversation$
  ]).pipe(
    map(([panel, sides, open, parentMessages, parent]) => panel
      ? this.buildView(panel, sides, open, parentMessages, parent)
      : null)
  );

  private shown: SidePanelState | null = null;  // The side chat the composer is for
  private streaming = false;
  private messages: Message[] = [];
  private subscriptions = new Subscription();
  private flashTimer: ReturnType<typeof setTimeout> | null = null;
  // The message a search opened (docs/chat_search.md) stands out for a moment
  flashedMessageId: number | null = null;
  private stopShowing?: () => void;

  constructor(
    public sideChats: SideChatService,
    private chatState: ChatStateService,
    private snackBar: MatSnackBar,
    private translate: TranslateService,
    private cdr: ChangeDetectorRef,
    private host: ElementRef<HTMLElement>,
    private uiState: UIStateService,
    private filesDialog: ConversationFilesDialogService
  ) {}

  get isMobile(): boolean {
    return this.uiState.isMobile;
  }

  ngOnInit(): void {
    // The side chat's agent (its own, which may differ from its conversation's)
    this.subscriptions.add(this.sideChats.activePersona$.subscribe(persona => {
      this.agentAvatar = persona?.avatar ?? null;
      this.agentName = persona?.name?.trim() || null;
      this.cdr.markForCheck();
    }));
    this.subscriptions.add(this.sideChats.isStreaming$.subscribe(streaming => this.streaming = streaming));
    this.subscriptions.add(this.sideChats.messages$.subscribe(messages => this.messages = messages));
    // A new side chat: the composer is ready to type in
    this.subscriptions.add(this.sideChats.panel$.subscribe(panel => {
      this.changeDraft(panel);
      if (panel?.view === 'chat' && !panel.sideId && !this.isPhone()) {
        setTimeout(() => this.composer?.focusInput());
      }
    }));
    // A search opened one of its messages: shown once the panel has it
    this.subscriptions.add(combineLatest([
      this.chatState.messageToShow$, this.sideChats.panel$, this.sideChats.messages$
    ]).subscribe(([message, panel, messages]) => {
      if (!message || panel?.view !== 'chat' || panel.sideId !== message.conversationId) return;
      if (messages.some(other => other.id === message.messageId)) setTimeout(() => this.showMessage(message));
    }));
  }

  ngOnDestroy(): void {
    this.changeDraft(null);
    this.subscriptions.unsubscribe();
    if (this.flashTimer) clearTimeout(this.flashTimer);
    this.stopShowing?.();
  }

  /** Show the message a search opened, its words marked; again while it is still being laid out. */
  private showMessage(message: IMessageToShow): void {
    const body = this.body?.nativeElement;
    const element = body?.querySelector<HTMLElement>(`app-chat-ui-message[data-message-id="${message.messageId}"]`);
    if (!body || !element || this.chatState.messageToShow$.getValue() !== message) return;
    this.stopShowing?.();
    this.chatState.messageToShow$.next(null);
    this.flashedMessageId = message.messageId;

    const show = () => showFound(body, element, message.terms, () => {
      unfoldMessage(message.messageId);
      this.cdr.detectChanges();
    });
    show();
    const observer = new ResizeObserver(show);
    observer.observe(element.parentElement!);
    const settled = () => observer.disconnect();
    const readerEvents = ['wheel', 'touchstart', 'keydown', 'pointerdown'];
    readerEvents.forEach(name => body.addEventListener(name, settled, { passive: true, once: true }));
    const timers = [
      setTimeout(settled, FOUND_SETTLES),
      setTimeout(() => this.flashedMessageId = null, FOUND_FLASH),
      setTimeout(() => this.stopShowing?.(), FOUND_MARKS)
    ];
    this.stopShowing = () => {
      settled();
      readerEvents.forEach(name => body.removeEventListener(name, settled));
      timers.forEach(timer => clearTimeout(timer));
      clearFoundMarks();
      this.flashedMessageId = null;
      this.stopShowing = undefined;
    };
  }

  private buildView(panel: SidePanelState, sides: Conversation[], open: Conversation | null,
                    parentMessages: Message[], parent: Conversation | null): PanelView {
    const byId = new Map(parentMessages.map(message => [message.id, message]));
    const items = [...sides]
      .sort((a, b) => b.lastActivity.getTime() - a.lastActivity.getTime())
      .map(side => {
        const fork = side.forkMessageId != null ? byId.get(side.forkMessageId) : undefined;
        return {
          id: side.id,
          title: side.name,
          from: fork ? this.excerpt(fork, 70) : '',
          fromUser: fork?.roleName === 'user',
          when: side.lastActivity,
          focus: panel.focusForkId != null && side.forkMessageId === panel.focusForkId
        };
      });
    const forkId = panel.view === 'chat' ? (panel.sideId ? open?.forkMessageId ?? null : panel.forkMessageId) : null;
    const fork = forkId != null ? byId.get(forkId) : undefined;
    return {
      panel,
      parentName: parent?.name ?? '',
      items,
      title: open?.name ?? this.translate.instant('sideChat.new'),
      isNew: panel.view === 'chat' && !panel.sideId,
      forkId,
      forkFromUser: fork?.roleName === 'user',
      // A message id is the server's clock in milliseconds: its time, also when this browser hasn't loaded it
      forkTime: forkId != null && forkId > 0 ? new Date(forkId) : null,
      forkExcerpt: fork ? this.excerpt(fork, 180) : ''
    };
  }

  /** The start of a message's text, on one line. */
  private excerpt(message: Message, length: number): string {
    const text = (message.isText() ? message.content.content : message.isAgent() ? message.content.content : '') ?? '';
    const plain = text.replace(/[#*_`>]+/g, '').replace(/\s+/g, ' ').trim();
    return plain.length > length ? plain.slice(0, length).replace(/\s+\S*$/, '') + '…' : plain;
  }

  private isPhone(): boolean {
    return window.matchMedia('(max-width: 768px)').matches;
  }

  // =========================================================================
  // The panel
  // =========================================================================

  close(): void {
    this.sideChats.close();
  }

  openList(): void {
    this.sideChats.openList();
  }

  openSide(id: string): void {
    this.sideChats.openSide(id);
  }

  /** Show the message the side chat was forked from in the chat, marked for a moment (the sheet closes on a phone). */
  showFork(forkId: number | null): void {
    if (forkId == null) return;
    if (this.isPhone()) {
      this.close();
    }
    setTimeout(() => {
      const element = document.querySelector<HTMLElement>(`app-chat-ui app-chat-ui-message[data-message-id="${forkId}"]`);
      if (!element || this.host.nativeElement.contains(element)) return;
      element.scrollIntoView({ block: 'center', behavior: 'smooth' });
      element.classList.add('side-chat-fork--flash');
      if (this.flashTimer) clearTimeout(this.flashTimer);
      this.flashTimer = setTimeout(() => element.classList.remove('side-chat-fork--flash'), FLASH_MS);
    });
  }

  // =========================================================================
  // Writing
  // =========================================================================

  /**
   * What is typed for a side chat, or waits there for the end of an answer, is kept while another
   * one is shown or the panel is closed. It would go out in the wrong one, or be lost.
   */
  private changeDraft(panel: SidePanelState | null): void {
    const before = this.shown, now = panel?.view === 'chat' ? panel : null;
    this.shown = now;
    if (this.isStill(before)) return;
    const key = (state: SidePanelState) => state.sideId ?? `new ${state.forkMessageId}`;
    if (before && this.composer) {
      this.sideChats.drafts.set(key(before), this.composer.messageText);
      this.composer.sendQueued = false;
    }
    const draft = now && this.sideChats.drafts.get(key(now));
    if (now && (draft || this.composer)) setTimeout(() => this.composer?.setText(draft ?? ''));
  }

  /** This side chat is the one shown; a new one that got its id with its first message still is. */
  private isStill(side: SidePanelState | null): boolean {
    if (!side || !this.shown) return false;
    return side.sideId ? side.sideId === this.shown.sideId : side.forkMessageId === this.shown.forkMessageId;
  }

  /** The composer sent a message: with the files attached in it. */
  async onMessageSent(text: string): Promise<void> {
    const files = this.pendingFiles;
    if (!text.trim() && !files.length) return;
    this.pendingFiles = [];
    await this.send(text, files);
  }

  /**
   * Files attached in the composer: kept for the next message. A voice message is sent on its own,
   * with its transcript as its text, once the transcript is there.
   */
  async onFilesSelected(files: FilePreview[]): Promise<void> {
    const voice = voiceMessageOf(files);
    if (!voice) {
      this.pendingFiles = files;
      return;
    }
    if ((voice as any).isSent) return;
    (voice as any).isSent = true;
    this.transcribing = true;
    const side = this.shown;
    const transcript = await transcriptOf(voice);
    // An answer may have begun while it was recorded
    await firstValueFrom(this.isStreaming$.pipe(filter(writing => !writing)));
    this.transcribing = false;
    if (this.isStill(side)) await this.send(transcript, [voice]);
  }

  private async send(text: string, files: FilePreview[]): Promise<void> {
    this.sending = true;
    try {
      await this.sideChats.send(text, files);
    } catch (error) {
      console.error('Failed to send in the side chat:', error);
      this.showError('sideChat.sendFailed', error);
    } finally {
      this.sending = false;
      this.cdr.markForCheck();
    }
  }

  /** "Files of this chat" in the composer: the side chat's files (with its conversation's up to the fork). */
  showFiles(sideId: string | null, title: string): void {
    if (sideId) void this.filesDialog.open(sideId, title);
  }

  stop(): void {
    void this.sideChats.stop();
  }

  async promote(): Promise<void> {
    if (this.promoting) return;
    this.promoting = true;
    try {
      const conversation = await this.sideChats.promote();
      if (conversation) {
        this.snackBar.open(this.translate.instant('sideChat.promoted', { name: conversation.name }),
                           this.translate.instant('sideChat.openPromoted'), { duration: 6000 })
          .onAction().subscribe(() => void this.chatState.loadConversation(conversation.id));
      }
    } catch (error) {
      console.error('Failed to make the side chat a conversation:', error);
      this.showError('sideChat.promoteFailed', error);
    } finally {
      this.promoting = false;
      this.cdr.markForCheck();
    }
  }

  async deleteSide(id: string): Promise<void> {
    if (!confirm(this.translate.instant('sideChat.deleteConfirm'))) return;
    try {
      await this.sideChats.deleteSideChat(id);
    } catch (error) {
      console.error('Failed to delete the side chat:', error);
      this.showError('sideChat.deleteFailed', error);
    }
  }

  private showError(key: string, error: unknown): void {
    this.snackBar.open(this.translate.instant(key, { error: describeHttpError(error, this.translate) }),
                       undefined, { duration: 6000 });
  }

  /** The newest answer of the side chat (it can be regenerated). */
  isLastAiMessage(message: Message, index: number, messages: Message[]): boolean {
    if (message.roleName === 'user' || message.roleName === 'system') return false;
    return !messages.slice(index + 1).some(later => later.roleName !== 'user' && later.roleName !== 'system');
  }

  trackById(_: number, message: Message): number {
    return message.id;
  }

  // =========================================================================
  // MessageHost: what the side chat's messages ask for
  // =========================================================================

  get isStreaming(): boolean {
    return this.streaming;
  }

  get canEdit(): boolean {
    return false;
  }

  get canForkSideChats(): boolean {
    return false;
  }

  sideChatCount(): number {
    return 0;
  }

  openSideChat(): void {}

  openSideChatsOf(): void {}

  deleteMessage(messageId: number): void {
    this.sideChats.deleteMessage(messageId).catch(error => this.showError('sideChat.deleteFailed', error));
  }

  switchAlternative(message: Message, position: number): Promise<void> {
    return this.chatState.switchAlternative(message, position);
  }

  deleteAlternative(message: Message): Promise<void> {
    return this.chatState.deleteAlternative(message);
  }

  patchMessage(): Promise<void> {
    return Promise.reject(new Error('Side chats are not edited'));
  }

  resendEditedMessage(): Promise<void> {
    return Promise.reject(new Error('Side chats are not edited'));
  }

  insertMessage(): Promise<void> {
    return Promise.reject(new Error('Side chats are not edited'));
  }

  resendMessage(): Promise<void> {
    return Promise.reject(new Error('Side chats are not edited'));
  }

  countMessagesAfter(message: Message): number {
    return this.messages.filter(other => Message.compare(other, message) > 0).length;
  }

  regenerateMessage(message: Message, modelId?: number, instruction: string | null = null): void {
    this.sideChats.regenerate(message, modelId, instruction).catch(error => this.showError('sideChat.sendFailed', error));
  }

  rateMessage(message: Message, rating: number | null): void {
    this.chatState.rateMessage(message, rating).catch(error => console.error('Failed to rate message:', error));
  }
}
