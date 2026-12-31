import { CommonModule } from '@angular/common';
import { Component, ElementRef, OnDestroy, OnInit, ViewChild, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogRef } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Subscription, combineLatest } from 'rxjs';
import { AgentAvatarComponent } from '../components/catalog/agent-avatar.component';
import { IChatSearchConversation, IChatSearchHit } from '../data/models/chat-search.model';
import { IPublicPersona } from '../data/models/catalog.model';
import { Conversation } from '../data/objects/conversation';
import { formatDate } from '../knowledge-base/kb-labels';
import { CatalogService } from '../services/catalog.service';
import { FamilyModeService } from '../services/family-mode.service';
import { ChatSearchAnswer, ChatSearchService } from './chat-search.service';
import { MIN_CHARS, TextPart, containsAll, markedParts, plainSnippet, splitQuery } from './search-terms';

/** How long nothing is typed before the messages are searched. */
const TYPING_MS = 200;
const RECENT_CHATS = 8;
/** As long as the server takes (QUERY_MAX_CHARS in backend/services/chat_search.py). */
const QUERY_MAX_CHARS = 200;

/** A message in the list. */
interface HitRow {
  id: string;
  messageId: number;
  who: string;
  date: string;
  parts: TextPart[];
  // In a version of a message that isn't shown (docs/answer_versions.md): which one, and what to show for it
  version: number | null;
  position: number | null;
}

/** A chat in the list: its name, and the messages found in it. */
interface ChatRow {
  id: string;
  chatId: string;
  name: TextPart[];
  // "Side chat in …", the agent's name, the day of its newest message
  details: string;
  avatar: string | null;
  sideChat: boolean;
  hidden: boolean;
  hits: HitRow[];
  // How many more messages match; the button that lists them has the id moreId
  more: number;
  moreId: string;
}

/**
 * The search over all chats (docs/chat_search.md). The names are searched here, at once, the
 * messages by the ChatSearchService while the user types. The keyboard stays in the input: the
 * arrow keys choose a chat or a message, Enter opens it.
 */
@Component({
  selector: 'app-chat-search-dialog',
  standalone: true,
  imports: [CommonModule, MatButtonModule, MatIconModule, MatProgressBarModule, TranslateModule, AgentAvatarComponent],
  templateUrl: './chat-search-dialog.component.html',
  styleUrls: ['./chat-search-dialog.component.scss']
})
export class ChatSearchDialogComponent implements OnInit, OnDestroy {
  @ViewChild('input', { static: true }) private input!: ElementRef<HTMLInputElement>;
  @ViewChild('list', { static: true }) private list!: ElementRef<HTMLElement>;

  private search = inject(ChatSearchService);
  private dialogRef = inject<MatDialogRef<ChatSearchDialogComponent>>(MatDialogRef);
  private catalog = inject(CatalogService);
  private translate = inject(TranslateService);

  readonly maxLength = QUERY_MAX_CHARS;
  query = '';
  rows: ChatRow[] = [];
  /** The chosen row (its id): what Enter opens. */
  chosen: string | null = null;
  state: 'idle' | 'searching' | 'failed' = 'idle';
  /** The messages found, null until the first answer. */
  answer: ChatSearchAnswer | null = null;

  private terms: string[] = [];
  // The chats of which all matches are listed
  private whole = new Map<string, IChatSearchConversation>();
  private chats: Conversation[] = [];
  private personas = new Map<number, IPublicPersona>();
  private hiddenPersonas: ReadonlySet<number> = new Set();
  // Whether the user chose the row: it then stays chosen while more is found
  private choseRow = false;
  private typing?: ReturnType<typeof setTimeout>;
  // Counts the searches: the answer to an earlier one is dropped
  private asked = 0;
  private subscription = new Subscription();

