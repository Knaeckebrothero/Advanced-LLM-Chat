# Takes, a story's own voices, checkpoints: seams report 2 (Q2)

- **Question:** Q2. Where in the story backend do three things land: (a) having a part or line spoken again with the same text and keeping several takes to choose from, (b) an agent reading and changing who speaks with which voice and how, for this story, and trying voices, (c) checkpoints of the whole story that an agent's work can be undone to?
- **Lens:** Seams
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 254312e (code and notes)
- **Searched:** `backend/services/story/`, `backend/services/tools/story_tools.py`, `backend/api/stories.py`, `backend/api/messages.py`, `backend/api/speech.py`, `backend/services/speech/`, `backend/services/file_store.py`, `backend/services/mcp/tools.py`, `backend/catalog/resolver.py`, `backend/catalog/service.py`, `backend/models/catalog.py`, `backend/llm/tools.py`, `backend/llm/agent_loop.py`, `backend/database/db.py`, `tables.py`, `schema.sql`, `story_test.py`, `src/app/story/`, `listen.service.ts`, `persona-speech.component.ts`; `docs/stories.md`, `docs/read_aloud.md`, `docs/answer_versions.md`, `docs/story_agent.md`; the ElevenLabs API reference; pages on the MP3 bit reservoir. Four small probes in memory (see "Probe log").

Labels as in the brief. **[probe]** marks what was run in memory for this report: functions copied out of the source, or ffmpeg through pipes. No test of the repository was run.

## Answer

All three land in the backend without a new architecture, and they share one missing piece: **a store of the story's audio by part key, outside `story_scenes.parts`.** Today a part's key is the hash of its lines (voice and text). It is the file's name, the part's identity in `parts`, and what the audio's name in `state.py` is made from. So a second take with the same key overwrites the first and looks unchanged to the browser. (a) needs a take id next to the key in the file name, in the part and in the audio's hash, plus a "wanted again" mark, since `missing_parts()` only sees `none` and `failed`. Only a whole part can be spoken again today. One line can be made replaceable by cutting its part at the known line starts into parts of their own; this needs decoding and one new encoding, as MP3 frames can't be cut cleanly. (b) A story needs a cast of its own (`stories.speech`, NULL = the agent's), because `personas.speech` belongs to the agent, can be changed by admins only and is shared by all its chats. One function, `voices.settings()`, is the only place that reads it. (c) A checkpoint is one JSON copy of the story's columns and all scene rows with their ids. It has to be restored with the task and the builder's answer stopped, and its part keys must count in `_tidy_files()`. [V for how it works now, I for the design]

## Evidence

### How a part works now

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | A line's hash is `[voice, text]`. The part's key is the hash of its lines' hashes. Service, model and neighbours are not in it | [V] | `backend/services/story/voices.py::_new_part`, `::_hash` |
| E2 | The file is `story_<conversation>_<key>.mp3`. Two scenes with an identical part share one file | [V] | `voices.py::audio_path` |
| E3 | `plan()` keeps an old part whole if its line hashes still follow each other and its status is in `KEPT` (`ready`, `refused`, `left_out`). It copies the entry with `{**part, …}`, so extra fields would survive | [V] | `voices.py::plan` |
| E4 | The same words with another voice are another part, also when the old part was refused | [T] | `story_test.py::test_parts` (last assertion) |
| E5 | Only parts with status `none` or `failed` are ever made. `_voice_scene` skips all others | [V] | `backend/services/story/runs.py::missing_parts`, `::_voice_scene` |
| E6 | `story_scenes.voice` says "make the voices of this scene". It covers every missing part of the scene, not one part | [V] | `runs.py::want_voices`, `::_next_step` |
| E7 | The audio's name in the state is the hash of the ready parts' keys. The browser caches a scene's audio under `<scene id>/<that name>` | [V] | `state.py::_scene`; `src/app/services/listen.service.ts::key`, `::blobs` |
| E8 | `_tidy_files()` keeps the keys in `parts` and in `earlier.parts`. `delete_files()` compares only the file name up to the first dot | [V] | `runs.py::_tidy_files`, `voices.py::delete_files` |
| E9 | `starts` are seconds by the line's number in the whole scene. `plan()` moves them when a part moves | [V] | `voices.py::plan`, `state.py::_scene` |
| E10 | `make_part` does not send a seed. The same request gives another take each time and is billed again | [V] and measured in the live probe | `providers.py::ElevenLabs.speak`; `docs/research/story_agent/story_agent_research_live_probe.md`, E17 |

