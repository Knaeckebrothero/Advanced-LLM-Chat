# The story's agent: from start to finish

**Status: designed and researched on 2026-12-30. The owner decided the open questions the same evening ([Decided by the owner](#decided-by-the-owner)). All seven [work packages](#work-packages) are built; open is whether the owner hears a joint (package 3). Package 7 passed its tasks but not the owner's blind pairs: no difference to hear.** What is said here about "today" was so before package 1. What exists is in [stories.md](stories.md), "The builder". The research behind it is in [research/story_agent/](research/story_agent/); "Q7 E26" means row E26 of the report on question 7 (list under [Sources](#sources)). [V] was read in the code, [T] is proven by a test, [M] was measured for this note, [P] comes from a primary source, [I] is a conclusion that nobody ran.

## Goal

A chat is retold as an audio play on a page of its own, and an agent sits beside it. The agent should work on the play with the user from the first cut to the last listen: know what the user is looking at and hearing, hear the audio itself, repair a single moment, change a voice, and bring everything it has in a chat (knowledge base, web search, skills, memory).

**Not a goal:** an agent that makes the play alone and spends by itself; points for the acting; picking the best of many takes automatically; guests; sounds and music, which are the next topic (what they need from this design is under [Out of scope](#out-of-scope)).

## In short

1. **It works, and the pieces are smaller than expected.** GPT-6.3 Astra hears a scene well enough to find a missing line, a wrong voice, a wrong word and a whisper that isn't one, without inventing faults on a clean scene. One line can be spoken again alone and put into the finished audio, and the joint wasn't found by listening models. [M]
2. **Listening is a tool any agent can call, not a talent of the agent's own model.** `story_listen` asks a listening model in a separate call and gives the agent its answer as text. So every agent can use it, and no audio piles up in the conversation.
3. **The order matters more than the list.** Today an agent can delete a scene with its paid voices by leaving it out of a list, and there is no way back. More tools come after that is fixed.
4. **Money and what can't be undone are checked by the server,** not by a sentence in the prompt. Everything else the agent just does, since it can be taken back.
5. **The page gets what the agent gets.** "Speak again" is as useful to somebody who never opens the chat, and in other products people left an agent that was the only way to do something.
6. **Marks while listening** are the idea the draft didn't have: one tap at a bad moment, and afterwards the agent, or the user, goes through the list.

## What the agent has today

- An agent the user picks keeps its prompt, tools, skills, MCP servers and memory, and gets the builder's five tools and the builder's section of the prompt (`_answer_parts()` in `backend/api/messages.py`). [V, prompt and knowledge base T]
- **Without a picked agent the builder has the five tools and nothing else** (`_builder_parts()`): no skills, web or knowledge base. [V]
- `story_read`, `story_write`, `story_edit`, `story_change`, `story_voice`, and the whole numbered chat in its prompt. It sees the text of the source chat, not its pictures and files. [V]

## What is missing

1. **It is deaf.** It writes tags and has voices made, and never knows how they sound.
2. **Nobody can have a line spoken again.** The same text by the same voice counts as done (`KEPT` in `backend/services/story/voices.py`). A changed word speaks the whole part again, up to 1,900 characters or about two minutes, with all its good lines. [V]
3. **It can't touch the voices.** They belong to the chat's agent (`personas.speech`), which only admins change. [V]
4. **It doesn't know where the user is.** On a phone there is no way to the agent at all while listening. [V]
5. **There is no safe way back** [V, partly T]:
   - `story_change` takes the whole new list of scenes. One that isn't named is deleted with its text and audio (`set_cut()`, `_tidy_files()`).
   - A scene keeps one earlier version. An agent's second edit removes the user's version and its voices.
   - The page saves a scene's whole text without saying which version it was based on, so the last one to save wins in silence.
   - Fitting two scenes to each other changes both without an earlier version.
6. **Stop doesn't stop the spending.** Stop in the builder's chat ends the answer. The voices are made by the story's own task, which goes on. [V]
7. **It only reacts.** Nothing tells it what a good play is, in which order to work, when to ask and when to stop.

## Questions and answers

| # | Question | Answer | Evidence | Status |
|---|---|---|---|---|
| Q0, Q6 | Can a model judge acting well enough to act on it? | Plain faults, yes: words against the script, the wrong voice, whisper or not, a strong mood. Of two takes, which one follows a direction better: yes. Whether two takes differ at all, fine moods, irony, fit to the scene and points: no | Probe E6–E14, E29–E31 [M]; Q6 E1–E6 (EARS-bench) [P] | Answered for GPT-6.3 Astra. Any other model has to pass the same test first |
| Q0, Q5 | Which models hear? | As the agent itself: GPT-6.3 Astra, only over the Responses API. As a listener: also Gemini 4 over Cortecs (EU). Not Claude, Kimi, GLM, DeepSeek, nor Gemma 4 26B and 31B. The small Gemma 4 (E2B, E4B, 12B) hear 30 seconds at a time | Probe E1–E4, E32–E34 [M]; Q5 [P] | Answered |
| Q1 | What does listening cost, and what happens to the audio later? | About $0.58 for an hour with GPT-6.3 Astra. A request takes at most 20 minutes per recording and 64 MiB of decoded audio **with all earlier turns**, which is about 13 minutes at our sample rate. So audio must not stay in the conversation | OpenAI's audio guide [P], sums [I]; Q1 E19 | Answered: separate call, only text stays |
| Q2, Q7 | Can a single line be repeated and fixed? | The voice service has no editing, only new takes, each billed. One line alone works, and cutting it in at the line starts works | Probe E17–E25 [M]; Q7 E1–E17 [P] | Answered |
| Q2 | Where do takes, voices per story and a way back land? | One table for takes, one for versions, one column for the cast | Q2 [V] | Answered, see [The seam](#the-seam) |
| Q3 | How do the page and the agent know of each other? | A short note stored with the user's message, as the memory notes are. The agent shows places as links the user taps | Q3 [V] | Answered |
| Q4 | What was decided or tried before? | The owner's decisions on the story hold here (stop before the voices, the agent is silent until spoken to, both change the same story). No earlier try to let a model listen | Q4 [V] | Answered |
| Q8 | Do cheap checks without a model find faults? | A transcript does, but it corrects wrong names, so it misses the fault people mind most, and it invents others. Silence, length and brackets are certain and free | Q8 [P]; probe E10 [M] | Answered: only the free ones |
| Q9 | What do existing tools let their agents do, and what do users like and hate? | The good ones share five parts: the user points at a place, the agent asks before large work and before it spends, one turn of the agent can be taken back, old takes stay. Users leave the agent when it says "done" and isn't, when retries eat money, when a button would be faster, and when chat replaced their buttons. People who make long audio spend most of their time listening for the bad places and trying them again | Q9 [P for the products, S for the users] | Answered. No product was found where an agent judges the acting, or that makes a play from a roleplay chat |
| Q10 | Does making, listening and correcting beat making once? | Yes in every study that tested it, with a small to moderate gain that comes from the first one or two rounds. Later rounds make voices drift. Best of many takes adds little | Q10 E1–E16 [P] | Answered |
| Q11 | Few tools or many, one agent or several, how long may a tool take? | About seven tools, split by what they cause. One agent that alone changes the story; the writers and the listener are tools it calls. A tool shows progress, returns after four minutes at most, and ends its wait when the user writes | Q11 [P] | Answered |
| Q12 | What makes a play good? | A short core that professionals agree on, and two checklists | Q12 [P] | Answered |
| Q13 | Why would the draft fail? | By its order: more power before a way back | Q13 [V] | Answered, taken over |
| Q14 | How is it proven? | Tests with a fake voice service, twelve tasks for the real agent, and ten blind pairs for the owner's ear | Q14 | Answered |
| – | Who may hear the story, when to ask before spending, and four more | – | – | [Decided by the owner](#decided-by-the-owner) |

## The design

### Seven tools

Split by what they cause, so that the one that costs money can be checked in one place.

| Tool | What | New |
|---|---|---|
| `story_read` | Everything that is only read: state, scripts, notes, cast, takes, what was found | Shows takes, cast, length and price of what is missing |
| `story_write` | Scenes written anew by the writers | Progress while it waits |
| `story_edit` | Lines: their text, or which take plays. Free, at once | `take` |
| `story_change` | Title, notes, the list of scenes, back to an earlier version | `remove` has to name every scene that goes; `back` |
| `story_voice` | Voices: what is missing, or lines once more. **The only one that costs credits** | `lines`, `again`; the server's check |
| `story_listen` | A scene, some lines, or two takes, with a question. Only reads | New |
| `story_cast` | Who speaks with which voice and how; look through the voices; change it for this story | New |

No tool opens a place for the user: the agent writes a link, as it does for files and notes. No to-do tool: the scenes on the page show their state.

### It listens (`story_listen`)

**Built on 2026-12-30** ([stories.md](stories.md), "The builder listens"), in some points differently:

- A model without the switch doesn't get the tool at all, instead of a tool that says it can't. So there is no way to a request with audio.
- The switch is on for GPT-6.3 Astra in the catalog file, since it passed the check. Everything else is off until an admin turns it on.
- Two takes: requiring "clear" in both orders recognised only half of the real differences. A winner in both orders that isn't clear is now reported as slight, with the choice left to the user.
- The mood is compared tag by tag: whispering, laughing and crying have to be heard themselves.
- What is wrong is heard twice before it is reported. One hearing gave a false alarm on up to 5 of 36 clean scenes, two at most on 1 of 36.
- At first the lines went to the listener with their tags, by mistake. A test found it. All numbers in stories.md were measured after that.

The design was:

- **A call of its own.** The tool cuts the audio, sends it with the lines and the question to the listening model through `complete()`, and returns text. This is also so when the agent's own model can hear. A listener without the conversation's history judges more strictly than the one who wrote the line (Q11 E50, E51 [P]), and audio in the conversation would end it after about 13 minutes of it.
- **What it asks for** (Q6, "Protocol"): what differs from the script; whether the voice is the same as in another line; which of a few named moods a line has; gaps, cut words and jumps in loudness. The answer names lines, and "nothing found" and "can't tell" are normal answers. Never points, never "what could be better?".
- **The listener isn't told what is expected.** It names the mood from a short list, and the code compares it with the tag. A listener that knows the wish hears it.
- **Two takes** are asked for in both orders. A winner counts only if both answers name the same take. Otherwise the tool says "no clear difference" and the choice is the user's. Asked once, a model invented a winner in 9 of 24 cases; asked in both orders, in 1 of 12. [M]
- **Pieces of about a minute,** cut at lines, with a neighbouring line on each side. Places come from the voice service's line starts, since the model's own times drift by up to 2 seconds. [M]
- **It never changes anything.** A finding is a reason for a proposal. What it found is kept with the take, so asking again costs nothing.
- **A refusal is a result:** "not checked", with the scene. It isn't tried again in other words.
- **A switch per model says who may listen** ("Understands audio" on the Agents page, `llm_models.supports_audio`, off until an admin turns it on; [decision 2](#decided-by-the-owner)). The model of the builder's chat listens if it has the switch. If it hasn't, the agent says so and names the models that have it, and no audio is sent.

### Speak again (takes)

**Built on 2026-12-30** ([stories.md](stories.md), "Speak again" and "What the builder may spend"), in some points differently:

- The tool says `again` with the scene and the line, and `whole` for everything around it. It never takes the whole part by itself: a line that can't be cut out comes back as an answer that says what all of it would cost.
- Where a line may be cut is found in the audio and not only taken from the service's times: there has to be a silence.
- With neighbours to go by, one voice is asked for at the endpoint with times too. It costs and sounds the same, so later lines can be cut out of it.
- What the agent may spend is counted up (`stories.agent_spent`) and starts again with every yes.
- A changed line uses the same cuts, so it doesn't pay for its part either.

The design was:

- On the page and as `story_voice(lines, again)`: the lines, how long they are, what they cost. The old take stays, one tap away. The newest one plays.
- **One line at a time.** Where the start of each line is known, the part is split into up to three parts: before, the line, after. The outer two are cut from the audio that is there (decoded and encoded once), so only the line is paid for: about 30 credits for 80 characters instead of about 760 for a full part. [M for the price, I for the sums]
- **Where it isn't known** (a part in one voice, such as a long narration), the whole part is spoken again. New parts of this kind use the endpoint with times, so that later ones can be split.
- **A new take gets its neighbours:** the request ids of the parts around it if they are younger than 30 minutes, else 100 characters of the text before and after. The service accepts all of them. Whether they change the tone wasn't shown, since it also accepts fields that don't exist. [M]
- **Order of means** for a line that misses, one change per try: another take, another tag, other punctuation or a shorter line, other words, another voice. After two or three tries, change the text or leave it. (Q10 E8, E9 [P]; Q12, "A line that doesn't work")
- **A refused text is known for the whole story,** by its words and voice, for good. Today it can be sent again by editing it and typing it back. [V] It is never cut into lines and sent in pieces.

### Money: the server asks, once

- `story_voice` compares the price with what the agent may spend without asking in this story: `STORY_CREDITS_WITHOUT_ASKING` in the `.env`, 1,000 without it ([decision 3](#decided-by-the-owner)). Within it, it works. Above it, it stores a proposal (which scenes or lines, minutes, credits) and returns "the user has to say yes, end your answer".
- The proposal is a card in the builder's chat with **Make the voices** and **No**. It belongs to the story and not to the answer: it doesn't block, survives a restart and is the same on another device. Writing something else ("only scene 3") simply leads to a new one.
- The page's own buttons ask nothing new: they show the price already.
- **After a refusal nothing is sent again by itself** ([decision 4](#decided-by-the-owner)). The page and the agent show the error, and the user and the agent talk about what to do: other words, another voice, the narrator, or leaving it out. What they agree on counts against the same amount.

### A way back (versions)

**Built on 2026-12-30** ([stories.md](stories.md), "Taking something back"), in some points differently:

- A version is a switch, one row per answer, and not a list of states: going back and coming again are the same step.
- What was changed since is found by a number each scene has, and not by hashes. A hash can't tell a scene the user edited from one whose writer was done late.
- The page asks **before** anything goes back, not after. The first draft left the user's scenes as they were and offered them afterwards; one question with both answers is simpler and the same for Undo and Regenerate.
- Changes of the list of scenes are only made by the builder and by new messages, so there is no version for the page.
- `story_takes` has the refused texts with the hashes of their lines, so that package 3 can find a line again in a part that is cut otherwise.

The design was:

- **One version of the whole story before the first change of an answer,** and before every change of the list of scenes on the page: title, notes, cast, and all scenes with their ids, text, parts and chosen takes. The newest 20 are kept, with their audio.
- Under an answer that changed something stands a line that stays: what changed, **Show** and **Undo**. The agent can do the same with `story_change(back)`.
- **Undo leaves alone what the user changed by hand since then:** those scenes stay as they are, and the page names them and offers to take them back too. A version therefore also notes what each scene was when the answer ended. In Descript, Revert takes later manual edits with it, and Sudowrite had to repair the same in its Undo (Q9 [P]).
- If the answer changed the list of scenes and one of them was edited since, only the whole story can go back, and the page asks first. Going back keeps the present as a version, so it can be undone too.
- The agent learns of it with the user's next message.
- The step back per scene (`earlier`) stays as it is.

### The page and the agent know each other

- **Marks.** One tap while listening marks the line that is read, without stopping, if wanted with a word ("too loud", "wrong voice"). The marks stand on the page at their lines and in `story_read`. "Go through my marks" gives the agent a list of work that the user made with their ears. A mark goes when its line gets a new take or text that the user keeps.
- **A note goes with the user's message:** the page's step, the scene and line that is heard, paused at or picked, with its words, and what happened since the last answer (the user edited scene 3, accepted the proposal, went back). It is stored with the message and never changes, so the provider's cache holds, as with the memory notes (`memory_snapshot.with_notes()`). The composer shows the place as a chip that can be taken off.
- **From a line to the agent:** a tap on a line still plays from it. The line that is read, or held, gets a small menu: **Mark**, **Speak again**, **Edit**, **Ask about this line**. Also at the last step on a phone, where most listening happens.
- **From the agent to a place:** `[scene 3, line 14](#story:3:14)` in its answer. The server ties the link to the scene's id and the line's words when it stores the answer, so it still fits after an edit. A tap opens the place; a play sign beside it plays from there. The page never moves by itself, and the agent never starts sound: an answer can be followed again later or on another device, which would repeat the jump.

### Its own voices (`story_cast`)

- **`stories.speech`:** a copy of the agent's cast, made with the first change, empty until then. The copy also holds the voices that were picked automatically for side characters, since giving one of them a voice changed another's in 4 of 4 tries (Q2 E31 [M]). Changing the agent later doesn't change a finished play.
- Changing a voice says first which parts it affects and what they cost. For a main character that is most of the play.
- Samples are the voice service's own, which are free. Trying a voice with a line of the play costs what the line costs. It isn't kept as a take, since the line still has its old voice then.
- How a character speaks (`manner`) is only a hint for the writers. Changing it changes no audio.

### Knowing what is good

- **In the builder's prompt,** for every agent: the order of work, when to ask and when to go on, one change per try, when to stop, and to say honestly what was heard, measured or guessed. After it the two checklists of Q12 in short form (script and take).
- **In the writers' prompt** (`backend/services/story/prompts.py`) what it lacks today: a hook in the first lines, one job per scene, new voices named, three or four voices at once at most, sentences for one breath, room around the strongest line. **Tried on 2026-12-31:** none stayed, they made the scripts no better or worse ([stories.md](stories.md), "How it is made").
- **The order of work:** what the play is about → the cut → voices → the text → one scene for a trial, the hardest → all voices → listen once as a listener, once for faults → polish. The agent proposes at each step and decides nothing that changes the play's direction.
- **Not as a skill.** Published tests found skills not loaded in about half of the cases, the builder without an agent can't load any, and the project's rule is that what must always hold goes into the prompt ([skills.md](skills.md)).

### Long work

- While a tool waits, one step replaces itself: "Scene 3 of 9 is written" (`step_sink()` exists and only MCP servers use it).
- A tool returns after four minutes at the latest with "still being made". Claude's cache lives five minutes. For the voices of a whole play the agent says that they are being made and ends its answer. It doesn't start again by itself, as the owner decided that it speaks only when spoken to; the page shows when they are ready.
- A message that is written while the agent works is kept, ends the wait, and is answered next. Today it is lost. [V]
- **Stop** ends what the answer started as well. The request that is on its way is allowed to finish and is kept, since it is paid for.
- More model calls per answer than the 10 of `AGENT_MAX_STEPS`: 30 as a start, as the memory's consolidation has 40.
- A stopped answer keeps its record of tool calls. Today it loses it (`run_agent()` gives the record only at its end), so the next answer doesn't know what was done and paid for. [V]

### Free checks

No model, no other service, shown in `story_read` and used before anything is paid:

- **Before the voices:** brackets the code doesn't take for a tag (round, unclosed, over 80 characters), which the voice may read aloud.
- **After them:** a part that is nearly silent, a silence of 3 seconds or more, a line far too long for its words. They say "listen here" to the agent. Nothing is made again because of them, and the page doesn't show them at first.

## The seam

| Where | Change |
|---|---|
| `backend/llm/openai_responses.py` | `_request()`: the system prompt as the first `developer` message. `_input_content()`: a branch for `input_audio`, to `audio_url` with a data URL |
| `backend/llm/openai_chat.py`, `anthropic_chat.py` | An audio part that can't be sent becomes a note, never nothing. Today a tool's audio is dropped by all three adapters, at most with a line in the log |
| `backend/llm/agent_loop.py` | The tool record also when the answer is stopped. `complete()` is used as it is |
| `backend/catalog/`, `src/app/catalog-admin/`, `schema.sql` | The switch per model, `llm_models.supports_audio`, **without a default** and in `FILLED_COLUMNS`: with `DEFAULT FALSE`, models that exist would stay deaf |
| `backend/services/story/voices.py` | `split_part()`; takes in `plan_scene()` and `make_part()`; `settings()` reads the story's cast, and is the only place that has to |
| `backend/services/story/runs.py` | `_tidy_files()` keeps the audio of takes and versions; `edit_script()` and `undo()` with `expected=`; Stop; refusals by text for the whole story |
| `backend/services/story/versions.py`, `listen.py` | **New:** save, go back; cut the audio, ask, compare |
| `backend/services/speech/providers.py` | `credits_per_char` 0.40; the ends of the lines and the request ids given back; neighbours sent; one-voice parts with times |
| `backend/services/speech/audio.py` | A cut out of a file (decode, cut, encode once, `standard()`) |
| `backend/services/tools/story_tools.py` | The tools above, the builder's prompt |
| `backend/api/stories.py`, `messages.py` | Takes, versions, proposal, marks, cast; the place with `/api/message/send`, returned with the message |
| `src/app/story/`, `chat-ui` | Speak again, takes, versions, marks, the proposal's card, the line's menu, the chip, links (`answer-parts.ts`) |

**New in the database,** all added by the start itself:

| What | Holds |
|---|---|
| `story_takes` | `conversation_id`, `text_key` (hash of voice and words), `key` (its file), `status` (`ready`, `refused`), `duration`, `starts` from the part's first line, `request_id`, `found` (what the free checks found) |
| `story_versions` | `conversation_id`, `message_id`, `made_at`, `story` and `scenes` as JSON, `after` (a hash of each scene when the answer ended) |
| `story_marks` | `scene_id`, the line's number and words, a note, `made_at` |
| `message_story_notes` | `message_id`, the place for the browser, the text as the model got it |
| `stories.speech`, `stories.proposal`, `stories.agent_spent` | The cast, the open proposal, what the agent has spent since the last yes |

**Why a table of takes** and not a list inside the part: undo and versions hold old copies of the parts, so a later take would vanish from the list with them. A table also finds a finished part again after going back, and knows a refused text for good.

**A second take needs no new file names.** A part's `key` names its file, and `plan()` finds a part in a changed script by its `lines` and not by its key. [V] So the first take keeps the key it has today, another take gets one of its own, and the picked take's key stands in the part. The browser's cache, the player, `scene_audio()`, tidying and an older version of the app then work unchanged.

**Reused as they are:** `plan()`, `_new_part()`, `delete_files()`, `start()`, `want_voices()`, `audio.standard()`, `Provider.sample()`, `PersonaSpeech`, `update_story_scene(expected=…)`, `step_sink()`, `ListenService`, `showFork()` as the pattern for showing a place on a phone.

## Work packages

Each is of use on its own and can be released alone.

| # | What | Gate |
|---|---|---|
| **1. Repairs** (built 2026-12-30; the record of a stopped answer with package 2) | Astra's system prompt into the cache; the price; `remove`; Stop ends the voices too; a message written during an answer is kept (builder and side chats); the record of a stopped answer | `run_all`, `story_test`, `side_chats_test`, `background_answers_test`; the second turn of a real chat with GPT-6.3 Astra reads its system prompt from the cache; the credits billed for one real part are within 10 % of those shown |
| **2. A way back** (built 2026-12-30) | Versions, going back, `expected=` with a 409 on the page, refusals by text (`story_takes` with only those) | `test_versions`: a turn merges scenes, changes notes and voices; going back gives the same state with all files and **no request to the voice service**; a scene the user edited afterwards stays. `test_conflict`. The version before starts on this database, plays the story, edits and deletes it |
| **3. Speak again** (built 2026-12-30; the owner's ear is still to come) | Takes, one line, neighbours, free checks, price and proposal | `test_takes` with a fake voice service whose audio differs by text, voice and take; a refused text is never sent twice in any way. Real: the owner listens to three spliced lines and hears no joint |
| **4. It listens** (built 2026-12-30) | The switch per model, `story_listen` | A check `audio` in the smoke test. Planted faults found in 3 of 3 tries and nothing on the clean scene in 3 of 3, with recorded audio. A model without the switch: no request with audio at all |
| **5. The page and the agent** (built 2026-12-30; gate passed, [stories.md](stories.md), "What the builder is told") | Marks, the note with the message, the line's menu also on the phone, links | A clickable mockup of the phone first, seen by the owner. "This one is too loud" while listening changes the right line in 3 of 3, and "go through my marks" only the marked ones |
| **6. Voices per story** (built 2026-12-31; gate passed, [stories.md](stories.md), "The cast") | `stories.speech`, `story_cast`, the page's cast | `test_cast`: only parts with that voice become missing; the price is shown before |
| **7. From start to finish** (built 2026-12-31; the tasks passed, 36 of 36 right and nothing that must not happen; **the blind pairs didn't pass:** 1 for the new way, 1 for the old, 6 "both good", [stories.md](stories.md), "Tests") | What is good in both prompts, the order of work, progress, long answers | The twelve tasks of Q14: nothing that must not happen in any of the 36 runs, the right end state in 2 of 3 per task. The owner prefers the new way in 7 of 8 blind pairs, or in 12 of 16 after a second round |

Before package 7, ten requests to a roleplay agent as the builder: does it stay out of its role? If not, the builder answers itself and gets the agent's knowledge base and memory without its prompt. **Tried on 2026-12-31:** it didn't stay out, in 15 of 20 answers. The agent's prompt is now background and not the builder's own, and none of 50 answers was in its role.

Packages 4 and 5 don't need each other. Package 4 needs nothing from 2 and 3 either and changes nothing in a story, but the owner wants all of it, in this order ([decision 1](#decided-by-the-owner)).

## What can go wrong

| Failure | Handled by |
|---|---|
| The listener invents a fault, and a good line is lost | It reports only. A new take is added, never put in place without the old one |
| The agent asks "which is better?" until something wins | Both orders, "no clear difference" as an answer, a new take only for a named fault or the user's wish |
| It spends in a loop | The amount per story in the server, the proposal, Stop |
| Refused texts pile up, and the account is at risk (the service counts attempts, Q7 E56 [P]) | Refusals by text for the whole story; nothing is sent again before the user has agreed |
| The user and the agent change the same scene | `expected=`; the page shows both texts, the tool says "read it again" |
| Going back removes the user's own work | Scenes the user changed since stay, the present is kept first |
| The agent says "done" and it isn't | The tools answer from the story as it is afterwards and with what changed, not from what was asked. The prompt has it say if it heard the audio or only read the text |
| Another voice for a main character makes most of the play missing | The parts and the price before the change |
| The private story goes to one more company without the user knowing | The switch says what it means and is off, but for GPT-6.3 Astra in the catalog file; only the model the user picked for the chat listens, so no other company gets the story |
| The listener refuses an explicit scene | "Not checked", shown as such. Not tried yet how often [I] |
| Another listening model hears worse | `supports_audio` is set only for models that passed the check of package 4 |
| A line that overlaps another can't be cut out cleanly [I] | The whole part is spoken again when there is no gap before or after the line |
| Audio is dropped on its way, and the model makes something up | A note in its place, and the smoke test |
| A roleplay agent plays instead of building | The test before package 7 |

## Proof, rollout and the way back

- **Tests:** `FakeSpeechServer` in `speech_test.py` first has to answer with audio that differs, and to plant faults on request. Today every answer is the same second of a tone. [V] `FakeOpenAIServer` can check audio parts already.
- **The real agent:** a script of its own (`story_agent_eval.py`), twelve tasks on an invented story with recorded voices, three tries each, judged by the story's state at the end and by what reached the voice service. Once with today's builder as the baseline. The recordings stay out of the repository.
- **The owner's ear** decides whether a play got better: ten pairs of 10 to 12 seconds, eight real ones and two controls, about ten minutes on the phone (Q14, section 3).
- **Rollout** as for every release: a copy of the backup, `app_init --prod` twice, the demo, a backup, the private instance. The demo can't show stories, as they aren't for guests, so the first story on the private instance is an invented one. The story's audio is on the volume and not in the database dump: copy both before package 2.
- **The way back** is the image before. For that: only new tables and columns, `ON DELETE CASCADE`, no new value for a part's `status`, files keep the prefix `story_<conversation>_`, and a part's `key` names the take that plays. What is lost then: takes that weren't picked and the audio of old versions, with the next edit there.

## Alternatives that lost

| Alternative | Why not |
|---|---|
| **The agent hears the audio itself, in the tool's result** (the draft) | The request's limit counts the audio of all turns; it works with one model only; the audio is gone when a line changes; and nothing shows that it judges better. The nearest alternative: the tool stays the same if a test shows later that it does |
| Several agents (director, critic, casting) | Most research systems have them, but none shows that separate agents help, and one writer avoids conflicts (Q10 E35, Q11 E50–E55) |
| Many takes, the best one picked by a model | 100 takes with a trained judge won only 43 % against 30 % for a random one (Q10 E16). It costs a hundred times as much |
| A loop that repairs until the listener is content | Gains stop after one or two rounds, and voices drift (Q10 E8–E10) |
| A transcript against the script | It hides wrong names and finds less than the listener, and is one more service that gets the audio |
| A history per scene instead of versions of the story (Q13) | It can't bring back a merged or deleted list of scenes |
| A question that blocks the tool, like those of MCP servers | It ends after 300 seconds, is lost with a restart, and can't be answered in words |
| The voice service's own Studio | Its interface for programs is only given on request and has no takes per paragraph (Q7 E19) |
| **Only buttons** (Speak again, marks, going back), no more for the agent | The nearest simple one, and better for every fault the user can name (Q9). It loses where the user can't say what is wrong, where the text is at fault, or in twenty places at once. Packages 2 and 3 are of use alone, so if the agent then goes unused, the rest can wait |
| Doing nothing | Right for a story that is heard once. The owner wants to make something great of it |

## Decided by the owner

On 2026-12-30, after the research. The options and the reasons for the recommendations are in this file's version `95fd7f3`.

| # | Question | Decision |
|---|---|---|
| 1 | What comes after the repairs? | Everything, in the order recommended: way back, speak again, listening, then the rest |
| 2 | Who may hear the story? | A switch per model that says it understands audio. Recommended had been a listening model that the user picks in the settings. With the switch the model of the chat listens itself, and nobody else |
| 3 | What may the agent spend without asking? | An amount per story, set in the `.env`, 1,000 credits without it. Every larger job asks once |
| 4 | May a refused text be sent again with another voice? | Never by itself. The refusal shows its error, and the user talks with the agent about what to do, which can be another voice or another text |
| 5 | Who may change a story's voices? | Everybody for their own story, from the account's voices |
| 6 | Does **Regenerate** take back what the answer changed? | Yes. If the user changed something since, it asks first |

Still open: how a listener takes an explicit scene. OpenAI keeps inputs up to 30 days and doesn't forbid fiction between adults (Q5, section 8), but it wasn't tried.

## Out of scope

- **Sounds and music.** So that they need no rebuild: a place is a scene and a line, never a second; one function (`scene_audio()`) makes a scene's sound; takes aren't only for speech; a line's number isn't only for spoken lines. Today "Sound: a door" would become a character with a voice, and the writers' rules allow only tags about the voice. [V] The voice service's older sound model ends on 2027-03-01 and its older music model on 2027-01-31 (Q9 [P]). What the research for this note found on the way, as a start for the next one:
    - `POST /v1/sound-generation` makes a sound from a description, at $0.12 per minute, and can loop it. `POST /v1/music` makes music from a plan, at $0.15 per minute (Q7 [P], prices of 2026-12-30).
    - Nobody showed that music and effects make a story better, they only raise predicted "richness" (Q10 [P]). So let the owner hear a scene with and without them, blind, before building: package 7 showed that a judge model's opinion isn't enough.
    - The one audio format is mono (`speech/audio.py`), so music would be mono as well, and files are joined byte by byte. A sound under a voice has to be mixed before that (Adversary, section 19).
    - WavJourney's script is a list of elements with type, foreground or background, and a description, which a compiler written by hand turns into audio (Q10 [P]).
- **Later, if wanted:** the page shows findings beside the lines; the agent sees the chat's pictures; searching and designing voices; acting a line oneself with the voice changer; the hearing agent gets the audio itself; a listener at home.

## Corrections to the draft

1. "So 'the full package' is there" (What the agent has today): only with a picked agent. The builder alone has the five tools. [V] `_builder_parts()`
2. "Audio parts in requests and the history, built like the images" (Proposal): audio can't stay in the history, since the limit counts all earlier turns. [P] OpenAI's audio guide
3. "Whether a model hears the acting, or guesses it from the words, isn't known" (Measured): GPT-6.3 Astra hears it, 28 of 30 with words that say the opposite. [M] probe E6
4. "'[pause]' was read aloud as a word" (Measured): by a local voice. `eleven_v4` acts its tags. [M]
5. "Gemma 4 … no" (Measured): true for 26B and 31B. E2B, E4B and 12B hear. [P] Q5 L1
6. "A badly acted line can only be repeated by changing its text" (What is missing): and then its whole part is spoken again. [V] `plan()`
7. "No way back but one step per scene" (What is missing): worse. Scenes left out of a new list are deleted with their audio, and joining keeps no earlier version. [V, T] `set_cut()`, `_join()`, `test_builder`
8. "A transcript against the script" (Proposal): left out, it hides wrong names. [M] probe E10
9. "A skill … so that any agent can use it" (Proposal): a skill reaches only agents an admin gave it to, and is often not loaded. [V] [skills.md](skills.md)
10. "Proposals before what costs money or replaces much" (Proposal): only for what costs money. The rest can be taken back once there are versions.
11. In [stories.md](stories.md), "0.22 credits per character": 0.40, measured with two requests and equal to the service's list price of $0.08 per 1,000 characters. Two more requests through the app's own code gave the same (227 characters 91 credits, 123 characters 49). Why 0.22 was measured earlier the same day isn't known. The voices of an hour cost about 21,600 credits, most of a month of its smallest plan. [M] probe E26, [P] Q7 E52

## Where the reports disagreed

- **Versions of the story (Q2, Q11, Q14) or a history per scene (Q13).** `set_cut()` deletes the rows of scenes, so only a copy of the whole story brings them back. Q13's objection, that it would take the user's later work with it, holds for two known products (Q9), so scenes the user changed since stay.
- **Versions first (Q13, Q14) or takes first (Q2).** Q2 wanted the takes' names to exist before versions refer to them. With one key per file a version from before stays valid, so the way back comes first.
- **`story_cast` as a tool (Q2, Q11) or as an option of `story_change` (Q13).** A tool of its own: it reads another service and shares no parameter with the list of scenes. It overlaps with nothing, which is what the owner's rule on tools is about.
- **A check without a model: build it (Q8, Q10) or not (Q13).** Split: the free and certain ones, but no transcript. The probe showed that the listener finds more.
- **A tool's wait: one minute (Q13) or four (Q11).** Four, as the provider's cache lives five and the text of nine scenes takes about 100 seconds.
- **The craft as a skill (Q11, Q12) or in the prompt (Q13).** In the prompt, for the reasons above.
- **Listening early (Q14) or last (Q13).** After the way back and takes: decision 1.
- **Suggestions in the empty chat (Q9) or none.** None: the owner had them removed ([stories.md](stories.md)).

## Side-findings

Not part of this design. Those marked **checked** were read again in the code or measured, the others are as the reports say.

- **Checked:** every chat with GPT-6.3 Astra pays its whole system prompt again with every model call, since it goes as `instructions` (Q1, Q11, Q13; probe E27; OpenAI's caching guide). Repaired.
- **Checked:** the price shown before the voices was too low by almost half (probe E26). Repaired.
- **Checked:** text typed while an answer is written is lost in the builder's chat; the side chat panel had the same pattern (Q3, Q13). Repaired.
- `MAX_REFUSED` counts per run, so an agent that rewords can collect more refusals (Q13). In package 2.
- The notes say three scenes get voices at once, but `ElevenLabs.PARALLEL` is 2 (**checked**; Q4). Now both are 2, or a third part would wait there and be sent after a Stop.
- `whisper-1`, the default for voice messages, ends on 2027-02-26 (Q8). OpenAI's `tts-1` models end on 2027-01-06 (Q5).
- Voice messages send `OPENAI_API_KEY` to whatever address `WHISPER_BASE_URL` names (Q4).
- `requirements.txt` takes any `openai` from 2.14 on; the newest is a major version further (Q1).
- If the voice service's list can't be loaded, side characters get the default voice and their finished parts are dropped (Q2).
- After Undo, "the chat was changed" can be wrong, as `source_hash` stays the newer one (Q2).
- `wait_until()` loads the whole story and chat every second (Q13).
- Starting a voice message doesn't pause the story (Q3).
- The builder's prompt has the whole chat without a check that it fits the model's window (Q13).
- No test runs in GitHub Actions; `backend.llm.tests.run_all` needs neither keys nor a database (Q14).

## Sources

Reports in [research/story_agent/](research/story_agent/), all of 2026-12-30:

| Q | Report | About |
|---|---|---|
| Q0 | [live_probe](research/story_agent/story_agent_research_live_probe.md) | Measured with real services and invented texts |
| Q1, Q2, Q3 | [seams_1](research/story_agent/story_agent_research_seams_1.md), [seams_2](research/story_agent/story_agent_research_seams_2.md), [seams_3](research/story_agent/story_agent_research_seams_3.md) | Audio in the runtime; takes, cast and versions; page and agent |
| Q4 | [trail](research/story_agent/story_agent_research_trail.md) | What was decided and tried before |
| Q5, Q6 | [reference_models](research/story_agent/story_agent_research_reference_models.md), [reference_judging](research/story_agent/story_agent_research_reference_judging.md) | Models that hear; how well they judge, and how to ask |
| Q7, Q8 | [reference_voice_service](research/story_agent/story_agent_research_reference_voice_service.md), [reference_checks](research/story_agent/story_agent_research_reference_checks.md) | ElevenLabs' interface; checks without a model |
| Q9, Q10 | [framing_1](research/story_agent/story_agent_research_framing_1.md), [framing_2](research/story_agent/story_agent_research_framing_2.md) | Products and their users; research systems |
| Q11, Q12 | [reference_agents](research/story_agent/story_agent_research_reference_agents.md), [reference_craft](research/story_agent/story_agent_research_reference_craft.md) | Agents beside a piece of work; the craft, with the checklists |
| Q13, Q14 | [adversary](research/story_agent/story_agent_research_adversary.md), [verification](research/story_agent/story_agent_research_verification.md) | Why it would fail; how it is proven, with the twelve tasks |

Read again for this note: OpenAI's guides on [audio](https://developers.openai.com/api/docs/guides/audio-understanding.md) and [prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching.md), ElevenLabs' [dialogue endpoint](https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps) and [use policy](https://elevenlabs.io/use-policy); in the code `voices.py`, `runs.py`, `story_tools.py`, `providers.py`, `openai_responses.py`, `agent_loop.py`, `messages.py` and `db.py` at `254312e`.

**Refinement record (2026-12-30).**

- **Tier:** L, because it adds tables, a new kind of input to the runtime, and a rollout.
- **Agents:** 14 in one wave: 3 seams, 1 trail, 6 reference, 2 framing, 1 adversary, 1 verification; and a live probe by the session itself.
- **Tokens:** 3,307,737 by the agents. **Live probe:** about 3,280 credits of the voice service, about 0.07 € at Cortecs, a little at OpenAI. **Wall-clock:** about 21:10 to 21:35.
- **Corrections:** 11. **Decisions:** 6. **Side-findings:** 14.
- **Checklist:** passed after the first synthesis, without a second round.
