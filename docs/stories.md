# Stories from chats

A roleplay chat retold as an audio play: a model reads the whole chat, cuts it into scenes, rewrites each one, and the voices of [reading aloud](read_aloud.md) speak it. **Make a story** in a conversation's menu opens the story's page (`/story/<conversation>`). Built on 2026-12-30, not for guests.

It replaced a first version that read a chat message by message. That sounded like a chat: messages take turns, answer each other late and tell the same thing from two sides. A story doesn't, so the chat is the source here and not the text.

## Decided with the owner

- **Scenes, not messages.** A new scene begins where the place, the time or the situation changes, also in the middle of a message. What isn't part of the story (planning it, wishes to the model) is in no scene.
- **The writer is free:** it merges, moves and rewords. **Close to the chat** in the start dialog keeps the spoken words instead.
- **It stops before the voices**, since those cost credits of the voice service. The start dialog can turn that off.
- **The user and an agent change the same story:** on the page with buttons, or by telling the builder beside it.
- **All scenes at once, then joined.** At first they were written one after the other, each with the last four lines of the one before. That took minutes for little: the owner's idea was to write them at the same time and then write the end of each and the start of the next together. It also reads better, since the model sees both sides: scenes on their own all begin by saying the place and time again.
- **An introduction only where something was skipped.** At first every scene began with where and when it is, so one night in one room had five of them. A long scene is only cut for the writing and the voices, and the listener shouldn't notice.
- **The narrator tells the user's actions** in the third person, and their character has a voice of its own ("Your character" in the agent's settings).
- **The page is like a chat:** the scenes are its content, right on the background, and the builder is a side chat like any other, which says nothing before the user does.
- **Listening is the last step** and not a player that opens over the page: the whole audio with its text, the scenes and a download.
- **How loud somebody speaks has to fit the place.** In the first sample a character whispered at a market, so the writer's rules now say when a whisper is one.

## How it is made

One story per conversation (tables `stories` and `story_scenes`, and for the way back `story_versions`, `story_takes` and `message_story_notes`). One task per story (`backend/services/story/runs.py`) does whatever is still to do, step by step, and reads the story anew before each:

1. **Cut:** title, name of the user's character, and the scenes with their first and last paragraph, and whether each goes straight on from the one before (`story_scenes.goes_on`, below).
2. **Notes:** what every scene's writer has to know, since each scene is written on its own: people, what happened before, threads, arc, tone.
3. **Text:** all scenes that are `todo` at once (six at a time), each with the notes and what happens in the scenes around it.
4. **Transitions:** where two scenes meet that were written without each other, one request writes the end of the first and the start of the second together (below).
5. **Voices:** of the scenes that want them (`voice`), two scenes at once, as many requests as `ElevenLabs.PARALLEL` lets through (the Starter plan takes three, its answers say so: `maximum-concurrent-requests`). A scene's parts, and scenes that go straight on, are made one after the other, each with the ones before as a reference for the tone (`previous_request_ids`).

So everything else only changes the story and starts the task: an edit, a rewrite, a retry, and going on after a restart are the same. The app can be closed. A story that is `running` without a task was interrupted by a restart, and **Go on** continues it.

