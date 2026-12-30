# The story's agent: adversary report 1 (Q13)

- **Question:** Why does the proposal in `docs/story_agent.md` fail? Argue against it as an experienced reviewer who has to live with the result.
- **Lens:** Adversary
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 254312e, note `docs/story_agent.md` @ 254312e
- **Searched:** `docs/story_agent.md`, `docs/stories.md`, `docs/read_aloud.md`, `docs/skills.md`, `docs/generalization_refactor.md` (item 26); `backend/services/story/`, `backend/services/speech/`, `backend/services/tools/story_tools.py`, `backend/llm/agent_loop.py`, `openai_responses.py`, `anthropic_chat.py`, `tool_record.py`, the answer's parts in `backend/api/messages.py`, `backend/api/stories.py`, `backend/services/tests/story_test.py`, `src/app/story/`, the composer. Web: OpenAI's guides (audio understanding, prompt caching, data, pricing), the Model Spec, ElevenLabs' docs, prices and use policy, Claude's caching and Claude Code's checkpointing docs, six papers. The live probe's report of the same day (`story_agent_research_live_probe.md`) was read near the end. Nothing was run.

## Answer

The proposal fails because of its order, not because of its ideas. It gives an agent more power over a story that it can already damage beyond repair. Today one tool call that names too few scenes deletes the others with their paid voices, two small edits lose the user's version, Stop in the chat doesn't stop the spending, and what the user types while the agent works is thrown away [V, T]. A director who works alone for ten minutes multiplies each of these. The most valuable missing piece needs no agent at all: a button that speaks a passage again and keeps both takes. The attack on listening that I expected to win, I lost: a probe of the same day shows that the one model that can listen hears plain faults and strong moods well. What stays true is that it can't score, that it is one model of one provider, and that audio kept in the history "like the images" breaks the session after roughly 13 to 23 minutes of audio [P, I]. I would accept the design in this order: make the story safe, then takes and a cast on the page, then `story_listen` as an ear that only reports. I would cut the check without a model, the agent that moves the user's page, the checkpoint as a feature of its own, and the skill as the carrier of the rules. That is six tools, not nine or ten.

## Evidence

