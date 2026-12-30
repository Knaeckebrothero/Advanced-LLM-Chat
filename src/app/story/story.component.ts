import { AsyncPipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DoCheck, OnDestroy, OnInit, QueryList, ViewChild, ViewChildren } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { ActivatedRoute, Router } from '@angular/router';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { combineLatest, Subscription } from 'rxjs';
import { describeHttpError } from '../catalog-admin/catalog-admin.utils';
import { isNarrator, lineAt, shownLines } from '../chat-ui/chat-ui-message/speech-player/speech-script';
import { IStory, IStoryCastChange, IStoryPlace, IStoryScene, IStorySceneChange, IStorySpeakAgain } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { CatalogService } from '../services/catalog.service';
import { ChatStateService } from '../services/chat-state.service';
import { isReady, ListenService } from '../services/listen.service';
import { SpeechService } from '../services/speech.service';
import { fileNameOf, saveBlob } from '../utils/download.util';
import { StoryBuilderComponent } from './story-builder.component';
import { StoryCastComponent } from './story-cast.component';
import { StoryHost } from './story-host';
import { askForLine } from './story-line-dialog.component';
import { StoryListenComponent } from './story-listen.component';
import { StoryMarks } from './story-marks';
import { StoryOpenerService } from './story-opener.service';
import { heardLines, IHeardLine, ILinePlace, isWhole, lineHeard, lineMeant, partOf, placeAt } from './story-places';
import { StorySceneComponent } from './story-scene.component';
import { about, errorKey, sceneScript, speakersOf } from './story-text';

// While something is made, the story is asked for this often; else after this long, for other devices
const POLL_MS = 2000;
const REST_MS = 60000;
// From here on the builder has room beside the story, as the side chats have beside a chat
const WIDE = '(min-width: 769px)';
// Set on a device whose user closed the builder beside the story
const BUILDER_CLOSED_KEY = 'storyBuilderClosed';

/** What the button of the bar does. */
type Main = 'stop' | 'go_on' | 'voices' | 'listen' | 'pause' | null;

interface IStep {
  label: string;
  state: 'done' | 'now' | 'open';
  count?: string;
}

/**
 * The story of a chat (docs/stories.md, route /story/:conversationId, loaded on demand): the steps
 * it is made in, its scenes to read and change, as the last step the player of the whole story
 * (?view=listen), and beside them the chat with its builder. The server makes it on its own; the
 * page asks how far it is.
 */
@Component({
  selector: 'app-story',
  standalone: true,
  imports: [
    AsyncPipe, FormsModule, MatButtonModule, MatIconModule, MatMenuModule, MatProgressSpinnerModule, MatSnackBarModule,
    StoryBuilderComponent, StoryCastComponent, StoryListenComponent, StorySceneComponent, TranslateModule
  ],
  templateUrl: './story.component.html',
  styleUrls: ['./story.component.scss'],
  // Its lines, the player and the builder ask it for what they need
  providers: [{ provide: StoryHost, useExisting: StoryComponent }]
})
export class StoryComponent implements StoryHost, OnInit, DoCheck, OnDestroy {
  @ViewChildren(StorySceneComponent) private sceneCards!: QueryList<StorySceneComponent>;
  @ViewChild(StoryBuilderComponent) private builder?: StoryBuilderComponent;
  @ViewChild(StoryListenComponent) private player?: StoryListenComponent;

  conversationId = '';
  chatName = '';
  story: IStory | null = null;
  state: 'loading' | 'none' | 'error' | 'ready' = 'loading';
  error = '';
  busy = false;  // A change is on its way
  builderOpen = false;  // Beside the story, or on a phone a sheet over it
  builderUsed = false;  // Closed again it stays there unseen, with what is typed or waits to be sent
  wide = false;
  castOpen = false;
  notesOpen = false;
  notesDraft: string | null = null;
  private notesBase = '';  // The version of the notes the draft was made of
  titleDraft: string | null = null;
  private atLastStep = false;
  creditsLeft: number | null = null;
  saving = false;  // The whole story is being downloaded
  readonly marks: StoryMarks;
  readonly uncut = new Set<string>();
  /** The line that is heard, as the place a message to the builder is about. */
  place: IStoryPlace | null = null;
  readonly errorKey = errorKey;