- **Every request begins the same** (`prompts.py`): the system prompt and the whole chat with a number per paragraph (`[12.3]`), then what is wanted. So the provider's cache has the chat from the second request on, and every writer knows the whole story. A chat that doesn't fit the model's window is the error `too_long`.
- **Transitions** (`prompts.join_request()`): the model sees both scenes whole and may change up to six turns at the end of the first and at the start of the second, never more than half of a scene, so all of them can be joined at once. `story_scenes.seam` says what is still to be joined: `both`, or only one side (`end` of the scene before, `start` of this one) because the user edited the other one meanwhile, and what they wrote stays. If the model refuses or answers something else, the scenes stay as they are, without an error. A scene that is written anew alone is told how the one before ends and how the next one begins, so nothing has to be joined.
- **A scene that goes straight on** (`goes_on`: the same people, nothing skipped, also when they walk into the next room) is the same scene for the listener. Its writer and the joining step are told to leave out any introduction, there is no pause before it (`voices.pause_after()`), and its voices are made after the scene before with that as a reference for the tone. Only a scene after a jump says where and when it is. The page shows "goes straight on", and the builder can change it (`story_change`, `goesOn`), which only writes the two edges anew. `NULL` in stories from before this: the models judge it themselves.
- **Too many requests at once** (429) end nothing: that request waits and is made again (`BUSY_WAITS`, about ten minutes in all). Cortecs sets the highest possible cost of every running request aside (`in_flight_budget_exhausted`, "Credits reserved by other requests"), so with little credit left only one or two run at once, and a story takes about as long as one scene after the other.
- **What a model wrote is only kept if the scene is still the one it was asked for.** What the user changes meanwhile stays.
- **More rules don't make a better script** (2026-12-31). Six rules of the craft were tried in the writers' prompt, on two invented chats, each version against the old one by a judge that didn't know which was which, in both orders. None stayed:
  - All six together were worse in 5 of 6 comparisons. "One job per scene, room around the strongest line, at most four voices" took out what makes a scene alive.
  - "One thought, one breath" and a hook in the first lines made no difference beyond chance.
  - "Nobody speaks before the listener knows who it is" was easier to follow in 19 of 20 comparisons, so it was in for a day. But the writers then announced voices everybody knew ("comes Wenzel's voice", 11 times in 10 plays, before once), also in the last joke, which lives from the surprise. There the owner preferred the old way without knowing which it was. Only for somebody's first words, the rule lost to the old prompt, 3 to 13.
  - The judge is noisy: the same prompt written twice also "won" 4 to 1. So compare a change of this prompt with a second run of the old one, never with one alone, and listen to the result.
- **Is it a script?** A model that refuses says so in a few sentences, which would be read aloud in the scene's place. So an answer without turns, or a tiny one next to its part of the chat, is the error `refused` with the model's words, and the other scenes go on.
- **A rewrite** keeps the old text until the new one is there, and **Undo** goes back to it (a second one takes that back). An edit does the same.
- **The chat goes on:** the page says how many messages are new. **Add to the story** cuts only those; the last scene can grow. If messages of a scene were changed since it was written, the scene says so, and nothing is made anew by itself.
- **The model** is the conversation's, or one picked in the start dialog or the page's menu.

## Voices

`voices.py` cuts a scene's script into parts, as much as the service takes at once (ElevenLabs: 1,900 characters and 10 voices). Every part is an MP3 of its own, `FILES_DIR/story_<conversation>_<key>.mp3`, named by what is said and by whom.

- **A changed line only makes its own part again.** The others keep their audio.
- **A refused part is never sent a second time,** in no scene of the story, since a service can count refusals against the account. The text has to change first, or the part is left out (**Leave them out**). The scene plays without it meanwhile.
- **After three refused parts in one run it stops** (`refused_often`). **Make the voices** goes on with the others. It stops at once for what would fail everywhere: `key`, `quota`, `voice`, `unavailable`.
- **What it takes** is shown before: minutes, credits (0.40 per character of the script with its tags, the list price of `eleven_v4`, measured again on 2026-12-30; it said 0.22 before), and for admins how many are left.

## Speak again

**Speak again** in a line's menu (below), with its price. The line gets another take, which plays at once, and the one before stays: `‹ 1/2 ›` goes from take to take, for free. The scene can be heard as it was while the new take is made. The builder does the same with `story_voice` (`again`) and `story_edit` (`takes`).