### One line, and cutting

| # | Finding | Label | Source |
|---|---|---|---|
| E11 | A part is at most 1,900 characters and 10 voices, normally one request. The whole part is always spoken again | [V] | `providers.py::Provider.PART_CHARS`, `voices.py::_even_parts`, `::make_part` |
| E12 | At 0.22 credits per character and 15 characters per second, a full part is about 418 credits and 127 s. A line of 80 characters is about 18 credits | [I] from the constants | `providers.py::ElevenLabs.credits_per_char`, `voices.py::CHARS_PER_SECOND` |
| E13 | Line starts come from `voice_segments`. The service also gives each segment's end, which the code drops | [V], [P] | `providers.py::ElevenLabs._line_starts`; https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps.md |
| E14 | A part with only one voice goes to `/v1/text-to-speech/{voice}` as one text. Only its first line has a start, so such a part can't be cut at a line. An endpoint with character times exists | [V], [P] | `ElevenLabs.speak` (`single`); https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps.md |
| E15 | With OpenAI and a local server, neighbouring lines of one voice are one text, so only the first of them has a start | [V] | `providers.py::_PieceByPiece.speak` |
| E16 | An MP3 frame's data can begin up to 511 bytes back, in earlier frames. A cut at the front can leave the first frames undecodable | [S] | https://offset.skew.org/wiki/User:Mjb/MP3, https://libzplay.sourceforge.net/LAMETAG.html |
| E17 | In the app's format 460 of 461 frames reached back, up to 511 bytes. After a cut on a frame border the first two frames (52 ms) were lost and the third was off. From the fourth on the samples were the same | [probe] | P1, P2 |
| E18 | Every piece that is encoded anew gets about 34 ms longer, since the frame with the exact length is taken out | [probe] | P2; `audio.py::standard` |
| E19 | Joining works because each file begins with a frame of its own encoding. Parts, pauses and scenes are joined byte by byte | [V] | `audio.py` (module text), `voices.py::scene_audio` |

### `previous_request_ids` and a later take

| # | Finding | Label | Source |
|---|---|---|---|
| E20 | The ids live only in a dictionary of the running task, one per chain of scenes. They are not stored with a part | [V] | `runs.py::_make_voices`, `::_voice_scene` (`earlier`) |
| E21 | So a part that is made in a later run has no reference for its tone, although its neighbours are there. In one run, `ids[-3:]` are the last parts *spoken*, which need not be the neighbours | [V] | `ElevenLabs.speak`, `runs.py::_make_voices` |
| E22 | "The request IDs should be no older than 30 minutes." | [P] | https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/request-stitching.md |
| E23 | The dialogue endpoint also takes `next_request_ids`, "Useful for maintaining continuity when regenerating a clip in the middle of a sequence", at most 3, "Not supported by every model" | [P] | https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert.md |
| E24 | It also takes `previous_text` and `future_text` (at most 100 characters each, "Not supported by every model"). They don't depend on an id's age | [P] | the same page |
| E25 | Dialogue ids are ids "of dialogue generations". The app keeps ids of the two endpoints apart as well | [P], [V] | the same page; `ElevenLabs.speak` (`"single" if single else "dialogue"`) |

### Voices

