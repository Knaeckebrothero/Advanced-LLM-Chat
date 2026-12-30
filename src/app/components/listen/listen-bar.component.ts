import { Component, OnDestroy, OnInit } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';
import { combineLatest, Subscription } from 'rxjs';
import { SpeechScriptComponent } from '../../chat-ui/chat-ui-message/speech-player/speech-script.component';
import { Conversation } from '../../data/objects/conversation';
import { ChatStateService } from '../../services/chat-state.service';
import { ListenService } from '../../services/listen.service';
import { SpeechService } from '../../services/speech.service';
import { clock } from './listen-time';

const RATES = [1, 1.25, 1.5, 0.75];

/**
 * The chat that is listened to (docs/read_aloud.md, "A whole chat"): a bar below the top bar, on
 * every page, that opens to the whole player with what is read.
 */
@Component({
  selector: 'app-listen-bar',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatProgressSpinnerModule, SpeechScriptComponent, TranslateModule],
  templateUrl: './listen-bar.component.html',
  styleUrls: ['./listen-bar.component.scss']
})
export class ListenBarComponent implements OnInit, OnDestroy {
  open = false;
  readonly time = clock;

  private known: string | null = null;  // The conversation, once this browser has it
  private subscription?: Subscription;

  constructor(readonly listen: ListenService, private speech: SpeechService, private chatState: ChatStateService) {}

  ngOnInit(): void {
    this.subscription = combineLatest([this.chatState.conversations$, this.chatState.visibleConversations$])
      .subscribe(([all, visible]) => this.follow(all, visible));
  }

  /** Signed out. */
  ngOnDestroy(): void {
    this.subscription?.unsubscribe();
    this.listen.close(true);
  }

  /** The bar is there as long as its conversation is in the sidebar; a start of the app brings it back. */
  private follow(all: Conversation[], visible: Conversation[]): void {
    const id = this.listen.conversationId;
    const conversation = all.find(c => c.id === id);
    if (!conversation) {
      if (id && this.known === id) this.listen.close();  // Deleted
      return;
    }
    this.known = id;
    const listed = conversation.sideChat && conversation.parentId ? conversation.parentId : id;
    if (!visible.some(c => c.id === listed)) this.listen.close(true);
    else if (this.listen.chat) this.listen.chat.name = conversation.name;
    else void this.listen.restore();
  }

  get rate(): number {
    return this.speech.rate;
  }

  get percent(): number {
    return this.listen.total ? Math.min(100, 100 * this.listen.played / this.listen.total) : 0;
  }

  get nextIsReady(): boolean {
    return this.listen.sections.at(this.listen.index + 1)?.status === 'ready';
  }

  /** Why no more is made, or why it doesn't play. */
  get problem(): string | null {
    return this.listen.failure ?? this.listen.state?.error ?? null;
  }

  /** Something is still to be made and nobody makes it. */
  get canMakeRest(): boolean {
    const state = this.listen.state;
    return !!state && !state.making && state.missing.messages > 0;
  }

  seek(event: Event): void {
    this.listen.seek(Number((event.target as HTMLInputElement).value));
  }

  nextRate(): void {
    this.listen.nextRate(RATES[(RATES.indexOf(this.rate) + 1) % RATES.length]);
  }

  playAt(offset: number): void {
    this.listen.goTo(this.listen.current!.messageId, offset);
    if (!this.listen.playing) this.listen.play();
  }

  close(): void {
    this.open = false;
    this.listen.close();
  }
}