### What the code does today

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | `story_change` takes "the whole new list" of scenes. A scene that isn't named is deleted, without a question. The result only says how many scenes there are now. Its audio files go with it | [V] | `backend/services/tools/story_tools.py::story_tools` (`change`), `backend/services/story/runs.py::set_cut`, `backend/database/db.py::set_story_scenes` |
| E2 | The builder's test proves it: after two scenes were merged, no audio file is left | [T] | `backend/services/tests/story_test.py::test_builder` |
| E3 | A scene keeps one earlier version. `_tidy_files()` deletes all audio that neither the scene nor that one version needs. So the agent's second edit removes the user's version and its voices | [V] | `backend/services/story/runs.py::_earlier`, `_tidy_files`, `edit_script` |
| E4 | Joining two scenes changes both scripts without setting `earlier`, then tidies the files. `goesOn` in `story_change` starts that for a scene that already has voices. Undo doesn't lead back to the text and voices before the joining | [V] | `backend/services/story/runs.py::_join`, `set_cut` |
| E5 | The page saves a scene's whole script and sends no version. `edit_script()` doesn't compare either. The last one to save wins, in silence. The knowledge base page has a version check against the agent's writes | [V] | `src/app/story/story-scene.component.ts::save`, `backend/api/stories.py::SceneChange`, `backend/services/story/runs.py::edit_script`; `backend/services/knowledge_base.py` (`base_version`) |
| E6 | Stop in the builder's chat cancels the answer's task. The story's task is another one and goes on, voices included | [V] | `backend/services/answer_runs.py::stop`, `backend/services/story/runs.py::start` |
| E7 | Stop on the page ends the story's task without an error. The waiting tool then reports "written, no voices yet". It doesn't say that the user stopped it, so the agent has a reason to try again | [V], the retry [I] | `backend/services/story/runs.py::stop`, `backend/services/tools/story_tools.py::story_tools` (`wait_until`, `outcome`) |
| E8 | While an answer runs, the builder's chat ignores a new message, but the composer has cleared the field by then. The text is lost without a word | [V] | `src/app/story/story-builder.component.ts::onMessageSent`, `src/app/chat-ui/chat-ui-inputfield/chat-ui-inputfield.component.ts::sendMessage` |
| E9 | A tool waits up to 900 s for the story's task. A server that stops waits 100 s for answers | [V] | `backend/services/tools/story_tools.py::WAIT_SECONDS`, `backend/config.py::ANSWER_SHUTDOWN_WAIT` |
| E10 | An answer has at most 10 model calls, and the last one has no tools | [V] | `backend/config.py::AGENT_MAX_STEPS`, `backend/llm/agent_loop.py::run_agent` |
| E11 | "Only when the user asks" for voices is a sentence in the prompt and in the tool's description. Nothing in the server holds the agent to it | [V] | `backend/services/tools/story_tools.py::BUILDER`, `story_voice` |
| E12 | "After three refused parts it stops" counts per run. Every `story_voice` starts a new run with a new count. The prompt tells the builder to reword and send again on its own. One answer can so collect up to 15 refused parts (five rounds in nine calls) | [V], the sum [I] | `backend/services/story/runs.py::StoryRun`, `MAX_REFUSED`, `story_tools.py::BUILDER` |
| E13 | A part is kept only if all its lines are the same. One changed word speaks the whole part again, with all its good lines. The measured play had 31 parts in 58 minutes, so a part is about 1:52 long, 1,680 characters and 370 credits | [V], the sums [I] | `backend/services/story/voices.py::plan`; `docs/stories.md`, "Measured" |
| E14 | A part spoken later, in the middle of a scene, gets no reference for its tone. The ids of earlier requests live only while a run goes on | [V] | `backend/services/story/runs.py::_make_voices` (`earlier`), `voices.py::_new_part` |
| E15 | The audio file is named by a hash of text and voice. A second take of the same text would write over the first, also where Undo or a checkpoint still points at it | [V], the consequence [I] | `backend/services/story/voices.py::audio_path`, `make_part`, `_new_part` |
| E16 | A part with only one voice, such as a long narration, has a start only for its first line. So "the line that is read now" isn't known there, and a cut of single lines can't be made | [V] | `backend/services/speech/providers.py::ElevenLabs.speak` |
| E17 | The voice is part of the hash. Another voice for one character makes every part with a line of theirs missing. In dialogue that is most of a play | [V], the extent [I] | `backend/services/story/voices.py::plan`, `backend/services/tests/story_test.py::test_parts` |
| E18 | Skills are attached to agents by admins. The builder without an agent has none | [V] | `docs/skills.md`, "Decisions"; `backend/api/messages.py::_builder_parts` |
| E19 | The project's own research says that models often don't load a skill when they should, and that "guidance that must always apply belongs in the agent's prompt, not in a skill" | [V] | `docs/skills.md`, "Why" |
| E20 | An agent with files, web, knowledge base with memory, past chats and a skill has 17 tools before the builder's five and before its MCP servers | [V] | `backend/llm/tools.py` (the `Tool` names), `backend/api/messages.py::_answer_parts` |
| E21 | On a phone the builder covers the whole screen. At the last step, where the user listens, there is no button to it | [V] | `src/app/chat-ui/side-chat-panel/side-chat-panel.component.scss`, `src/app/story/story.component.html` |
| E22 | The agent loop keeps every tool result of an answer in full. The cut to 20,000 characters is only for later turns | [V] | `backend/llm/agent_loop.py::run_agent`, `backend/services/conversation_history.py::replayed_record` |
| E23 | All changes since the release came from the owner's use of the first story: scenes at once, no needless introductions, the page like a chat, listening with the text and a download. The decisions before name one fault of acting: a whisper at a market, put right in the writer's rules | [V] | `docs/generalization_refactor.md`, item 26; `docs/stories.md`, "Decided with the owner" |

### What was measured and what others found

