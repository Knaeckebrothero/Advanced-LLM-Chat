# The story's page and its agent know of each other: seams report 3 (Q3)

- **Question:** How can the story's page and its agent know of each other? (a) The agent gets with each message what the user sees and hears: the open scene, the line selected or just heard, whether it is playing. (b) The agent can open a place for the user: scroll to a scene or line, play from a line, show two takes to compare. (c) A proposal that the user accepts or declines before something expensive happens.
- **Lens:** seams
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 254312e, note `docs/story_agent.md` @ 254312e
- **Searched:** `src/app/story/`, `src/app/chat-ui/` (message, steps, elicitation card, side chat panel, composer), `listen.service.ts`, `answer-follower.ts`, `backend/api/messages.py`, `backend/api/stories.py`, `backend/api/mcp.py`, `backend/llm/tools.py`, `backend/llm/agent_loop.py`, `backend/services/` (`memory_snapshot.py`, `conversation_history.py`, `answer_runs.py`, `mcp/elicitation.py`, `story/`, `tools/story_tools.py`, `tools/hide_tools.py`), `schema.sql`, `docs/side_chats.md`, `docs/mcp.md`, `docs/files.md`, `docs/background_answers.md`. Web: MCP Apps and MCP elicitation specifications, AI SDK, OpenAI Agents SDK, LangGraph, AG-UI, Claude Code, Zed, Descript, WebKit source and bug tracker, W3C Audio Session, Anthropic's prompt caching page.

Nothing was run. [V] means read in the code, [I] means a behaviour concluded from the code.

## Answer

All three are possible with patterns the app already has, but none of them exists for the story today. **(a)** A note on the user's place can be stored with the user message when it is sent (`POST /api/message/send`), and put at the start of that message in every later request, as the memory notes are. It then never changes, so provider caches hold. Unlike the memory notes it must also be returned to the browser, which has no field for it yet. The page knows the scene and line being read; it doesn't know which scene is in view or which line the user means, because there is no selection and no line action. **(b)** A tool can already act on the browser through metadata on its step (`hiddenChat` does), and the page already has functions to open a scene and to play from a line. But steps are replayed when an answer is followed again, also on a second device, so an automatic jump would repeat there. A link in the agent's text that the user taps has none of these problems. **(c)** The elicitation cards work for a question of our own without an MCP server, except for "accept automatically", which is tied to one. But such a question blocks the answer, ends after 300 s, is lost on a restart and can't be answered in words. For costs, a stored proposal that doesn't block fits better. [V] for the code, [I] for the replay on a second device, [P] for the outside patterns.

## Evidence

### What reaches the agent today

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | A message to the builder carries only its text and attachments. Neither the send request nor the stream-generate request has a field for a context. | [V] | `src/app/story/builder-chat.ts::BuilderChat.send`, `src/app/data/objects/message.ts::Message.toApiSend`, `backend/models/message.py::ApiMessageSend`, `::StreamGenerateRequest` |
| E2 | The system prompt holds the whole chat and tells the agent to use scene numbers and titles. It says nothing about the user's place. | [V] | `backend/services/tools/story_tools.py::builder_prompt` |
| E3 | One exception: buttons on problem cards send a ready-made question with the scene's number and title as the user's text. | [V] | `src/app/story/story.component.ts::StoryComponent.ask`, `src/app/story/story-scene.component.ts::StorySceneComponent.ask` |

### (a) Where a note on the user's place can be attached

