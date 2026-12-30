import { containsAll, markedParts, plainSnippet, rangesOf, snippetOf, splitQuery } from './search-terms';

describe('search terms', () => {
  it('splits a query into words and quoted text, each once', () => {
    expect(splitQuery('  eat in Lisbon IN ')).toEqual(['eat', 'in', 'Lisbon']);
    expect(splitQuery('"in  lisbon" food')).toEqual(['in lisbon', 'food']);
    expect(splitQuery('"in lis')).toEqual(['in', 'lis']);
    expect(splitQuery('" ""')).toEqual([]);
  });

  it('finds texts with every term, regardless of case', () => {
    expect(containsAll('Frühstück in LISBON', ['lisbon', 'FRÜH'])).toBeTrue();
    expect(containsAll('in Lisbon', ['lisbon', 'food'])).toBeFalse();
    expect(containsAll('anything', [])).toBeFalse();
  });

  it('marks the terms as they are, also signs with a meaning in regular expressions', () => {
    expect(markedParts('100% (sure) 100%', ['100%', '(sure)'])).toEqual([
      { text: '100%', match: true }, { text: ' ', match: false }, { text: '(sure)', match: true },
      { text: ' ', match: false }, { text: '100%', match: true }
    ]);
    expect(markedParts('no terms', [])).toEqual([{ text: 'no terms', match: false }]);
  });

  it('cuts a snippet around the passage with the most terms', () => {
    const filler = 'word '.repeat(100);
    const snippet = snippetOf(`red ${filler}\n\nthe red fox ${filler}`, ['red', 'fox']);
    expect(snippet).toContain('the red fox');
    expect(snippet.startsWith('…')).toBeTrue();
    expect(snippet.indexOf('red fox')).toBeLessThan(60);
    expect(snippetOf('short\n text', ['text'])).toBe('short text');
  });

  it('leaves Markdown signs out of a snippet', () => {
    expect(plainSnippet('## A *walnut* bread, `now` #1')).toBe('A walnut bread, now #1');
  });

  it('finds the terms in an element, and where their best passage begins', () => {
    const element = document.createElement('div');
    element.innerHTML = `<p>very ${'word '.repeat(60)}</p><p>the <b>walnut</b> cake, very good</p>`;
    const { all, best } = rangesOf([element], ['very', 'walnut', 'cake']);
    expect(all.map(String)).toEqual(['very', 'walnut', 'cake', 'very']);
    expect(best).toBe(all[1]);
    expect(rangesOf([element], ['nowhere'])).toEqual({ all: [], best: undefined });
  });
});
