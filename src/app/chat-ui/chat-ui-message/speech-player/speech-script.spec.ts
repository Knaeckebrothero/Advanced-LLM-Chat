import { ISpeechScript } from '../../../data/models/speech.model';
import { lineAt, shownLines } from './speech-script';

/** The script below the player of a message that is read aloud (docs/read_aloud.md). */
describe('speech script', () => {
  const script = (lines: ISpeechScript['lines']): ISpeechScript => ({ mode: 'roleplay', lines, voices: {} });

  it('gives every speaker a color and takes the audio tags out of the text', () => {
    const lines = shownLines(script([
      { speaker: 'Narrator', text: 'The lamp turns.' },
      { speaker: 'Mara', text: '[whispers] I heard it. [sighs] Again.', start: 1 },
      { speaker: 'Tomas', text: 'No.' },
      { speaker: 'Mara', text: 'Yes.' }, { speaker: 'Mara', text: 'Now.' }
    ]));
    expect(lines.map(line => line.color)).toEqual([0, 1, 2, 1, 1]);
    expect(lines.map(line => line.named)).toEqual([false, true, true, true, false]);
    expect(lines[1].parts).toEqual([
      { text: 'whispers', tag: true }, { text: 'I heard it.', tag: false },
      { text: 'sighs', tag: true }, { text: 'Again.', tag: false }
    ]);
    expect(lines[0].start).toBeNull();
  });

  it('finds the line that is read, with lines that were read together as one', () => {
    const at = (starts: (number | null)[], time: number) =>
      lineAt(shownLines(script(starts.map(start => ({ speaker: 'Mara', text: 'x', start })))), time);
    expect(at([0, 2, null, 5], 0)).toBe(0);
    expect(at([0, 2, null, 5], 1.96)).toBe(1);
    expect(at([0, 2, null, 5], 4)).toBe(1);
    expect(at([0, 2, null, 5], 60)).toBe(3);
    // One text, or no starts at all: nothing to follow
    expect(at([0], 3)).toBe(-1);
    expect(at([null, null], 3)).toBe(-1);
  });
});
