import {
  ChangeDetectorRef, Component, Input, Output, EventEmitter, NgZone, OnChanges, OnDestroy, SimpleChanges, ViewChild,
  ElementRef
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MarkdownModule } from 'ngx-markdown';
import { AudioMessageComponent } from '../../components/audio-message/audio-message.component';
import { FileTileComponent } from '../../components/file-tile/file-tile.component';
import { AgentStepsComponent } from './agent-steps/agent-steps.component';
import { SpeechPlayerComponent } from './speech-player/speech-player.component';
import { Message, AgentStatus } from '../../data/objects/message';
import { DomSanitizer, SafeUrl } from '@angular/platform-browser';
import { Router } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { ConnectedPosition, OverlayModule } from '@angular/cdk/overlay';
import { HoldDirective } from '../generate/hold.directive';
import { RegenerateMenuComponent, RegenerateRequest } from '../generate/regenerate-menu.component';
import { MessageHost } from '../message-host';
import { FileType, FilePreviewUtil, FilePreview } from '../../data/objects/file-preview';
import {
  FilePreviewDialogComponent, FilePreviewDialogData, openFilePreview
} from '../../components/file-preview-dialog/file-preview-dialog.component';
import { SpeechService } from '../../services/speech.service';
import { SettingsStateService } from '../../services/settings-state.service';
import { CatalogService } from '../../services/catalog.service';
import { IMessageUsage, IPublicModel } from '../../data/models/catalog.model';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Observable } from 'rxjs';
import { describeHttpError } from '../../catalog-admin/catalog-admin.utils';
import { confirmDialog } from '../../knowledge-base/kb-confirm';
import { NOTE_ROUTE, noteMarkdown, noteSlugFromHref } from '../../knowledge-base/kb-markdown';
import { FilePreviewsService } from '../../services/file-previews.service';
import { ConversationFilesService } from '../../services/conversation-files.service';
import { MessageWithSyncStatus } from '../../repositories/message.repository';
import { IFileRef } from '../../data/models/file.model';
import { IAgentStep } from '../../data/models/message.model';
import { ISpeech } from '../../data/models/speech.model';
import { AnswerFilesComponent, stepFiles, unplacedFiles } from './answer-files/answer-files.component';
import { AnswerPart, FILE_LINK, STORY_LINK, answerParts, findFile } from './answer-parts';

// The IDs the server gives stored files (backend FILE_ID_PATTERN); a file not uploaded yet has another
const SERVER_FILE_ID = /^file_\d+_[0-9a-f]+$/;

// Your own long message shows this many lines and "Read more". One that is at most FOLD_SLACK
// lines longer is shown whole: "Read more" for a line or two would only be in the way
const FOLD_LINES = 10;
const FOLD_SLACK = 3;
// The text of a photo up to this many characters is its caption: the bubble stays as wide as the photo
const CAPTION_CHARS = 200;
// The messages read in full, while the app runs (a message's component can be made anew)
const unfoldedMessages = new Set<Message['id']>();

/** Show a long message of the user in full, as "Read more" does. */
export function unfoldMessage(id: Message['id']): void {
  unfoldedMessages.add(id);
}

@Component({
  selector: 'app-chat-ui-message',
  templateUrl: './chat-ui-message.component.html',
  styleUrls: ['./chat-ui-message.component.scss'],
  standalone: true,
  imports: [
    AgentStepsComponent, AnswerFilesComponent, AudioMessageComponent, CommonModule, FileTileComponent, FormsModule,
    HoldDirective, MarkdownModule, MatButtonModule, MatIconModule, MatTooltipModule, OverlayModule,
    RegenerateMenuComponent, SpeechPlayerComponent, TranslateModule
  ]
})
export class ChatUiMessageComponent implements OnChanges, OnDestroy {
  // Pass the message object from the parent component
  @Input() message!: Message;
  @Input() isLastAiMessage: boolean = false;

  // Event emitter for agent steps expansion (for scroll adjustment)
  @Output() stepsExpanded = new EventEmitter<{ expanded: boolean; messageElement: HTMLElement }>();

  // Variables
  editing: boolean = false;
  backupContent!: string;
  messageTextContent: string = '';
  @ViewChild('editableDiv') editableDiv?: ElementRef<HTMLDivElement>;
  // Why the last edit couldn't be saved
  editError: string | null = null;

  // Manual editing: a message inserted above or below this one
  inserting = false;
  insertPosition: 'before' | 'after' = 'after';
  insertRole: 'user' | 'Assistant' | 'system' = 'user';
  insertText = '';
  insertBusy = false;
  insertError: string | null = null;
  readonly insertRoles: { value: 'user' | 'Assistant' | 'system'; label: string }[] = [
    { value: 'user', label: 'message.insertUser' },
    { value: 'Assistant', label: 'message.insertAssistant' },
    { value: 'system', label: 'message.insertSystem' },
  ];
  readonly insertPositions: { value: 'before' | 'after'; label: string }[] = [
    { value: 'after', label: 'message.insertBelow' },
    { value: 'before', label: 'message.insertAbove' },
  ];