| # | Finding | Label | Source |
|---|---|---|---|
| E24 | GPT-6.3 Astra named the acted mood against the words in 28 of 30 answers, found all four planted faults of a scene, and gave no false alarm in 8 answers | [V] of the report, not repeated here | `docs/research/story_agent/story_agent_research_live_probe.md` |
| E25 | The same probe: 32 of 40 with subtle moods, and nobody knows whether the voice or the listener was wrong. Points from 1 to 10 were 8 for every take with a direction. Between two takes with the same direction it chose the same one in 5 of 6 pairs, always called "slight" | [V] of the report | the same |
| E26 | The same probe: a transcript by Whisper large-v3 corrected a mispronounced name, so a check by transcript passes that fault | [V] of the report | the same |
| E27 | Papers on models of 2025 say the opposite about listening: six models "largely 'transcribe' rather than 'listen'" | [P] | https://arxiv.org/html/2510.10444v2 |
| E28 | GPT-4o-Audio was near chance on pronunciation and speaking rate. Comparing two clips worked better than points (65–70% against 55–59%). The judges prefer longer clips and one of the two positions | [P] | https://arxiv.org/html/2507.12705v1 |
| E29 | People hardly agree either: for the style of played dialogues their ratings correlate with 0.253 | [P] | https://arxiv.org/html/2506.05984v1 |
| E30 | A model that refines its own text gets more fluent, not better, and rates its own work higher each round. Outside feedback that is right helps | [P] | https://arxiv.org/html/2402.11436v2 |
| E31 | "Only GPT-6.3 Astra currently supports audio understanding in the Responses API." A recording can have 20 minutes, a request 64 MiB of **decoded** audio, "including audio from earlier turns and tool results". Above that the request fails. "Two 15-minute clips use about 18,000 context tokens but can exceed the audio limit" | [P] | https://developers.openai.com/api/docs/guides/audio-understanding.md |
| E32 | Audio costs 1,200 input tokens a minute at $8 per million. A play of 58 minutes costs about $0.56 to hear once | [P], the sum [I] | https://developers.openai.com/api/docs/pricing.md |
| E33 | From GPT-6.2 on, OpenAI bills `instructions` uncached in every request. The adapter sends the system prompt there, and the builder's has the whole chat | [P] and [V] | https://developers.openai.com/api/docs/guides/prompt-caching.md, `backend/llm/openai_responses.py` |
| E34 | Claude's cache lives 5 minutes unless one asks for an hour. The adapter doesn't ask | [P] and [V] | https://platform.claude.com/docs/en/build-with-claude/prompt-caching.md, `backend/llm/anthropic_chat.py::stream_turn` |
| E35 | ElevenLabs: the output is nondeterministic. "Consider generating several generations and allowing the user to select the best one." By its own numbers another try solves "roughly half of issues with quality". The two free ones exist only in its dashboard, not in the API | [P] | https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue.md |
| E36 | The dialogue API takes `next_request_ids`, "useful for maintaining continuity when regenerating a clip in the middle of a sequence", "not supported by every model" | [P] | https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert.md |
| E37 | The Starter plan has 30,000 credits a month for $6. The voices of the 58-minute play took about 11,500 | [P], the sum [I] | https://elevenlabs.io/pricing, `docs/stories.md` |
| E38 | ElevenLabs may restrict, suspend or end the access of those who "repeatedly try to circumvent" its policy | [P] | https://elevenlabs.io/use-policy |
| E39 | Claude Code's docs on its checkpoints: "restoring code can discard changes you or another session made to that file after the selected checkpoint" | [P] | https://code.claude.com/docs/en/checkpointing.md |
| E40 | OpenAI keeps prompts and answers up to 30 days for abuse monitoring by default, also of the Responses API. Exceptions need an approval | [P] | https://developers.openai.com/api/docs/guides/your-data.md |
| E41 | OpenAI's Model Spec of 2026-10-29: its models should not generate erotica outside some contexts, on a level that developers can't override. Transforming such content that the user provides is allowed | [P] | https://model-spec.openai.com/2026-10-29.html |
| E42 | "Too many tools or overlapping tools can also distract agents." A small quantized model that got 46 tools failed a task that it solved with 19 | [P] | https://www.anthropic.com/engineering/writing-tools-for-agents, https://arxiv.org/html/2411.15399v1 |
| E43 | "The autonomous nature of agents means higher costs, and the potential for compounding errors" | [P] | https://www.anthropic.com/engineering/building-effective-agents |

