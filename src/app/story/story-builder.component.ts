import {
  AfterViewChecked, Component, ElementRef, EventEmitter, Input, OnDestroy, OnInit, Output, ViewChild
} from '@angular/core';
import { AsyncPipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { BehaviorSubject, combineLatest, firstValueFrom, Observable, Subscription } from 'rxjs';
import { filter, map, shareReplay } from 'rxjs/operators';
import { describeHttpError } from '../catalog-admin/catalog-admin.utils';
import { ChatUiInputfieldComponent } from '../chat-ui/chat-ui-inputfield/chat-ui-inputfield.component';
import { ChatUiMessageComponent } from '../chat-ui/chat-ui-message/chat-ui-message.component';
import { transcriptOf, voiceMessageOf } from '../chat-ui/composer-files';
import { MessageHost } from '../chat-ui/message-host';
import { ModelPickerComponent, SelectionSource } from '../chat-ui/model-picker/model-picker.component';
import { PanelEdgeComponent } from '../components/panel-edge/panel-edge.component';
import { IConversationSelection, IPublicModel, IPublicPersona, PersonaValues } from '../data/models/catalog.model';
import { IStory, IStoryBuilder, IStoryChange, IStoryPlace, IStoryProposal } from '../data/models/story.model';
import { FilePreview } from '../data/objects/file-preview';
import { Message } from '../data/objects/message';
import { ApiService } from '../services/api.service';
import { CatalogService } from '../services/catalog.service';
import { NotificationService } from '../services/notification.service';
import { SettingsStateService } from '../services/settings-state.service';
import { StreamingService } from '../services/streaming.service';
import { UIStateService } from '../services/ui-state.service';
import { BuilderChat } from './builder-chat';
import { StoryChangeComponent } from './story-change.component';
import { StoryHeardComponent } from './story-heard.component';
import { StoryHost } from './story-host';
import { StoryPlaceComponent } from './story-place.component';
import { linkTarget, placeTarget } from './story-places';
import { StoryProposalComponent } from './story-proposal.component';
import { askSince } from './story-since-dialog.component';

/**
 * The chat with the story's builder, beside the story: it changes it with its tools as the user
 * asks. It is a side chat like the main chat's (SideChatPanelComponent): the chat's messages and
 * composer, with a model and an agent of its own.
 */
@Component({
  selector: 'app-story-builder',
  standalone: true,
  imports: [
    AsyncPipe, ChatUiInputfieldComponent, ChatUiMessageComponent, MatButtonModule, MatIconModule, ModelPickerComponent,
    PanelEdgeComponent, StoryChangeComponent, StoryHeardComponent, StoryPlaceComponent, StoryProposalComponent, TranslateModule
  ],
  templateUrl: './story-builder.component.html',
  styleUrls: ['../chat-ui/side-chat-panel/side-chat-panel.component.scss', './story-builder.component.scss'],
  // Its messages ask it for what they need (ChatUiMessageComponent)
  providers: [{ provide: MessageHost, useExisting: StoryBuilderComponent }],
  // Files dropped on the panel are its composer's
  host: { 'data-drop-area': '' }
})
export class StoryBuilderComponent implements MessageHost, SelectionSource, OnInit, AfterViewChecked, OnDestroy {
  @Input({ required: true }) story!: IStory;
  @Output() closed = new EventEmitter<void>();
  /** The builder did something: the story may be another one. */
  @Output() acted = new EventEmitter<void>();
  /** Something was taken back, or the user said yes or no: the story as it is now. */
  @Output() turned = new EventEmitter<IStory>();
  /** A scene (its id), the notes or the voices are to be shown on the page. */
  @Output() shown = new EventEmitter<number | 'notes' | 'voices'>();
  @ViewChild('talk') private talk?: ElementRef<HTMLElement>;
  @ViewChild(ChatUiInputfieldComponent) private composer?: ChatUiInputfieldComponent;

  chat: BuilderChat | null = null;
  error: string | null = null;  // The chat couldn't be opened
  // Files attached in the composer, sent with the next message
  pendingFiles: FilePreview[] = [];
  // A voice message waits for its transcript before it is sent
  transcribing = false;

  readonly selection$ = new BehaviorSubject<IConversationSelection>({ modelId: null, personaId: null, personaValues: null });
  readonly effectiveModel$: Observable<IPublicModel | null>;
  readonly activePersona$: Observable<IPublicPersona | null>;

  private given: IStoryPlace | null = null;  // The place the next message is about, if the user asked about one
  private noPlace = false;  // The next message is about nothing in particular
  private builder: IStoryBuilder | null = null;
  private persona: IPublicPersona | null = null;
  private sending = false;
  turning = false;  // A change is being taken back
  answering = false;  // The yes or no to a proposal is on its way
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
    readonly uiState: UIStateService,
    private api: ApiService,
    private streaming: StreamingService,
    private notifications: NotificationService,
    private snackBar: MatSnackBar,
    private translate: TranslateService,
    private dialog: MatDialog,
    catalog: CatalogService,
    settings: SettingsStateService,
    readonly page: StoryHost
  ) {
    this.effectiveModel$ = combineLatest([this.selection$, catalog.models$, settings.settings$]).pipe(
      map(([selection, models, current]) => catalog.resolveModel(selection.modelId, current?.defaultModelId, models)),
      shareReplay(1)
    );
    this.activePersona$ = combineLatest([this.selection$, catalog.personas$]).pipe(
      map(([selection, personas]) => personas.find(persona => persona.id === selection.personaId) ?? null),
      shareReplay(1)
    );
    this.subscriptions.add(this.activePersona$.subscribe(persona => this.persona = persona));
  }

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

  get messages(): Message[] {
    const writing = this.chat?.answers.streamingMessage$.value;
    return this.chat?.messages.filter(message => message.id !== writing?.id) ?? [];
  }

  onScroll(): void {
    const talk = this.talk!.nativeElement;
    this.atEnd = talk.scrollHeight - talk.scrollTop - talk.clientHeight < 40;
  }

  // Writing

  /** It takes no message now: the composer keeps what is sent until it does. */
  get busy(): boolean {
    return this.sending || this.transcribing || this.isStreaming;
  }

  /** Say something to the builder, after what it is doing now. */
  ask(text: string, place: IStoryPlace | null = null): void {
    this.given = place;
    if (this.busy) this.composer?.queue(text);
    else void this.send(text);
  }

  /** The user wants to ask about a place: the message is still to be written. */
  about(place: IStoryPlace): void {
    this.given = place;
    this.composer?.focusInput();
  }

  /** What the next message is about: what the user asked about, or the line they hear. */
  get place(): IStoryPlace | null {
    return this.given ?? (this.noPlace ? null : this.page.place);
  }

  leavePlace(): void {
    this.given = null;
    this.noPlace = true;
  }

  /** Writing takes a while, so the audio waits. */
  onFocus(event: FocusEvent): void {
    if ((event.target as HTMLElement).tagName === 'TEXTAREA') this.page.writes();
  }

  private async send(text: string, files: FilePreview[] = []): Promise<void> {
    text = text.trim();
    if ((!text && !files.length) || this.sending || this.isStreaming) return;
    const place = this.place;
    this.given = null;
    this.noPlace = false;
    this.sending = true;
    this.atEnd = true;
    try {
      const chat = await this.connect();
      this.error = null;
      await chat.send(text, files, place);
    } catch (error) {
      this.failed(error);
    } finally {
      this.sending = false;
    }
  }

  onMessageSent(text: string): void {
    const files = this.pendingFiles;
    this.pendingFiles = [];
    void this.send(text, files);
  }

  /** Files attached in the composer are kept for the next message, a voice message is sent on its own. */
  async onFilesSelected(files: FilePreview[]): Promise<void> {
    const voice = voiceMessageOf(files);
    if (!voice) {
      this.pendingFiles = files;
      return;
    }
    if (this.transcribing) return;
    this.transcribing = true;
    const transcript = await transcriptOf(voice);
    // An answer may have begun while it was recorded
    if (this.chat) await firstValueFrom(this.chat.answers.isStreaming$.pipe(filter(writing => !writing)));
    this.transcribing = false;
    await this.send(transcript, [voice]);
  }

  // The model and agent (the picker in the composer)

  selectModel(modelId: number | null): Promise<void> {
    return this.select({ modelId });
  }

  selectPersona(persona: IPublicPersona | null, values: PersonaValues | null = null): Promise<void> {
    return this.select({
      personaId: persona?.id ?? null, personaValues: persona && values && Object.keys(values).length ? values : null
    });
  }

  private async select(changes: Partial<IConversationSelection>): Promise<void> {
    const before = this.selection$.value;
    const selection = { ...before, ...changes };
    this.selection$.next(selection);
    try {
      await this.api.updateConversationSelection(this.builder!.conversationId, this.builder!.name, selection);
    } catch (error) {
      this.selection$.next(before);
      this.failed(error);
    }
  }

  // MessageHost: what the messages ask for

  readonly userName = 'user';
  readonly aiName = 'Assistant';
  readonly canEdit = false;
  readonly canForkSideChats = false;

  get agentName(): string {
    return this.persona?.name?.trim() || this.translate.instant('story.builder.title');
  }

  get agentAvatar(): string | null {
    return this.persona?.avatar ?? null;
  }

  /** An answer is being written. */
  get isStreaming(): boolean {
    return this.chat?.answers.isStreaming$.value ?? false;
  }

  sideChatCount(): number {
    return 0;
  }

  openSideChat(): void {}

  openSideChatsOf(): void {}

  deleteMessage(id: number): void {
    this.chat?.delete(id).catch(error => this.failed(error));
  }

  switchAlternative(message: Message, position: number): Promise<void> {
    return this.chat!.switchAlternative(message.id, position);
  }

  deleteAlternative(message: Message): Promise<void> {
    return this.chat!.deleteAlternative(message.id);
  }

  /** A new version of an answer, which begins with the story as it was before the old one. */
  async regenerateMessage(message: Message, modelId?: number, instruction: string | null = null): Promise<void> {
    if (this.busy || this.turning) return;
    const change = this.changeOf(message);
    if (change && !change.takenBack && !await this.turnBack(change, true)) return;
    this.atEnd = true;
    this.chat?.regenerate(message, modelId, instruction);
  }

  // The places the messages point at

  followStoryLink(message: Message, link: string, play: boolean): void {
    this.goTo(linkTarget(this.story, message.story?.links, link), play);
  }

  /** Show what a message of the user is about. */
  showPlace(place: IStoryPlace): void {
    this.goTo(placeTarget(this.story, place), false);
  }

  private goTo(target: ReturnType<typeof linkTarget>, play: boolean): void {
    if (target) this.page.goTo(target, play);
    else this.snackBar.open(this.translate.instant('story.place.gone'), undefined, { duration: 5000 });
  }

  // What the answers changed in the story

  /** What this answer changed, if it still can be taken back. */
  changeOf(message: Message): IStoryChange | undefined {
    const versions = message.alternatives;
    // The changes are the newest version's
    if (versions && versions.position < versions.count) return undefined;
    return this.story.changes.find(change => change.messageId === message.id);
  }

  /**
   * Take a change back, or bring it back; asks first if something of it was changed since.
   * @param anew The answer is written anew after it.
   */
  async turnBack(change: IStoryChange, anew = false): Promise<boolean> {
    if (this.turning) return false;
    this.turning = true;
    try {
      const { scenes, texts, whole, all } = change.since;
      const choice = scenes.length || texts.length || whole ? await askSince(this.dialog, change.since, anew) : 'ask';
      if (!choice) return false;
      if (choice === 'keep' && all) return true;  // Nothing goes back
      this.turned.emit(await this.api.turnStoryBack(this.story.conversationId, change.id, choice));
      return true;
    } catch (error) {
      this.acted.emit();  // It may have been changed just now: the next try asks
      if (error instanceof HttpErrorResponse && error.status === 409) {
        this.snackBar.open(this.translate.instant('story.changedMeanwhile'), undefined, { duration: 6000 });
      } else {
        this.failed(error);
      }
      return false;
    } finally {
      this.turning = false;
    }
  }

  /** Say yes or no to the voices it wants to have made. The builder hears it with the next message. */
  async answerProposal(proposal: IStoryProposal, yes: boolean): Promise<void> {
    if (this.answering) return;
    this.answering = true;
    try {
      this.turned.emit(await this.api.answerStoryProposal(this.story.conversationId, proposal.id, yes));
    } catch (error) {
      this.acted.emit();  // To show what it is now
      if (error instanceof HttpErrorResponse && error.status === 409) {
        this.snackBar.open(this.translate.instant('story.changedMeanwhile'), undefined, { duration: 6000 });
      } else {
        this.failed(error);
      }
    } finally {
      this.answering = false;
    }
  }

  rateMessage(message: Message, rating: number | null): void {
    this.chat?.rate(message, rating).catch(error => this.failed(error));
  }

  countMessagesAfter(message: Message): number {
    return this.messages.filter(other => Message.compare(other, message) > 0).length;
  }

  patchMessage(): Promise<void> {
    return this.notEdited();
  }

  resendEditedMessage(): Promise<void> {
    return this.notEdited();
  }

  insertMessage(): Promise<void> {
    return this.notEdited();
  }

  resendMessage(): Promise<void> {
    return this.notEdited();
  }

  private notEdited(): Promise<void> {
    return Promise.reject(new Error('The chat with the builder is not edited'));
  }

  private failed(error: unknown): void {
    console.error('The chat with the builder:', error);
    this.snackBar.open(this.translate.instant('story.failed', { error: describeHttpError(error, this.translate) }), undefined, { duration: 6000 });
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
    const builder = await this.api.getStoryBuilder(this.story.conversationId);
    const chat = new BuilderChat(builder.conversationId, {
      streamingService: this.streaming, apiService: this.api, notificationService: this.notifications, translate: this.translate
    });
    if (this.destroyed) {
      chat.close();
      return chat;
    }
    const { modelId = null, personaId = null, personaValues = null } = builder;
    this.selection$.next({ modelId, personaId, personaValues });
    this.builder = builder;
    this.chat = chat;
    this.subscriptions.add(chat.answers.streamingMessage$.subscribe(message => {
      const steps = message?.isAgent() ? message.content.steps : [];
      const results = steps.filter(step => step.type === 'tool_call' || step.type === 'tool_result').length;
      if (results !== this.results) this.acted.emit();
      this.results = results;
    }));
    await chat.load();
    return chat;
  }
}
