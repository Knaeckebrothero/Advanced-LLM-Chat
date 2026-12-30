import { Component, DoCheck, ElementRef, Input, OnChanges, OnDestroy, SimpleChanges, ViewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';
import { IShownLine, lineAt, shownLines } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { clock } from '../components/listen/listen-time';
import { IStory, IStoryMark, IStoryScene, StoryMarkReason } from '../data/models/story.model';
import { isReady, ListenService } from '../services/listen.service';
import { SpeechService } from '../services/speech.service';
import { StoryHost } from './story-host';
import { StoryLineComponent } from './story-line.component';
import { StoryMarkComponent } from './story-mark.component';
import { heardLines, isWhole, partOf, saysBelow, wordsOf } from './story-places';
import { StoryReasonsComponent } from './story-reasons.component';
import { sceneScript } from './story-text';

const RATES = [1, 1.25, 1.5, 0.75];
// The strip of a line that was just marked goes by itself, sooner once it is said what is wrong
const STRIP_MS = 7000;
const SAID_MS = 1400;

/** A marked line for the list of them. */
interface IMarked {
  mark: IStoryMark;
  scene: IStoryScene;
  words: string;
  start: number | null;  // Its second in the scene, if it has a voice
}

/** A scene as it is heard. */
interface IHeard {
  scene: IStoryScene;
  ready: boolean;
  start: number;  // Its second in the whole story
  lines: (IShownLine & { silent: boolean })[];  // Silent: no voice reads it, the story skips it
}

/**
 * The last step of a story (docs/stories.md, "Listening"): the text of all scenes, which follows
 * the audio, with a menu below the line that was tapped, and below it the player of the whole
 * story, where a line that isn't right is marked while it plays on.
 */
@Component({
  selector: 'app-story-listen',
  standalone: true,
  imports: [
    MatButtonModule, MatIconModule, MatProgressSpinnerModule, StoryLineComponent, StoryMarkComponent, StoryReasonsComponent, TranslateModule
  ],
  templateUrl: './story-listen.component.html',
  styleUrls: ['./story-listen.component.scss']
})
export class StoryListenComponent implements OnChanges, DoCheck, OnDestroy {
  @Input({ required: true }) story!: IStory;
  @ViewChild('text') private textRef?: ElementRef<HTMLElement>;

  readonly time = clock;
  scenes: IHeard[] = [];
  total = 0;
  dragged: number | null = null;  // Where the slider is held
  sceneId = 0;  // What is read now; 0: nothing
  line = -1;  // -1: which of its lines isn't known

  picked: { scene: number; line: number } | null = null;  // The line that was tapped, with its menu
  strip: number | null = null;  // The mark that was just made
  listOpen = false;  // The marks, one below the other
  readonly saysBelow = saysBelow;

  private jumped = false;  // The user went somewhere else in the audio
  private stripTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(readonly listen: ListenService, private speech: SpeechService, readonly page: StoryHost) {}

  ngOnDestroy(): void {
    this.openStrip(null);
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (!changes['story']) return;
    this.total = 0;
    this.scenes = this.story.scenes.map(scene => {
      const ready = isReady(scene), start = this.total;
      if (ready) this.total += scene.duration!;
      const lines = shownLines(sceneScript(scene, this.story)).map((line, index) => ({
        ...line,
        silent: !ready || scene.parts.some(part => part.status !== 'ready' && part.first <= index && index <= part.last)
      }));
      return { scene, ready, start, lines };
    });
  }

  /** The audio went on. The text follows it, unless the user has scrolled away from what is read. */
  ngDoCheck(): void {
    const { current, offset, playing, waiting } = this.listen;
    const heard = this.mine && (playing || waiting || offset) ? this.scenes.find(h => h.scene.id === current?.id) : undefined;
    const sceneId = heard?.scene.id ?? 0;
    const line = heard?.ready ? lineAt(heard.lines, offset) : -1;
    if (heard && !playing && offset >= heard.scene.duration! - 0.2) this.wasHeard(sceneId, line);  // The last one
    if (sceneId === this.sceneId && line === this.line) return;
    if (playing && !this.jumped && sceneId) this.wasHeard(this.sceneId, this.line);
    const follow = this.jumped || !this.sceneId || this.isInSight();
    this.sceneId = sceneId;
    this.line = line;
    this.jumped = false;
    if (sceneId && follow) setTimeout(() => this.showCurrent());
  }

  // What is shown

  /** The player plays this story, and not another one or none. */
  get mine(): boolean {
    return this.listen.conversationId === this.story.conversationId && !!this.listen.story;
  }

  get played(): number {
    return this.dragged ?? (this.mine ? this.listen.played : 0);
  }

  /** The scene at the place of the player. */
  get current(): IStoryScene | null {
    return this.dragged === null ? (this.mine ? this.listen.current : null) : this.at(this.dragged)?.scene ?? null;
  }

  get readyCount(): number {
    return this.scenes.filter(heard => heard.ready).length;
  }

  get nextIsReady(): boolean {
    const next = this.mine && this.listen.scenes[this.listen.index + 1];
    return !!next && isReady(next);
  }

  get rate(): number {
    return this.speech.rate;
  }

  isPicked(scene: IStoryScene, line: number): boolean {
    return this.picked?.scene === scene.id && this.picked.line === line;
  }

  /** The line is among those that are spoken again with the tapped one. */
  isTogether(scene: IStoryScene, line: number): boolean {
    const part = this.picked?.scene === scene.id ? partOf(scene, this.picked.line) : undefined;
    return !!part && isWhole(part, this.page.uncut) && part.first <= line && line <= part.last;
  }

  /** The marks there is something to do about, in the order of the story. */
  get marked(): IMarked[] {
    return this.scenes.flatMap(({ scene }) => this.page.marks.open.filter(mark => mark.scene === scene.id && scene.lines[mark.line])
      .sort((a, b) => a.line - b.line)
      .map(mark => ({ mark, scene, words: wordsOf(scene.lines[mark.line]), start: scene.lines[mark.line].start ?? null })));
  }

  /** The mark that was just made, and its line. */
  get stripped(): IMarked | undefined {
    const mark = this.page.marks.get(this.strip);
    return mark && this.marked.find(one => one.mark === mark);
  }

  part(seconds: number): number {
    return this.total ? Math.min(1, seconds / this.total) : 0;
  }

  // What the user does

  toggle(): void {
    if (this.mine) this.listen.toggle();
    else this.listen.start(this.story);
  }

  playFrom(scene: IStoryScene, offset: number | null): void {
    if (offset === null || !isReady(scene)) return;
    this.jumped = true;
    this.listen.start(this.story, scene.id, offset);
  }

  /** A tap on a line plays from it and opens its menu; another one on the line that is read closes that. */
  tap(scene: IStoryScene, line: number, start: number | null): void {
    const isRead = this.sceneId === scene.id && this.line === line;
    if (this.isPicked(scene, line) && (start === null || isRead)) {
      this.picked = null;
      return;
    }
    this.picked = { scene: scene.id, line };
    this.playFrom(scene, start);
  }

  /** Bring a scene or a line into view, a line with its menu. */
  show(scene: IStoryScene, line: number | null): void {
    if (line !== null) this.picked = { scene: scene.id, line };
    setTimeout(() => this.center(this.textRef?.nativeElement.querySelector(`[data-place="${scene.id}/${line ?? ''}"]`)));
  }

  // Marks

  /** Something isn't right: mark the line that is heard. It plays on. */
  mark(): void {
    this.openStrip(this.page.markHeard());
  }

  /** The mark is meant for the line before or after. */
  shift({ mark, scene }: IMarked, by: 1 | -1): void {
    const next = this.beside(scene, mark.line, by);
    if (!next) return;
    this.page.marks.change(this.story.conversationId, mark.id, next.scene, next.line, mark.reason ?? null);
    this.openStrip(this.strip);
  }

  /** The nearest line before or after that can be heard and has no mark. */
  beside(scene: IStoryScene, line: number, by: 1 | -1): { scene: IStoryScene; line: number } | undefined {
    const lines = heardLines(this.story);
    let index = lines.findIndex(one => one.scene.id === scene.id && one.line === line);
    if (index < 0) return undefined;
    let next;
    do next = lines[index += by];
    while (next && this.page.marks.open.some(mark => mark.scene === next!.scene.id && mark.line === next!.line));
    return next;
  }

  because({ mark, scene }: IMarked, reason: StoryMarkReason | null): void {
    this.page.marks.change(this.story.conversationId, mark.id, scene, mark.line, reason);
    this.openStrip(this.strip, reason ? SAID_MS : STRIP_MS);
  }

  unmark({ mark }: IMarked): void {
    this.page.marks.remove(this.story.conversationId, mark.id);
  }

  give(): void {
    this.openStrip(null);
    this.listOpen = false;
    void this.page.giveMarks();
  }

  private openStrip(id: number | null, wait = STRIP_MS): void {
    if (this.stripTimer) clearTimeout(this.stripTimer);
    this.stripTimer = id === null ? null : setTimeout(() => this.strip = null, wait);
    this.strip = id;
  }

  /** A line that was repaired was heard to its end: nothing has to be said about it any more. */
  private wasHeard(sceneId: number, line: number): void {
    const mark = this.page.marks.at(sceneId, line);
    if (mark?.changed) this.page.marks.remove(this.story.conversationId, mark.id);
  }

  drag(event: Event): void {
    this.dragged = Number((event.target as HTMLInputElement).value);
  }

  seek(event: Event): void {
    const time = Number((event.target as HTMLInputElement).value);
    this.dragged = null;
    this.jumped = true;
    if (this.mine) return this.listen.seek(time);
    const heard = this.at(time);
    if (heard) this.playFrom(heard.scene, time - heard.start);
  }

  skip(seconds: number): void {
    this.jumped = true;
    this.listen.skip(seconds);
  }

  step(by: 1 | -1): void {
    this.jumped = true;
    this.listen.step(by);
  }

  nextRate(): void {
    this.listen.nextRate(RATES[(RATES.indexOf(this.rate) + 1) % RATES.length]);
  }

  /** Bring what is read into the middle of the text. */
  showCurrent(): void {
    this.center(this.nowElement);
  }

  private center(element: HTMLElement | null | undefined): void {
    const box = this.textRef?.nativeElement;
    if (!box || !element) return;
    const by = element.getBoundingClientRect().top - box.getBoundingClientRect().top - (box.clientHeight - element.offsetHeight) / 2;
    box.scrollBy({ top: by, behavior: Math.abs(by) < box.clientHeight ? 'smooth' : 'instant' });
  }

  private at(time: number): IHeard | null {
    const ready = this.scenes.filter(heard => heard.ready);
    return ready.filter(heard => heard.start <= time).pop() ?? ready[0] ?? null;
  }

  private get nowElement(): HTMLElement | null {
    return this.textRef?.nativeElement.querySelector<HTMLElement>('.is-now') ?? null;
  }

  private isInSight(): boolean {
    const now = this.nowElement?.getBoundingClientRect(), box = this.textRef?.nativeElement.getBoundingClientRect();
    return !now || !box || (now.bottom > box.top && now.top < box.bottom);
  }
}