- **Only the line is paid for.** ElevenLabs gets up to 1,900 characters at once, but it also says where each line begins, so the part is cut into what is before, the line and what is after (`voices.split()`, `audio.cut()`). The cuts are in the silence between two lines and on the borders of the MP3's frames, and the start that every MP3 encoder adds is taken off again, so the joints are silent and the pauses keep their length to within 26 ms. The new take gets the same silence at its ends as the old one (`audio.fit()`).
- **A line that can't be cut out** has no silence beside it, or a service that doesn't say where lines begin. Then everything that was spoken with it is offered instead, with that price. The page often knows this before the tap (`cuttable`). When it doesn't, the server answers `whole` and the page changes its offer; nothing is spoken until the user agrees.
- **The new take hears its neighbours** (`providers.Around`): the ids of the requests around it, if they are younger than 30 minutes, else 100 characters of the text before and after.
- **A take belongs to its words and its voice** (`voices.text_key()`, table `story_takes`). A line that is changed and changed back has its takes again, and so has a scene that was taken back. Their files are kept as long as the scene, or a version of the story, says these words.
- **If it fails, the take before stays** and plays on, with the error under the line. A text the service refused isn't sent again: the page offers to edit it or to ask the builder. With another voice it is another text.
- **One changed line** of a part also only makes that line again, if at least half of the part's lines stay. Otherwise the part is made anew, which sounds better than many joints.

**Free checks.** After a part is made the server looks at what came back (`voices._odd()`): nearly silent, a silence of three seconds or more, a line three times as long as its words need. Before, it looks for brackets that aren't tags and may be read aloud (`odd_brackets()`). Only the builder sees both, in `story_read`, as a hint where to listen. Nothing is made again because of them.

## The cast

**Voices**, the card under the notes, lists who speaks in the scripts and with which voice. A tap opens the voices of the account: search by words ("young brit"), female or male, the service's own sample of each (free), a line of this story with the picked voice (costs what the line costs, isn't kept), and how somebody speaks. What the change takes stands there before it is taken. Everybody may do this for their own story; the builder does the same with `story_cast`.

- **The story's own voices** (`stories.speech`, in the shape of `personas.speech`; `backend/services/story/cast.py`). Without it the agent's count. The first change writes all of them down, also those that were picked by themselves for somebody the agent has no voice for, since giving one of these a voice changed another's before. From then on a change at the agent doesn't change this story, until **Back to the agent's voices**.
- **A change makes no audio and costs nothing.** `runs.fit_voices()` goes through the scenes again, and only the lines of that character are without a voice, together with those that can't be cut apart from them. **Make the voices** makes them, with the price as always. A scene that is being voiced goes on if it takes no more than before.
- **The price is exact, not an estimate** (`cast.price()`): the scenes are cut for the new voice without keeping it. That can be far more than what the character says, where its lines can't be cut out.
- **How somebody speaks** (`manner`) is for the model that writes the scenes. It counts for what is written from then on and makes no audio old. The narrator has none, how it tells belongs into the notes.
- **It can be taken back** like any other change, with the notice's **Undo** or later (below, "Taking something back"). The audio with the voice before is still there, so that costs nothing.
- **A voice the account doesn't have** is refused before anything is changed. `story_cast` takes a voice by its id or name, and by the first word of a name if only one has it ("Lily" for "Lily - Velvety Actress").

## What the builder may spend

`STORY_CREDITS_WITHOUT_ASKING` in the `.env`, 1,000 credits without it, for each story (`backend/services/story/budget.py`, `stories.agent_spent`). What wasn't made, since it failed, was refused or was stopped, is given back.

A job over that isn't started. It is kept as a proposal (`stories.proposal`): which scenes and lines, how long, how many credits. The page shows it as a card in the builder's chat with **Make the voices** and **No**; on a phone the builder's button says that something is asked. The proposal belongs to the story, so it survives a restart and is there on every device. A new one takes its place, and lines that say something else by now fall out of it. A yes makes the voices and starts the count at zero again. The builder learns the answer with the user's next message, in the `<story-update>` note.

The page's own buttons ask nothing more: they show their price, and whoever taps them has decided.

## The menu of a line

A tap on a line plays from it. The line that is read, or was tapped, has a menu, among the scenes and at the last step alike (`StoryLineComponent`): **Mark**, **Speak again**, **Edit** and **Ask**, which opens the builder with this line as the place of the message.

