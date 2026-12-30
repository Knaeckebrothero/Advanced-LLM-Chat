import { Component, Input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { IStory, IStoryMark, IStoryPart, IStoryScene, StoryMarkReason } from '../data/models/story.model';
import { StoryHost } from './story-host';
import { isWhole, partOf } from './story-places';
import { StoryReasonsComponent } from './story-reasons.component';
import { about } from './story-text';

/**
 * Below a line of a story (docs/stories.md, "The menu of a line"): what can be done about the one
 * that was tapped, the takes there are of it, and how speaking it again goes.
 */
@Component({
  selector: 'app-story-line',
  standalone: true,
  imports: [MatIconModule, MatProgressSpinnerModule, StoryReasonsComponent, TranslateModule],
  templateUrl: './story-line.component.html',
  styleUrls: ['./story-line.component.scss']
})
export class StoryLineComponent {
  @Input({ required: true }) story!: IStory;
  @Input({ required: true }) scene!: IStoryScene;
  @Input({ required: true }) index!: number;
  @Input() picked = false;  // It was tapped: its menu is shown

  constructor(readonly page: StoryHost, private translate: TranslateService) {}

  /** What it was spoken with, if it has a voice. */
  get part(): IStoryPart | undefined {
    return partOf(this.scene, this.index);
  }

  /** Its mark, as long as there is something to do about it. */
  get mark(): IStoryMark | undefined {
    const mark = this.page.marks.at(this.scene.id, this.index);
    return mark?.changed ? undefined : mark;
  }

  because(mark: IStoryMark, reason: StoryMarkReason | null): void {
    this.page.marks.change(this.story.conversationId, mark.id, this.scene, this.index, reason);
  }

  isWhole(part: IStoryPart): boolean {
    return isWhole(part, this.page.uncut);
  }

  /** About what another take costs, if the voice service counts in credits. */
  price(part: IStoryPart): string {
    const each = this.story.creditsPerCharacter;
    if (!each) return '';
    const characters = this.isWhole(part) ? part.characters : this.scene.lines[this.index].text.length;
    return about(Math.max(1, Math.round(characters * each)), this.translate.currentLang);
  }

  speakAgain(part: IStoryPart): void {
    this.page.speakAgain(this.scene, { line: this.index, base: this.scene.scriptVersion, whole: this.isWhole(part) });
  }

  takeOf(part: IStoryPart): number {
    return part.takes.findIndex(take => take.key === part.key);
  }

  /** Have the take before or after this one play. */
  pickTake(part: IStoryPart, by: 1 | -1): void {
    const take = part.takes[this.takeOf(part) + by];
    if (take) void this.page.changeScene(this.scene, { take: { part: part.key, take: take.key } });
  }
}