| # | Finding | Label | Source |
|---|---|---|---|
| E26 | `voices.settings()` is the only reader of the agent's speech settings for a story. The state, the tools, the writer, the parts, the player's name, the run check and the credits all go through it | [V] | `voices.py::settings` and its callers in `state.py`, `runs.py`, `story_tools.py`, `backend/api/stories.py` |
| E27 | It takes the settings of the agent the **source chat** has now. An agent picked for the builder's chat does not change the voices. Another agent in the source chat changes them all | [V] | `backend/services/speech/runs.py::speech_settings` |
| E28 | Only admins can change an agent, and not another creator's that isn't public. A public one is everybody's | [V] | `backend/api/catalog.py::admin_update_persona`, `backend/catalog/service.py::update_persona`, `resolver.py::persona_of_another` |
| E29 | The list of voices and the voice samples are for admins only | [V] | `backend/api/speech.py::get_voices`, `::get_voice_sample` |
| E30 | `manner` is not in the part's hash and never goes to the voice service. It is a hint for the scene's writer | [V] | `voices.py::cast`, `prompts.py::write_request` |
| E31 | Voices for characters outside the cast are picked by name from the pool without the cast's voices. Giving one character a voice from the pool changed the voice of another one in 4 of 4 tries | [V], [probe] | `backend/services/speech/runs.py::give_voices`, `providers.py::pick`; P4 |
| E32 | Two characters outside the cast can get the same voice: a pick is not added to `taken` | [V], [probe] | the same; P4 |
| E33 | If the service's voice list can't be loaded, such a character gets the default voice, so its parts get other keys | [V] | `providers.py::Provider.voice_for_stranger` |
| E34 | A finished scene does not notice a new voice in the agent's settings. Its parts are planned anew only when something is missing or the script changes | [I] | `runs.py::missing_parts`, `::_voice_scene`, `state.py::_scene` |
| E35 | ElevenLabs' own sample of a voice costs nothing | [V] | `providers.py::ElevenLabs.sample` |
| E36 | Speaking with a voice of the shared library adds it to the account | [V] (notes) | `docs/read_aloud.md`, "Choosing voices" |

### Undo, the task and races

| # | Finding | Label | Source |
|---|---|---|---|
| E37 | `earlier` holds one script with its parts. Undo swaps the two. It doesn't bring `source_hash` back | [V], [T] | `runs.py::undo`, `::_earlier`; `story_test.py::test_edits` |
| E38 | The joining step changes scripts without filling `earlier`, so there is no way back from it | [V], [T] | `runs.py::_join`; `story_test.py::test_join` (`canUndo` is false) |
| E39 | A scene left out of a new list is deleted with its script, and its audio is tidied away | [V], [T] | `runs.py::set_cut`, `db.py::set_story_scenes`; `story_test.py::test_builder` (no files left after the merge) |
| E40 | A deleted scene can't come back under its id: `set_story_scenes()` drops `id` when it inserts | [V] | `db.py::set_story_scenes` |
| E41 | A writer's result is kept only if bounds, script, instruction and `todo` are still as asked | [V], [T] | `runs.py::_write_scene` (`expected`), `db.py::update_story_scene` |
| E42 | The cut has no such check. Its answer replaces the list of scenes. The tool `story_change` refuses during a cut for this reason | [V] | `runs.py::_cut`, `story_tools.py` (`change`) |
| E43 | Stop cancels the task at once. A part that is being spoken then is paid for and lost | [I] | `runs.py::stop` |
| E44 | The tools of one model turn run at the same time | [V] | `backend/llm/agent_loop.py::_run_tools` |
| E45 | The tools are built anew for every answer, so a variable in `story_tools()` lives exactly one turn | [V] | `backend/api/messages.py::_answer_parts`, `story_tools.py::story_tools` |
| E46 | Everything runs in one process with a synchronous database layer. A read and a write without an `await` between them can't be interrupted | [V] | `runs.py::_runs`; `helm/advanced-llm-chat/values.yaml` (`replicas: 1`) |
| E47 | The page sends the whole script when the user saves, without saying which version it was based on | [V] | `src/app/story/story-scene.component.ts::save`, `backend/api/stories.py::SceneChange` |