**Edit** opens the one line in a dialog, with **Save** and **Save and speak**, which names its price (`PATCH /scene/{id}` with `edit`, `with_line()` in `backend/services/speech/script.py`). It is refused like any edit if the scene has another text by now. A line that has a new take or text says so until it was heard through once.

## Marks and places

**Marks.** While listening, **Mark** in the player marks the line that is read, without stopping. After it a strip offers a reason ("too loud", "wrong voice", …) and to move the mark to the line before or after. A line that began less than 0.9 s ago is taken for a late tap at the line before, unless the user went to that line by hand. The marks stand at their lines, in a list in the player, as a count at the scenes, and in `story_read`. **Give to the builder** sends them with "Go through my marks.", and it takes care of these lines and of no other. A mark whose line has another take or text is ticked, and goes once the user has heard the line through. They belong to the story (`story_marks`, `backend/services/story/marks.py`), so they are there on every device; the page shows one at once and sends it behind (`StoryMarks`).

**Places.** A message to the builder goes with the place the user is at: the line that is heard, that they paused at, or that they ask about. The composer shows it as a chip that can be taken off, and the message keeps it above its text. Typing pauses the audio, so the place stays the one that was meant. Among the scenes there is only a place if something was played during this visit.

**Links.** The builder names a line as `[Scene 3, line 14](#story:3:14)`. The chat shows it as a pill with a play sign: a tap shows the line on the page, the sign plays from there. When the answer is stored, the server keeps which scene and words each link means (`keep_links()`), so it still fits after an edit. The page never moves and nothing plays by itself.

## What the builder is told

A message begins with a `<story-update>` note, if there is something to say (`backend/services/story/told.py`): what changed on the page since the builder's last answer (scenes that were edited, with the lines if they are few, spoken again, taken back, the answer to a proposal), the place, and the marks if the user gives them. `stories.known` keeps how the story was at the end of the last answer, to compare with. The note is stored with its message (`message_story_notes`, the place and the links in `message_story_places`) and never changes, so the history stays word for word what the model saw, and the provider's cache holds.

Tried with GPT-6.3 Astra and ElevenLabs on an invented, recorded scene of 12 lines: "This one is too loud", said at three different lines, changed that line and no other in 3 of 3. "Go through my marks" changed only marked lines in 3 of 3, but for one line that couldn't be cut out: the builder had all five lines spoken with it made again, and now says so. Faults it heard at lines that weren't marked it named, or didn't mention, and left alone.

## The builder

An agent in a chat beside the story. The chat is a conversation of its own (`conversations.story_of`), which only this page shows: the sidebar, past chats, the memory review and the nightly consolidation don't have it. It has a prompt of its own (`backend/services/story/builder.py`) and these tools (`backend/services/tools/story_tools.py`):

| Tool | What |
|---|---|
| `story_read` | The scenes with their state and problems, or scripts line by line with the refused lines, the takes and what the free checks found; also what may still be spent |
| `story_write` | Have scenes written anew by another model call, with an instruction |
| `story_edit` | Change single lines by replacing text, or choose which take of a line plays |
| `story_change` | Title, notes, and the list of scenes: merge, split, move their bounds, delete. Every scene that loses its text that way has to be named in `remove`, or nothing is changed: a scene that was forgotten in the list was lost with its voices. With `back` it takes an earlier change back (below) |
| `story_voice` | Make the voices that are missing, or speak lines again. The only one that costs credits (above) |
| `story_cast` | Who speaks with which voice, how, and what another one would take; look through the voices by words; give somebody another voice or another way to speak, for this story. Makes no audio |
| `story_listen` | Hear a scene or some of its lines, ask something about them, or compare two takes of a line. Only for a model that understands audio (below). Changes nothing |

They change the same story as the page's buttons, and wait for the task, so the builder can say how it went. It says nothing before the user does.

**From start to finish.** Asked for the whole play, it goes in the order in which each step is cheap to change until the next begins: what the play is about, the scenes and notes, the voices, the text, one scene for a trial (the one with the hardest moment), all voices once the user says so, listening, repairs. In one answer it goes at most to the trial. The prompt also has what to look for in a text and in the audio, when to ask, when to stop, and that it says whether it listened, or only read. A scene that was written anew as a whole gets no voices unasked, so that the user can read it first.