## The attacks

How likely and how bad are my judgement from the evidence [I]. "Changes the design" says what the note would have to say differently.

### 1. The order

- **How it fails:** The note lists nine parts of equal weight and no order. The interesting ones (listening, cast, direction) get built first. The safety parts come last, though the first real session needs them.
- **Likely:** high. **Bad:** high.
- **What prevents it:** three slices, each of use on its own (see "The version I would accept"). The smallest thing that gives most of the value is **"Speak again" on the page with two takes**: no model, no new service, no new tool. ElevenLabs itself recommends it (E35).
- **Changes the design:** yes, the most of all.

### 2. Listening that flatters or invents faults

- **How it fails:** I expected a model that reads the mood off the words. For the 2025 models that is well documented (E27, E28). For GPT-6.3 Astra the probe says otherwise (E24), and it was made with this voice service. I withdraw that part.
- What stays: the agent asks "is this good?" and gets "8 of 10" for everything (E25). Or it acts on a "slight" difference. With subtle moods voice and listener disagreed in one of five answers, and nobody knows who was right. If the agent then edits the line, the whole part of nearly two minutes is spoken anew (E13), and the good lines around it change too.
- **Likely:** high for useless praise, medium for a good line lost. **Bad:** medium, high without takes.
- **What prevents it:** the ear reports and never changes. It answers three kinds of question: what differs from the script, which of these moods, which of two takes. The tool refuses points. A finding is a proposal with a play button. A better take is added, never put in place of the one that is there.
- **Changes the design:** yes. `story_listen` returns findings. Nothing follows from them without the user.

### 3. Loops that spend credits

- **How it fails:** "Go through the play and make it great." Listen, reword, make the voices, listen again. Making the whole play and redoing it twice takes about 34,000 credits, more than a month of the Starter plan (E37). Pressing Stop in the chat doesn't stop it (E6). Pressing Stop on the page makes the agent think it failed (E7).
- The worse loop is the one of refusals (E12). It risks the account, not only credits (E38). It exists today.
- **Likely:** medium for the credits, medium for the refusals in an intimate story. **Bad:** high.
- **What prevents it:** a rule in the server, not in the prompt. A tool that costs credits puts a question with the amount into the chat and waits for the tap. The chat has this for the questions of MCP servers (`backend/services/mcp/elicitation.py`). The user can allow an amount for this chat. Refusals count per story and day, and the second refusal of one place ends in a question. Stop stops both tasks, and the tool says "the user stopped it".
- **Changes the design:** yes. "It stays with the user" has to be code.

### 4. The context over a long session

- **How it fails, first way:** audio "in the history, built like the images" is sent again with every request. The limit counts decoded audio (E31). At 44.1 kHz it is reached after 12.7 minutes, at 24 kHz after 23.3 minutes. Which rate OpenAI decodes to isn't documented [U]. Two to four scenes of the measured play would end the session with an error, and nobody would know why.
- **Second way:** the whole chat is in the system prompt, and each round adds scripts in full (E22). With GPT-6.3 Astra as the director, the chat is billed at the full price in each call (E33). A chat of 22,000 tokens costs about $0.18 per call, up to $1.80 per answer, before a word is written [I]. With Claude, a tool that waits longer than 5 minutes loses the cache (E34).
- **Third way:** "where the user is" put into the system prompt changes the prompt with every message, so no cache ever holds.
- **Likely:** certain for the first, if built as written. **Bad:** high.
- **What prevents it:** audio never enters the conversation. `story_listen` makes a call of its own and returns text with places. The page's state goes with the user's message and stays there, as the memory notes do.
- **Changes the design:** yes. "Built like the images" has to go.

### 5. Two writers on one story

- **How it fails:** the user opens a scene to edit it. The agent changes a line in it. The user saves, and the agent's change is gone, or the other way round (E5). Nobody is told. The other pairs are handled: what the task writes is only kept if the scene is still the same, and a test covers it (`test_edits`) [T].
- **Likely:** high once the agent works for minutes while the user reads. **Bad:** medium to high.
- **What prevents it:** a version per scene. The page and the tools send the one they started from. A conflict on the page shows both texts, a conflict of the tool is an error that says "read it again".
- **Changes the design:** yes. It is missing in the note, and comes first.