  private subscriptions = new Subscription();
  private timer: ReturnType<typeof setTimeout> | null = null;
  private known = false;  // The conversation was in the sidebar
  private askedCredits = -1;
  private placed: IStoryScene | null = null;  // The scene as it was when place was made
  private listened = false;  // The story was played while the page was open
  // The line the user meant when they stopped to write, as long as the audio stands there
  private stoppedAt: { sceneId: number; line: number; offset: number; from: ListenService['from'] } | null = null;
  private changes = 0;  // An answer that was on its way during a change is an old one
  private media = window.matchMedia(WIDE);
  private onMedia = () => {
    this.wide = this.media.matches;
    this.openBuilder(this.wide && !localStorage.getItem(BUILDER_CLOSED_KEY));
  };
  private onVisible = () => {
    if (!document.hidden) void this.refresh();
  };

  constructor(
    route: ActivatedRoute,
    readonly catalog: CatalogService,
    readonly listen: ListenService,
    private api: ApiService,
    private chatState: ChatStateService,
    private opener: StoryOpenerService,
    private router: Router,
    private snackBar: MatSnackBar,
    private translate: TranslateService,
    private speech: SpeechService,
    private dialog: MatDialog
  ) {
    this.marks = new StoryMarks(api, story => {
      if (story.conversationId === this.conversationId) this.turned(story);
    }, error => this.failed(error));
    this.subscriptions.add(route.paramMap.subscribe(params => {
      this.conversationId = params.get('conversationId') ?? '';
      this.story = null;
      this.known = false;
      this.askedCredits = -1;
      this.notesDraft = this.titleDraft = null;
      this.listened = false;
      this.marks.take([]);
      void this.load();
    }));
    this.subscriptions.add(route.queryParamMap.subscribe(params => this.atLastStep = params.get('view') === 'listen'));
  }

  ngOnInit(): void {
    this.onMedia();
    this.media.addEventListener('change', this.onMedia);
    document.addEventListener('visibilitychange', this.onVisible);
    this.subscriptions.add(combineLatest([this.chatState.conversations$, this.chatState.visibleConversations$])
      .subscribe(([all, visible]) => {
        const chat = all.find(conversation => conversation.id === this.conversationId);
        this.chatName = chat?.name ?? '';
        // Deleted, or not shown any more: its story isn't either
        const gone = chat ? !visible.some(conversation => conversation.id === chat.id) : this.known;
        this.known ||= !!chat;
        if (gone) void this.router.navigate(['/']);
      }));
  }

  ngDoCheck(): void {
    this.listened ||= this.isListening;
    const heard = this.heard, before = this.place;
    const how = this.listen.playing ? 'playing' : 'paused';
    if (!heard) this.place = null;
    else if (before?.scene !== heard.scene.id || before.line !== heard.line || before.how !== how || this.placed !== heard.scene) {
      this.place = placeAt(heard, how);
      this.placed = heard.scene;
    }
  }

  ngOnDestroy(): void {
    this.subscriptions.unsubscribe();
    this.media.removeEventListener('change', this.onMedia);
    document.removeEventListener('visibilitychange', this.onVisible);
    this.stopTimer();
    this.conversationId = '';
  }

  // The story

  async load(): Promise<void> {
    this.state = 'loading';
    await this.refresh();
  }

  /** The story as the server has it now. */
  async refresh(): Promise<void> {
    const id = this.conversationId, changes = this.changes;
    this.stopTimer();
    try {
      const story = await this.api.getStory(id, this.story?.version);
      if (this.conversationId !== id) return;
      if (story === null) {
        this.story = null;
        this.state = 'none';
        return;
      }
      if (story !== 'same' && changes === this.changes) this.take(story);
    } catch (error) {
      if (this.conversationId !== id) return;
      if (!this.story) {
        this.error = describeHttpError(error, this.translate);
        this.state = 'error';
        return;
      }
      console.warn('Could not ask how far the story is:', error);  // Again in a moment
    }
    this.schedule();
  }