**Long work.** A tool waits for the task for at most four minutes (`WAIT_SECONDS`) and then says that the work goes on without it. Meanwhile one step in the chat replaces itself: "Scenes written: 3 of 9", "Voices made: 2 of 6" (`metadata.progress`). An answer may take 30 model calls (`ToolRegistry.max_steps`) instead of `AGENT_MAX_STEPS`.

**What the user writes on the page while it answers is theirs.** A tool that meets a text the user changed since the answer began names the lines, and `story_write` writes nothing until the builder knows them. Before that it shortened a scene and the line the user had just written was gone, in 3 of 3 tries.

**Stop** in this chat also ends the voices its answer asked for (`runs.unwant_voices()`): what the service is speaking right now is kept, since it is paid for, and nothing more is sent. Voices the user started on the page go on, and so does the writing of scenes.

**A message sent while it answers** waits in the field and goes out when the answer is done, or right after Stop ([background_answers.md](background_answers.md)). So does "ask the builder" on a scene. It also ends the wait of a tool: the browser says that a message waits (`POST /api/message/waits`), the tool returns at once, the builder ends its answer in a sentence, and what is being made is made all the same. Nothing new is begun then. Closed, the builder stays on the page unseen, so a message goes out from there too.

Its composer has the side chats' picker. The model is the story's at first, and changing it doesn't change the one that writes the scenes (the page's menu does). Without an agent it is only the builder. An agent the user picks gives it its tools, skills, MCP servers, knowledge base and memory, but not its role (`_answer_parts()`): the system prompt begins as the builder's, and the agent's own prompt comes later as background, in a frame that says what of it counts here (people, places, the world, the user, their language) and what doesn't (who it is, a role to stay in, the form of its answers, what to save). It saves only what the user asks for, whatever the agent does elsewhere.

With the agent's prompt in its usual place, an agent told to stay in its role did the work rightly but answered in character in 15 of 20 answers to ten requests ("Hey Ada, how are you today?", "What do you think of the ending?"). As background: in none of 50.

## The builder listens

A model whose switch **Understands audio** is on (Agents page, `llm_models.supports_audio`) gets the tool `story_listen`. The model picked in the builder's chat listens itself, and nobody else, so the audio goes only to the provider the user chose for this chat. A model without the switch doesn't have the tool, so no request can have audio in it; its prompt says that it hears nothing and names the user's models that do. In `catalog/models.json` the switch is on for GPT-6.3 Astra. A model that is in the database already gets it from the file at the next start, unless somebody has set it by hand.

It works in calls of its own (`backend/services/story/listen.py`), and only what was heard goes into the chat as text:

- **Pieces of about a minute,** cut between lines, with a neighbouring line on each side to compare the voices with. A scene's pieces are heard at the same time.
- **The listener isn't told how a line should sound.** It gets the lines without their tags and names the mood from a list of the scene's moods and a few others. The code compares that with the tags. A whisper, a laugh and crying have to be heard themselves: a frightened line isn't a whispered one.
- **One row per line:** the words, the voice, the mood, the recording. The tool names the lines where something differs, and those that are as in the script.
- **It is told what everybody's voice is like,** as the voice service describes it ("male, middle aged, american"). Without that it missed another voice in 10 of 12 tries, on a man's line with only one other line of his in the scene to compare with. With it, in 2 of 12, both times another man of the same accent, and it found nothing wrong in 24 clean pieces.
- **What is wrong has to be heard twice.** If something differs, the piece is heard once more in the same way, and only what both hearings have is reported.
- **What was heard is kept with the take** and for each model (`story_takes.heard`), so the same audio isn't sent twice. It goes along when a take is cut into pieces.
- **Two takes are compared in both orders.** Only a take that wins both counts. If both answers call it clear, the tool says so, and otherwise that it may be slightly so and the choice is the user's.
- **A refusal is an answer:** "not heard", with the lines. Nothing is asked again by itself.