  // Phones: your own messages show edit and delete only after a tap on them
  actionsOpen = false;

  // Your own long message: its text is folded until it is measured ('unknown'), then shown
  // whole, or folded ('cut') with "Read more"
  readonly foldLines = FOLD_LINES;
  foldState: 'unknown' | 'whole' | 'cut' = 'unknown';
  private foldObserver?: ResizeObserver;

  // The copy button shows a check for a moment after copying
  copied = false;
  private copiedTimer: ReturnType<typeof setTimeout> | null = null;

  // The message's text as parts (Markdown, and the files placed in it), worked out again only
  // when the text, the answer's steps or the known files change
  private partsSource: string | null = null;
  private partsState = '';
  private parts: AnswerPart[] = [];
  private placed: ReadonlySet<string> = new Set<string>();
  private images: IFileRef[] = [];

  // Model catalog: per-message model and usage
  showUsage = false;
  catalogModels$: Observable<IPublicModel[]>;
  readonly chatModel$: Observable<IPublicModel | null>;

  // Regenerate's menu: under its button, or above it when there is no room
  regenerateMenu = false;
  readonly regenerateMenuPositions: ConnectedPosition[] = [
    { originX: 'start', originY: 'bottom', overlayX: 'start', overlayY: 'top', offsetY: 6 },
    { originX: 'start', originY: 'top', overlayX: 'start', overlayY: 'bottom', offsetY: -6 },
    { originX: 'end', originY: 'bottom', overlayX: 'end', overlayY: 'top', offsetY: 6 },
    { originX: 'end', originY: 'top', overlayX: 'end', overlayY: 'bottom', offsetY: -6 }
  ];

  // The line that says who wrote the message, with an instruction longer than the line
  noteOpen = false;

  constructor(
    private sanitizer: DomSanitizer,
    private chatUI: MessageHost,
    private dialog: MatDialog,
    private speechService: SpeechService,
    private settingsState: SettingsStateService,
    private elementRef: ElementRef,
    private catalogService: CatalogService,
    private translate: TranslateService,
    private router: Router,
    private filePreviews: FilePreviewsService,
    private conversationFiles: ConversationFilesService,
    private changeDetector: ChangeDetectorRef,
    private ngZone: NgZone
  ) {
    this.catalogModels$ = this.catalogService.models$;
    this.chatModel$ = this.chatUI.effectiveModel$;
  }

  /**
   * The message's only attachment is an image: it is shown large, as in a messenger, and the
   * bubble is as wide as the image, with the text under it. Several attachments are tiles.
   */
  get singlePhoto(): boolean {
    const attachments = this.message?.attachments;
    return !!attachments && attachments.length === 1 && attachments[0].type === 'image';
  }

  /**
   * A photo with more than a caption: the bubble gets the width of a message, so the text isn't a
   * narrow column under the photo. The photo stays as it is.
   */
  get photoWithText(): boolean {
    return this.singlePhoto && (this.message.textContent?.length ?? 0) > CAPTION_CHARS;
  }

  /** Your own messages are folded when they are long; answers and system messages never. */
  get foldable(): boolean {
    return this.message?.roleName === 'user';
  }

  /** Your own long message that was opened with "Read more". */
  get unfolded(): boolean {
    return unfoldedMessages.has(this.message.id);
  }

  /**
   * The text of your own message, as long as it is shown. Its height is measured whenever it
   * changes: the text inside the fold keeps its own height, so folding it doesn't change it.
   */
  @ViewChild('foldContent') set foldContent(ref: ElementRef<HTMLElement> | undefined) {
    this.foldObserver?.disconnect();
    this.foldObserver = undefined;
    if (!ref || !this.foldable || typeof ResizeObserver === 'undefined') return;
    const content = ref.nativeElement;
    this.ngZone.runOutsideAngular(() => {
      this.foldObserver = new ResizeObserver(() => this.measureFold(content));
      this.foldObserver.observe(content);
    });
  }

  /**
   * Fold the text or show it whole. Called after the layout and before the browser paints, so the
   * fold (there from the first layout) and "Read more" are drawn at once.
   */
  private measureFold(content: HTMLElement): void {
    const style = getComputedStyle(content);
    const lineHeight = parseFloat(style.lineHeight) || (parseFloat(style.fontSize) || 16) * 1.6;
    const state = content.offsetHeight > lineHeight * (FOLD_LINES + FOLD_SLACK) ? 'cut' : 'whole';
    if (state !== this.foldState) {
      this.foldState = state;
      this.changeDetector.detectChanges();
    }
  }

  /** "Read more" shows the whole text in place, "Show less" folds it again. */
  toggleFold(event: MouseEvent): void {
    const id = this.message.id;
    if (!unfoldedMessages.has(id)) {
      unfoldedMessages.add(id);
      return;
    }
    // Folding a long text moves its end up: the view goes with it, so "Read more" is where
    // "Show less" was, under the pointer, with the text's first lines above it
    const button = event.currentTarget as HTMLElement;
    const before = button.getBoundingClientRect().top;
    unfoldedMessages.delete(id);
    this.changeDetector.detectChanges();
    const scroller = this.scrollParent(button);
    if (scroller) {
      scroller.scrollTop += button.getBoundingClientRect().top - before;
    }
  }