| # | Finding | Label | Source |
|---|---|---|---|
| E4 | The memory notes are the pattern: one row per user message (`message_id` is the key), the text as the model got it, put at the start of that message in every later request. A second save for the same message is ignored. | [V] | `backend/services/memory_snapshot.py::with_notes`, `::noted`, `backend/database/queries/schema.sql::message_memory_notes`, `backend/database/db.py::save_memory_note` |
| E5 | That a note stays with its message is tested. | [T] | `backend/llm/tests/test_memory_snapshot.py::test_notes_stay_with_their_message` |
| E6 | Provider caches match an exact prefix in the order tools, system, messages. A change invalidates its level and what follows. On models with preserved thinking, an edited system prompt or earlier message can also give a 400. So the place belongs in the newest user message, not in the system prompt, and must not change later. | [P] | https://platform.claude.com/docs/en/build-with-claude/prompt-caching (What invalidates the cache) |
| E7 | The message is stored by `/api/message/send` before stream-generate is called, and Regenerate builds the history before the answer again. A note stored with the message is therefore sent again unchanged. A note sent with stream-generate would belong to the answer request, not to the message. | [V] | `backend/api/messages.py::user_send_message`, `::stream_generate` |
| E8 | The memory notes are not returned to the browser. The message list gives content and attachments, and the browser's message model has no field for a context. | [V] | `backend/api/conversations.py::format_messages_for_client`, `backend/models/message.py::MessageResponse`, `src/app/data/objects/message.ts::Message.fromApiResponse` |
| E9 | A user message with attachments is stored as JSON in `messages.content`. The history reads only `content` and `attachments` from it. An edit keeps that JSON only when there are attachments, so a context put in there would be lost by an edit. The builder's messages can't be edited today. | [V] | `backend/services/conversation_history.py::ConversationHistoryBuilder._parse_content`, `backend/api/messages.py::patch_message`, `src/app/story/story-builder.component.ts::StoryBuilderComponent.canEdit` |
| E10 | The page and the agent count lines the same way: both use `parse_script()`; the page counts from 0, `story_read` shows the number plus 1. | [V] | `backend/services/story/state.py::_scene`, `backend/services/tools/story_tools.py` (`story_read`) |
| E11 | Lines have no ids, so their numbers move after an edit. Scenes have ids in the database, but the tools take scene numbers, which change when scenes are cut anew. `story_edit` finds its place by text that must occur exactly once. | [V] | `backend/services/tools/story_tools.py`, `backend/services/story/runs.py::set_cut` |

### What the page knows and doesn't

| # | Finding | Label | Source |
|---|---|---|---|
| E12 | Known in one place for the whole app: the story, the scene, the second in it, playing or paused. The place is kept in the browser and restored after a start, paused. | [V] | `src/app/services/listen.service.ts::ListenService` |
| E13 | The line being read is computed from that second, also while paused. It is unknown (-1) unless at least two lines have a start time. | [V] | `src/app/story/story.component.ts::StoryComponent.lineOf`, `src/app/chat-ui/chat-ui-message/speech-player/speech-script.ts::lineAt` |
| E14 | Start times are per line with ElevenLabs. The other providers join neighbouring lines of one voice, so the line is coarser there. | [V] | `backend/services/speech/providers.py::ElevenLabs._line_starts`, `::_PieceByPiece` |
| E15 | Open or closed, text or source, editing and the unsaved draft are private state of each scene's card. Several scenes can be open at once. The page can reach the cards but doesn't collect their state. | [V] | `src/app/story/story-scene.component.ts::StorySceneComponent`, `src/app/story/story.component.ts::StoryComponent.sceneCards` |
| E16 | Not known: which scene is in view (no scroll tracking on the scenes page) and what was heard before the current place (no history). | [V] | `src/app/story/`, `src/app/services/listen.service.ts::ListenService` |
| E17 | Selected text is used nowhere in the app: no `getSelection`, no `selectionchange`. | [V] | search over `src/app` |
| E18 | The main chat has no quote either. A side chat forks from a message, not from a passage; "Ask on the side" on selected text is listed as not built and undecided. `SelectionSource` is about the picked model and agent, not about text. | [V] | `docs/side_chats.md` (Not built), `src/app/chat-ui/model-picker/model-picker.component.ts::SelectionSource` |
| E19 | A tap on a line plays from it, when it has a start time. There is no menu or button per line. Text can be selected with the system's own selection, but a mouse selection within one line ends in a click on it and probably starts playback. | [V], last sentence [I] | `src/app/story/story-scene.component.html`, `::StorySceneComponent.play`, `src/app/story/story-listen.component.ts::StoryListenComponent.playFrom` |

### (b) How a tool can act on the page