  ngOnInit(): void {
    this.subscription.add(
      combineLatest([this.search.chats$, this.catalog.personas$, this.catalog.hiddenPersonaIds$])
        .subscribe(([chats, personas, hiddenPersonas]) => {
          this.chats = chats;
          this.personas = new Map(personas.map(persona => [persona.id, persona]));
          this.hiddenPersonas = hiddenPersonas;
          this.show();
        })
    );
  }

  ngOnDestroy(): void {
    clearTimeout(this.typing);
    this.asked++;
    this.subscription.unsubscribe();
  }

  focusInput(): void {
    this.input.nativeElement.focus();
  }

  /** On a phone the keyboard covers half of the list: scrolling it puts the keyboard away. */
  hideKeyboard(): void {
    this.input.nativeElement.blur();
  }

  // =========================================================================
  // Searching
  // =========================================================================

  /** Whether the query is long enough for the messages to be searched. */
  get searchesMessages(): boolean {
    return this.terms.some(term => term.length >= MIN_CHARS);
  }

  onInput(value: string): void {
    this.query = value;
    const terms = splitQuery(value);
    if (terms.join('\n') === this.terms.join('\n')) return;  // Only a space, say
    this.terms = terms;
    this.whole.clear();
    this.choseRow = false;
    clearTimeout(this.typing);
    this.asked++;
    if (this.searchesMessages) {
      this.state = 'searching';
      this.typing = setTimeout(() => void this.searchMessages(), TYPING_MS);
    } else {
      this.state = 'idle';
      this.answer = null;
    }
    this.show();
    this.list.nativeElement.scrollTop = 0;
  }

  clear(): void {
    this.input.nativeElement.value = '';
    this.onInput('');
    this.focusInput();
  }

  async searchMessages(): Promise<void> {
    const asked = ++this.asked;
    this.state = 'searching';
    try {
      const answer = await this.search.search(this.query);
      if (asked !== this.asked) return;
      this.answer = answer;
      this.state = 'idle';
    } catch (error) {
      if (asked !== this.asked) return;
      console.error('The search failed:', error);
      this.answer = null;
      this.state = 'failed';
    }
    this.show();
  }

  /** List all messages of a chat that match, not only its newest ones. */
  async showAllOf(row: ChatRow): Promise<void> {
    const asked = this.asked;
    try {
      const [chat] = (await this.search.search(this.query, row.chatId)).conversations;
      if (asked !== this.asked || !chat) return;
      // The first of the new ones is chosen, so the keyboard goes on from there
      this.chosen = hitId(chat.hits[row.hits.length] ?? chat.hits[0]);
      this.whole.set(chat.id, chat);
      this.show();
    } catch (error) {
      console.error('The search failed:', error);
      if (asked === this.asked) this.state = 'failed';
    }
  }

  // =========================================================================
  // The list
  // =========================================================================

  /** Nothing matches, and nothing is being searched any more. */
  get nothingFound(): boolean {
    return this.terms.length > 0 && !this.rows.length && this.state === 'idle';
  }

  /** The chats whose name matches, then those with messages that do; without a query the newest ones. */
  private show(): void {
    // While a longer query is searched, what was found last stays, as far as it still matches
    const found = (this.searchesMessages ? this.answer?.conversations ?? [] : [])
      .map(chat => this.whole.get(chat.id) ?? chat)
      .map(chat => this.state !== 'searching' ? chat
        : { ...chat, hits: chat.hits.filter(hit => containsAll(hit.snippet, this.terms)) })
      .filter(chat => chat.hits.length);
    const byId = new Map(found.map(chat => [chat.id, chat]));
    const named = this.terms.length
      ? this.chats.filter(chat => containsAll(chat.name, this.terms))
      : this.chats.slice(0, RECENT_CHATS);
    const namedIds = new Set(named.map(chat => chat.id));
    const known = new Map(this.chats.map(chat => [chat.id, chat]));

    this.rows = [
      ...named.map(chat => this.rowOf(chat.id, chat.name, chat, byId.get(chat.id))),
      ...found.filter(chat => !namedIds.has(chat.id))
        .map(chat => this.rowOf(chat.id, known.get(chat.id)?.name ?? chat.name, known.get(chat.id), chat))
    ];
    const ids = this.rowIds();
    if (!this.choseRow || !this.chosen || !ids.includes(this.chosen)) {
      this.choseRow = false;
      this.chosen = this.terms.length ? ids[0] ?? null : null;
    }
  }