### 6. A roleplay agent as the director

- **How it fails:** its prompt says "stay in character, never speak as an AI", it is long, and it comes first. The builder's section comes last and says the opposite. The agent answers in the voice of a character, praises its own scenes (it wrote half of the chat), or goes on with the story. The notes say this was never tried (`docs/generalization_refactor.md`, item 26, "Not tried").
- **Likely:** medium. **Bad:** medium: annoying, not destructive. A model that rates its own work kindly is documented (E30).
- **What prevents it:** a test first, with two real agents and ten requests. If it slips, the builder stays the one who answers, and the picked agent lends its knowledge: its knowledge base and memory, without its prompt.
- **Changes the design:** maybe. It decides whether "any agent can direct" is a promise.

### 7. Tools that block for up to 15 minutes

- **How it fails:** the user sees a step that doesn't move, types "stop, not that scene", and the text disappears (E8). A release of the app in that time kills the answer after 100 s (E9). The voices were paid for, and the agent never reports them. The next answer doesn't know what became of them.
- **Likely:** high for the lost message, low for the restart. **Bad:** high for trust.
- **What prevents it:** the message must be kept and sent when the answer ends, or go into the running answer. A tool that makes something waits about a minute, then returns "still being made, the page shows it". The agent ends its turn. When the task is done, the page shows it, and the user goes on. The story's task already works without the agent.
- **Changes the design:** yes. "Works for ten minutes" becomes several short turns.

### 8. A weak or local model with ten tools

- **How it fails:** a model that is asked to rename one scene sends a list with one scene. All others are deleted, with their voices (E1, E2). This needs no weak model, only a hurried one. With nine or ten story tools beside 17 others, picking the wrong one gets likelier (E20, E42).
- **Likely:** medium with strong models, high with weak ones. **Bad:** the worst case in this report: hours of work and paid audio, with no way back.
- **What prevents it:** `story_change` refuses a list that leaves out a scene, unless that scene is named in `remove`. New abilities become options of the tools that are there. An agent with the builder's tools gets only the tool groups that a story needs.
- **Changes the design:** yes, and the first point is worth fixing before anything else.

### 9. Checkpoints that restore the wrong thing

- **How it fails:** the checkpoint is taken before the agent's turn. During the turn the user edits scene 4 by hand. "Back" restores scene 4 too, so the user's work is lost. This is a known limit of such checkpoints elsewhere (E39). Then the files: `_tidy_files()` doesn't know checkpoints and deletes their audio (E3). With takes under the same name, a checkpoint plays the wrong take (E15). At last the chat: the agent's history still says that it made the change, so it goes on from there.
- **Likely:** high if built as a snapshot of the whole story. **Bad:** high, since a way back that loses work is worse than none.
- **What prevents it:** a history per scene, not a snapshot of the story: who changed it (user, agent, task), in which answer. "Undo what this answer did" puts back only the scenes that nobody changed since, and names the others. The list of scenes and the notes get the same. Files live as long as a version names them. The agent is told with the next message.
- **Changes the design:** yes. The history is the feature, and the checkpoint is one button of it.

### 10. Takes that multiply storage and choices

- **How it fails:** storage is no problem: 58 minutes are 56 MB, three takes of everything 167 MB [I]. The choice is one. Thirty-one parts with three takes each, on a phone, is work nobody wants. And "speak this line again" speaks about two minutes again (E13), without the tone of what comes before (E14).
- **Likely:** high for the surprise. **Bad:** medium.
- **What prevents it:** a take is only made on request, for one place. The button says what it does: "Speaks lines 12 to 20 again, 1:50, about 370 credits". The newest plays, the one before is one tap away. No gallery. The request ids of every part are stored. Whether a single line can be spoken again and put in between is Q6's question, and it decides how good this feature is.
- **Changes the design:** yes: file names, stored request ids, and the size of a part.

### 11. Privacy

