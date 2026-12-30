import { inject, Injectable } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { IStory } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { UIStateService } from '../services/ui-state.service';

/** The way to a chat's story (docs/stories.md). */
@Injectable({ providedIn: 'root' })
export class StoryOpenerService {
  private api = inject(ApiService);
  private dialog = inject(MatDialog);
  private router = inject(Router);
  private uiState = inject(UIStateService);

  /** Open the page of a chat's story; without one ask how it should be made first. */
  async open(conversationId: string): Promise<void> {
    if (await this.api.getStory(conversationId) || await this.make(conversationId)) {
      this.uiState.closeSidebarOnMobile();
      await this.router.navigate(['/story', conversationId]);
    }
  }

  /** Ask how the story should be made, and begin it; null if the user cancels. */
  async make(conversationId: string): Promise<IStory | null> {
    const { StoryStartDialogComponent } = await import('./story-start-dialog.component');
    const dialog = this.dialog.open<unknown, string, IStory>(StoryStartDialogComponent, {
      data: conversationId,
      panelClass: 'catalog-dialog-panel',
      backdropClass: 'custom-backdrop',
      autoFocus: 'dialog',
      width: '480px',
      maxWidth: 'calc(100vw - 24px)'
    });
    return await firstValueFrom(dialog.afterClosed()) ?? null;
  }
}