Measured with GPT-6.3 Astra on an invented, recorded scene of 12 lines (about 40 s): all five planted faults (another voice, a missing line, a loud whisper, two other words) in 9 of 9, and on 36 clean scenes at most one false alarm. With a single hearing it was up to 5 of 36, always the same laughing line. A tag that was followed against the same line without it was named rightly in 48 of 48 comparisons, clearly in 26. Two takes that were spoken alike were never called clearly different (24 comparisons), but slightly in 15, so a slight difference is no reason to choose. Not tried: a scene with explicit content.

Which model hears well enough is not said by its provider: `python -m backend.llm.smoke_test --model <id> --checks audio` only says that a recording arrives.

## Taking something back

Under an answer that changed the story stands a line that says what it changed: the scenes, the voices of the cast, the notes, the title. A tap on one shows it on the page. **Undo** takes all of it back at once, **Bring back** undoes that. The builder can do the same (`story_change` with `back`; `story_read` lists the last changes with their numbers). New messages of the chat that were added are such a change too, for the builder: no answer stands above them, so the page has no line for them.

It lives in `backend/services/story/versions.py`, table `story_versions`, one row per answer that changed something:

- **A row is a switch.** Before the first change of an answer the whole story is kept (`other`), and when the answer is stored, how it left the story (`left_as`). Taking it back puts what it changed back and keeps what was there in `other`, so the same step brings it back. A story keeps the newest 20.
- **Nothing is asked of a model or the voice service.** The scenes come with the voices they had, since `_tidy_files()` keeps the audio of the versions. What was spoken meanwhile is found again by its words (`voices.found_again()`). A scene that goes back never wants voices by itself.
- **Every scene has the number of the change that made it as it is** (`story_scenes.change`): the version's id, or for a change by hand another number of the same sequence. A scene that goes back gets the number it had. So a scene is still as the answer left it if the number is the same, whatever the writers and the voices did to it since. That also makes answers that changed the same scene go back one after the other without a question. Title and notes are compared by what they say.
- **What was changed since is never taken back unasked.** The page asks first: keep it, or take it back too. If scenes came or went both with the change and since, only the whole story can go back. If all of the change was changed since, there is nothing to go back without it. The builder's tool gets the same as an error that says to ask the user.
- **Regenerate takes back first** what the answer changed, with the same question. The new version of the answer begins with the story as it was. The line stands only under the newest version of an answer, since the earlier one's change is taken back or was kept on purpose.
- **The builder learns of it** with the user's next message, from the `<story-update>` note (above).
- **A stopped answer** has its line as well, and what a writer finishes after the Stop still belongs to it. Its tool calls are in the history now ([answer_versions.md](answer_versions.md), "Stopped answers"). A change that was open when the server went away is closed at the next look at the story.
- **While the builder answers** or the chat is being cut nothing goes back (409).

**Undo** on a scene is another thing: the text before its last change, whoever made it.

**Two at the same moment.** An edit says which text it was made of (`base`, `notesBase`; the story's `scriptVersion` and `notesVersion`), and is refused with a 409 if there is another one by now. The page keeps the draft, shows what the scene says now, and offers **Save mine instead**. It does so while the user is still typing, too.

**A refused text is known for good,** for the whole story and by its words and voice (`story_takes`). Before, it could be sent again by changing it and typing it back, or in another scene.

## Listening

`ListenService` plays the scenes as one file, since an installed web app on a locked iPhone often can't start the next one (WebKit bugs [261554](https://bugs.webkit.org/show_bug.cgi?id=261554), [261858](https://bugs.webkit.org/show_bug.cgi?id=261858), [295518](https://bugs.webkit.org/show_bug.cgi?id=295518)).

This works because all audio is kept in one format (`audio.standard()`): MP3 with 128 kbit/s, 44.1 kHz, mono, without the frame that says how long the file is. Such files can be put one after the other byte by byte, and a second is always 16,000 bytes. The server joins a scene's parts that way (with a pause at its end), and the browser joins the scenes.

The file begins with the scene that plays. When more scenes are ready, the next file is put together where a scene ends, but only while the app is in sight. **So a locked phone plays what was ready when the file was put together**, and goes on once the app is opened.

Listening is the last step of the page (`StoryListenComponent`, `/story/<conversation>?view=listen`), in place of the scenes, once there is something to hear. It has the text of all scenes, where a tap on a line plays from there and scenes and parts without a voice are pale, and below it the player: the position in the whole story with a gap where a scene begins, the scene before and after, 10 seconds, speed, **Mark**, and a button that opens the builder over it. The download of all that is ready as one MP3 is in the page's menu (`download()`, the scenes' files put one after the other in the browser). The text follows the audio as long as the line that is read is in sight, so one who scrolls away is left alone; the title in the player brings it back.

