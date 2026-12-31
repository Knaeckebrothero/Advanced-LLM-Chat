import { HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { TranslateService } from '@ngx-translate/core';
import { Observable, combineLatest, firstValueFrom } from 'rxjs';
import { map } from 'rxjs/operators';
import { AuthService } from '../auth/auth.service';
import { IChatSearchConversation, IChatSearchHit, IChatSearchResult } from '../data/models/chat-search.model';
import { Conversation } from '../data/objects/conversation';
import { Message } from '../data/objects/message';
import { MessageRepository } from '../repositories/message.repository';
import { ApiService } from '../services/api.service';
import { ChatStateService } from '../services/chat-state.service';
import { UIStateService } from '../services/ui-state.service';
import { ChatSearchDialogComponent } from './chat-search-dialog.component';
import { containsAll, snippetOf, splitQuery } from './search-terms';

/** What a search found; onDevice: the server can't be reached, so only what this browser has was searched. */
export interface ChatSearchAnswer extends IChatSearchResult {
  onDevice: boolean;
}

const HITS = 3;

/**
 * The search over all chats (docs/chat_search.md): opens its dialog, searches, and opens what was
 * found. The server searches the messages, since a browser only has the newest ones of the chats it
 * opened. A guest's chats are only in their browser, so there, and offline, the browser searches.
 */
@Injectable({ providedIn: 'root' })
export class ChatSearchService {
  private api = inject(ApiService);
  private auth = inject(AuthService);
  private chatState = inject(ChatStateService);
  private messages = inject(MessageRepository);
  private dialog = inject(MatDialog);
  private router = inject(Router);
  private snackBar = inject(MatSnackBar);
  private translate = inject(TranslateService);
  private uiState = inject(UIStateService);

  /** The chats to search, newest first: the ones the sidebar shows, and their side chats. */
  readonly chats$: Observable<Conversation[]> = combineLatest([
    this.chatState.visibleConversations$, this.chatState.sideChatsByParent$
  ]).pipe(
    map(([shown, sides]) => shown.flatMap(conversation => [conversation, ...(sides.get(conversation.id) ?? [])])
      .sort((a, b) => ownActivity(b) - ownActivity(a)))
  );

  /** Open the search, unless it or another dialog is open. */
  open(): void {
    if (this.dialog.openDialogs.length) return;
    const dialog = this.dialog.open(ChatSearchDialogComponent, {
      // Its size and place are in the styles
      panelClass: 'chat-search-dialog-panel',
      backdropClass: 'custom-backdrop',
      maxWidth: '100vw',
      position: { top: 'var(--chat-search-top)' },
      autoFocus: false,
      ariaLabel: this.translate.instant('chatSearch.title')
    });
    // Within the tap: an iPhone opens its keyboard only then, not once the dialog has faded in
    dialog.componentInstance.focusInput();
  }

  /** The messages that contain every word of the query, of all chats or of one. */
  async search(query: string, conversationId?: string): Promise<ChatSearchAnswer> {
    if (!this.auth.isGuest) {
      try {
        return { ...await this.api.searchConversations(query, conversationId), onDevice: false };
      } catch (error) {
        // Offline (the service worker answers 504 then)
        if (!(error instanceof HttpErrorResponse) || ![0, 504].includes(error.status)) throw error;
      }
    }
    return { ...await this.searchDevice(query, conversationId), onDevice: !this.auth.isGuest };
  }

  /** The same search over the messages this browser has. */
  private async searchDevice(query: string, conversationId?: string): Promise<IChatSearchResult> {
    const terms = splitQuery(query);
    const chats = new Map((await firstValueFrom(this.chats$)).map(chat => [chat.id, chat]));
    const found = new Map<string, IChatSearchConversation>();
    const newestFirst = (await firstValueFrom(this.messages.getAll())).sort((a, b) => Message.compare(b, a));
    for (const message of newestFirst) {
      const chat = chats.get(message.conversationId);
      const text = (message.isAgent() ? message.content.content : message.textContent) ?? '';
      if (!chat || (conversationId && chat.id !== conversationId) || !containsAll(text, terms)) continue;
      const entry = found.get(chat.id) ?? { id: chat.id, name: chat.name, matches: 0, hits: [] };
      found.set(chat.id, entry);
      entry.matches++;
      if (conversationId || entry.hits.length < HITS) {
        entry.hits.push({ messageId: message.id, role: roleOf(message), snippet: snippetOf(text, terms) });
      }
    }
    const newest = (entry: IChatSearchConversation) => Math.abs(entry.hits[0].messageId);
    return { conversations: [...found.values()].sort((a, b) => newest(b) - newest(a)), more: false };
  }

  /** Open a chat, at its end. */
  openChat(conversationId: string): void {
    void this.chatState.loadConversation(conversationId);
    this.showChat();
  }

  /**
   * Open a chat at a message, with the words marked in it. A match in a version that isn't shown
   * (docs/answer_versions.md) is shown first.
   */
  async openMessage(conversationId: string, hit: Pick<IChatSearchHit, 'messageId' | 'version' | 'position'>,
                    terms: string[]): Promise<void> {
    this.showChat();
    const result = await this.chatState.openMessage(
      { conversationId, messageId: hit.messageId, terms },
      hit.version != null ? { position: hit.position ?? null } : undefined
    );
    if (result !== 'shown') {
      this.snackBar.open(this.translate.instant(result === 'gone' ? 'chatSearch.messageGone' : 'chatSearch.answering'),
        undefined, { duration: 5000 });
    }
  }

  private showChat(): void {
    void this.router.navigate(['/']);
    this.uiState.closeSidebarOnMobile();
  }
}

/** When a chat got its own newest message, without those of its side chats. */
function ownActivity(chat: Conversation): number {
  return (chat.lastMessageAt ?? chat.createdAt).getTime();
}

function roleOf(message: Message): IChatSearchHit['role'] {
  return message.roleName === 'user' || message.roleName === 'system' ? message.roleName : 'assistant';
}