  private rowOf(id: string, name: string, chat: Conversation | undefined,
                found: IChatSearchConversation | undefined): ChatRow {
    const persona = chat?.personaId != null ? this.personas.get(chat.personaId) : undefined;
    const parent = chat?.sideChat ? this.chats.find(other => other.id === chat.parentId) : undefined;
    const newest = chat?.lastMessageAt ?? chat?.createdAt;
    return {
      id: `chat-search-${id}`,
      chatId: id,
      name: markedParts(name, this.terms),
      details: [
        parent && this.translate.instant('sideChat.subtitle', { name: parent.name }),
        persona?.name,
        newest && formatDate(newest.toISOString(), this.translate)
      ].filter(Boolean).join(' · '),
      avatar: persona?.avatar ?? null,
      sideChat: !!parent,
      hidden: FamilyModeService.isConversationHidden(chat, this.hiddenPersonas),
      hits: (found?.hits ?? []).map(hit => this.hitOf(hit, persona)),
      more: found ? found.matches - found.hits.length : 0,
      moreId: `chat-search-more-${id}`
    };
  }

  private hitOf(hit: IChatSearchHit, persona: IPublicPersona | undefined): HitRow {
    return {
      id: hitId(hit),
      messageId: hit.messageId,
      who: hit.role === 'assistant' ? persona?.name ?? 'Assistant' : this.translate.instant(`chatSearch.${hit.role}`),
      // A stored message's id is its time; one that was never sent has its negative
      date: formatDate(new Date(Math.abs(hit.messageId)).toISOString(), this.translate),
      parts: markedParts(plainSnippet(hit.snippet), this.terms.map(plainSnippet).filter(Boolean)),
      version: hit.version ?? null,
      position: hit.position ?? null
    };
  }

  // =========================================================================
  // Choosing and opening
  // =========================================================================

  /** Everything that can be chosen, from top to bottom. */
  private rowIds(): string[] {
    return this.rows.flatMap(row => [row.id, ...row.hits.map(hit => hit.id), ...(this.hasMore(row) ? [row.moreId] : [])]);
  }

  /** Whether the button for a chat's other matches shows; once all it can show are listed, no more. */
  hasMore(row: ChatRow): boolean {
    return row.more > 0 && !this.whole.has(row.chatId);
  }

  onKeydown(event: KeyboardEvent): void {
    if (event.isComposing) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      if (this.chosen) this.list.nativeElement.querySelector<HTMLElement>(`#${CSS.escape(this.chosen)}`)?.click();
      return;
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    event.preventDefault();
    const ids = this.rowIds();
    if (!ids.length) return;
    const at = this.chosen ? ids.indexOf(this.chosen) : -1;
    const next = event.key === 'ArrowDown' ? at + 1 : at < 0 ? ids.length - 1 : at - 1;
    this.chosen = ids[(next + ids.length) % ids.length];
    this.choseRow = true;
    this.list.nativeElement.querySelector(`#${CSS.escape(this.chosen)}`)?.scrollIntoView({ block: 'nearest' });
  }

  openChat(row: ChatRow): void {
    this.dialogRef.close();
    this.search.openChat(row.chatId);
  }

  openHit(row: ChatRow, hit: HitRow): void {
    this.dialogRef.close();
    void this.search.openMessage(row.chatId, hit, this.terms);
  }

  close(): void {
    this.dialogRef.close();
  }

  trackRow(_: number, row: { id: string }): string {
    return row.id;
  }
}

function hitId(hit: IChatSearchHit): string {
  return `chat-search-hit-${hit.messageId}`;
}
