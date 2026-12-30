# Showing differences, and the prompt of one answer: Reference report (Q6)

- **Question:** Q6. How are changes between two versions of prose and Markdown (paragraphs written as single long lines, a memory of up to 200 one-line facts, a prompt of a few thousand characters) computed and shown so that a person reads them easily, on desktop and phone, in an Angular 19 app with a strict Content-Security-Policy? And how do existing products lay out "what this answer was told", the prompt of one LLM answer in its parts?
- **Lens:** Reference
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 38e8355 (develop). Other work was going on in the same checkout, so the code was read or checked again at that commit.
- **Searched:** `src/app/knowledge-base/`, `src/app/chat-ui/`, `src/styles/themes/`, `docker/nginx.conf`, `backend/services/{knowledge_base,memory_snapshot,memory_dream}.py`, `backend/llm/prompts.py`, `docs/agent_clinic.md`, `docs/knowledge_base.md`; the npm registry and the packages' own files (through jsDelivr and esm.sh); the source of SillyTavern, Langfuse, Letta Code, wikidiff2, delta, VS Code, CPython, git; docs of GitHub, Notion, Google Docs, MediaWiki, LangSmith, Letta, Claude Code, Cursor, W3C, MDN; web searches on the readability of diffs

## Answer

**Computing:** no good example compares prose by lines alone or by characters alone. The pattern is two steps: match whole lines first, then compare words inside the lines that belong together, and show two lines as one changed line only if they are similar enough (wikidiff2, git `--word-diff`, delta, Langfuse) [P]. Two refinements make it readable: drop coincidental matches ("chaff", diff-match-patch's semantic cleanup), and never mark parts of a word (CodeMirror, ProseMirror) [P]. **Library:** jsdiff (`diff` 10.0.1, BSD-3-Clause, own types, ES modules, no `eval`, no injected styles) is enough. The three functions needed are about 4.3 kB gzipped, against about 90 kB for `@codemirror/merge` with its editor [P]. **Showing:** one column with `<ins>` and `<del>`, marked by more than colour. Wikipedia's mobile site does this, and VS Code switches to it below 900 pixels [P]. No study of prose diffs on phones was found. **The memory:** a similarity threshold is only a fallback here. Every memory tool call is a revision of its own, so for one night the server can follow which line replaced which [V, I]. **The prompt of an answer:** the products name 6 to 8 parts with estimated tokens, a bar of shares and a raw view. SillyTavern does have a "Show Prompt Differences" button against an earlier prompt, but it compares characters over the whole flattened prompt, without cleanup [P]. The design's parts stored by hash allow something better: say which parts changed, and show a difference only inside those [I].

## Evidence

### This repository

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | The policy is `script-src 'self'` (no `eval`, no inline script) but `style-src 'self' 'unsafe-inline'`, in nginx and in the meta tag. Injected styles are allowed, `eval` is not. | [V] | `docker/nginx.conf::$csp`, `src/index.html` (meta `Content-Security-Policy`) |
| E2 | No diff library and no CodeMirror in the dependencies. The history shows one version in full, rendered as Markdown. The docs list "A diff between two versions in the history" under "Not built yet". | [V] | `package.json`, `src/app/knowledge-base/note-history.component.html`, `docs/knowledge_base.md` "Not built yet" |
| E3 | The Agents, Knowledge base, MCP and Story pages are loaded on demand. The chat page is not: `ChatUiComponent` is in the first bundle, whose budget warns at 1 MB and fails at 2 MB. | [V] | `src/app/app.module.ts::routes`, `angular.json` (budgets) |
| E4 | A memory line is `- <fact> (<date>)`, plus ` #hidden` if marked. `memory_replace` always writes today's date, so **every reworded line also has a changed date**. | [V] | `backend/services/knowledge_base.py::_memory_line`, `::memory_replace` |
| E5 | Bullet, date and `#hidden` are already stripped to compare two lines (`_line_key`). | [V] | `backend/services/knowledge_base.py::_line_key` |
| E6 | Each `memory_add`, `memory_replace` and `memory_remove` changes one line and writes one revision, under a lock on the row. `memory_replace` puts the new line at the old one's index. The nightly consolidation uses these tools with the author `dream`. | [V] | `backend/services/knowledge_base.py::_change_memory`, `::memory_replace`, `::memory_remove`; `backend/services/memory_dream.py` (`knowledge_base_tools(..., author="dream")`) |
| E7 | The limits: 200 lines, 20,000 characters, 500 per line. | [V] | `backend/services/knowledge_base.py::MEMORY_MAX_LINES`, `::MEMORY_MAX_CHARS`, `::MEMORY_LINE_CHARS` |
| E8 | A difference of two memories exists already, for the model: added and removed lines as sets, without pairs. | [V] | `backend/services/memory_snapshot.py::change_note` |
| E9 | The list of revisions comes without their text. | [V] | `backend/services/knowledge_base.py::get_revision`, `::list_revisions` |
| E10 | The system prompt is joined text. Its parts: the agent's prompt (or the built-in identity), format, tool rules, files, knowledge graph, knowledge base, past chats, hidden content, then skills, MCP servers, memory (with today's date) and the conversation's instructions. | [V] | `backend/llm/prompts.py::build_system_prompt`, `::with_skills`, `::with_mcp_servers`, `::with_memory`, `::with_instructions` |
| E11 | The app shows the system prompt as plain text ("the model gets it as it is, with its marks and tags"), folded, with estimated tokens. The token indicator splits the input into system, tools and history. | [V] | `src/app/chat-ui/system-prompt/system-prompt.component.html`, `backend/api/messages.py::context_size` |
| E12 | Green and red pairs of text and tint exist in both themes, noted there as at least 5.6:1 (light) and 6.3:1 (dark): `--theme-tier-local(-bg)` and `--theme-tier-untrusted(-bg)`. | [V] | `src/styles/themes/_theme-config.scss` |