- **How it fails:** today two services see the story: the provider of the writing model, and the voice service. Listening adds OpenAI, with up to 30 days of logs (E40), and the audio of an intimate chat is more personal than its text. A user who picked a European host for the text doesn't know that a helper sends the sound elsewhere. A check by transcript would do the same without being asked, as Whisper runs at OpenAI by default (`backend/config.py::WHISPER_BASE_URL`) [V].
- **Likely:** certain, if a helper is picked automatically. **Bad:** high for this user group.
- **What prevents it:** listening is off until somebody picks the listening model in the settings. The text there names the provider and what it gets. The first use in a story says it once more.
- **Changes the design:** yes. "One that can hear listens in its place" must not happen by itself.

### 12. Refusals in the middle of the work

- **How it fails:** the ear refuses one scene of nine. The agent reports that all is well, or tries again with other words. An intimate, not explicit scene was described without a refusal in the probe. An explicit one wasn't tried. The Model Spec allows work on what the user provides, but not writing new erotica (E41). So the ear probably works, and the same model as the *writer* of changed lines probably refuses. Since it is the only one that hears by itself, "a director who listens" and "a director who writes these scenes" may never be the same model.
- **Likely:** medium. **Bad:** medium.
- **What prevents it:** ear and director are two models, always. A refusal is a result of its own ("not checked"), shown on the scene, never repeated in other words.
- **Changes the design:** yes. It settles the note's open question on helpers.

### 13. The phone

- **How it fails:** the user listens at the last step. A line is wrong. There is no way to tell the agent there (E21). If they go back and open the builder, it covers the story. If the agent then "opens a place for the user", that happens behind the sheet. An answer can also be followed later, which sends its events again. A command to open a place would then move a page the user has been reading [I].
- **Likely:** certain. **Bad:** high, since the app is mostly used on a phone.
- **What prevents it:** at the last step a tap on the line that plays offers "Speak again", "Edit" and "Ask about this line". The last opens the builder with the line attached to the message. The agent names places as links that the user taps, as it does with notes and files.
- **Changes the design:** yes. Links replace the agent's hand on the page. The way from a line to the agent is the main path, not an extra.

### 14. What the user will ask for in the first week

This is a prediction from what was asked so far (E23) [I]:

1. "Say this line again" / "she shouldn't whisper here".
2. "This voice doesn't fit him."
3. "Too long here" / "you left out the moment where …"
4. "Go back to how it was."
5. "Is there anything wrong in it?" before listening for an hour.
6. "Add thunder." (which is the next topic)

One, two and four need buttons and data, no new intelligence. Three works today. Only five needs an ear. "Direct the whole play from start to finish" isn't on the list. It would come after the first good play.

### 15. Worse for somebody who never wants the agent

- **How it fails:** a check runs after each making of the voices. A finished play then says "7 lines may have a problem", and somebody who only wanted to listen has a list of chores, some of it wrong. Take marks and versions stand on every scene. The voices take longer. The transcript goes to a third service.
- **Likely:** medium. **Bad:** medium, but it hits every user.
- **What prevents it:** nothing runs by itself. "Check the audio" is a button and a tool. Takes and history show only where there is one.
- **Changes the design:** yes. It cuts the automatic check.

### 16. The check without a model

- **How it fails:** a transcript corrects a mispronounced name (E26), so it misses a fault that listeners mind most. It writes invented names in its own way, so it reports faults that aren't there [I]. The ear did both better in the probe (E24). A silence is a fault or a dramatic pause, and no number tells which. How often `eleven_v4` makes such faults isn't known: the notes say that tags were acted and not read aloud (`docs/read_aloud.md`, "Directing the voices").
- **Likely:** high. **Bad:** low, it is mostly wasted work.
- **What prevents it:** check the plays that exist by hand once, and count. Keep only what is certain and cheap: a part that is far too short or too long for its text.
- **Changes the design:** yes. Cut it, or build it last with a number that justifies it.

### 17. The cast