## Probe log

In memory only: `python3 -B -I` with the code on standard input, ffmpeg through pipes. Nothing was imported from the app, no file was written, nothing had to be set up or removed.

| # | What | Result |
|---|---|---|
| P1 | 12 s of synthetic sound as 128 kbit/s mono MP3; `main_data_begin` of each frame | 461 frames, 460 reach back, at most 511 bytes, 26.1 ms per frame |
| P2 | 6 s encoded and decoded, whole and from frame 100 on | Error to signal of the first frames after the cut: 1.0, 0.99, 0.19, then 0. The 264,600 samples became 266,112 (34 ms more) |
| P3 | `plan()` with a refused part: its text edited, then typed back; and the same with Undo | Typed back: status `none` under **the same key**. Undo: `refused` |
| P3b | A part of lines 4 and 5 is made while a line is added before it; stored as `_voice_scene` does | `first` 5, `last` 6, but `starts` for lines 4 and 5 |
| P4 | `give_voices()` with six speakers and pools of three voices; one character gets a voice from the pool | Another character's voice changed each time. Two characters shared a voice from the start |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "The same text by the same voice is the same part (`KEPT` in `voices.py`), so a badly acted line can only be repeated by changing its text, and the user can't either" (What is missing, 2) | Yes, no button or tool does it. Two corrections. The unit is the part, not the line: a changed line has its whole part spoken again. And there is a detour: change the text, save, type it back, save, make the voices. The part is then `none` again (P3) and is paid again. The audio's name is then the old one, so a browser that still has the old audio plays that | [V], [probe], [I] | `voices.py::plan`, `state.py::_scene`, `listen.service.ts::audioOf` |
| "No way back but one step per scene (`earlier`), and none for the list of scenes and the notes" (5) | Yes, and it is worse than that. There is also none for the title, for what the joining step rewrote (E38), and for deleted scenes (E39). Two edits in a row lose the first text | [V], [T] | `runs.py::undo`, `::_join`, `::set_cut` |
| "'the full package' is there: an agent the user picks keeps its prompt, tools, skills, MCP servers and memory and gets the builder's five tools" (What the agent has today) | Mostly. See the next table | [V] | `backend/api/messages.py::_answer_parts` |

"The full package", one by one. All of it needs an agent the user may use and a model with tools. Without an agent, `_builder_parts()` gives the five story tools and nothing else.

| What | There? | Label | Source |
|---|---|---|---|
| Prompt | Yes, first. The builder's section with the whole chat comes last | [T] | `story_test.py::test_builder` |
| Files | The tools yes, but they see only the files of the **builder's chat**. Pictures and uploads of the source chat are out of reach, and the numbered chat has only its text | [V] | `backend/llm/tools.py::file_tools` (`conversation_id`), `transcript.py::Transcript.text` |
| Web search, `web_fetch` | Yes, if the agent selects them (`web_search` also without a selection) | [V] | `tools.py::tools_for_groups`, `::OPT_IN_GROUPS` |
| Knowledge base and memory | Yes, with the agent's own one if it has one, and a memory snapshot of its own for this chat | [T] for the tools, [V] for the rest | `test_builder`; `resolver.py::persona_vault`, `messages.py::_memory_prompt` |
| Past chats | Yes, with the knowledge base. The source chat can be read, builders' chats are left out | [V] | `backend/services/past_chats.py::_left_out` |
| Skills | Yes, listed in the prompt and loaded with `use_skill` | [V] | `resolver.py::persona_skills`, `messages.py::_agent_tools` |
| MCP servers of the agent, and the user's own (`user_mcp`) | Yes. The five story tools are registered first, and MCP tools get names that are still free | [V] | `messages.py::_mcp_tools`, `backend/services/mcp/tools.py::answer_servers` |
| Saving to the memory | The tools are there. The prompt then says two things: the agent's section has the usual save rules (if it saves on its own), and the builder's section says to save nothing of the story unless asked. The background review and the nightly consolidation skip this chat | [V], [T] for the last part | `backend/llm/prompts.py::kb_prompt`, `story_tools.py::_AGENT_RULES`; `test_builder` |