| # | Finding | Label | Source |
|---|---|---|---|
| E20 | A tool can return `ToolText` with metadata, which goes on its `tool_result` step, and can send steps while it runs through the step sink. The story's tools return plain text and use neither. | [V] | `backend/llm/tools.py::ToolText`, `::with_step_sink`, `::step_sink`, `backend/llm/agent_loop.py::_run_tools`, `backend/services/tools/story_tools.py` |
| E21 | There is an exact precedent for a tool that acts on the browser: `hide_chat` returns `{"hiddenChat": …}`, and the answer follower calls a hook for it. The builder's chat passes no such hook. | [V], metadata [T] | `backend/services/tools/hide_tools.py::hide_chat`, `src/app/services/answer-follower.ts::AnswerFollower.handleStreamEvent`, `backend/services/tests/knowledge_base_test.py` |
| E22 | The page already reacts to the agent, but coarsely: it counts tool steps and loads the story again. | [V] | `src/app/story/story-builder.component.ts::StoryBuilderComponent.acted`, `src/app/story/story.component.ts::StoryComponent.refresh` |
| E23 | The functions a "visit" needs exist: open a scene and scroll to it, play from a scene and second, bring the read line into view while listening. Scrolling to a line on the scenes page doesn't exist. | [V] | `::StorySceneComponent.show`, `::ListenService.start`, `::StoryListenComponent.showCurrent` |
| E24 | Links in an answer's text are already caught by the chat, for files (`#file:`) and for notes. The message component has no hook for a place in a story. | [V] | `src/app/chat-ui/chat-ui-message/answer-parts.ts::FILE_LINK`, `src/app/chat-ui/chat-ui-message/chat-ui-message.component.ts::onBodyClick` |
| E25 | The project dropped its `show_file` tool in favour of files placed in the answer's text: it costs no extra model call, and there is one way instead of two. | [V] | `docs/files.md` (Showing a file: placed in the answer's text) |
| E26 | **App closed:** the answer goes on and its steps are stored. Nothing tells a tool whether anybody is watching. | [V] | `backend/services/answer_runs.py::AnswerRun`, `docs/background_answers.md` |
| E27 | **Coming back, or a second device:** following an answer replays everything written so far, then goes on. The stream has no mark for "from here on it is live". A jump triggered by a step would therefore run again on return, and also on the second device. | [V], effect [I] | `backend/services/answer_runs.py::merged`, `src/app/services/answer-follower.ts::AnswerFollower.follow` |
| E28 | The browser can tell the two cases apart: `start()` is used by the device that asked, `follow()` by one that joins. | [V] | `::AnswerFollower.start`, `::AnswerFollower.follow` |
| E29 | iOS wants a tap for sound: `play()` must come directly from a handler such as `click`. In WebKit's current source, playing an element once within a tap lifts that rule for this element. | [P] | https://webkit.org/blog/6784/new-video-policies-for-ios/, https://github.com/WebKit/WebKit/blob/main/Source/WebCore/html/HTMLMediaElement.cpp (`play`, `removeBehaviorRestrictionsAfterFirstUserGesture`), `MediaElementSession.cpp` (`playbackStateChangePermitted`) |
| E30 | The app keeps one audio element for listening. So the agent could probably start playback on an iPhone after the user has played something since the app started, and not before. A refused start is only logged; the page shows nothing. | [I] | `::ListenService.element`, `::ListenService.unlock`, `::ListenService.playElement` |
| E31 | Two takes of a line can't be compared today: a scene keeps one version of its parts and one earlier state for undo. | [V] | `backend/services/story/runs.py::edit_script` (`earlier`) |

### (c) A proposal before costs

