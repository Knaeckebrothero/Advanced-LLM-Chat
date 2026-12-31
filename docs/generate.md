# Generate and Regenerate with instructions

The chat's own model can write a message for either side, and write a message again as you tell it. Both are for trying things out: getting a test chat without typing it, or seeing how a conversation goes when one message says something else.

**Generate** is in manual editing (setting `editingMode`), in place of the send button while the composer is empty:

- **Tap:** the message of whoever is next. After an answer that is you, after a message of yours the agent; in an empty chat you begin. The badge on the button shows a person or a robot for who it is.
- **Hold** (or right-click, or arrow up or down): a menu with an optional **What should it say?** and the buttons **As me** and **As <agent>**. The one a tap would pick stands out, and Enter picks it. **As <agent>** after an answer asks the model to go on.
- **A message written as you goes straight into the chat, and nothing answers it.** The next tap on Generate does.

**Regenerate** writes a message again, as a new version (`docs/answer_versions.md`):

- **Tap:** anew, as before.
- **Regenerate with…** next to it, or holding Regenerate: a menu with an optional **What should change?**, the model, and a line that says what happens to the messages after it. The model sees the chat with the message it changes. The old one stays as a version, and the instruction is no message in the chat.
- **Which messages:** the newest answer; in manual editing every message, older ones and your own too, and the messages after it stay as they are. A message in the middle is written in its place.

**The mark:** under a message of yours that a model wrote stands which one, and what you told it ("Written by Kimi K3 · “asks for the price”"). Under an answer stands only what you told it, as its model is next to its name. Editing a generated message of yours makes it your own: the mark goes, and stays with the version before.

Built on 2026-12-31.

## Decisions

With the owner on 2026-12-31, after a clickable mockup (private to them: https://claude.ai/artifact/7dbZtSWgJSMoaKMY6NpxUn):

- **A generated message of yours isn't answered by itself,** so that you can look at it first.
- **Versions instead of "try again, then delete the old one".** The first idea was to send the instruction as a message and delete the old answer afterwards, out of worry about the provider's cache. The note at the end of the history costs no more cache than that: in tries with DeepSeek V4.1 Flash, Kimi K3, GLM-5.4 and Claude Sonnet 5.5, 94 to 99 % of a rewrite was read from the cache. It also leaves nothing to clean up.
- **The model sees the old message.** With only the instruction it wrote another scene; with the message it changed the one that was there.
- **The model stays in its own role.** Turning the roles around, so that the model answers as the user, wrote no better than a note that asks for the user's message (five models, German and English, a roleplay), and it would miss the cache with every message.

## The notes

What is asked for stands in a note in the user's place at the end of the history (`backend/services/generate.py`, `request_note()`). Everything before it is what an answer is sent with: the same system prompt, tools and history. A note is never stored as a message.

| Asked for | Note |
|---|---|
| An answer to your message | none; with an instruction `ANSWER_NOTE` |
| An answer after an answer | `CONTINUE_NOTE` (`conversation_history.py`), with an instruction `NEXT_ANSWER_NOTE` |
| The agent's first message in an empty chat | `OPENING_NOTE` |
| Your next message | `AS_USER_NOTE`, in an empty chat `AS_USER_FIRST_NOTE` |
| A message again, with an instruction | `REWRITE_NOTE`, for one of yours `REWRITE_USER_NOTE` |
| A message again, without one | as for a new one, from the history before it |

- **An answer shows its note** as its first step ("Asked to go on", "Got your instruction", "Asked to write it again"). A message of yours has no steps.
- **In an empty chat** the note asks for the instruction's language. Without that, Kimi K3 wrote German for an English instruction that named a German city.

## The server

`POST /api/message/stream-generate` has two more fields: `asUser` writes the user's next message, and `instruction` (at most 4000 characters, blank counts as none) says what the message should say, or with `regenerateId` what to change. A `regenerateId` may also be a message of the user; 400 for a system message.

**A message in the user's place:**
- `message_start` has `type: "text"` and `roleName: "user"`, no steps are sent, and `done` has the message's `content`: `clean_user_text()` takes it out of a code block a model put around the whole of it.
- The tools are in the request, since leaving them out would miss the cache, but the note says not to call any, and none is run (`run_agent(run_tools=False)`).
- If the model wrote nothing, or the request failed, nothing is stored. A stopped one is stored once it has text.
- A new version keeps the message's attachments.

**An answer written again with an instruction:**
- **The tools of the old answer aren't lost:** their calls and results are in the history, the new version keeps them in its tool record and their steps, so the images they made still show. The model can call tools again.
- **Its tool record has the text without the thinking,** as the thinking is about the note, which later requests don't have.
- **A failed answer without text, and one of a story's builder** are answered anew instead, with the instruction as a wish. What the builder's answer changed in the story is taken back before, so its calls no longer hold.
- **The memory note of an answer** (`message_memory_notes`) is only made for an answer to the newest message.

**Stored:** a message of the user with a `model_name` was written by that model; `model_id` and `usage` are kept as for an answer. `messages.instruction` (and in `message_alternatives`) has what was asked for. `PATCH /api/message/patch` clears all four of a user's message, since the new text is the user's.

**What agents make of it:**
- **The memory review and the nightly consolidation** mark such a message as made up by a model (`MADE_UP_TAG`): models invent a name or a height for the user, and that must not become a memory.
- **`chat_search`, `chat_read`** give its role as "user, made up by a model in their place".
- **The agent that answers in the chat doesn't know:** it sees a message of the user, as that is what is tried out. So an agent that saves to its memory while it answers can save something made up. For test chats, use an agent without the knowledge base.

Exported conversation files have `modelName`, `usage` and `instruction` at messages of the user too (`docs/conversation_file.md`).

## The browser

- **`src/app/chat-ui/generate/`:** `HoldDirective` (a tap or a hold of 450 ms, a right-click, the arrow keys; lifting the finger after a hold sends a click to whatever opened under it, which is swallowed for 350 ms), the two menus and their text field. The field has the focus at once, but not on a touch screen, where the keyboard would cover the chat.
- **`ChatStateService.generateNext(asUser, instruction)`** creates the conversation of a new chat first. It gets its title from its first message, also if that is typed after all.
- **`AnswerFollower`** also follows messages in the user's place: a text message with a `status` while it is written, which isn't stored. If nothing came of it, the chat says so in a snack bar (`generateFailed$`), as for a message in the middle that failed.
- **A message in the middle** is written in its place (`ChatUiComponent.messages$`; the newest one stands under the list, as ever), and the view holds its top edge.
- **Side chats and a story's builder** have **Regenerate with…** on their newest answer.

## Tests

- `python backend/services/tests/generate_test.py`: both sides, empty chats, instructions, messages written again (tools, attachments, older ones, both editing modes), what stays after a stop or an error, edits, the memory review and past chats, conversation files, the limits, only the owner. Through the real app, the fake OpenAI server and a real Postgres, in a `<POSTGRES_DB>_generate_test` database it creates itself.
- `story_test.py` (`test_versions`): an answer of the builder with an instruction.
- Frontend: `hold.directive.spec.ts`, `generate-menus.spec.ts`, `answer-follower.spec.ts`, `message-versions.spec.ts`.