The tests cover the prompt, the knowledge base tools and the skipped review. Skills, MCP servers and web search in a builder's chat have no test. The status notes also say that files in the builder's chat and a roleplay agent as the builder were not tried (`docs/generalization_refactor.md`, item 26).

## Fit to our constraints

- **Voices only when asked:** takes, trials and a new cast fit, if a new take makes only the part that was asked for. The `voice` flag alone would also make every other missing part of the scene (E6).
- **A refused text is never sent again unchanged:** this has a hole today (P3), and all three features would widen it. Refusals have to be kept by key for the whole story, not only in the current `parts`. Cutting a refused part into lines and sending those would be the same text again, so a refused part must not be cut. A new voice for a refused text is a new part today (E4); whether that counts as "unchanged" is for the owner.
- **One MP3 format:** cut pieces go through one encoding and `audio.standard()`. Everything after that stays as it is.
- **No redundant tools:** a new take is an option of `story_voice`, and choosing one too. Only the cast needs a new tool.
- **Public upstream, one developer:** two small tables and one column. The backend adds them itself at the start through `schema.sql`.

## Not found

- Whether `eleven_v4` accepts `next_request_ids`, `previous_text` and `future_text` on the dialogue endpoint. The reference says "Not supported by every model" and names none.
- What the service does with ids older than 30 minutes: an error, or no effect.
- Whether the dialogue endpoint takes a single line with one voice, and at which price. The reference gives only upper limits.
- How clean a cut at `start_time_seconds` sounds when two speakers overlap or there is no pause.
- The service's OpenAPI file could not be read (it did not come back as JSON), so only the reference pages were used.

## Recommendation

### 1. First: a table of takes, the audio's own store

`story_takes`: `conversation_id`, `key`, `take` (a short random id), `status` (`ready` or `refused`), `duration`, `starts` and `ends` **counted from the part's first line**, `request_id`, `made_at`. A part in `story_scenes.parts` keeps its fields and gets `take`: the one that is chosen.

Why a table and not a list inside `parts`:

- Undo and checkpoints hold old copies of `parts`. A take made later would vanish from the list with them.
- A part that was finished after a checkpoint is found again by its key, so nobody pays twice.
- A refusal is known by its key for good. This closes the hole of P3.
- A trial of a voice can be stored under the key its part *would* have. If the user likes it, it is already the take.

The pattern is `message_alternatives`: the one shown sits in the main row, the others in a table of their own (`docs/answer_versions.md`).

What a second take with the same key needs:

| Place | Change |
|---|---|
| `voices.audio_path()` | `story_<conversation>_<key>.<take>.mp3`, and the old name for parts without `take`. `delete_files()` cuts at the first dot, so it keeps all takes of a kept key without a change |
| `voices.plan_scene()` | A part with status `none` looks for a take of its key: ready, or refused |
| `voices.make_part()`, `providers.Spoken` | Give back the request ids and the ends of the lines |
| `runs._voice_scene()` | Put the new take into the entry as it is **now** (`{**old, …}`), not over it with the part from the start. Else a choice made meanwhile is lost. A failed or refused new take leaves the old one in place |
| `runs.missing_parts()`, `_next_step()`, `_make_voices()`, `stop()`, `state._status()` | A mark on the part (`again`) that counts without the scene's `voice` flag, and that Stop clears |
| `state._scene()` | The take's id in the audio's hash. The browser then loads the new audio with no other change |
| `runs._tidy_files()` | Keep the keys of checkpoints too |
| `StoryPart`, `SceneChange`, `IStoryPart` | The takes with their length, `again` (a key), `take` (key and id). `GET /scene/{id}/audio` for one take |
| `story_voice` | `again` with lines, and a way to choose a take |

### 2. One line