| # | Finding | Label | Source |
|---|---|---|---|
| E32 | "Voices only when the user asks" is a sentence in the prompt. The tool `story_voice` doesn't check it. | [V] | `backend/services/tools/story_tools.py::BUILDER`, `::story_voice` |
| E33 | The server already knows what voices are missing, in characters, seconds and credits, and an endpoint already makes the voices of given scenes. An accepted proposal needs nothing more. | [V] | `backend/services/story/state.py` (`missing`), `backend/api/stories.py::run_story` |
| E34 | The elicitation code works without an MCP server: its test uses an `Asker` without a server id. | [T] | `backend/services/tests/mcp_test.py::test_elicitation`, `backend/services/mcp/elicitation.py::ask` |
| E35 | What it assumes about MCP: the parameter and result types of the MCP SDK, a server name in the step's title and on the card ("… asks"), and the address `/api/mcp/elicitations/{id}`. The endpoint itself only checks that the question belongs to the user. | [V] | `backend/services/mcp/elicitation.py::Asker`, `backend/api/mcp.py::answer_elicitation`, `src/app/chat-ui/chat-ui-message/agent-steps/elicitation-card/elicitation-card.component.ts::ElicitationCardComponent` |
| E36 | "Accept automatically" can't be reused as it is: `mcp_auto_accept.server_id` is required and refers to `mcp_servers`, and the card offers it only for a question with a server id. | [V] | `backend/database/queries/schema.sql::mcp_auto_accept`, `backend/services/mcp/elicitation.py::ask` |
| E37 | A question blocks the tool, and so the answer, for at most 300 s by default, also while the app is closed. Then it counts as cancelled. Pending questions live in the process's memory, so a restart loses them. | [V] | `docs/mcp.md` (`MCP_ELICITATION_TIMEOUT`; "Pending questions live in the backend process's memory"), `backend/services/mcp/elicitation.py::_Pending` |
| E38 | While a question waits, the user can't answer in words ("yes, but only scene 3"): the builder takes no message while an answer runs, and the server allows one answer per conversation. | [V] | `src/app/story/story-builder.component.ts::StoryBuilderComponent.onMessageSent`, `backend/api/messages.py::stream_generate` (409) |
| E39 | The card has a form (text, number, yes/no, choices) and Decline/Accept. It has no price and no audio. It shows only while the answer runs and the question is pending. | [V] | `::ElicitationCardComponent`, `src/app/chat-ui/chat-ui-message/agent-steps/agent-steps.component.ts::AgentStepsComponent.openQuestions` |
| E40 | The builder uses the chat's own message component, so the cards of an agent's MCP servers should already show there. | [I] | `src/app/story/story-builder.component.html` |

### On a phone

| # | Finding | Label | Source |
|---|---|---|---|
| E41 | Up to 768 px the builder covers the whole screen, the story and its player included. The bar with the player isn't shown on the story's own page. If audio plays, it goes on, and the page shows no pause button while the sheet is open; the lock screen's controls remain. | [V] | `src/app/chat-ui/side-chat-panel/side-chat-panel.component.scss`, `src/app/app.component.ts::isListenPage`, `::ListenService.updateMediaSession` |
| E42 | On the last step, Listen, a phone has no button to the agent at all. "This line", said while listening, isn't possible there. The status document lists this as decided without asking the owner. | [V] | `src/app/story/story.component.html` (`story-ask`), `docs/generalization_refactor.md` |
| E43 | A precedent for showing a place from a sheet: the side chat panel closes itself on a phone, scrolls to the message and marks it for a moment. | [V] | `src/app/chat-ui/side-chat-panel/side-chat-panel.component.ts::showFork` |
| E44 | Closing the sheet destroys the builder's component; the answer goes on, but its steps aren't followed until the sheet opens again. A jump through step metadata would not arrive then. | [V], effect [I] | `src/app/story/story.component.html`, `src/app/story/builder-chat.ts::BuilderChat` |
| E45 | Starting a voice message doesn't pause the story. | [V] | `src/app/chat-ui/chat-ui-inputfield/voice-recording.service.ts::startRecording` |
| E46 | An open WebKit report from 2020 describes a stall of about a second in audio output on an iPhone when the microphone starts. Its present state wasn't tested. | [S] | https://bugs.webkit.org/show_bug.cgi?id=215965 |

### How others do it

