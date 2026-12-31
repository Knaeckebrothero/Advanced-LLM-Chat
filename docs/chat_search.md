# Chat search

**Search chats** in the sidebar, under **New Chat** (Ctrl+K, ⌘K on a Mac), finds the user's chats by their names and by what was written in them, and opens a found message at its place in the chat. Built on 2026-12-30.

It is the user's own search. The agents' search over past chats (`docs/past_chats.md`) is another one: it takes regular expressions and sees the chats of one memory.

## What it finds

- **All words, in one message:** a message is found when it contains every word of the query, in any order, regardless of case and also inside longer words. Text in quotes is looked for as it is. At least one word must have two characters; ten words and 200 characters at most.
- **Names:** a chat whose name contains every word is found by its name too. The browser has all names, so these results are there at once, before the server answers.
- **Which chats:** those of the sidebar and their side chats, which open in their panel. The chats with the builders of stories are left out. System messages are searched too; attachments' names and the steps of an answer are not.
- **Versions that aren't shown** (`docs/answer_versions.md`) are searched too, and the messages that follow them. Such a match says "In version 1, not shown now", and opening it switches to that version. Each message is listed once: the version shown if it matches, else its newest one that does. The server says which version a match is in or behind (`version`), and which version of the message itself to show (`position`). A browser that searches on its own has only what is shown.
- **Order:** chats found by name first, then the chat with the newest match. 30 chats at most, three matches of each; **Show N more matches** gets the rest of a chat (up to 200). Without a query the dialog lists the chats used last.

## How it works

- **Server:** `GET /api/conversations/search?q=&conversation=` (`backend/services/chat_search.py`). `ILIKE` on `message_search_text(content)`, which the trigram index `idx_messages_search_trgm` covers; no new table or column. A search is stopped after 5 seconds and answers 503. The snippet is cut around the passage with the most words, with the match near its start, so a phone shows it as well.
- **Browser:** `src/app/chat-search/`. `ChatSearchService` opens the dialog, searches and opens what was found; `search-terms.ts` splits the query and cuts snippets by the same rules as the server. **Change both together.**
- **Guests and offline:** a guest's chats are only in their browser, so it searches there and the server refuses guests (403). When the server can't be reached, the browser searches what it has and the dialog says so.
- **An iPhone's keyboard** opens only within the tap, so the dialog is part of the main bundle and its input gets the focus right away. Loading it later would lose that.

## Opening a message

- A match that isn't shown is shown first (`POST /api/message/alternatives/show`); while an answer is written in that chat the versions can't be switched, and a note says so.
- `ChatStateService.openMessage()` opens the chat and `ConversationRepository.loadThrough()` loads its messages back to the found one, 50 at a time: the browser must never have a gap between messages, since scrolling up asks for the page before the oldest one it has. A message that is gone gives a note.
- `ChatUiComponent.showMessage()` (for side chats, `SideChatPanelComponent`) puts the passage the snippet showed a third down the view (`found-message.ts`), unfolds a long message and marks the words for 12 seconds with the CSS Custom Highlight API, which leaves the message's HTML alone. A browser without it shows the message without marks. A word that is half bold isn't marked.
- A thread that is being laid out keeps changing its height, so the view is put there again for 1.5 seconds, unless the reader moves it. Meanwhile scrolling near the top loads no older messages: the thread passes its top on the way, and the page loaded then pushed the found message out of view.

## Tests

- `python backend/services/tests/chat_search_test.py`: the words, quotes and signs like `%`, the order and limits, one chat's matches, side chats, story builders, guests, the timeout, versions that aren't shown, that the index is used, only the owner; through the real app and a real Postgres, in a `<POSTGRES_DB>_search_test` database it creates itself.
- `src/app/chat-search/search-terms.spec.ts`, and `loadThrough()` in `conversation.repository.sync.spec.ts`.
- In a browser (2026-12-30, invented chats): the dialog with mouse and keyboard, a failed and an offline search, a guest; opening a message far back in a chat of 240, in the open chat, from another page, in a folded message and in a side chat; wide and phone, light and dark. **Not tried: a real iPhone.**

## Later

- Filters (agent, period, only my own messages), if the plain search proves too coarse.
- The same jump from an agent's `chat_read` step (`docs/past_chats.md`, "Later").