- **How it fails:** another voice for the main character looks like a small change. It makes most parts of the play missing (E17), about the price of the whole play again. Until the next making of voices the page still shows the old ones as ready (`backend/services/story/state.py::_status` reads the stored parts) [V]. The agent "looks for voices" in the shared library, and speaking with one of them adds it to the account without a question (`docs/read_aloud.md`, "Choosing voices") [V]. Voices are a matter for admins today (`backend/api/speech.py`), and the account belongs to all users of the server.
- **Likely:** high for the surprise at the price. **Bad:** medium.
- **What prevents it:** a cast per story, with the price of the change before it. The agent proposes from the voices of the account. New ones stay with admins. Samples are the free ones the service has.
- **Changes the design:** partly. The cast per story is right. The search through the library should wait.

### 18. The skill

- **How it fails:** the owner writes a fine text on directing, and nobody loads it. The builder without an agent has no skills, a roleplay agent has it only if an admin attaches it (E18), and an agent that has it often doesn't load it (E19).
- **Likely:** high. **Bad:** low, but the note counts on it for "makes the play great".
- **What prevents it:** the rules stand in the builder's section of the prompt, where every director reads them. If the owner wants to change them, they become a text in the settings, like the rules of reading aloud.
- **Changes the design:** yes.

### 19. Sounds and music

- **How it fails:** less than I expected. Four things must not be built in, or they force a rebuild:
  - **Places as seconds.** Seconds move with each edit and each sound. A place is a scene and a line.
  - **A second way to join the audio.** `scene_audio()` puts the parts after each other byte by byte. A sound under a voice has to be mixed. As long as this one function makes the scene's sound, it can mix instead [V, I].
  - **Takes only for speech.** A sound will be made more than once too.
  - **Line numbers that count only speech.** In today's format "Sound: a door" would be a character with a voice of its own (`backend/services/speech/script.py::parse_script`) [V].
- Music will be mono, since the one format is mono (`backend/services/speech/audio.py::_frames`) [V]. That is a decision to make then, not now.
- **Likely:** low if the four hold. **Bad:** high if not.
- **Changes the design:** a paragraph with these four rules.

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "The full package is there" (What the agent has today) | Mostly. Without a picked agent there are no skills, no memory, no web | [V] | `backend/api/messages.py::_builder_parts` |
| "Nothing checks the audio" (What is missing, 1) | For ElevenLabs yes. The OpenAI voices are compared with the text already | [V] | `backend/services/speech/providers.py::OpenAISpeech._speak_piece` |
| A line can only be repeated by changing its text (2) | Yes, and the change speaks the whole part anew | [V] | `backend/services/story/voices.py::plan` |
| "No way back but one step per scene" (5) | Yes, and it is worse: the audio is deleted, and joining has no way back at all | [V] [T] | `runs.py::_join`, `_tidy_files`; `story_test.py::test_builder` |
| "Whether a model hears the acting … isn't known" (Measured) | Known now for GPT-6.3 Astra: strong moods yes, points no | [V] of the report | `story_agent_research_live_probe.md` |
| Audio parts "built like the images" (Proposal) | No. The limit on decoded audio counts all turns | [P] | https://developers.openai.com/api/docs/guides/audio-understanding.md |
| A skill, "so that any agent can use it" (Proposal) | No. Only agents an admin gave it to | [V] | `docs/skills.md` |
| "Everything else done at once and undoable" (Proposal) | Not today | [V] | E1, E3, E4 |

The live probe's report says that a whole play of an hour "can be heard". By OpenAI's documentation not in one request: a recording has at most 20 minutes, and a request 64 MiB of decoded audio (E31) [P].

## Fit to our constraints

- **Quality before speed:** takes and a history serve quality more than autonomy does. Waiting isn't the problem, silence and lost messages are.
- **No redundant tools:** six tools carry all of it. `story_cast` is an option of `story_change`, and takes are options of `story_voice`.
- **Voices only when asked:** needs a rule in the server. A prompt doesn't hold.
- **A refused text is never sent again unchanged:** holds. The gap is rewording in a loop.
- **A private chat:** listening has to be chosen, with the provider's name.
- **One MP3 format:** nothing here breaks it.
- **One developer, a feature a day old:** the four newest changes aren't released, and the locked phone wasn't tried (`docs/generalization_refactor.md`, item 26). Each slice below can be released on its own.

## Not found

