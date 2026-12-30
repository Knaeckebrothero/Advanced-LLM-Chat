import { Component, DoCheck, ElementRef, Input, OnChanges, SimpleChanges, ViewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { IShownLine, lineAt, shownLines } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { clock } from '../components/listen/listen-time';
import { IStory, IStoryScene } from '../data/models/story.model';
import { isReady, ListenService } from '../services/listen.service';
import { SpeechService } from '../services/speech.service';
import { fileNameOf, saveBlob } from '../utils/download.util';
import { sceneScript } from './story-text';

const RATES = [1, 1.25, 1.5, 0.75];

/** A scene as it is heard. */
interface IHeard {
  scene: IStoryScene;
  ready: boolean;
  start: number;  // Its second in the whole story
  lines: (IShownLine & { silent: boolean })[];  // Silent: no voice reads it, the story skips it
}

/**
 * The last step of a story (docs/stories.md, "Listening"): the text of all scenes, which follows
 * the audio, and below it the player of the whole story, which can also be downloaded.
 */
@Component({
  selector: 'app-story-listen',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatProgressSpinnerModule, MatSnackBarModule, TranslateModule],
  templateUrl: './story-listen.component.html',
  styleUrls: ['./story-listen.component.scss']
})
export class StoryListenComponent implements OnChanges, DoCheck {
  @Input({ required: true }) story!: IStory;
  @ViewChild('text') private textRef?: ElementRef<HTMLElement>;

  readonly time = clock;
  scenes: IHeard[] = [];
  total = 0;
  dragged: number | null = null;  // Where the slider is held
  saving = false;
  sceneId = 0;  // What is read now; 0: nothing
  line = -1;  // -1: which of its lines isn't known

  private jumped = false;  // The user went somewhere else in the audio

  constructor(
    readonly listen: ListenService,
    private speech: SpeechService,
    private snackBar: MatSnackBar,
    private translate: TranslateService
  ) {}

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
    if (sceneId === this.sceneId && line === this.line) return;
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

  /** Save all that can be heard as one MP3. */
  async download(): Promise<void> {
    const story = this.story;
    this.saving = true;
    try {
      const files: Blob[] = [];
      for (const scene of story.scenes.filter(isReady)) files.push(await this.listen.audioOf(story, scene));
      const name = fileNameOf(story.title) || this.translate.instant('story.title');
      saveBlob(new Blob(files, { type: 'audio/mpeg' }), `${name}.mp3`);
    } catch (error) {
      console.error('Could not download the story:', error);
      this.snackBar.open(this.translate.instant('listen.downloadFailed'), undefined, { duration: 5000 });
    } finally {
      this.saving = false;
    }
  }

  /** Bring what is read into the middle of the text. */
  showCurrent(): void {
    const box = this.textRef?.nativeElement, now = this.nowElement;
    if (!box || !now) return;
    const by = now.getBoundingClientRect().top - box.getBoundingClientRect().top - (box.clientHeight - now.offsetHeight) / 2;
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
