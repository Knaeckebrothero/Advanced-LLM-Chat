import { rangesOf } from '../chat-search/search-terms';

/**
 * Showing a message a search found (docs/chat_search.md), in the chat and in the side chat panel:
 * the passage the search showed stands a third down the view, and the searched words are marked.
 */

/** A message is laid out piece by piece (Markdown, images): so long it is put in its place again (ms). */
export const FOUND_SETTLES = 1500;
/** How long the message stands out, and how long the words in it stay marked (ms). */
export const FOUND_FLASH = 1600;
export const FOUND_MARKS = 12000;

const HIGHLIGHT = 'chat-search';

/** The browser's registry of marked text (CSS Custom Highlight API); undefined where it has none. */
function highlights(): Map<string, unknown> | undefined {
  const css = globalThis.CSS as unknown as { highlights?: Map<string, unknown> } | undefined;
  return typeof Highlight === 'undefined' ? undefined : css?.highlights;
}

export function clearFoundMarks(): void {
  highlights()?.delete(HIGHLIGHT);
}

/**
 * Put a message at its place in the view, its words marked.
 * @param unfold - called when the words are in the folded part of a long message of the user
 */
export function showFound(scroller: HTMLElement, message: HTMLElement, terms: string[], unfold: () => void): void {
  // Only its text, not the agent's steps
  const { all, best } = rangesOf(Array.from(message.querySelectorAll('.message-text, .response-text')), terms);
  if (all.length) highlights()?.set(HIGHLIGHT, new Highlight(...all));

  let box = (message.querySelector('.message-row') ?? message).getBoundingClientRect();
  if (best) {
    box = best.getBoundingClientRect();
    // The last lines of a folded text fade out
    const fold = message.querySelector('.text-fold.is-folded .text-fold-clip')?.getBoundingClientRect();
    if (fold && box.bottom > fold.bottom - fold.height * 0.3) unfold();
  }
  scroller.scrollTop += box.top - scroller.getBoundingClientRect().top - scroller.clientHeight / 3;
}