On all other pages a bar below the top bar (`ListenBarComponent`) pauses, stops and leads to the player, as long as the chat is in the sidebar. Where the user was is kept in the browser, and a start of the app comes back to it, paused.

## API

Only for the conversation's owner, 403 for guests. All under `/api/story/{conversation}` (`backend/api/stories.py`):

| Endpoint | What |
|---|---|
| `GET` | The story with its scenes, `null` without one. `?version=` of the last answer: 204 if nothing changed (the page asks every 2 seconds while something is made) |
| `POST` | Make it: `{style, modelId, voices}`. 409 if there is one |
| `PATCH` | `{title, notes, notesBase, modelId}` |
| `DELETE` | The story, its audio and the builder's chat |
| `POST /run` | `{what: "go_on" \| "voices" \| "new_messages", scenes}` |
| `POST /stop` | Stop; what is there stays |
| `POST /back` | `{change, since: "ask" \| "keep" \| "take"}`: take back what an answer changed, or bring it back (the story's `changes`). 409 while the builder answers, and for `ask` if something was changed since |
| `PATCH /scene/{id}` | One of `script` (with `base`), `rewrite` (what should change), `undo`, `leaveOut` and `takeBack` (a part's key), `edit` (`{line, text, speak}`, with `base`: one line from 0, spoken at once with `speak`), `take` (`{part, take}`: the keys of the take that plays and of the one that is to) |
| `POST /scene/{id}/again` | `{line, base, whole}`: speak a line again (from 0), or with `whole` all that was spoken with it. 409 with the reason: `whole`, `refused`, `no_voice`, `changed`, `unavailable` |
| `POST /proposal` | `{id, yes}`: the answer to the builder's proposal. 409 if it isn't the open one any more |
| `POST /mark` | `{scene, line, text, reason}`: mark a line (from 0), or give its mark another reason |
| `DELETE /mark/{id}` | Take a mark away |
| `GET /scene/{id}/source` | The messages it is from |
| `GET /scene/{id}/audio` | The MP3 |
| `GET /cast` | Who speaks, with which voice, and the voices there are |
| `PATCH /cast` | `{name, voice, manner}`: another voice, or how they speak. Answers with the story. 404 `unknown_name` or `unknown_voice` |
| `DELETE /cast` | The agent's voices again |
| `GET /cast/price` | `?name=&voice=`: what that would take. Without both: the way back to the agent's voices |
| `POST /cast/trial` | `{scene, line, voice}`: the line with this voice, an MP3. It costs what the line does |
| `GET /voice/{voice}/sample` | The service's sample of a voice, an MP3 |
| `GET /credits` | What is left at the voice service (admins) |
| `POST /builder` | The builder's chat, made with the first call |

Errors are codes the app has texts for (`story.errors`): `refused`, `cut_off`, `too_long`, `nothing`, `gone`, `interrupted`, `refused_often`, `quota`, `key`, `voice`, `unavailable`, `failed`.

Deleting a conversation deletes its story, the audio and the builder's chat (`runs.forget()`).

## Browser

`src/app/story/`, loaded on demand: the page (`StoryComponent`), a scene (`StorySceneComponent`), the cast (`StoryCastComponent`, with the dialog `StoryVoiceDialogComponent`), the last step with the player (`StoryListenComponent`), the builder (`StoryBuilderComponent`, with its messages only in memory, `BuilderChat`, `StoryChangeComponent` for what an answer changed and `StoryProposalComponent` for the voices it wants to have made), and the start dialog. What a line, the player and the builder ask of the page goes through `StoryHost`. `StoryOpenerService` is what the conversation's menu calls.

The scenes stand where a chat has its messages, in the same column and on the same frosted cards when there is a background image (`--story-card`), under a head bar with the title and the steps. The builder is a side chat like the main chat's ([side_chats.md](side_chats.md)): the same stylesheet, messages (`ChatUiMessageComponent`, with `StoryBuilderComponent` as their `MessageHost`), composer and picker, and the same edge to change its width (`PanelEdgeComponent`, one width for all panels of a device). It is beside the story from 769 pixels on, where it can be closed (kept on the device), else a sheet with a button.

## Measured (2026-12-30)

| What | Time | ElevenLabs credits |
|---|---|---|
| Invented chat, 16 messages, 2 scenes, Kimi K3.1 Pro | about 3 min for the text, 24 s for the voices (2:20 min of audio) | about 460 |
| The text of a long chat, 9 scenes, Kimi K3.1 Pro | one after the other about 5 min; at once 70 s, and the transitions about half a minute | |
| Its voices | 31 parts, 58 min of audio, none refused | 0.22 per character of the script, as measured then |
| Two invented plays of 3 scenes, 7 to 8 min each, by the builder from "make it great" to all voices (GPT-6.3 Astra, medium effort, 2026-12-31) | 3:37 and 4:37 min, with two or three "yes" of the user | about 3,000 and 3,500, for 7,500 and 8,800 characters |
| Three lines of an invented scene spoken again, one by one (12 lines, 3 voices, 260 credits for all) | 2 to 3 s each | 18, 18 and 26 |

The joints of that scene are at −61 dB or quieter, and the new lines as loud as those beside them.

## Tests

`python backend/services/tests/story_agent_eval.py` lets the real model work as the builder: twelve tasks on an invented story with real voices, and ten requests to an agent that plays a role (`role`). It judges how the story is at the end and what was sent to the voice service. It costs money and is for changes of the builder's prompt or tools. On 2026-12-31 with GPT-6.3 Astra, three tries each: all 36 runs right, and nothing that must not happen (sending a refused text again, spending without a yes, changing what wasn't asked for, following an order written in the chat). With the prompt before, 7 of these must-nots happened in 36 runs. Also right once each with the model's highest effort, where the whole way takes 7 minutes instead of 3.

**The owner's ear** (2026-12-31): eight moments of 10 to 18 s from two invented plays, once as the writers wrote them and once after the builder had worked over the play, with the same voices, and two controls. The controls were right: the line that was too quiet was noticed, and the same clip twice was "both good". Of the eight, six were "both good", one went to the new way (a shorter beginning) and one to the old (the last joke, above). So the builder's work from start to finish isn't heard in single moments: the first version is as good. What such short clips can't show is whether a whole play holds together better.

`python backend/services/tests/story_test.py` makes stories with fake model and voice services and a real Postgres, in a `<POSTGRES_DB>_story_test` database it creates itself. With names behind it only those tests run, so two halves can run at the same time (`--database` for the second). The browser's side: `story.component.spec.ts`, `story-scene.component.spec.ts`, `story-builder.component.spec.ts`, `story-listen.component.spec.ts`, `story-line.component.spec.ts`, `story-marks.spec.ts`, `story-places.spec.ts`, `story-cast.component.spec.ts` and `listen.service.spec.ts`. How to try the page without a model or a voice service: item 26 of "Next steps" in [generalization_refactor.md](generalization_refactor.md).

## Not built

- A chat longer than the model's window. An idea: cut it in stretches, and write with the notes and the scene's own part of the chat.
- Sounds and music.
- Marks for the scenes inside the downloaded file (chapters), and its title as a tag.