Two steps, the second only if it turns out to be needed:

1. **The whole part again.** It needs nothing but the above. It costs up to about 418 credits and changes the lines that were good.
2. **Cut a part at a line.** `voices.split_part()` makes up to three parts of a ready one: before, the line, after. Each has its own key by `_new_part()`. The audio before and after is cut from the file, with a new helper in `audio.py` (decode, cut, encode once, `standard()`), and stored as takes. The line is then a part like any other: takes, Undo, tidying and joining all work, and `plan()` keeps the pieces, because it matches by line hashes.

This is better than putting a new line into the old file. No mixing step is needed, and the other lines are encoded anew only once. It works only where the starts are known, so not inside a part with one voice (E14). For those, use the endpoint with timestamps from now on. Old ones have to be spoken again as a whole.

### 3. The tone of a later take

Keep the `request_id` and the time with each take. For a new take, send the ids of the up to three parts before it and after it, if they are younger than 30 minutes. Else send `previous_text` and `future_text`. Try with one paid request whether `eleven_v4` takes them. Speak a single line through the dialogue endpoint, since ids of the other endpoint don't fit (E25). This also helps today's case: a part that is spoken again after an edit has no reference at all (E21).

### 4. The story's own cast

- **`stories.speech`** (JSONB, the shape of `PersonaSpeech`), NULL = the agent's. The first change copies the agent's settings. NULL goes back to them. This is how `conversations.system_prompt` works.
- **A full copy, not an overlay.** The agent's settings can change, or the source chat can get another agent. Neither should change a finished play.
- **Write the picked voices of all other characters into the copy.** Else a voice for one character changes others (E31), and an outage of the voice list changes them too (E33).
- **`voices.settings()`** reads it, with the story's row as its argument. No other reader changes.
- **After a change, plan all scenes anew** (`_parts()` per scene, then `_tidy_files()`). Stale are exactly the parts with a line by that voice. For the narrator's voice that is nearly every part. `manner` makes no part stale: it counts for texts written from then on, and changing how somebody sounds means changing the tags.
- **Say the price first:** plan in memory, then "8 parts, about 2,000 credits". The play is silent at stale parts until they are made. Offer to go back, which costs nothing while a checkpoint keeps the files.
- **`story_cast`** as the one new tool: read, change, look for voices, try one. A sample of the service is free (`Provider.sample()`). A trial with a line of the play costs its characters. Its audio can go to the builder's chat with `file_store.save_tool_file()`.
- **Rights:** the cast belongs to the conversation's owner. Listing voices is for admins now (E29), so the tool would open it to every signed-in user. `PersonaSpeechComponent` could show the cast on the story's page, but loads its voices from the admin endpoint.

### 5. Checkpoints

**Table `story_checkpoints`:** `id`, `conversation_id` (deleted with the story), `message_id` (the answer, not unique, as a regenerated one keeps its id), `created_at`, `story` and `scenes` as JSONB.

| Held | Not held |
|---|---|
| Of the story: title, notes, style, player, `cut_until`, `speech` | `running`, `error`, `error_detail`, `extend`, `voices_too`: they describe a run. `model_id`: a setting of the user |
| Of every scene, **with its id**: position, title, place, `happens`, `goes_on`, the four bounds, script, parts with the chosen take, `earlier`, `source_hash`, `todo`, `instruction`, `seam` | `voice`: restoring must never start paid work |

The text is small. The audio counts: 16,000 bytes a second, so a full part is about 2 MB and a play of 58 minutes about 56 MB. Keep the last 20 or so.

**When:** in `story_tools()`, before the first tool of an answer that changes something. A variable there lives one turn (E45), and saving is synchronous, so tools that run side by side make only one. `_answer_parts()` has to pass `answer_id` on. Not in `runs.py`, since the page's buttons use the same functions.

**Going back:**