  async make(): Promise<void> {
    const story = await this.opener.make(this.conversationId);
    if (story) {
      this.take(story);
      this.schedule();
    }
  }

  private take(story: IStory): void {
    this.story = story;
    this.state = 'ready';
    this.listen.update(story);
    this.marks.take(story.marks);
    // Shown before the voices are made, so asked for when that comes up, and again after they were
    if (!story.running && story.missing.credits && this.askedCredits !== story.missing.characters) {
      this.askedCredits = story.missing.characters;
      this.api.getStoryCredits(story.conversationId).then(left => this.creditsLeft = left)
        .catch(error => console.warn('The credits are not known:', error));
    }
  }

  private schedule(): void {
    this.stopTimer();
    if (!this.conversationId) return;
    const wait = this.story?.running || this.builder?.isStreaming ? POLL_MS : REST_MS;
    this.timer = setTimeout(() => {
      if (document.hidden) this.schedule();
      else void this.refresh();
    }, wait);
  }

  private stopTimer(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  /**
   * Change something, and take the story the server answers with.
   * @param refused Whether a 409 with this detail was dealt with.
   */
  private async run(request: () => Promise<IStory>, refused?: (code: string) => boolean): Promise<boolean> {
    this.busy = true;
    this.changes++;
    try {
      this.take(await request());
      return true;
    } catch (error) {
      const meanwhile = error instanceof HttpErrorResponse && error.status === 409;
      if (!meanwhile || !refused?.(error.error?.detail)) this.failed(error);
      return false;
    } finally {
      this.busy = false;
      this.changes++;
      this.schedule();
    }
  }

  /** A change didn't get there: say why. */
  private failed(error: unknown): void {
    const meanwhile = error instanceof HttpErrorResponse && error.status === 409;
    console.error('Could not change the story:', error);
    this.snackBar.open(meanwhile ? this.translate.instant('story.changedMeanwhile')
      : this.translate.instant('story.failed', { error: describeHttpError(error, this.translate) }), undefined, { duration: 6000 });
    if (meanwhile) setTimeout(() => void this.refresh());  // To show what it is now
  }

  // What is shown

  get steps(): IStep[] {
    const { scenes, notes, step, running, unjoined } = this.story!;
    const written = scenes.filter(scene => scene.script && scene.status !== 'waiting' && scene.status !== 'writing').length;
    const voiced = scenes.filter(scene => scene.status === 'voiced').length;
    const all = scenes.length;
    const state = (done: boolean, now: boolean) => done ? 'done' : now ? 'now' : 'open';
    const now = (name: string) => running && step === name;
    return [
      { label: 'scenes', state: now('cut') ? 'now' : state(all > 0, false) },
      { label: 'notes', state: state(!!notes, now('notes')) },
      { label: 'text', state: state(all > 0 && written === all, now('write')), count: all && written < all ? `${written}/${all}` : '' },
      // A single scene has no other one to lead over to
      ...(all === 1 ? [] : [{ label: 'join', state: state(all > 0 && written === all && !unjoined, now('join')) }]),
      ...(this.story!.hasVoices ? [{
        label: 'voices', state: state(all > 0 && voiced === all, now('voices')),
        count: voiced && voiced < all ? `${voiced}/${all}` : ''
      } as IStep] : [])
    ] as IStep[];
  }

  /** The scenes something is wrong with. */
  get problems(): IStoryScene[] {
    return this.story!.scenes.filter(scene => scene.error || scene.parts.some(part => part.status === 'refused'));
  }

  private get problemTitles(): string {
    return this.problems.map(scene => `“${scene.title}”`).join(', ');
  }

  get main(): Main {
    const story = this.story!;
    if (story.running) return 'stop';
    if (story.error && !['refused_often'].includes(story.error) && !this.onlyVoicesMissing) return 'go_on';
    if (!story.scenes.length || story.unjoined || story.scenes.some(scene => scene.error || scene.status === 'waiting')) return 'go_on';
    if (story.missing.characters && story.hasVoices) return 'voices';
    if (this.isListening) return 'pause';
    return this.canHear ? 'listen' : null;
  }

  /** The last step is shown: the player, in place of the scenes. */
  get listening(): boolean {
    return this.atLastStep && this.canHear;
  }

  /** There is something to hear. */
  get canHear(): boolean {
    return !!this.story?.scenes.some(isReady);
  }

  /** Listening is possible besides the main button. */
  get canListen(): boolean {
    return this.main !== 'listen' && this.main !== 'pause' && this.canHear;
  }

  get isListening(): boolean {
    return this.listen.conversationId === this.conversationId && (this.listen.playing || this.listen.waiting);
  }

  private get onlyVoicesMissing(): boolean {
    const { scenes, notes, unjoined } = this.story!;
    return !!notes && !unjoined && scenes.length > 0 && scenes.every(scene => scene.script && !scene.error && scene.status !== 'waiting');
  }

  /** What happens, or what comes next. */
  get hint(): string {
    const story = this.story!;
    const say = (key: string, params = {}) => this.translate.instant(`story.hint.${key}`, params) as string;
    const count = story.scenes.length;
    if (story.running) {
      const again = story.scenes.reduce((sum, scene) => sum + scene.parts.filter(part => part.again).length, 0);
      if (again && (story.step ?? 'voices') === 'voices' && story.scenes.every(scene => scene.status !== 'voicing')) {
        return say(again === 1 ? 'again' : 'againSome', { count: again });
      }
      switch (story.step) {
        case 'notes': return say('notes', { count });
        case 'write': {
          const open = story.scenes.filter(scene => scene.status === 'waiting' || scene.status === 'writing');
          if (open.length === 1) return say('write', { number: open[0].number, count });
          return say(open.length < count ? 'writeOthers' : 'writeAll', { ready: count - open.length, count });
        }
        case 'join': return say('join');
        case 'voices': {
          const ready = story.scenes.filter(isReady).length;
          return say(ready ? 'voices' : 'firstVoices', { ready, count });
        }
        case 'cut': return say(count ? 'extend' : 'cut');
        default: return say(count ? 'starting' : 'cut');  // It has only just begun
      }
    }
    if (story.error) return this.translate.instant(errorKey(story.error));
    const failed = story.scenes.filter(scene => scene.error);
    if (failed.length) return say(failed.length === 1 ? 'oneFailed' : 'someFailed', { title: failed[0].title, count: failed.length });
    if (story.unjoined || story.scenes.some(scene => scene.status === 'waiting')) return say('stopped');
    if (!story.hasVoices) return say('noVoices');
    if (story.missing.characters) return this.costs(story);
    if (this.problems.length) return say('refused', { titles: this.problemTitles });
    return say('ready', { minutes: Math.max(1, Math.round(story.seconds / 60)) });
  }

  private costs(story: IStory): string {
    const language = this.translate.currentLang;
    const say = (key: string, params = {}) => this.translate.instant(`story.hint.${key}`, params) as string;
    const some = story.scenes.some(isReady);
    const minutes = Math.max(1, Math.round(story.missing.seconds / 60));
    const { credits } = story.missing;
    const price = !credits ? '' : this.creditsLeft === null
      ? say('credits', { credits: about(credits, language) })
      : say('creditsOf', { credits: about(credits, language), left: about(this.creditsLeft, language) });
    const refused = this.problems.length ? say('alsoRefused', { titles: this.problemTitles }) : '';
    return [say(some ? 'missing' : 'written', { minutes }), price, refused].filter(Boolean).join(' ');
  }

  /** The credits aren't enough for the missing voices. */
  get tooFew(): boolean {
    return this.main === 'voices' && this.creditsLeft !== null && this.creditsLeft < (this.story!.missing.credits ?? 0);
  }

  get modelName(): string {
    return this.catalog.getModel(this.story?.modelId)?.displayName ?? this.translate.instant('story.chatModel');
  }

  /** The line of a scene that is read now. */
  lineOf(scene: IStoryScene): number {
    if (this.listen.conversationId !== this.conversationId || this.listen.current?.id !== scene.id) return -1;
    if (!this.listen.playing && !this.listen.offset) return -1;
    return lineAt(shownLines(sceneScript(scene, this.story!)), this.listen.offset);
  }

  isPlaying(scene: IStoryScene): boolean {
    return this.isListening && this.listen.current?.id === scene.id;
  }

  // What the user does

  act(): void {
    const id = this.conversationId;
    switch (this.main) {
      case 'stop': void this.run(() => this.api.stopStory(id)); break;
      case 'go_on': void this.run(() => this.api.runStory(id, 'go_on')); break;
      case 'voices': void this.run(() => this.api.runStory(id, 'voices')); break;
      case 'listen': this.listenToAll(); break;
      case 'pause': this.listen.pause(); break;
    }
  }

  goOn(): void {
    void this.run(() => this.api.runStory(this.conversationId, 'go_on'));
  }

  addNew(): void {
    void this.run(() => this.api.runStory(this.conversationId, 'new_messages'));
  }

  async changeScene(scene: IStoryScene, change: IStorySceneChange): Promise<void> {
    const done = await this.run(() => this.api.changeStoryScene(this.conversationId, scene.id, change));
    if (done && change.take) this.hearTake(scene.id, change.take.take);
  }

  /** Whoever picks another take wants to hear it. */
  private hearTake(sceneId: number, key: string): void {
    const scene = this.story?.scenes.find(one => one.id === sceneId);
    const part = scene?.parts.find(one => one.key === key);
    const start = part && scene!.lines[part.first].start;
    if (typeof start === 'number') this.startListening(scene!, start);
  }

  /** Have a line spoken once more. If it can't be cut out, its menu offers all that was spoken with it. */
  speakAgain(scene: IStoryScene, again: IStorySpeakAgain): void {
    void this.run(() => this.api.speakStoryLineAgain(this.conversationId, scene.id, again), code => {
      if (code === 'whole') {
        const part = partOf(scene, again.line);
        if (part) this.uncut.add(part.key);
        return true;
      }
      if (code !== 'refused') return false;
      this.snackBar.open(this.translate.instant('story.again.refusedBefore'), undefined, { duration: 8000 });
      return true;
    });
  }

  /** Give a line other words, and with them its voice. */
  async editLine(scene: IStoryScene, line: number): Promise<void> {
    this.listen.pause();
    const { creditsPerCharacter: each, hasVoices } = this.story!;
    const said = scene.lines[line], part = partOf(scene, line), base = scene.scriptVersion;
    // What gets a voice with it: lines it can't be cut out of, and what the scene lacks anyway
    const besides = (part && isWhole(part, this.uncut) ? part.characters - said.text.length : 0)
      + scene.parts.filter(one => one.status === 'none').reduce((sum, one) => sum + one.characters, 0);
    const answer = await askForLine(this.dialog, {
      scene: scene.number, line: line + 1, speaker: said.speaker, text: said.text, canSpeak: hasVoices && !!scene.duration,
      price: text => each ? about(Math.max(1, Math.round((text.trim().length + besides) * each)), this.translate.currentLang) : ''
    });
    if (answer) await this.changeScene(scene, { edit: { line, ...answer }, base });
  }

  // Listening

  get heard(): IHeardLine | null {
    const { story, listen } = this;
    if (!story || listen.conversationId !== story.conversationId || !listen.current) return null;
    // Where it stands from an earlier visit isn't what the user looks at among the scenes
    if (!listen.playing && (!listen.offset || !(this.listening || this.listened))) return null;
    const stopped = this.stoppedAt;
    if (stopped && !listen.playing && stopped.from === listen.from && Math.abs(stopped.offset - listen.offset) < 0.5) {
      const line = heardLines(story).find(one => one.scene.id === stopped.sceneId && one.line === stopped.line);
      if (line) return line;
    }
    return lineHeard(story, listen.current.id, listen.offset);
  }

  /** The line somebody means who says "this one" now. While it stands, that is the one that is shown. */
  private get meant(): IHeardLine | null {
    const { story, listen, heard } = this;
    return heard && listen.playing ? lineMeant(story!, heard.scene.id, listen.offset, this.speech.rate, listen.from) : heard;
  }

  writes(): void {
    if (!this.isListening) return;
    const line = this.meant, { offset, from } = this.listen;
    this.listen.pause();
    this.stoppedAt = line && { sceneId: line.scene.id, line: line.line, offset, from };
  }

  markHeard(): number | null {
    const line = this.meant;
    return line && this.marks.add(this.conversationId, line.scene, line.line);
  }

  toggleMark(scene: IStoryScene, line: number): void {
    const mark = this.marks.at(scene.id, line);
    if (mark && !mark.changed) this.marks.remove(this.conversationId, mark.id);
    else this.marks.add(this.conversationId, scene, line);
  }

  async giveMarks(): Promise<void> {
    this.openBuilder(true);
    await this.marks.settled;  // It gets those the server has
    await new Promise(done => setTimeout(done));  // Once it is there
    const marks = this.marks.open.length;
    if (marks) this.builder?.ask(this.translate.instant('story.mark.goThrough'), { marks });
  }

  askAbout(scene: IStoryScene, line: number): void {
    this.listen.pause();
    this.openBuilder(true);
    setTimeout(() => this.builder?.about(placeAt({ scene, line }, 'asked')));  // Once it is there
  }

  /** Show a place the builder points at, or play from there: the page only moves when the user says so. */
  goTo({ scene, line }: ILinePlace, play: boolean): void {
    const start = line === null ? 0 : scene.lines[line].start ?? null;
    if (play && start !== null && isReady(scene)) {
      if (this.player) this.player.playFrom(scene, start);
      else this.startListening(scene, start);
      return;
    }
    if (!this.wide) this.showBuilder(false);
    if (this.player) this.player.show(scene, line);
    else this.sceneCards.find(card => card.scene.id === scene.id)?.show(line);
  }

  /** Save all that can be heard as one MP3. */
  async download(): Promise<void> {
    const story = this.story!;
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

  /** How many scenes can be heard. */
  get readyCount(): number {
    return this.story!.scenes.filter(isReady).length;
  }

  showProblem(): void {
    const id = this.problems[0]?.id;
    this.sceneCards.find(card => card.scene.id === id)?.show();
  }

  /** Hear a scene from a second on, where it is. */
  startListening(scene: IStoryScene, offset: number): void {
    this.listen.start(this.story!, scene.id, offset);
  }

  /** Hear the whole story, or go on where it was, at the last step. */
  listenToAll(): void {
    this.listen.start(this.story!);  // First, as it must be in the tap
    this.showListening();
  }

  showListening(): void {
    void this.router.navigate(['/story', this.conversationId], { queryParams: { view: 'listen' } });
  }

  /** @param open Also open the notes for all of them, or the voices. */
  showScenes(open: 'notes' | 'voices' | null = null): void {
    if (open === 'notes' && this.story!.notes) this.notesOpen = true;
    if (open === 'voices') this.castOpen = true;
    if (this.listening) void this.router.navigate(['/story', this.conversationId]);
  }

  /** Who speaks: "Narrator, Mara, Alex". */
  get speakers(): string {
    return [this.translate.instant('speech.narrator'), ...speakersOf(this.story!)].join(', ');
  }

  /** Somebody gets another voice, or speaks in another way. What it takes was said before. */
  async recast(change: IStoryCastChange): Promise<void> {
    if (!await this.run(() => this.api.changeStoryCast(this.conversationId, change))) return;
    const name = isNarrator(change.name) ? this.translate.instant('speech.narrator') : change.name;
    this.offerUndo(this.translate.instant(change.voice ? 'story.cast.changed' : 'story.cast.mannerChanged', { name }));
  }

  async forgetCast(): Promise<void> {
    if (await this.run(() => this.api.forgetStoryCast(this.conversationId))) this.offerUndo(this.translate.instant('story.cast.agentsNow'));
  }

  /** The user's own change of the voices, just made, can go back with the audio there was. */
  private offerUndo(said: string): void {
    const change = this.story!.changes.at(-1), id = this.conversationId;
    if (!change || change.messageId) return;
    this.snackBar.open(said, this.translate.instant('story.undo'), { duration: 8000 })
      .onAction().subscribe(() => void this.run(() => this.api.turnStoryBack(id, change.id)));
  }

  editNotes(): void {
    this.notesOpen = true;
    this.notesDraft = this.story!.notes ?? '';
    this.notesBase = this.story!.notesVersion;
  }

  /** The notes became others while they are edited here. */
  get notesOutdated(): boolean {
    return this.notesDraft !== null && this.notesBase !== this.story!.notesVersion;
  }

  async saveNotes(): Promise<void> {
    const notes = this.notesDraft?.trim(), notesBase = this.story!.notesVersion;  // The one that is shown
    if (notes && await this.run(() => this.api.changeStory(this.conversationId, { notes, notesBase }))) this.notesDraft = null;
  }

  async saveTitle(): Promise<void> {
    const title = this.titleDraft?.trim();
    this.titleDraft = null;
    if (title && title !== this.story!.title) await this.run(() => this.api.changeStory(this.conversationId, { title }));
  }

  setModel(modelId: number | null): void {
    void this.run(() => this.api.changeStory(this.conversationId, { modelId }));
  }

  /** Open or close the builder; beside the story it stays so on this device. */
  showBuilder(open: boolean): void {
    this.openBuilder(open);
    if (!this.wide) return;
    if (open) localStorage.removeItem(BUILDER_CLOSED_KEY);
    else localStorage.setItem(BUILDER_CLOSED_KEY, '1');
  }

  private openBuilder(open: boolean): void {
    this.builderOpen = open;
    this.builderUsed ||= open;
  }

  /** Something was changed outside of run(): the story as it is now. */
  turned(story: IStory): void {
    this.changes++;
    this.take(story);
    this.schedule();
  }

  /** Show what the builder changed: a scene, the notes or the voices. */
  showChanged(what: number | 'notes' | 'voices'): void {
    if (!this.wide) this.showBuilder(false);
    this.showScenes(typeof what === 'number' ? null : what);
    setTimeout(() => {
      if (typeof what === 'string') document.querySelector(`.story-card-${what}`)?.scrollIntoView({ block: 'start', behavior: 'smooth' });
      else this.sceneCards.find(card => card.scene.id === what)?.show();
    });
  }

  /** Ask the builder about a scene: a key under story.builder. */
  ask(scene: IStoryScene, key: string): void {
    this.openBuilder(true);
    const text = this.translate.instant(`story.builder.${key}`, { number: scene.number, title: scene.title });
    setTimeout(() => this.builder?.ask(text, placeAt({ scene, line: null }, 'asked')));  // Once it is there
  }

  async deleteStory(): Promise<void> {
    if (!confirm(this.translate.instant('story.deleteConfirm'))) return;
    try {
      await this.api.deleteStory(this.conversationId);
      if (this.listen.known === this.conversationId) this.listen.close();
      this.back();
    } catch (error) {
      this.snackBar.open(this.translate.instant('story.failed', { error: describeHttpError(error, this.translate) }), undefined, { duration: 6000 });
    }
  }

  /** To the chat the story is from. */
  back(): void {
    void this.router.navigate(['/']);
    void this.chatState.loadConversation(this.conversationId);
  }
}
