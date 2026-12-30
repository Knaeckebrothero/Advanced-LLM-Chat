import { NgTemplateOutlet } from '@angular/common';
import { Component, ElementRef, EventEmitter, Input, OnChanges, Output, SimpleChanges } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule } from '@ngx-translate/core';
import { IShownLine, shownLines } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { clock } from '../components/listen/listen-time';
import { IStory, IStoryPart, IStoryScene, IStorySceneChange, IStorySource } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { StoryHost } from './story-host';
import { StoryLineComponent } from './story-line.component';
import { StoryMarkComponent } from './story-mark.component';
import { isWhole, partOf, saysBelow } from './story-places';
import { errorKey, sceneScript } from './story-text';

/** Lines of a scene that belong together: a part the voice service refused, or that is left out, is marked. */
interface ILineGroup {
  part: IStoryPart | null;
  lines: { line: IShownLine; index: number }[];
}

/** A scene of a story: closed a row with its title and state, open its text, where it is from, and what can be done. */
@Component({
  selector: 'app-story-scene',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatIconModule, NgTemplateOutlet, StoryLineComponent, StoryMarkComponent, TranslateModule],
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
  @Output() listen = new EventEmitter<number>();  // From this second on
  @Output() pause = new EventEmitter<void>();

  readonly time = clock;
  readonly errorKey = errorKey;
  readonly saysBelow = saysBelow;
  open = false;
  view: 'text' | 'source' = 'text';
  editing = false;
  draft = '';
  private base = '';  // The version of the script the draft was made of
  private saving: string | null = null;  // The script that was sent, until the scene has it
  asking = false;
  wish = '';
  picked = -1;  // The line that was tapped last, with its menu
  groups: ILineGroup[] = [];
  source: IStorySource[] | null = null;
  sourceFailed = false;

  constructor(private api: ApiService, private host: ElementRef<HTMLElement>, readonly page: StoryHost) {}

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

  /** Open it and bring it into view, or one of its lines with its menu. */
  show(line: number | null = null): void {
    this.open = true;
    this.view = 'text';
    if (line !== null) this.picked = line;
    setTimeout(() => {
      const element = line === null ? null : this.host.nativeElement.querySelector(`[data-line="${line}"]`);
      (element ?? this.host.nativeElement).scrollIntoView({ block: element ? 'center' : 'start', behavior: 'smooth' });
    });
  }

  /** How many of its lines are marked. */
  get marks(): number {
    return this.page.marks.open.filter(mark => mark.scene === this.scene.id).length;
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

  /** A tap on a line plays from it and opens its menu; another one on the line that is read closes that. */
  tap(line: IShownLine, index: number): void {
    if (this.picked === index && (line.start === null || this.line === index)) {
      this.picked = -1;
      return;
    }
    this.picked = index;
    if (line.start !== null) this.listen.emit(line.start);
  }

  /** The line is among those that are spoken again with the tapped one. */
  isTogether(index: number): boolean {
    const part = this.picked < 0 ? undefined : partOf(this.scene, this.picked);
    return !!part && isWhole(part, this.page.uncut) && part.first <= index && index <= part.last;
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