| # | Finding | Label | Source |
|---|---|---|---|
| E47 | **MCP Apps** has the same need: a page inside a chat tells the model its state (`ui/update-model-context`). Each update replaces the one before; the host may wait for the next user message, should then send only the last one, and may show it to the user. | [P] | https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx |
| E48 | **Claude Code in VS Code** shows the number of selected lines in the prompt box, with an X to leave them out of this message, and has settings to stop sending the selection or the open file. | [P] | https://code.claude.com/docs/en/vs-code-guide |
| E49 | **Descript** (editing audio and video by its script) lets the user attach scenes and script passages to a prompt: with @, with +, or by a right-click on a selection, "Add to Underlord". The reason it gives: the agent needn't guess. | [P] | https://help.descript.com/ai-assistant/prompting |
| E50 | **Zed** lets the user follow the agent through the files it reads and edits. It is a switch the user turns on, also per message. | [P] | https://zed.dev/docs/ai/agent-panel |
| E51 | **AG-UI** lets the frontend define tools that the agent calls, for actions in the page and for confirmations. | [P] | https://docs.ag-ui.com/concepts/tools |
| E52 | **Approvals end the run instead of blocking it.** AI SDK: the tool runs on the second call, after approval; a denial is told to the model, with the advice to instruct it not to retry. OpenAI Agents SDK: the paused run can be stored in a database and resumed. LangGraph: the state is saved and waits without a limit. | [P] | https://ai-sdk.dev/docs/agents/tool-approvals, https://openai.github.io/openai-agents-python/human_in_the_loop/, https://docs.langchain.com/oss/python/langgraph/interrupts |
| E53 | MCP's own elicitation has moved the same way: since revision 2026-07-28 a server returns its question as a result, and the client calls the tool again with the answer. | [P] | https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "It doesn't know where the user is: which scene is open, what was just heard, which line is meant by 'this one'." (What is missing) | Yes. One small exception: the buttons on problem cards put a scene's number and title into the message. | [V] | E1, E2, E3 |
| "It can't show the user a place either." (What is missing) | Yes: no tool, metadata or link does it. The page's own functions and the way from a tool to the browser exist, so this is a missing connection, not a missing foundation. | [V] | E20 to E24 |
| "each message carries what the user sees and hears" (Proposal) | Possible, but only part of it is known today: the line being read, yes; the scene in view and the line meant, no. | [V] | E12 to E19 |

## Fit to our constraints

- **Caches and thinking:** a note stored with its message fits the existing rule that nothing already sent changes (E4, E6).
- **No redundant tools:** links in the text and metadata on the existing tools need no new tool (E20, E24, E25).
- **Costs only when asked:** today only the prompt says so (E32). A proposal lets the server check it.
- **iPhone:** a link or button the user taps is a tap for Safari too (E29). The sheet and the missing button on the last step are the larger obstacles (E41, E42).
- **Private chat:** the note quotes a line of the story. It goes to the model that already gets the whole chat, so to no new party. It needs the same deletion as its message, which a foreign key gives (as in E4).
- **Public repository:** nothing in this is domain-specific.

## Not found

- A way to select or quote text in a chat or a story (search over `src/app`).
- Any tracking of the scene in view on the scenes page.
- A mark in the answer stream that separates replayed events from live ones.
- Anything that tells the server whether a browser is watching an answer.
- An Apple document that says a play within one tap unlocks an audio element for later. Only WebKit's source shows it (E29), and it wasn't tried on an iPhone.
- Measurements of how well models use such a note on the user's place.

## Recommendation

Separate from the facts above.

**(a) A note stored with the message, seen by the user.**

1. The browser sends a small structured place with `/api/message/send`: view, scene id, line index and its text, whether the line was picked, is being read or was just heard, and playing or paused. The server checks it against the story and writes one short note in a fixed form.
2. Store both, the structure for the browser and the text as the model got it, in a table of their own beside `message_memory_notes`. Not in the JSON of `messages.content` (E9). Put the text at the start of the message, and never build it again from the present story.
3. Name the scene by number and title, the line by number **and its words**, since numbers move (E11).
4. Send one place, the most exact one: a line the user picked, else the line being read or paused at, else the scene in view. Leave it out when there is none. Tell the agent that the note says where the user is, not what they want.
5. Show it as a chip in the composer before sending, with an X, and on the sent message afterwards. This is what Claude Code does (E48).
6. New on the page: the scene in view, and one action per line, "Ask about this line". I would add a small button that appears on the line being read and on a line held or pointed at, and keep tap for playing. System text selection on a phone competes with both, so I would not build on it first.

