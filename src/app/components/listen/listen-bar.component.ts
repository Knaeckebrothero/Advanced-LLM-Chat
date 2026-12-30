import { Component, OnDestroy, OnInit } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { RouterLink } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { combineLatest, Subscription } from 'rxjs';
import { SpeechScriptComponent } from '../../chat-ui/chat-ui-message/speech-player/speech-script.component';
import { Conversation } from '../../data/objects/conversation';
import { ChatStateService } from '../../services/chat-state.service';
import { isReady, ListenService } from '../../services/listen.service';
import { SpeechService } from '../../services/speech.service';
import { clock } from './listen-time';

const RATES = [1, 1.25, 1.5, 0.75];

/**
 * The story that is listened to (docs/stories.md): a bar below the top bar, on every page, that
 * opens to the whole player with what is read.
 */
@Component({
  selector: 'app-listen-bar',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatProgressSpinnerModule, RouterLink, SpeechScriptComponent, TranslateModule],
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
    const id = this.listen.known;
    const conversation = all.find(c => c.id === id);
    if (!conversation) {
      if (id && this.known === id) this.listen.close();  // Deleted
      return;
    }
    this.known = id;
    if (!visible.some(c => c.id === id)) this.listen.close(true);
    else void this.listen.restore();
  }

  get rate(): number {
    return this.speech.rate;
  }

  get percent(): number {
    return this.listen.total ? Math.min(100, 100 * this.listen.played / this.listen.total) : 0;
  }

  get nextIsReady(): boolean {
    const next = this.listen.scenes[this.listen.index + 1];
    return !!next && isReady(next);
  }

  seek(event: Event): void {
    this.listen.seek(Number((event.target as HTMLInputElement).value));
  }

  nextRate(): void {
    this.listen.nextRate(RATES[(RATES.indexOf(this.rate) + 1) % RATES.length]);
  }

  playAt(offset: number): void {
    this.listen.goTo(this.listen.current!.id, offset);
    if (!this.listen.playing) this.listen.play();
  }

  close(): void {
    this.open = false;
    this.listen.close();
  }
}