- How often `eleven_v4` leaves out a line, reads a tag aloud or takes the wrong voice in real plays. The notes have no count.
- To which sample rate OpenAI decodes audio before it counts the 64 MiB.
- Whether `eleven_v4` supports `next_request_ids`.
- Whether GPT-6.3 Astra listens to an explicit scene. Not tried by anyone here.
- Published tests of GPT-6.3 Astra as a judge of acting. The papers are about older models.
- What people who use such directors in other products like and hate. That is another question of this round, and I didn't search for it.

## Recommendation: the version I would accept

**Slice 0: make the story safe.** Small, and right even if nothing else is built.

1. `story_change` refuses to drop a scene that isn't named in `remove`.
2. A history per scene and one for the list and the notes, with who and in which answer. Audio stays while a version names it. "Undo what this answer did" as above. A limit for old versions is the owner's choice.
3. A version per scene, sent by the page and the tools. A conflict is shown, never swallowed.
4. Stop in the chat stops the story's task too, and the tools say that the user stopped it.
5. A message written while the agent works is kept.
6. Refusals count per story and day, and rewording by itself ends after the second refusal of a place.

**Slice 1: what a person needs, on the page, usable by the agent.**

1. "Speak again" for a place, with its length and price. Two takes to switch between. Request ids stored with each part.
2. A cast per story, from the voices of the account, with the price of the change.
3. From a line, also while listening on a phone, to "Speak again", "Edit" and "Ask about this line". The message carries the place.
4. The agent gets the same as options: `story_voice` with `lines` and `again`, `story_change` with `cast`. It names places as links.
5. Every tool call that costs credits asks in the chat, or stays within an amount the user allowed.
6. The rules of a good play in the builder's prompt. Its order of work: read, name the three weakest places, propose, wait.

**Slice 2: an ear.** Only after ten blind pairs in which the owner and the model agree often enough to be of use.

1. `story_listen`: scene, lines, a question or two takes. A call of its own to the listening model, in pieces of about a minute. It returns text with places, and "not checked" for a refusal.
2. The listening model is picked in the settings and off by default. `supports_audio` says which can be picked.
3. "Check the audio" as a button that does the same without the agent.
4. It never changes anything and never gives points.

**Not built:** the check without a model (until a count asks for it), audio in the conversation's history, an agent that moves the page, the search in the voice library, a separate checkpoint, the skill as the carrier.

**A sign to stop:** if after two plays the user has used "Speak again" and the page's buttons but not the agent, slice 2 can wait.

So the tools are `story_read`, `story_write`, `story_edit`, `story_change`, `story_voice` and `story_listen`.

## New questions

- Can one line be spoken again and put between the kept rest of its part, without a click and with the right tone? It decides the size of a take.
- Does a roleplay agent with a strong prompt stay out of its role as the builder? Two agents and ten requests would tell.
- How many faults do the existing plays have, counted once by a person or by the ear?
- Should a message written during an answer wait for its end, or reach the running answer?
- How long are old versions and their audio kept?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| The builder's prompt says "do what the user asks with your tools" also to a model without tools, which then has none | [V] | `backend/api/messages.py::_builder_parts`, `story_tools.py::builder_prompt` |
| `wait_until()` loads the whole story and chat every second, with synchronous database calls on the event loop, for up to 15 minutes | [V] | `backend/services/tools/story_tools.py`, `backend/services/story/state.py::state` |
| The notes say voices are made for three scenes at once. The ElevenLabs provider lets only two requests through | [V] | `runs.py::VOICES_AT_ONCE`, `providers.py::ElevenLabs.PARALLEL`, `docs/stories.md` |
| The story's writer checks that the chat fits the model's window. The builder's prompt has the whole chat without such a check | [V] | `runs.py::_ask`, `story_tools.py::builder_prompt`, `conversation_history.py::history_token_budget` |
| Two scenes with a part of the same text and voices share one file. Harmless now, not with takes | [V] | `voices.py::audio_path`, `_new_part` |

## Confidence

High for the ways the code loses work, spends and swallows a message: all of them were read in the code, and one is asserted by a test. High for the provider limits, which are in the official docs. Medium for the order and for what the user will ask in the first week: this is judgement from one day of use by one person. Low for how a roleplay agent behaves as the director, since nobody has tried it.
