import { IStoryPlace, IStoryScene, IStorySceneChange, IStorySpeakAgain } from '../data/models/story.model';
import { StoryMarks } from './story-marks';
import { IHeardLine, ILinePlace } from './story-places';

/**
 * What the parts of a story's page ask of it (StoryComponent): its lines, wherever they are shown,
 * the player and the builder.
 */
export abstract class StoryHost {
  abstract readonly marks: StoryMarks;
  /** A change of the story is on its way. */
  abstract busy: boolean;
  /** The builder is beside the story, and not a sheet over it. */
  abstract wide: boolean;
  abstract builderOpen: boolean;
  /** Parts that turned out to have no place to cut a line out. */
  abstract readonly uncut: ReadonlySet<string>;

  /** The line the user hears, or stopped at; null if they don't listen to this story. */
  abstract get heard(): IHeardLine | null;
  /** That line as the place a message to the builder is about, the same object as long as it is the same. */
  abstract get place(): IStoryPlace | null;

  /** Mark the line somebody means who says so now; the mark's id, null if nothing is heard. */
  abstract markHeard(): number | null;
  /** Mark a line, or take its mark away. */
  abstract toggleMark(scene: IStoryScene, line: number): void;
  /** Have the builder go through the marks. */
  abstract giveMarks(): Promise<void>;
  abstract speakAgain(scene: IStoryScene, again: IStorySpeakAgain): void;
  abstract changeScene(scene: IStoryScene, change: IStorySceneChange): Promise<void>;
  /** Give a line other words. */
  abstract editLine(scene: IStoryScene, line: number): Promise<void>;
  /** Ask the builder about a line. */
  abstract askAbout(scene: IStoryScene, line: number): void;
  /** Ask the builder about a scene: a key under story.builder. */
  abstract ask(scene: IStoryScene, key: string): void;
  abstract showBuilder(open: boolean): void;
  /** The user writes to the builder: it is quiet meanwhile. */
  abstract writes(): void;
  /** Show a place, or play from there. */
  abstract goTo(place: ILinePlace, play: boolean): void;
}
