import { NgTemplateOutlet } from '@angular/common';
import { Component, ElementRef, EventEmitter, Input, OnChanges, Output, SimpleChanges } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { IShownLine, shownLines } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { clock } from '../components/listen/listen-time';
import { IStory, IStoryPart, IStoryScene, IStorySceneChange, IStorySource, IStorySpeakAgain } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { about, errorKey, sceneScript } from './story-text';

/** Lines of a scene that belong together: a part the voice service refused, or that is left out, is marked. */
interface ILineGroup {
  part: IStoryPart | null;
  lines: { line: IShownLine; index: number }[];
}

/** A scene of a story: closed a row with its title and state, open its text, where it is from, and what can be done. */
@Component({
  selector: 'app-story-scene',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatIconModule, MatProgressSpinnerModule, NgTemplateOutlet, TranslateModule],
  templateUrl: './story-scene.component.html',
  styleUrls: ['./story-scene.component.scss']
})
export class StorySceneComponent implements OnChanges {
  @Input({ required: true }) story!: IStory;
  @Input({ required: true }) scene!: IStoryScene;
  @Input() busy = false;  // A change of the story is on its way
  @Input() line = -1;  // The line that is read now
  @Input() playing = false;  // This scene is read now

  @Output() changed = new EventEmitter<IStorySceneChange>();
  @Output() retry = new EventEmitter<void>();
  @Output() ask = new EventEmitter<string>();  // A question for the builder: a key under story.builder
  @Output() again = new EventEmitter<IStorySpeakAgain>();  // Speak a line once more
  @Output() listen = new EventEmitter<number>();  // From this second on
  @Output() pause = new EventEmitter<void>();

  readonly time = clock;
  readonly errorKey = errorKey;
  open = false;
  view: 'text' | 'source' = 'text';
  editing = false;
  draft = '';
  private base = '';  // The version of the script the draft was made of
  private saving: string | null = null;  // The script that was sent, until the scene has it
  asking = false;
  wish = '';
  picked = -1;  // The line that was tapped last, with what can be done about its voice
  private uncut = new Set<string>();  // Parts that turned out to have no place to cut a line out
  groups: ILineGroup[] = [];
  source: IStorySource[] | null = null;
  sourceFailed = false;

  constructor(private api: ApiService, private host: ElementRef<HTMLElement>, private translate: TranslateService) {}

  ngOnChanges(changes: SimpleChanges): void {
    const change = changes['scene'];
    if (!change) return;
    const before = change.previousValue as IStoryScene | undefined;
    this.groups = this.grouped();
    if (this.saving !== null && this.scene.script === this.saving) this.editing = false;
    if (before && before.scriptVersion !== this.scene.scriptVersion) this.picked = -1;
    if (before?.firstMessage !== this.scene.firstMessage || before?.lastMessage !== this.scene.lastMessage
      || before?.chatChanged !== this.scene.chatChanged) {
      this.source = null;
      if (this.open && this.view === 'source') void this.loadSource();
    }
  }

  get refused(): IStoryPart[] {
    return this.scene.parts.filter(part => part.status === 'refused');
  }

  get canOpen(): boolean {
    return !!this.scene.script || !!this.scene.error || this.scene.status !== 'waiting';
  }

  /** The state on the row: a key under story.status, or the length once there is something to hear. */
  get status(): string | null {
    const scene = this.scene;
    if (scene.error) return 'error';
    if (scene.status === 'waiting' || scene.status === 'writing' || scene.status === 'voicing') return scene.status;
    if (this.refused.length) return 'refused';
    return scene.duration ? null : 'written';
  }

  get messages(): string {
    const { firstMessage, lastMessage } = this.scene;
    return firstMessage === lastMessage ? `${firstMessage}` : `${firstMessage}–${lastMessage}`;
  }

  toggle(): void {
    this.open = !this.open;
    if (this.open && this.view === 'source') void this.loadSource();
  }

  /** Open it and bring it into view. */
  show(): void {
    this.open = true;
    this.view = 'text';
    setTimeout(() => this.host.nativeElement.scrollIntoView({ block: 'start', behavior: 'smooth' }));
  }

  showView(view: 'text' | 'source'): void {
    this.view = view;
    if (view === 'source') void this.loadSource();
  }

  /** The script became another one while it is edited here. */
  get outdated(): boolean {
    return this.editing && this.base !== this.scene.scriptVersion;
  }