  /** The element the thread scrolls in. */
  private scrollParent(element: HTMLElement): HTMLElement | null {
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      const overflow = getComputedStyle(parent).overflowY;
      if ((overflow === 'auto' || overflow === 'scroll') && parent.scrollHeight > parent.clientHeight) {
        return parent;
      }
    }
    return null;
  }

  // The server's previews of this message's uploaded files, by file ID
  private serverPreviews = new Map<string, string>();
  private requestedPreviews = new Set<string>();

  /**
   * The server's preview of an attachment: of an image that has none in the browser (a message
   * that came from the server: another device, or after the browser's data was cleared), and
   * the first page of a PDF. Asked for once; null until it is there, and for a file the server
   * has no preview of.
   */
  serverPreview(attachment: FilePreview): string | null {
    const wanted = attachment.type === 'image' ? !attachment.preview : attachment.mimeType === 'application/pdf';
    if (!wanted || !SERVER_FILE_ID.test(attachment.id)) {
      return null;
    }
    if (!this.requestedPreviews.has(attachment.id)) {
      this.requestedPreviews.add(attachment.id);
      // A photo on its own is shown large, so it needs the large preview
      this.filePreviews.url(attachment.id, this.singlePhoto ? 'large' : 'small').then(
        url => this.serverPreviews.set(attachment.id, url),
        () => undefined
      );
    }
    return this.serverPreviews.get(attachment.id) ?? null;
  }

  // Copy message content to clipboard
  copyMessage(): void {
    let textToCopy = '';
    if (this.message.isText()) {
      textToCopy = this.message.textContent || '';
    } else if (this.message.isAgent()) {
      textToCopy = this.message.content.content || '';
    }

    if (textToCopy) {
      navigator.clipboard.writeText(textToCopy).then(() => {
        this.copied = true;
        if (this.copiedTimer) clearTimeout(this.copiedTimer);
        this.copiedTimer = setTimeout(() => {
          this.copied = false;
          this.copiedTimer = null;
        }, 1500);
      }).catch(err => {
        console.error('Failed to copy message:', err);
      });
    }
  }


  ngOnChanges(changes: SimpleChanges) {
    if (changes['message']) {
      // Another text (an edit, another version of the answer): the server deleted its speech
      const previous = changes['message'].previousValue as Message | undefined;
      if (previous && previous.id === this.message.id && previous.version !== this.message.version) {
        this.speechService.changed(this.message);
      }
      this.updateFormattedContent();
    }
  }

  private updateFormattedContent() {
    if (this.message && this.message.isText()) {
      const textContent = this.message.getDisplayContent();
      // Apply user/AI name replacements - markdown will be parsed by ngx-markdown
      this.messageTextContent = textContent
        .replace(/\{\{user\}\}/g, this.chatUI.userName)
        .replace(this.chatUI.aiName + ':', '')
        .replace(/"/ + this.chatUI.aiName + ':' + /"/, '');
    }
  }

  /**
   * The message's text for the chat: its Markdown ([[note]] links open the note on the Knowledge
   * base page), and between that the files it places in its text (answer-parts.ts): an agent's
   * answer shows files of the conversation that way. While an answer is written only its last
   * part changes, so what stands above it is not drawn again.
   */
  get textParts(): AnswerPart[] {
    if (!this.message) return [];
    const answer = this.message.isAgent() ? this.message.content : null;
    if (!answer && this.message.isBeingWritten) this.updateFormattedContent();  // Written in the user's place
    const content = answer ? answer.content || '' : this.messageTextContent;
    const streaming = this.message.content.status === 'responding';
    const steps = answer?.steps ?? [];
    const state = `${streaming}:${steps.length}:${this.conversationFiles.version}`;
    if (content === this.partsSource && state === this.partsState) return this.parts;
    this.partsSource = content;
    this.partsState = state;

    const conversationId = this.message.conversationId;
    // The message's own files come first: what the answer's tools created, the files of notes its
    // knowledge base tools named, or what a message attaches
    const own: IFileRef[] = answer
      ? this.filesOfSteps(steps)
      : (this.message.attachments ?? []).filter(attachment => SERVER_FILE_ID.test(attachment.id)).map(attachment => (
        { fileId: attachment.id, name: attachment.name, mimeType: attachment.mimeType, size: attachment.size }));
    const parts = answerParts(
      content,
      reference => {
        const file = findFile(reference, own, this.conversationFiles.files(conversationId), this.message.id,
          this.conversationFiles.kept(conversationId));
        // Not in the list: the file may be newer than it
        return file === null && this.conversationFiles.retry(conversationId, reference) ? undefined : file;
      },
      streaming,
      name => this.translate.instant('files.notFound', { name: '`' + name.replace(/`/g, '') + '`' })
    );
    for (const part of parts) {
      if (part.type === 'text') part.text = noteMarkdown(part.text);
    }
    this.parts = parts;
    this.placed = new Set(parts.flatMap(part => part.items.map(item => item.file?.fileId ?? '')));
    // The message's images as they follow each other on the page: what stands above the text,
    // then what the text places
    const above = unplacedFiles(steps, this.placed);
    const images = new Map<string, IFileRef>();
    for (const file of [...above.shown, ...above.created, ...parts.flatMap(part => part.items.map(item => item.file))]) {
      if (file?.mimeType.startsWith('image/') && !images.has(file.fileId)) images.set(file.fileId, file);
    }
    this.images = [...images.values()];
    return parts;
  }

  /** The files the answer places in its text (their IDs): they are not shown again above it. */
  get placedFileIds(): ReadonlySet<string> {
    void this.textParts;  // Worked out with the parts, whichever the template asks for first
    return this.placed;
  }

  /**
   * The images this message shows, in their order: an image opened from the message steps to
   * the one before and the one after it in the preview, without closing it in between. The
   * same list until the message's files change.
   */
  get gallery(): IFileRef[] {
    void this.textParts;
    return this.images;
  }

  /** The parts keep their place while the answer grows, so only the last one is drawn again. */
  trackPart(index: number, part: AnswerPart): string {
    return `${index}:${part.type}`;
  }

  trackPlaced(index: number, item: { reference: string }): string {
    return `${index}:${item.reference}`;
  }

  /** Once the Markdown is rendered: links to notes get their look, web links open in a new tab. */
  decorateLinks(): void {
    const host = this.elementRef.nativeElement as HTMLElement;
    host.querySelectorAll<HTMLAnchorElement>('.message-body markdown a[href]').forEach(anchor => {
      if (noteSlugFromHref(anchor.getAttribute('href'))) {
        anchor.classList.add('note-link');
      } else if (this.storyLink(anchor)) {
        this.decorateStoryLink(anchor);
      } else if (/^https?:/i.test(anchor.getAttribute('href') ?? '')) {
        anchor.target = '_blank';
        anchor.rel = 'noopener noreferrer';
      }
    });
  }

  /**
   * A link to a note opens it in the app instead of loading the page again; a link to a file
   * of the conversation (one placed in a table) opens the file.
   */
  onBodyClick(event: MouseEvent): void {
    if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) {
      return;
    }
    const play = (event.target as HTMLElement | null)?.closest<HTMLElement>('button.story-play');
    const anchor = (event.target as HTMLElement | null)?.closest('a');
    const link = play?.dataset['link'] ?? this.storyLink(anchor);
    if (link) {
      event.preventDefault();
      this.chatUI.followStoryLink?.(this.message, link, !!play);
      return;
    }
    const href = anchor?.getAttribute('href') ?? '';
    if (href.startsWith(FILE_LINK)) {
      event.preventDefault();
      const fileId = href.slice(FILE_LINK.length);
      const file = this.conversationFiles.files(this.message.conversationId)?.find(known => known.fileId === fileId)
        ?? this.ownFile(fileId)
        ?? this.conversationFiles.kept(this.message.conversationId).find(known => known.fileId === fileId);
      if (file) this.openFile(file);
      return;
    }
    const slug = noteSlugFromHref(href || null);
    if (!anchor || !slug) {
      return;
    }
    event.preventDefault();
    this.router.navigate([NOTE_ROUTE, slug]);
  }

  /** "3:14" of a link to scene 3, line 14 of a story, where the chat has one. */
  private storyLink(anchor: Element | null | undefined): string {
    const href = anchor?.getAttribute('href') ?? '';
    return this.chatUI.followStoryLink && href.startsWith(STORY_LINK) ? href.slice(STORY_LINK.length) : '';
  }

  /** Beside a link to a place in a story: play from there. */
  private decorateStoryLink(anchor: HTMLAnchorElement): void {
    if (anchor.closest('.story-place')) return;
    const place = document.createElement('span');
    place.className = 'story-place';
    anchor.replaceWith(place);
    const play = document.createElement('button');
    play.type = 'button';
    play.className = 'story-play material-icons';
    play.textContent = 'play_arrow';
    play.dataset['link'] = this.storyLink(anchor);
    play.title = this.translate.instant('listen.fromHere');
    play.setAttribute('aria-label', `${anchor.textContent}: ${play.title}`);
    place.append(anchor, play);
  }

  /** A file of this answer's steps, by its ID. */
  private ownFile(fileId: string): IFileRef | undefined {
    if (!this.message.isAgent()) return undefined;
    return this.filesOfSteps(this.message.content.steps).find(file => file.fileId === fileId);
  }

  /**
   * The files an answer's steps know: what its tools created or showed, then the files of notes
   * that its knowledge base tools named (kept under names of their own, docs/knowledge_base.md).
   */
  private filesOfSteps(steps: IAgentStep[]): IFileRef[] {
    return [
      ...steps.flatMap(step => [...stepFiles(step, 'files'), ...stepFiles(step, 'shownFiles')]),
      ...steps.flatMap(step => stepFiles(step, 'kbFiles'))
    ];
  }

  /** Open a stored file in the preview dialog; an image of this message steps to its other images. */
  private openFile(file: IFileRef): void {
    openFilePreview(this.dialog, file, this.gallery);
  }

  getAttachmentIcon(type: FileType): string {
    return FilePreviewUtil.getFileIcon(type);
  }

  onAttachmentClick(event: MouseEvent, attachment: FilePreview): void {
    event.preventDefault();
    this.openFilePreviewDialog(attachment);
  }

  createDownloadUrl(file: File): SafeUrl {
    const objectUrl = URL.createObjectURL(file);
    return this.sanitizer.bypassSecurityTrustUrl(objectUrl);
  }

  /** An attachment of this message as the preview dialog takes it. */
  private attachmentData(attachment: FilePreview): FilePreviewDialogData {
    return {
      fileId: attachment.id,
      fileName: attachment.name,
      fileSize: attachment.sizeFormatted,
      fileType: attachment.type as FileType,
      mimeType: attachment.mimeType,
      // Pass local content if available
      localUrl: attachment.preview,
      localFile: attachment.file,
      // Pass message info for thumbnail regeneration on synced images
      messageId: this.message.id,
      conversationId: this.message.conversationId
    };
  }

  openFilePreviewDialog(attachment: FilePreview): void {
    const dialogData = this.attachmentData(attachment);
    // An image of several: the preview steps through the message's images
    const images = (this.message.attachments ?? []).filter(other => other.type === FileType.IMAGE);
    if (images.length > 1 && images.includes(attachment)) {
      dialogData.gallery = images.map(other => other === attachment ? dialogData : this.attachmentData(other));
    }

    this.dialog.open(FilePreviewDialogComponent, {
      data: dialogData,
      panelClass: 'file-preview-dialog-panel',
      autoFocus: 'dialog',  // As openFilePreview()
      hasBackdrop: false, // Component handles its own backdrop
      maxWidth: '100vw',
      maxHeight: '100vh',
      width: '100vw',
      height: '100vh'
    });
  }

  // Edit message button: the text of a text message, the answer text of an agent message
  editMessage() {
    if (!this.isEditable) {
      return;
    }

    // Backup the current content
    this.backupContent = this.editableText;
    this.editError = null;
    this.alternativeError = null;

    // Enable editing, with the cursor at the end of the text
    this.editing = true;
    setTimeout(() => {
      const field = this.editableDiv?.nativeElement;
      if (!field) return;
      field.focus({ preventScroll: true });
      const selection = window.getSelection();
      selection?.selectAllChildren(field);
      selection?.collapseToEnd();
    });
  }

  /** In the edit field, Ctrl or ⌘ and Enter saves, Escape cancels. */
  onEditKeydown(event: KeyboardEvent): void {
    if (event.isComposing) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      this.abortEditing();
    } else if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void this.doneEditing();
    }
  }

  /** What saving the edit does: a new version, and where the messages after this one stay. */
  get editNote(): string {
    return this.newVersionNote(this.resendsOnEdit, !this.resendsOnEdit);
  }

  /** What regenerating the message does, as editNote. */
  get regenerateNote(): string {
    return this.newVersionNote(false, this.manualEditing);
  }

  /** @param stay - The messages after this one stay as they are; otherwise with the version shown now. */
  private newVersionNote(answered: boolean, stay: boolean): string {
    const versions = this.message.alternatives;
    const count = this.chatUI.countMessagesAfter(this.message);
    const note = this.translate.instant(`message.editNote.${answered ? 'guided' : 'manual'}`,
      { version: (versions?.count ?? 1) + 1 });
    if (!count) return note;
    const after = this.translate.instant(`message.editNote.${stay ? 'manual' : 'guided'}After${count === 1 ? 'One' : ''}`,
      { count, shown: versions?.position ?? 1 });
    return `${note} ${after}`;
  }

  /** The text an edit changes. */
  get editableText(): string {
    if (this.message.isAgent()) {
      return this.message.content.content || '';
    }
    return this.message.isText() ? this.message.textContent || '' : '';
  }

  // A tap on your own message shows or hides its actions (only phones hide them, see the styles)
  toggleActions(event: MouseEvent) {
    if (this.message.roleName !== 'user' || this.editing) {
      return;
    }
    // Taps on links, buttons, attachments and the audio player keep their own meaning
    const target = event.target as HTMLElement;
    if (target.closest('a, button, input, audio, .message-attachments, .editable-message')) {
      return;
    }
    this.actionsOpen = !this.actionsOpen;
  }

  // Delete message button: of a message with other versions only the version shown
  deleteMessage() {
    if (this.message.alternatives && !this.message.isLocal) {
      void this.deleteVersion();
      return;
    }
    this.chatUI.deleteMessage(this.message.id!);
  }

  // ===== Versions of a message (docs/answer_versions.md) =====

  /** Delete the version shown; asked first when messages after it belong to it alone. */
  private async deleteVersion(): Promise<void> {
    const versions = this.message.alternatives;
    if (!versions || this.alternativeBusy || this.chatUI.isStreaming) {
      return;
    }
    const shared = !versions.tails || versions.tails.some((own, index) => own === null && index !== versions.position - 1);
    const lost = shared ? 0 : this.chatUI.countMessagesAfter(this.message);
    if (lost && !await confirmDialog(this.dialog, {
      title: this.translate.instant('message.deleteVersionTitle', { version: versions.position }),
      message: [
        this.translate.instant(lost === 1 ? 'message.deleteVersionTextOne' : 'message.deleteVersionText', { count: lost }),
        versions.position < versions.count
          ? this.translate.instant('message.deleteVersionThenNext')
          : this.translate.instant('message.deleteVersionThen', { version: versions.position - 1 })
      ].join(' '),
      confirmLabel: this.translate.instant(
        lost === 1 ? 'message.deleteVersionConfirmOne' : 'message.deleteVersionConfirm', { count: lost }),
      danger: true
    })) {
      return;
    }
    await this.changeVersion('message.deleteVersionFailed', () => this.chatUI.deleteAlternative(this.message));
  }

  /** The versions differ in the messages after them: the chat can go back and forth between them. */
  get forked(): boolean {
    return !!this.message.alternatives?.tails;
  }

  /** The tooltip of the arrows: the version they lead to, and how many messages of its own it has. */
  versionTitle(position: number): string {
    const versions = this.message.alternatives;
    if (!versions || position < 1 || position > versions.count) {
      return this.translate.instant(position < 1 ? 'message.previousVersion' : 'message.nextVersion');
    }
    const own = versions.tails?.[position - 1];
    return this.translate.instant(
      !own ? 'message.version' : own === 1 ? 'message.versionWithOne' : 'message.versionWith', { version: position, count: own });
  }

  /** A version is being switched to. */
  alternativeBusy = false;
  /** Why switching or deleting a version failed. */
  alternativeError: string | null = null;

  /** While an answer is written, the versions stay as they are. */
  get streaming(): boolean {
    return this.chatUI.isStreaming;
  }

  /** Show the previous (-1) or the next (+1) version of the message, which the next answers get. */
  async showAlternative(step: -1 | 1): Promise<void> {
    const versions = this.message.alternatives;
    if (!versions || this.alternativeBusy || this.chatUI.isStreaming) {
      return;
    }
    const position = versions.position + step;
    if (position < 1 || position > versions.count) {
      return;
    }
    await this.changeVersion('message.switchFailed', () => this.chatUI.switchAlternative(this.message, position));
  }

  private async changeVersion(failure: string, change: () => Promise<void>): Promise<void> {
    this.alternativeBusy = true;
    this.alternativeError = null;
    try {
      await change();
    } catch (error) {
      console.error('Failed to change the version shown:', error);
      this.alternativeError = this.translate.instant(failure, { error: describeHttpError(error, this.translate) });
    } finally {
      this.alternativeBusy = false;
    }
  }

  /**
   * Your message the server didn't take: only this browser has it, it isn't being sent, and
   * nothing answered it. (A voice message waiting for its transcript isn't sent yet either, but
   * counts as 'synced' until then.)
   */
  get notSent(): boolean {
    const status = (this.message as MessageWithSyncStatus).syncStatus;
    return this.message.isLocal && this.message.isText() && this.message.roleName === 'user'
      && status !== 'pending' && status !== 'synced';
  }

  /** Sending it again answers it, so not while another answer streams. */
  get canResend(): boolean {
    return this.notSent && !this.chatUI.isStreaming && this.chatUI.canEdit;
  }

  resendMessage(event: Event) {
    event.stopPropagation();
    this.chatUI.resendMessage(this.message.id!).catch(error => console.error('Error resending message:', error));
  }

  /*
  Method for editing the messages content
  */
  updateContent(newContent: string) {
    // Store the new content temporarily
    this.backupContent = newContent;
  }

  /**
   * Save the edit as a new version of the message (docs/answer_versions.md). Guided editing answers
   * it again, and the messages after it stay with the version before; manual editing leaves them as
   * they are.
   */
  async doneEditing() {
    if (!this.editing) return;
    const content = (this.editableDiv?.nativeElement.innerText ?? this.backupContent ?? '').trim();
    this.editing = false;
    if (!content || content === this.editableText.trim()) {
      return;
    }

    const resend = this.resendsOnEdit;
    this.editError = null;
    try {
      if (resend) {
        await this.chatUI.resendEditedMessage(this.message.id, content);
      } else {
        await this.chatUI.patchMessage(this.message.id, content);
      }
    } catch (error) {
      console.error('Failed to save the edited message:', error);
      this.editError = this.translate.instant('message.editFailed', { error: describeHttpError(error, this.translate) });
    }
  }

  abortEditing() {
    console.log('Aborted editing message:', this.message.id);

    // Disable editing
    this.editing = false;

    // Reset backup content
    this.backupContent = '';
  }

  // Get the display content for the template
  get displayContent(): string {
    return this.message.getDisplayContent();
  }

  // Check if this is a voice message (text with only audio attachment)
  // In this case, we don't show the text content separately since
  // the AudioMessageComponent handles the transcript display
  isVoiceMessageWithTranscript(): boolean {
    if (!this.message.isText() || !this.message.hasAttachments()) {
      return false;
    }
    const attachments = this.message.attachments;
    // If there's exactly one audio attachment and the text looks like a transcript
    // (not manually typed text), treat it as a voice message
    if (attachments && attachments.length === 1 && attachments[0].type === FileType.AUDIO) {
      // Check if the attachment name indicates it's a voice message
      return attachments[0].name.includes('Voice message');
    }
    return false;
  }

  /** Manual editing (the setting): edit any message and insert messages; nothing is generated. */
  get manualEditing(): boolean {
    return this.settingsState.getCurrentSettings()?.editingMode === 'manual';
  }

  /**
   * Manual: any stored message (an agent message once complete). Guided: only your own
   * messages. Not while an answer streams, nor for messages only this browser has.
   */
  get isEditable(): boolean {
    if (this.message.isLocal || this.chatUI.isStreaming || !this.chatUI.canEdit) {
      return false;
    }
    if (this.manualEditing) {
      return this.message.isText() || (this.message.isAgent() && this.message.content.status === 'complete');
    }
    return this.message.isText() && this.message.roleName === 'user';
  }

  /** Whether saving an edit answers the message again (guided editing of your own message). */
  get resendsOnEdit(): boolean {
    return !this.manualEditing && this.message.roleName === 'user';
  }

  /** A message that is still being written: no actions on it until it is done. */
  get inProgress(): boolean {
    return this.chatUI.isStreaming && this.message.isBeingWritten;
  }

  /** The image of the conversation's agent for an answer, or null (the icons are shown). */
  get agentAvatar(): string | null {
    return this.isAnswer ? this.chatUI.agentAvatar : null;
  }

  /** The name of the conversation's agent for an answer, or null ("Assistant" is shown). */
  get agentName(): string | null {
    return this.isAnswer ? this.chatUI.agentName : null;
  }

  /** An answer of the assistant: not your message, nor a system message (an instruction to the model). */
  get isAnswer(): boolean {
    return this.message.roleName !== 'user' && this.message.roleName !== 'system';
  }

  get canInsert(): boolean {
    return this.manualEditing && !this.message.isLocal && !this.chatUI.isStreaming && this.chatUI.canEdit;
  }

  /** A side chat can be forked from a stored message (docs/side_chats.md), not in a side chat. */
  get canForkSideChat(): boolean {
    return this.chatUI.canForkSideChats && !this.message.isLocal;
  }

  /** How many side chats this message has (its badge). */
  get sideChatCount(): number {
    return this.chatUI.canForkSideChats && !this.message.isLocal ? this.chatUI.sideChatCount(this.message) : 0;
  }

  openSideChat(): void {
    this.chatUI.openSideChat(this.message);
  }

  openSideChats(): void {
    this.chatUI.openSideChatsOf(this.message);
  }

  startInsert() {
    this.inserting = true;
    this.insertError = null;
  }

  cancelInsert() {
    this.inserting = false;
    this.insertText = '';
    this.insertError = null;
    this.insertRole = 'user';
    this.insertPosition = 'after';
  }

  async submitInsert() {
    const content = this.insertText.trim();
    if (!content || this.insertBusy) {
      return;
    }
    this.insertBusy = true;
    this.insertError = null;
    try {
      await this.chatUI.insertMessage(this.message, this.insertPosition, this.insertRole, content);
      this.cancelInsert();
    } catch (error) {
      console.error('Failed to insert the message:', error);
      this.insertError = this.translate.instant('message.insertFailed', { error: describeHttpError(error, this.translate) });
    } finally {
      this.insertBusy = false;
    }
  }

  /**
   * The newest answer; in manual editing every stored message, your own ones too (docs/generate.md).
   * One message at a time.
   */
  get canRegenerate(): boolean {
    if (this.chatUI.isStreaming || this.message.roleName === 'system') {
      return false;
    }
    return (this.isAnswer && this.isLastAiMessage)
      || (this.manualEditing && this.chatUI.canEdit && !this.message.isLocal);
  }

  /** Write a new version of the message, by the chat's model unless another one was picked. */
  regenerate({ modelId, instruction }: RegenerateRequest): void {
    this.regenerateMenu = false;
    this.chatUI.regenerateMessage(this.message, modelId, instruction);
  }

  closeRegenerateMenu(): void {
    if (!this.regenerateMenu) return;
    this.regenerateMenu = false;
    this.elementRef.nativeElement.querySelector('.regenerate-with')?.focus({ preventScroll: true });
  }

  /**
   * Under a message of yours that a model wrote: which one, and what you told it. Under an answer
   * only what you told it, as its model stands next to its name.
   */
  get writtenNote(): string | null {
    const { modelName, instruction } = this.message.content;
    if (this.editing || this.message.isBeingWritten) return null;
    const wish = instruction ? this.translate.instant('generate.instruction', { instruction }) : null;
    if (this.message.roleName !== 'user') return wish;
    if (!modelName) return null;
    const by = this.translate.instant('catalog.message.writtenBy', { model: modelName });
    return wish ? `${by} · ${wish}` : by;
  }

  // Rate the message
  rateMessage(rating: number) {
    console.log('Rating message:', this.message.id, 'with rating:', rating);

    // Toggle rating if clicking the same rating
    if (this.message.rating === rating) {
      // If already rated with this value, remove the rating
      this.chatUI.rateMessage(this.message, null);
    } else {
      // Otherwise, set the new rating
      this.chatUI.rateMessage(this.message, rating);
    }
  }

  // ===== Model and Usage =====

  /** Display name of the model that wrote this answer (agent messages from a catalog-aware backend). */
  get modelName(): string | null {
    return this.message.isAgent() ? this.message.content.modelName || null : null;
  }

  get usage(): IMessageUsage | null {
    return this.message.content.usage || null;
  }

  /** One line for the tooltip and screen readers: tokens in/out (reasoning), cost. */
  get usageSummary(): string {
    const usage = this.usage;
    if (!usage) return '';
    const parts = [
      this.translate.instant('catalog.message.inputTokens', { count: this.formatCount(usage.inputTokens) }),
      this.translate.instant('catalog.message.outputTokens', { count: this.formatCount(usage.outputTokens) })
    ];
    if (usage.reasoningTokens) {
      parts.push(this.translate.instant('catalog.message.reasoningTokens', { count: this.formatCount(usage.reasoningTokens) }));
    }
    const cost = this.costText;
    if (cost) {
      parts.push(this.translate.instant('catalog.message.cost', { cost }));
    }
    return parts.join(' · ');
  }

  /** The cost with its currency; empty when the model has no prices. */
  get costText(): string {
    const usage = this.usage;
    if (!usage || usage.cost === null || usage.cost === undefined) return '';
    const digits = usage.cost !== 0 && Math.abs(usage.cost) < 0.01 ? 4 : 2;
    if (usage.currency) {
      try {
        return new Intl.NumberFormat(this.locale, {
          style: 'currency',
          currency: usage.currency,
          minimumFractionDigits: 2,
          maximumFractionDigits: digits
        }).format(usage.cost);
      } catch {
        // Unknown currency code: fall through to the plain number
      }
    }
    const amount = new Intl.NumberFormat(this.locale, { maximumFractionDigits: digits }).format(usage.cost);
    return usage.currency ? `${amount} ${usage.currency}` : amount;
  }

  formatCount(value: number | null | undefined): string {
    return new Intl.NumberFormat(this.locale).format(value ?? 0);
  }

  private get locale(): string {
    return this.translate.currentLang || this.settingsState.getCurrentSettings()?.language || 'en';
  }

  // ===== Agent Message Helper Methods =====

  // Get status text for agent status
  getStatusText(status: AgentStatus): string {
    return status === 'complete' ? '' : this.translate.instant(`message.status.${status}`);
  }

  /**
   * The status label of an answer in progress ("Thinking…") is shown only while nothing else says
   * what the answer is doing: its steps' card shows the step in progress, its text that it is
   * being written, and the error box what went wrong. Next to them the label said it twice.
   */
  get statusLabelShown(): boolean {
    if (!this.message.isAgent()) return false;
    const { status, steps, content, error } = this.message.content;
    if (status === 'thinking') return steps.length === 0;
    if (status === 'responding') return !content;
    return status === 'error' && !error;
  }

  // Handle steps panel expansion change - emit event for scroll adjustment
  onStepsExpandedChange(expanded: boolean): void {
    // Emit event with the message element for scroll adjustment
    this.stepsExpanded.emit({
      expanded,
      messageElement: this.elementRef.nativeElement
    });
  }

  // Reading aloud (docs/read_aloud.md)

  get speech(): ISpeech | null {
    return this.speechService.of(this.message);
  }

  get speechFailure(): string | null {
    return this.speechService.failure(this.message);
  }

  get speechShown(): boolean {
    return this.canReadOutLoud && this.speechService.isShown(this.message);
  }

  get speechRunning(): boolean {
    return this.speechService.isRunning(this.speech);
  }

  /** There is audio of the message, made on this device or another one: a tap plays it. */
  get speechReady(): boolean {
    return this.speech?.status === 'ready';
  }

  get speechLabel(): string {
    return this.speechReady && !this.speechShown ? 'message.audioReady' : 'message.readOutLoud';
  }

  toggleReadOutLoud(): void {
    void this.speechService.toggle(this.message);
  }

  /** Answers with a text can be read aloud, if the server can read or has read them already. */
  get canReadOutLoud(): boolean {
    // Only for AI messages (not user or system)
    if (!this.isAnswer) return false;
    if (!this.speechService.available && !this.speech) return false;

    // Must have text content
    if (this.message.isText()) {
      return !!(this.message.textContent?.trim());
    }
    if (this.message.isAgent()) {
      return !!(this.message.content?.content?.trim());
    }
    return false;
  }

  /**
   * Cleanup on destroy
   */
  ngOnDestroy(): void {
    this.foldObserver?.disconnect();
    if (this.copiedTimer) {
      clearTimeout(this.copiedTimer);
    }
  }
}
