import { IStory, IStoryMark, IStoryMarkLine, IStoryScene } from '../data/models/story.model';
import { StoryMarks } from './story-marks';

/** Marks show at once and reach the server one after the other (docs/stories.md, "Marks and places"). */
describe('StoryMarks', () => {
  let marks: StoryMarks;
  let stored: IStoryMark[];
  let asked: string[];
  let failed: jasmine.Spy;
  let refuse: boolean;
  const scene = { id: 5, lines: ['a', 'b', 'c'].map(text => ({ speaker: 'Ann', text })) } as unknown as IStoryScene;
  const shown = () => marks.list.map(mark => `${mark.line}${mark.reason ? ' ' + mark.reason : ''}`);

  beforeEach(() => {
    stored = [];
    asked = [];
    refuse = false;
    let id = 100;
    const answer = async (): Promise<IStory> => {
      if (refuse) throw new Error('no');
      return { conversationId: 'c1', marks: [...stored] } as unknown as IStory;
    };
    failed = jasmine.createSpy('failed');
    marks = new StoryMarks({
      markStoryLine: async (_: string, mark: IStoryMarkLine) => {
        asked.push(`${mark.id ?? 'new'} ${mark.line} ${mark.text} ${mark.reason}`);
        if (!refuse) {
          const one = { id: mark.id ?? ++id, scene: mark.scene, line: mark.line, reason: mark.reason };
          stored = [...stored.filter(other => other.id !== one.id && other.line !== one.line), one];
        }
        return answer();
      },
      removeStoryMark: async (_: string, gone: number) => {
        asked.push(`remove ${gone}`);
        stored = stored.filter(mark => mark.id !== gone);
        return answer();
      }
    }, story => marks.take(story.marks), failed);
  });

  it('shows a mark at once, and finds it when the server has given it another id', async () => {
    const id = marks.add('c1', scene, 1);
    expect(shown()).toEqual(['1']);
    marks.change('c1', id, scene, 0, 'loud');
    expect(shown()).toEqual(['0 loud']);
    await marks.settled;
    expect(asked).toEqual(['new 1 Ann: b null', '101 0 Ann: a loud']);
    expect(marks.get(id)).toEqual({ id: 101, scene: 5, line: 0, reason: 'loud' });
    marks.remove('c1', id);
    expect(shown()).toEqual([]);
    await marks.settled;
    expect(asked[2]).toBe('remove 101');
    expect(stored).toEqual([]);
  });

  it('keeps what is on its way when an answer of the server comes in between', async () => {
    marks.add('c1', scene, 0);
    marks.add('c1', scene, 2);
    marks.take([]);
    expect(shown()).toEqual(['0', '2']);
    await marks.settled;
    expect(shown()).toEqual(['0', '2']);
  });

  it('keeps one mark per line, and marks a repaired one anew', async () => {
    marks.take([{ id: 1, scene: 5, line: 0, reason: 'tone' }, { id: 2, scene: 5, line: 1, changed: 'take' }]);
    expect(marks.open.length).toBe(1);
    expect(marks.add('c1', scene, 0)).toBe(1);
    expect(asked).toEqual([]);
    expect(marks.add('c1', scene, 1)).toBeLessThan(0);
    expect(marks.open.length).toBe(2);
    await marks.settled;
  });

  it('takes a mark away again that the server refused', async () => {
    refuse = true;
    marks.add('c1', scene, 1);
    await marks.settled;
    expect(shown()).toEqual([]);
    expect(failed).toHaveBeenCalledTimes(1);
  });
});
