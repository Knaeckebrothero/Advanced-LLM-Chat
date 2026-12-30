import { IStory, IStoryMark, IStoryScene, StoryMarkReason } from '../data/models/story.model';
import { ApiService } from '../services/api.service';
import { saidIn } from './story-places';

/** A change of the marks the server doesn't have yet. */
interface IPending {
  apply: (marks: IStoryMark[]) => IStoryMark[];
  send: () => Promise<IStory>;
}

/**
 * The lines the user marked (docs/stories.md, "Marks and places"). A change shows at once and is
 * sent after the ones before it, so that marking never waits for the server while the story plays.
 */
export class StoryMarks {
  /** The marks as they are shown. */
  list: IStoryMark[] = [];
  private stored: IStoryMark[] = [];
  private pending: IPending[] = [];
  private ids = new Map<number, number>();  // The server's ids of marks that were new here
  private byLine = new Map<string, IStoryMark>();
  private lastId = 0;
  private sending: Promise<void> = Promise.resolve();

  /**
   * @param taken The story as the server has it after a change.
   * @param failed A change didn't get there, and shows no more.
   */
  constructor(
    private api: Pick<ApiService, 'markStoryLine' | 'removeStoryMark'>,
    private taken: (story: IStory) => void,
    private failed: (error: unknown) => void
  ) {}

  /** The marks the server has. */
  take(marks: IStoryMark[]): void {
    this.stored = marks;
    this.show();
  }

  /** Those there is still something to do about. */
  get open(): IStoryMark[] {
    return this.list.filter(mark => !mark.changed);
  }

  at(scene: number, line: number): IStoryMark | undefined {
    return this.byLine.get(`${scene}/${line}`);
  }

  get(id: number | null): IStoryMark | undefined {
    return id === null ? undefined : this.list.find(mark => mark.id === this.known(id));
  }

  /** Mark a line; one that has an open mark keeps it. The mark's id. */
  add(conversationId: string, scene: IStoryScene, line: number): number {
    const mark = this.at(scene.id, line);
    if (mark && !mark.changed) return mark.id;
    return this.set(conversationId, --this.lastId, scene, line, null);
  }

  /** Move a mark to another line, or say what is wrong. */
  change(conversationId: string, id: number, scene: IStoryScene, line: number, reason: StoryMarkReason | null): void {
    this.set(conversationId, id, scene, line, reason);
  }

  remove(conversationId: string, id: number): void {
    this.push({
      apply: marks => marks.filter(mark => mark.id !== this.known(id)),
      send: () => this.api.removeStoryMark(conversationId, this.known(id))
    });
  }

  /** Once the server has everything. */
  get settled(): Promise<void> {
    return this.sending;
  }

  private set(conversationId: string, id: number, scene: IStoryScene, line: number, reason: StoryMarkReason | null): number {
    const text = saidIn(scene.lines[line]);
    this.push({
      apply: marks => {
        const mark: IStoryMark = { id: this.known(id), scene: scene.id, line, reason };
        const others = marks.filter(one => one.id === mark.id || one.scene !== scene.id || one.line !== line);
        return others.some(one => one.id === mark.id) ? others.map(one => one.id === mark.id ? mark : one) : [...others, mark];
      },
      send: async () => {
        const known = this.known(id);
        const story = await this.api.markStoryLine(conversationId, { scene: scene.id, line, text, reason, ...(known > 0 && { id: known }) });
        // The newest of its line, which may be another one by now
        const stored = known < 0 && [...story.marks].reverse().find(mark => mark.scene === scene.id && !mark.changed && mark.line === line);
        if (stored) this.ids.set(id, stored.id);
        return story;
      }
    });
    return id;
  }

  private known(id: number): number {
    return this.ids.get(id) ?? id;
  }

  private push(change: IPending): void {
    this.pending.push(change);
    this.show();
    this.sending = this.sending.then(async () => {
      try {
        const story = await change.send();
        this.pending.shift();
        this.taken(story);
      } catch (error) {
        this.pending.shift();
        this.show();
        this.failed(error);
      }
    });
  }

  private show(): void {
    this.list = this.pending.reduce((marks, change) => change.apply(marks), this.stored);
    this.byLine = new Map(this.list.map(mark => [`${mark.scene}/${mark.line}`, mark]));
  }
}