  edit(): void {
    this.view = 'text';
    this.editing = true;
    this.base = this.scene.scriptVersion;
    this.saving = null;
    this.asking = false;
    this.draft = this.scene.script ?? '';
    // At the lines that need it
    const first = this.refused[0]?.first;
    setTimeout(() => {
      const area = this.host.nativeElement.querySelector('textarea');
      if (!area) return;
      area.focus();
      const at = first ? this.draft.split('\n').slice(0, first).join('\n').length + 1 : 0;
      area.setSelectionRange(at, at);
      area.scrollTop = at ? area.scrollHeight * at / this.draft.length - area.clientHeight / 3 : 0;
    });
  }

  /** The draft stays until the scene has it: it may be refused. */
  save(): void {
    if (!this.draft.trim()) return;
    this.base = this.scene.scriptVersion;  // The one that is shown
    this.saving = this.draft.trim();
    this.changed.emit({ script: this.draft, base: this.base });
  }

  toggleWish(): void {
    this.asking = !this.asking;
    if (this.asking) setTimeout(() => this.host.nativeElement.querySelector<HTMLInputElement>('.scene-wish input')?.focus());
  }

  rewrite(): void {
    this.changed.emit({ rewrite: this.wish.trim() });
    this.asking = false;
    this.wish = '';
  }

  play(line: IShownLine, index: number): void {
    if (line.start === null) return;
    this.picked = index;
    this.listen.emit(line.start);
  }

  // Speaking again

  /** What a line was spoken with, if it has a voice. */
  partOf(index: number): IStoryPart | undefined {
    return this.scene.parts.find(part => part.status === 'ready' && part.first <= index && index <= part.last);
  }

  /** A line that can only be spoken again with the others of its part. */
  isWhole(part: IStoryPart): boolean {
    return part.first < part.last && (!part.cuttable || this.uncut.has(part.key));
  }

  /** Below which line something is said about its voice: the tapped one, or the last one of its part. */
  isBelow(part: IStoryPart, index: number): boolean {
    if (part.again || part.error) return index === part.last;
    return index === this.picked;
  }

  /** The line is among those that are spoken again with the tapped one. */
  isTogether(index: number): boolean {
    const part = this.picked < 0 ? undefined : this.partOf(this.picked);
    return !!part && this.isWhole(part) && part.first <= index && index <= part.last;
  }

  /** About what another take costs, if the voice service counts in credits. */
  price(part: IStoryPart, index: number): string {
    const each = this.story.creditsPerCharacter;
    if (!each) return '';
    const characters = this.isWhole(part) ? part.characters : this.scene.lines[index].text.length;
    return about(Math.max(1, Math.round(characters * each)), this.translate.currentLang);
  }

  speakAgain(part: IStoryPart, index: number): void {
    this.again.emit({ line: index, base: this.scene.scriptVersion, whole: this.isWhole(part) });
  }

  /** The server found no place to cut this line out. */
  cannotCut(index: number): void {
    const part = this.partOf(index);
    if (part) this.uncut.add(part.key);
  }

  takeOf(part: IStoryPart): number {
    return part.takes.findIndex(take => take.key === part.key);
  }

  /** Have the take before or after this one play. */
  pickTake(part: IStoryPart, by: 1 | -1): void {
    const take = part.takes[this.takeOf(part) + by];
    if (take) this.changed.emit({ take: { part: part.key, take: take.key } });
  }

  async loadSource(): Promise<void> {
    if (this.source) return;
    this.sourceFailed = false;
    const scene = this.scene;
    try {
      const source = await this.api.getStorySource(this.story.conversationId, scene.id);
      this.source = source;
    } catch (error) {
      console.error('Could not load what the scene is from:', error);
      this.sourceFailed = true;
    }
  }

  private grouped(): ILineGroup[] {
    const groups: ILineGroup[] = [];
    const lines = shownLines(sceneScript(this.scene, this.story));
    lines.forEach((line, index) => {
      const part = this.scene.parts.find(p => (p.status === 'refused' || p.status === 'left_out')
        && p.first <= index && index <= p.last) ?? null;
      const last = groups[groups.length - 1];
      if (last && last.part === part) last.lines.push({ line, index });
      else groups.push({ part, lines: [{ line, index }] });
    });
    return groups;
  }
}
