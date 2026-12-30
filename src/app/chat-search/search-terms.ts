/**
 * The words of a search, as the server reads them (split_query() and snippet() in
 * backend/services/chat_search.py): this browser searches the chats' names, and the messages where
 * the server can't, and marks the words in what is found.
 */

const MAX_TERMS = 10;
/** A single letter is in nearly every message: from here on messages are searched. */
export const MIN_CHARS = 2;
const SNIPPET_CHARS = 180;
const SNIPPET_LEAD = 50;

/** What a text must contain, all of it: the words, and text in quotes as it is. */
export function splitQuery(query: string): string[] {
  const terms: string[] = [];
  for (const [, quoted, word] of query.matchAll(/"([^"]+)"|(\S+)/g)) {
    const term = quoted?.trim().replace(/\s+/g, ' ') || (word ?? '').replace(/^"+|"+$/g, '');
    if (term && !terms.some(known => known.toLowerCase() === term.toLowerCase())) terms.push(term);
  }
  return terms.slice(0, MAX_TERMS);
}

/** Finds any of the terms, regardless of case; the longest first, where one begins with another. */
function anyOf(terms: string[]): RegExp {
  const sorted = [...terms].sort((a, b) => b.length - a.length);
  return new RegExp(sorted.map(term => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'), 'gi');
}

/** Whether a text contains every term, regardless of case. */
export function containsAll(text: string, terms: string[]): boolean {
  const lower = text.toLowerCase();
  return terms.length > 0 && terms.every(term => lower.includes(term.toLowerCase()));
}

/** One of the terms in a text: where it stands, and which it is. */
interface Found {
  at: number;
  term: string;
}

/** Where the passage with the most of the terms begins (the first such passage): what a snippet shows. */
function bestOf<T extends Found>(found: T[], terms: string[]): T | undefined {
  let best: T | undefined;
  let most = 0;
  for (const match of found) {
    const end = match.at + SNIPPET_CHARS - SNIPPET_LEAD;
    const here = new Set(found.filter(other => other.at >= match.at && other.at < end).map(other => other.term)).size;
    if (here > most) [best, most] = [match, here];
    if (most === terms.length) break;
  }
  return best;
}

/** The part of a text, on one line, that has the most of the terms. */
export function snippetOf(text: string, terms: string[]): string {
  const line = text.replace(/\s+/g, ' ').trim();
  const found = [...line.matchAll(anyOf(terms))].map(match => ({ at: match.index, term: match[0].toLowerCase() }));
  const best = bestOf(found, terms)?.at ?? 0;
  let start = Math.max(0, best - SNIPPET_LEAD);  // The match is in the first line or two
  if (start) {
    // Begin with a whole word, if one begins before the match
    const space = line.indexOf(' ', start);
    if (space >= 0 && space < best) start = space + 1;
  }
  const end = start + SNIPPET_CHARS;
  return (start ? '…' : '') + (end < line.length ? line.slice(start, end).trimEnd() + '…' : line.slice(start));
}

/** A piece of a text, and whether it is one of the terms. */
export interface TextPart {
  text: string;
  match: boolean;
}

/** A text cut into the terms, which are shown marked, and what is between them. */
export function markedParts(text: string, terms: string[]): TextPart[] {
  if (!terms.length) return [{ text, match: false }];
  const parts: TextPart[] = [];
  let end = 0;
  for (const match of text.matchAll(anyOf(terms))) {
    if (match.index > end) parts.push({ text: text.slice(end, match.index), match: false });
    end = match.index + match[0].length;
    parts.push({ text: match[0], match: true });
  }
  if (end < text.length) parts.push({ text: text.slice(end), match: false });
  return parts;
}

/** A snippet without the Markdown signs that only get in the way on one line. */
export function plainSnippet(snippet: string): string {
  return snippet.replace(/[*`]+/g, '').replace(/(^|\s)#{1,6}\s/g, '$1');
}

/**
 * Where the terms stand in the text of elements, in order, and the one where the passage begins
 * that a snippet shows. A term split over two elements (half of it bold) isn't found.
 */
export function rangesOf(elements: Element[], terms: string[]): { all: Range[]; best?: Range } {
  const found: (Found & { range: Range })[] = [];
  if (!terms.length) return { all: [] };
  let before = 0;  // The length of the text so far
  for (const element of elements) {
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const text = node.nodeValue ?? '';
      for (const match of text.matchAll(anyOf(terms))) {
        const range = document.createRange();
        range.setStart(node, match.index);
        range.setEnd(node, match.index + match[0].length);
        found.push({ range, at: before + match.index, term: match[0].toLowerCase() });
      }
      before += text.length;
    }
  }
  return { all: found.map(match => match.range), best: bestOf(found, terms)?.range };
}