**(b) Links first, following second.**

1. The agent writes places into its text as links, for example `[scene 3, line 14](#story:3:14)`. A tap opens the scene and marks the line; a play sign beside it plays from there. It works again later, on every device, and does no harm when replayed. The link needs the scene's id and the line's words behind it, or it points to the wrong line after an edit; the server can add them when it stores the answer.
2. Give the story's tools metadata with the scene and lines they read or changed. The page can mark these at once without moving. Moving with the agent should be a switch the user turns on, as in Zed (E50), and only on the device that asked (E28), for live events, and not while the user edits or listens.
3. The agent never starts sound by itself. It offers a play button.
4. On a phone a link closes the sheet, then shows and marks the place, as `showFork` does (E43). For listening together, a half-height sheet with the player above it would be better; that needs a mockup.
5. Two takes: a card with two play buttons and a choice. It depends on takes being kept (E31), which is another question.

**(c) A stored proposal that doesn't block.**

1. The agent proposes, the server works out scenes, minutes and credits (E33), stores the proposal and the answer ends. The card stays in the chat until it is accepted, declined or out of date.
2. Accept starts the existing run for these scenes. The outcome goes to the agent with the next message. Decline, or simply writing something else, just goes on.
3. The server refuses `story_voice` without an accepted proposal or a direct request by the user, so the rule no longer rests on the prompt. How "direct request" is recognised is the hard part. The simplest rule: the agent always proposes, and the page's own button always counts as a request.
4. "Without asking" should be a setting of the story with a limit in credits, not `mcp_auto_accept` (E36).
5. The elicitation cards remain for MCP servers. Their look can be shared, their waiting shouldn't be (E37, E38).

**Order:** the note with the line being read and the scene in view, then the button on the phone's last step, then links, then the proposal. The first three are small and make "this line" work.

## New questions

1. Does tap stay "play from here", with a second action for "ask about this line"? (Owner)
2. May the page move with the agent at all, or only when the user taps a link? (Owner)
3. How is the agent reached on a phone while listening: a full sheet, or a half-height sheet with a small player? (Owner, with a mockup)
4. Does every voice job need a proposal, or only one above an amount? (Owner)
5. Does playback started without a tap work on a real iPhone, in the installed app, after an earlier tap? (Test on a device)
6. Do the models used here take the note as a place, without answering to it when it doesn't matter? (Test with real models)

## Side-findings

| Finding | Label | Source |
|---|---|---|
| **Typed text can be lost.** With text in the composer, the Send button shows also while an answer is written. The composer clears its text after sending, but the builder and the side chat panel ignore a message sent then. | [V], not run | `src/app/chat-ui/chat-ui-inputfield/chat-ui-inputfield.component.ts::sendMessage`, `src/app/story/story-builder.component.ts::onMessageSent`, `src/app/chat-ui/side-chat-panel/side-chat-panel.component.ts::onMessageSent` |
| **Save can overwrite the agent's work.** Saving a scene's text replaces the whole script without checking whether the agent changed it meanwhile. The earlier state stays for one undo. | [V], effect [I] | `src/app/story/story-scene.component.ts::save`, `backend/services/story/runs.py::edit_script` |
| Lines that play on a tap can't be reached with the keyboard: they are paragraphs with a click handler, without role or tabindex. | [V] | `src/app/story/story-scene.component.html`, `src/app/story/story-listen.component.html` |
| Starting a voice message leaves the story playing, so it may be recorded with it. | [V], effect [I] | E45 |

## Confidence

High for what exists in the code and for the two claims. Medium for the behaviour on a second device and on an iPhone, since nothing was run. The recommendations are judgement; the outside patterns support them, but no measurements do.
