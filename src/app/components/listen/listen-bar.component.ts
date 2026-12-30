import { Component, Input, OnDestroy, OnInit } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { RouterLink } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { combineLatest, Subscription } from 'rxjs';
import { Conversation } from '../../data/objects/conversation';
import { ChatStateService } from '../../services/chat-state.service';
import { ListenService } from '../../services/listen.service';
import { clock } from './listen-time';

/**
 * The story that is listened to (docs/stories.md, "Listening"): a bar below the top bar on all other
 * pages, that leads to its player. It is there on every page, as it also brings the story back.
 */
@Component({
  selector: 'app-listen-bar',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatProgressSpinnerModule, RouterLink, TranslateModule],
  templateUrl: './listen-bar.component.html',
  styleUrls: ['./listen-bar.component.scss']
})
export class ListenBarComponent implements OnInit, OnDestroy {
  @Input() shown = true;  // Not on the story's own page, which has the player
  readonly time = clock;

  private known: string | null = null;  // The conversation, once this browser has it
  private subscription?: Subscription;

  constructor(readonly listen: ListenService, private chatState: ChatStateService) {}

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

  get percent(): number {
    return this.listen.total ? Math.min(100, 100 * this.listen.played / this.listen.total) : 0;
  }
}