1. Stop the builder's answer (`answer_runs.stop_conversation()`), else it goes on changing things. `forget()` does the same.
2. `runs.stop()`. No `await` between this and step 4. This also settles the cut, which has no check of its own (E42).
3. Save the present state as a checkpoint, so that going back can be undone.
4. In one transaction, delete the scenes and insert the saved ones with their old ids. Ids of a sequence are never used twice, so this is safe. The page and the player keep their place. It needs a function of its own (E40).
5. Plan the parts anew. `plan_scene()` already turns a part without its file into `none`, and with the takes table it also finds what was finished since. Without a voice service `_parts()` gives None: keep the saved parts then.
6. Tell the agent with the user's next message that the story was put back. Its history still says that it made the changes.

What the user changed by hand since then goes back as well. The page should name the scenes that differ. Since scenes have ids, going back for single scenes is possible later.

### 6. Races to close

| Race | Now | Fix |
|---|---|---|
| The user saves a draft that is older than the agent's edit | The agent's text is replaced without a word. It is in `earlier` until the next change | Send the hash of the text the draft was based on. The API has a 409 "The scene was changed meanwhile" already |
| `edit_script()` and `undo()` wait for the voice list between reading and writing | A part finished in between is lost, or another tool's edit of the same scene | Pass `expected={"script": …}` to `update_story_scene()`, and try again |
| A line is added before a part that is being made | Its `starts` have the old numbers for good (P3b). The text runs a line off the audio | Count `starts` from the part's first line |
| A take is chosen while another one is made | Would be overwritten | Build on the entry as it is now |
| Going back during a cut | The cut's answer would replace the restored list | Stop first |
| Stop while a part is spoken | Paid and lost (E43) | Let the request end and store its take by key. The table makes this possible |

### Reused as they are

`voices.plan()`, `_new_part()`, `make_part()`, `delete_files()`, `runs._parts()`, `_tidy_files()`, `start()`, `stop()`, `want_voices()`, `audio.standard()`, `audio.length()`, `Provider.sample()`, `Provider.voices()`, `PersonaSpeech`, `file_store.save_tool_file()`, `answer_runs.stop_conversation()`, `db.update_story_scene(expected=…)`, the polling by `version`, `ListenService`, and in the tests `FakeSpeechServer`, which gives request ids and line times.

**Order:** the takes table with parts spoken again, then checkpoints (they need its keys in `_tidy_files()`), then the cast, then cutting a line out.

## New questions

- Does `eleven_v4` accept `next_request_ids`, `previous_text`, `future_text` and a dialogue of one line? One small paid request each would tell.
- For the owner: may a refused text be sent again with another voice? The code allows it today.
- For the owner: may every signed-in user see the account's voices, and may an agent add one from the shared library (E36)?
- For the owner: should going back also take back what the user changed by hand in the meantime?
- Should the agent see the files of the source chat? It can't today.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| A refused text can be sent again unchanged: edit it, save, type it back, save, make the voices | [probe] | `voices.py::plan`, `runs.py::edit_script` |
| New voices in the agent's settings don't reach a finished story. In a scene with one missing part, though, all parts with a changed voice are made anew, while the page showed only the price of the missing one | [I] | `runs.py::_voice_scene`, `state.py::_missing` |
| If the voice list can't be loaded while a scene is planned, characters outside the cast get the default voice, and their finished parts are dropped | [I] | `providers.py::voice_for_stranger`, `runs.py::_voice_scene` |
| Two equal parts in one scene are paid twice, and the first keeps the line numbers of the second | [I] | `runs.py::_voice_scene` |
| After Undo of a rewrite, `source_hash` is still the newer text's, so "the chat was changed" can be wrong | [I] | `runs.py::undo` |
| The speech settings of the chat's agent are used without a check that the user may still use that agent | [V] | `backend/services/speech/runs.py::speech_settings` |

## Confidence

High for how it works now: all files named in the brief were read, and the doubtful spots were run in memory or are covered by tests. Medium for the design: nothing of it was built. Low for how a cut line sounds and for what `eleven_v4` accepts, since no paid request was made.