### Libraries

Version, date and licence are from the npm registry (`https://registry.npmjs.org/<package>`), read on 2026-12-30. Sizes are measured on the files the CDNs serve, compressed with `gzip -9` ([Probe log](#probe-log)). Bundlephobia answered automated requests with a bot check, so its numbers are not used.

| # | Package | Version, last release | Licence | Size (raw / gzip) | Modules, types | CSP | State | Label |
|---|---|---|---|---|---|---|---|---|
| E13 | `diff` (jsdiff) | 10.0.1, 2026-12-23 | BSD-3-Clause | whole package 27.3 / 9.9 kB; only `diffArrays`, `diffWords`, `diffWordsWithSpace` 11.4 / 4.3 kB | ESM and CommonJS, `sideEffects: false`, own types since 8.0, no dependencies | no `eval`, no styles found | active | [P] |
| E14 | `diff-match-patch` | 1.0.5, 2020-05-20 | Apache-2.0 | 21.6 / 6.5 kB | CommonJS, types only as `@types/diff-match-patch` | none found | Google's repository is archived | [P] |
| E15 | `diff-match-patch-es` | 2.0.1, 2026-08-10 | Apache-2.0 | 18.2 / 6.7 kB; only `diffMain`, `diffCleanupSemantic` 7.4 / 3.0 kB | ESM, own types | none found | active | [P] |
| E16 | `@sanity/diff-match-patch` | 3.2.1, 2026-09-21 | Apache-2.0 | 20.2 / 7.4 kB | ESM, own types | none found | active | [P] |
| E17 | `@codemirror/merge` | 6.13.0, 2026-11-25 | MIT | 279 / 90 kB with the editor it needs | ESM, own types | injects styles with `style-mod` (allowed here, E1) | active, moved from GitHub to code.haverbeke.berlin | [P] |
| E18 | `diff2html` | 3.8.34, 2026-12-28 | MIT | 103.7 / 25.3 kB, and 22.4 / 3.1 kB CSS | module build, own types; depends on `diff` | returns HTML as a string, no `eval` found | active; its input is a git or unified diff | [P] |
| E19 | `ngx-diff` | 16.0.0, 2026-08-04 | MIT | not measured with its peer | Angular component; needs `diff-match-patch-ts` | none found | 16.0.0 needs Angular 22 or later. 10.0.0 (2024-12-06) is the one released for Angular 19 | [P] |
| E20 | `fast-diff` | 1.3.0, 2023-05-19 | Apache-2.0 | 9.4 / 3.5 kB | CommonJS, own types | none found | quiet; characters only | [P] |

Sources: [jsdiff README](https://cdn.jsdelivr.net/npm/diff@10.0.1/README.md), [release notes](https://cdn.jsdelivr.net/npm/diff@10.0.1/release-notes.md), [google/diff-match-patch](https://github.com/google/diff-match-patch), [codemirror/merge](https://github.com/codemirror/merge), [diff2html README](https://cdn.jsdelivr.net/npm/diff2html@3.8.34/README.md), [ngx-diff in the registry](https://registry.npmjs.org/ngx-diff).

| # | Finding | Label | Source |
|---|---|---|---|
| E21 | jsdiff 10.0.0 is about 4 times faster on most diffs that aren't trivial and fixes possible denial-of-service cases. Its options `timeout` and `maxEditLength` give up with `undefined`. | [P] | https://cdn.jsdelivr.net/npm/diff@10.0.1/release-notes.md |
| E22 | `diffWords` keeps the whitespace out of the comparison: with separate tokens for spaces, the best diff often keeps the spaces and replaces the words. Its letters include the Latin ones with diacritics, so German works without `Intl.Segmenter`, which is an option. | [P] | https://cdn.jsdelivr.net/npm/diff@10.0.1/libesm/diff/word.js |
| E23 | Angular's build warns about CommonJS dependencies and recommends ES modules. | [P] | https://angular.dev/tools/cli/build |
| E24 | Python's `difflib` treats items that make up more than 1 % of a sequence of 200 or more as junk, which its docs say "can also cause pathological cases". `autojunk=False` turns it off. This app does that where it uses `difflib` for hidden lines. | [P] [V] | https://github.com/python/cpython/blob/main/Doc/library/difflib.rst, `backend/services/hidden_content.py::restore_hidden` |

### Algorithms

| # | Finding | Label | Source |
|---|---|---|---|
| E25 | Two different texts share "small coincidental equalities called 'chaff'". It is worst with characters, better with words, and even lines can match by chance. | [P] | https://neil.fraser.name/writing/diff/ |
| E26 | diff-match-patch compares characters. Its wiki describes a line mode and a word mode, and calls `diff_cleanupSemantic` "probably a good idea" after the line mode. | [P] | https://github.com/google/diff-match-patch/wiki/Line-or-Word-Diffs |
| E27 | Two editors avoid marks inside words. CodeMirror's `presentableDiff` drops short unchanged ranges and aligns changes to word boundaries. ProseMirror's `simplifyChanges` assumes that insertions and deletions within one word are confusing and widens them to the word. | [P] | https://cdn.jsdelivr.net/npm/@codemirror/merge@6.13.0/dist/index.d.ts, https://cdn.jsdelivr.net/npm/prosemirror-changeset@2.5.1/README.md |
| E28 | git's `--word-diff` takes the line diff and compares words within each hunk. | [P] | https://github.com/git/git/blob/master/Documentation/diff-options.adoc |
| E29 | Wikipedia's wikidiff2 compares lines, then words in changed lines, and detects moved lines and split paragraphs. Its inline output uses `<ins>` and `<del>`. | [P] | https://github.com/wikimedia/mediawiki-php-wikidiff2 (README, `src/lib/InlineFormatter.cpp`) |
| E30 | wikEd diff goes from paragraphs over sentences and words to characters, shows one column, marks moved blocks at both places, and rejects matches shorter than three words that aren't unique. Its last version is from 2014. | [P] | https://en.wikipedia.org/wiki/User:Cacycle/diff, https://en.wikipedia.org/wiki/User:Cacycle/diff.js |

**When are a removed and an added line one changed line?** The defaults differ widely, because each measures something else:

| # | Tool | Default | What it measures | Label | Source |
|---|---|---|---|---|---|
| E31 | `difflib.Differ` / `ndiff` | above 0.74999 | matching characters, twice their number divided by both lengths; looks up to 10 lines away | [P] | https://github.com/python/cpython/blob/main/Lib/difflib.py (`Differ._fancy_replace`) |
| E32 | `difflib.get_close_matches` | 0.6 | the same ratio | [P] | same file |
| E33 | wikidiff2 | 0.2 to show as a change, 0.4 as a moved line; no search for moves above 100 added and deleted lines | unchanged characters (by words) divided by all characters | [P] | https://github.com/wikimedia/mediawiki-php-wikidiff2 (README, `src/lib/WordDiffStats.cpp`) |
| E34 | delta | distance up to 0.6 | edit distance over words | [P] | https://github.com/dandavison/delta/blob/main/src/cli.rs (`max_line_distance`) |
| E35 | diff2html | distance below 0.25 | edit distance, to match words within lines | [P] | https://github.com/rtfpessoa/diff2html (`src/render-utils.ts`, README) |
| E36 | git, renamed files | 50 % | whole files, not lines | [P] | https://github.com/git/git/blob/master/Documentation/diff-options.adoc |
| E37 | VS Code, moved code | above 0.90 | blocks of at least 3 lines; off by default | [P] | https://github.com/microsoft/vscode (`computeMovedLines.ts`, `diffEditor.ts`) |

### How products show it, and what is known about reading it

| # | Finding | Label | Source |
|---|---|---|---|
| E38 | GitHub has a source view and a rendered "rich diff" for prose files. Changes that can't be seen in the rendered text, such as a link's address, are told in a tooltip. Comments work only in the source view. | [P] | https://docs.github.com/en/repositories/working-with-files/using-files/working-with-non-code-files |
| E39 | Notion's version history marks what was added, removed or changed in a picked version and shows who did it, before restoring. | [P] | https://www.notion.com/help/duplicate-delete-and-restore-content |
| E40 | Wikipedia's visual diff marks additions, removals, new links and formatting in the rendered page, recognizes swapped paragraphs, and describes other changes in notes at the side. | [P] | https://www.mediawiki.org/wiki/VisualEditor/Diffs |
| E41 | Wikimedia's mobile site shows changes in one column. It "saves vertical space", as unchanged text isn't repeated. The page also says it can confuse when many parts of a paragraph changed. | [P] | https://www.mediawiki.org/wiki/Moderator_Tools/Content_moderation_on_mobile_web/Diff |
| E42 | VS Code shows two columns, but one column when the editor is narrower than 900 pixels. Collapsing unchanged regions (off by default) keeps 3 lines of context. | [P] | https://github.com/microsoft/vscode/blob/main/src/vs/editor/common/config/diffEditor.ts |
| E43 | Wikimedia's review of its diffs: colour should not be the only indicator, the `+` and `–` signs of the two-column view were unintuitive to some, and red and green can be read as bad and good. It added a legend and tooltips and uses blue and yellow. | [P] | https://meta.wikimedia.org/wiki/Community_Wishlist_Survey_2022/Better_diff_handling_of_paragraph_splits |
| E44 | In its unmoderated tests a paragraph break was the least clear: 2.75 of 5 in the visual diff, against 4.5 for added and removed content. The page gives no number of participants. | [P] | same page |
| E45 | An eye-tracking study with 12 participants, on code: less visual strain with one column, but no statistically significant difference on the variables examined. Read as abstract. | [P] | https://doi.org/10.1109/ACCESS.2023.3336859 |
| E46 | A study found that animating the text between two revisions let people follow changes more effectively than flipping pages. Read as abstract. | [P] | https://doi.org/10.1145/1753326.1753427 |
| E47 | Ink & Switch, from their own experiments: prose diffs are "often very noisy", replaced text above all with strikethrough. Their favourites were deleted text behind a glyph and a small bar of where changes are. Words or sentences are a better count for prose than characters. | [P] | https://www.inkandswitch.com/patchwork/notebook/2024-version-control/04/ |

### Accessibility

| # | Finding | Label | Source |
|---|---|---|---|
| E48 | WCAG 1.4.1: colour may not be the only visual means of conveying information. | [P] | https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html |
| E49 | `<ins>` and `<del>` have the ARIA roles `insertion` and `deletion`, made for differences between two versions. | [P] | https://github.com/w3c/aria (`index.html`, roles `insertion`, `deletion`) |
| E50 | Tests from April 2025, default settings: NVDA, JAWS, Orca and TalkBack announce both elements. Narrator only pauses. VoiceOver on iPadOS announces them when moving through the text, not when reading everything. A VoiceOver bug on macOS that skipped the text before them is fixed in macOS 26. | [P] | https://adrianroselli.com/2025/04/tweaking-text-level-styles-reprised.html |
| E51 | The old advice to add "deletion start" as hidden CSS text is withdrawn, by its author ("do not use CSS generated content") and by MDN (removed on 2026-10-17). | [P] | same page, https://github.com/mdn/content/pull/46185 |
| E52 | The same author warns that an underline looks like a link and suggests another line style, such as wavy, for `<ins>`. | [P] | same page |
| E53 | VS Code has a separate Accessible Diff Viewer: a list of unchanged, inserted and deleted lines to step through, with commands for the next and the previous difference. | [P] | https://code.visualstudio.com/docs/configure/accessibility/accessibility |

### "What this answer was told"

| # | Product | Parts and numbers | Raw view | Comparing | Label | Source |
|---|---|---|---|---|---|---|
| E54 | **SillyTavern**, Prompt Itemization, an icon on the reply | API, model, preset, tokenizer. System info, prompt (description, personality, scenario, examples, user persona), world info, chat history with the number of messages, extensions (summary, author's note, vector storage), bias. Tokens per part, a stacked bar of shares, total and maximum. Says "All numbers are estimates" | yes, and copy | yes, see E55 | [P] | https://docs.sillytavern.app/usage/prompts/, https://github.com/SillyTavern/SillyTavern (`public/scripts/itemized-prompts.js`, `public/scripts/templates/itemizationChat.html`) |
| E55 | **SillyTavern**, "Show Prompt Differences" | Shown when an earlier prompt is stored. Flattens both prompts to text and runs `diff_main` with a limit of 2 seconds and `diff_prettyHtml`, without `diff_cleanupSemantic`. It doesn't know the parts. The raw view opens a dialog of its own on phones, the difference does not | | | [P] | `itemized-prompts.js::promptItemize`, `::findItemizedPromptSet` |
| E56 | **Claude Code**, `/context` | A coloured grid and a breakdown by category, with suggestions (heavy tools, memory bloat). The items per category are folded in fullscreen mode, `/context all` shows them | not found | not found | [P] | https://code.claude.com/docs/en/commands.md, https://code.claude.com/docs/en/context-window.md |
| E57 | **Cursor**, a ring at the input that opens a breakdown | System prompt, tools, rules, skills, MCP, subagents, summarized conversation, conversation. Pointing at a segment or a row highlights the category. (The page now calls the product "Grok Build") | not found | not found | [P] | https://cursor.com/docs/agent/prompting.md |
| E58 | **Letta Code**, context usage | System, core memory, tools, messages, summary, other, each with tokens and percent, "Estimated usage by category", and a bar | not found | not found | [P] | https://github.com/letta-ai/letta-code/blob/main/src/cli/helpers/context-chart.ts |
| E59 | **Langfuse**, a recorded call | A formatted view of the messages and a JSON view. The system prompt can be folded; tools are grouped into called and not called | JSON | Versions of a prompt: two columns, lines and then words, with `diff` | [P] | https://github.com/langfuse/langfuse (`IOPreview.tsx`, `IOPreviewPretty.tsx`, `DiffViewer.tsx`), https://langfuse.com/docs/prompt-management/features/prompt-version-control |
| E60 | **LangSmith**, a trace | Trajectory, Turns and Details views, with tokens, cost and model per call | in Details | A prompt's commit with its previous version, by a "Diff" switch | [P] | https://docs.langchain.com/langsmith/view-traces.md, https://docs.langchain.com/langsmith/manage-prompts.md |

## Probe log

All texts were made up. Nothing was installed or written: the packages' files were streamed into Node 22.23.4 (`node --permission -`, without access to the disk) or into `gzip -9 | wc -c`. Python was 3.14.10. Nothing to tear down.

**1. A paragraph on one line.** Two versions of a prompt with three sentences, two words changed in the second one (diff-match-patch got only that sentence).

| Method | Result |
|---|---|
| jsdiff `diffLines` | 2 parts, 0 unchanged characters: the whole paragraph removed and added |
| jsdiff `diffWords` | `… and [-mention-]{+name+} the source of [-every-]{+each+} claim. …` |
| diff-match-patch `diff_main`, also after `diff_cleanupSemantic` | `… and {+na+}me[-ntion-] the source of e[-very-]{+ach+} claim.` |

**2. A sentence written anew.**

| Method | Result |
|---|---|
| `diff_main` | 56 fragments, unreadable |
| `diff_main` and `diff_cleanupSemantic` | 3 parts: the old sentence, the new one, the full stop |
| jsdiff `diffWords`, which has no such cleanup | keeps "the source of" and "claim" between the changes |
| jsdiff `diffSentences` | the old sentence and the new one |

**3. A word diff over a whole memory**, without matching lines first. One line had moved up and another was replaced by an unrelated fact. The result mixed facts: `[-learning Spanish-]{+building a bird house+} with [-an app-]{+a friend+}`, and parts of dates were kept (`2026-01-[-05-]{+02+}`).

**4. Similarity of 11 pairs of facts** (`SequenceMatcher(autojunk=False)`), 6 reworded and 5 unrelated:

| Compared | Threshold | Reworded pairs found | Unrelated pairs taken for one |
|---|---|---|---|
| the fact only, characters | 0.75 | 4 of 6 | 0 of 5 (highest 0.71) |
| the fact only, words | 0.6 | 4 of 6 | 0 of 5 (highest 0.55) |
| with bullet and date, words | 0.6 | 4 of 6 | **3 of 5** |

The two that were missed had their words in another order or mostly new words ("Has a dog named Bruno" → "Bruno, the dog, is seven years old", 0.14 by words). Eleven pairs show the effect of the date, not the right threshold.

**5. Time** in Node on the development machine, average of 5: 200 lines with a third replaced, `diffLines` 0.6 ms; the same 16,800 characters with `diffWords` in one go, 81 ms; a prompt of 11,600 characters with a third of its words changed, 17 ms. A phone is slower; not measured.

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| SillyTavern can show the difference to the previous prompt (the brief) | Yes, to the nearest earlier stored prompt, by characters | [P] | E55 |
| "SillyTavern has a Prompt Itemization icon on every reply" (`docs/agent_clinic.md`, What others do) | Mostly: the icon opens something only for replies whose prompt is still stored in that browser | [P] | `itemized-prompts.js::initItemizedPrompts`, `::promptStorage` |
| "Letta shows an agent's context window and memory beside the chat, and keeps the memory in git with diffs", linked to the ADE overview (same section) | Partly outdated: the page now says that the ADE is deprecated and kept for reference. The web app's Memory view shows commits and diffs | [P] | https://docs.letta.com/guides/ade/overview, https://docs.letta.com/configuration/memory/index.md |
| The policy is `script-src 'self'` (the brief) | Yes; styles may be inline | [V] | E1 |
| The history has no diff, and the docs list it as not built (the brief) | Yes | [V] | E2 |

## Fit to our constraints

- **Policy:** all candidates run under it. The difference comes as data, so Angular templates can put it into `<ins>`, `<del>` and `<span>` with normal escaping, without `innerHTML` [I].
- **Bundle:** jsdiff adds about 4.3 kB gzipped to pages that are loaded on demand. The chat page is in the first bundle, so **What it was told** needs its dialog loaded with a dynamic `import()` to keep the library out of it [V, I].
- **Strict TypeScript:** jsdiff has its own types at the top level of `package.json`, which `moduleResolution: "node"` finds. Not compiled here [I].
- **`ngx-diff`** would tie a small part of the page to a version made for Angular 19 in 2024. **`diff2html`** needs a unified diff first and returns an HTML string. **CodeMirror** is an editor, for a page that doesn't edit [I].
- **Phones:** two columns of prose on a phone are a few words wide each, and the app's history already stacks its list and its text below 1100 pixels [V, I].

## Not found

- A study of how people read differences in prose, by words or by sentences, or on small screens. The studies found are on code (E45) and on animation (E46).
- How Google Docs marks changes in its version history: the help page read (https://support.google.com/docs/answer/190843) doesn't say, and the address tried for "Compare documents" gave a 404.
- How GitHub computes its rich diff.
- Bundlephobia's numbers (bot check).
- A product that compares two answers' prompts part by part.
- LangSmith's comparison of two traces: search results describe one, but the address now leads to a page without it [S].

## Recommendation

**1. Take `diff` (jsdiff), nothing larger.** Pin 10.0.1; it is a week old, and 9.0.0 (2026-04-13) is the step back if something shows up. A word diff could be written by hand, but the handling of spaces (E22) and the time limit are what makes such code go wrong, for 4 kB. Use it only behind one module of our own, so the three places share the rules.

**2. One function for all three places,** in the browser, on the plain text:

1. Compare lines (`diffArrays`).
2. Within a block of removed and added lines, pair the most similar ones first. Compare without bullet, date and `#hidden`.
3. For a pair, compare words (`diffWords`), then drop short matches between two changes, as the semantic cleanup does. If little is left unchanged, show the old line and the new one whole.
4. In a long paragraph, compare sentences first and words only inside a changed sentence.
5. A line that was removed and added unchanged elsewhere is "moved", shown once.

Start with a similarity of 0.6 by words, as a named constant, and set it on real revisions. The threshold only decides between "reworded" and "removed and added", and both are true, so a wrong guess does little harm.

**3. The memory of one night: let the server say which line became which.** A new endpoint walks through the consolidation's revisions and follows each line: added, removed, or replaced by, with its section. Two rewordings become one, and a line added and removed in the same night drops out. It also saves the browser from loading every revision. The browser only marks the words. Similarity stays the fallback, for a model that removes a line and adds its new wording in two calls, and for the user's edits of the whole text. Show the result by section as Added, Reworded, Removed, with the date outside the comparison.

**4. Show it in one column everywhere.** No side-by-side view at first: nothing found speaks for it with prose.

- On top a line such as "3 added, 2 reworded, 1 removed", in lines or words and not characters, with buttons to the next and previous change.
- Unchanged text folded to a line or two around each change, to be opened in place.
- In the history, a switch between **Changes** and **Full text**. Changes compare a version with the one before it.
- The source text, with line breaks kept, not rendered Markdown. The model gets the source, the app shows prompts that way already (E11), and tags put into Markdown break its marks.

**5. Accessibility.** `<ins>` and `<del>`, with strikethrough for removed text, an underline that doesn't look like a link for added text, a tint each, and a word or sign in front of whole lines. No hidden CSS text. The green and red pairs of E12 can serve as tints, better under names of their own. The history's preview has `aria-live="polite"` on all of its content; with a difference in it, announce only the summary line.

**6. What it was told, as a list of parts in the order they were sent.** A row per part with its name, tokens and share, folded, with a thin bar on top:

- the app's rules, the agent, skills, MCP servers, memory, this chat's instructions (E10), tools, the summary, the messages with their number.
- From SillyTavern: opened from the answer, model and settings on top, the word "estimated", copy, the raw text. From Cursor: the parts' names, and rows and bar that highlight each other. From Langfuse: tools folded into called and not called.
- **Better than any of them:** each part says "same as in the answer before" or "changed". Equal hashes answer that without a comparison, and only a changed part offers its difference. So a changed line in the app's rules can't drown in a memory that moved.
- Leave today's date (in the memory's heading) out of the hash, or every new day marks the memory as changed.

## New questions

1. `build_system_prompt()` returns joined text (E10). Where are the borders of the parts taken from, so that each can be stored under its own hash, and that together they are exactly what was sent?
2. How often does the consolidation reword a line by removing and adding it, instead of replacing it? The existing revisions can answer that, and give real pairs to set the threshold.
3. What does **What it was told** compare with by default: the answer before it in the chat, or the earlier version of the same answer?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| The link to Letta's ADE in `docs/agent_clinic.md` leads to a page that calls it deprecated. The current one is https://docs.letta.com/configuration/memory/index.md | [P] | https://docs.letta.com/guides/ade/overview |
| `--theme-error` and `--theme-success` are used in several styles but defined in no theme, so their fallback colours always apply, the same in light and dark | [V] | `src/styles/themes/_themes.scss::apply-app-theme`, `src/app/chat-ui/chat-ui-message/agent-steps/agent-steps.component.scss`, `src/app/knowledge-base/note-view.component.scss` |
| `change_note()` tells the model a reworded line as one added and one removed line. If the server learns to pair lines, this note could use it | [V, I] | `backend/services/memory_snapshot.py::change_note` |

## Confidence

**High** for the libraries, the two-step method, the thresholds of the tools, the accessibility facts and SillyTavern, Cursor, Letta Code and Langfuse: read in their source, package data or docs. **High** for the memory's revisions, read in the code. **Medium** for one column being the better choice: it rests on what products do and on one small study of code. **Low** for the threshold of 0.6: eleven made-up pairs. Sizes come from CDN builds, not from this app's own build.
