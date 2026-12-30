# Audio input for the story's agent: seams report 1 (Q1)

- **Question:** On which seams of the LLM runtime does audio input land, when a tool (`story_listen`) returns a cut of an MP3 that a model with audio input hears? What of the image machinery can be reused, what is new, what would break?
- **Lens:** seams
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 254312e, note `docs/story_agent.md` @ 254312e
- **Searched:** `backend/llm/` (all adapters, `images.py`, `tools.py`, `tool_record.py`, `agent_loop.py`, `smoke_test.py`, tests), `backend/services/` (`conversation_history.py`, `conversation_summary.py`, `file_store.py`, `vision_helper.py`, `story/`, `speech/audio.py`, `tools/story_tools.py`, `tools/file_tools.py`), `backend/catalog/`, `backend/models/catalog.py`, `backend/api/messages.py`, `backend/database/`, `catalog/models.json`, `src/app` (catalog), `docs/files.md`, `docs/model_catalog_api.md`, the installed SDKs (`openai` 2.14.0, `anthropic` 2.3.0). Web: OpenAI's guides (audio understanding, prompt caching, pricing) and Responses reference, the openai-python changelog, vLLM and Gemini docs, Claude's Messages reference.

## Answer

Audio lands on six seams: the tool result (`ToolText`, `tool_message_content()`), the part converter of each adapter, the tool record (`_stored()`), the history (`build_entries()` to `resolve_images()`), the token estimate, and a per-model switch in the catalog. The carrier can be reused as it is: a tool message whose content is a list of parts already runs from the tool to the adapter. Everything that decides *what kind* a part is knows only text and images, so an audio part today is dropped without an error on every adapter, and the stored record says an "image" was there [V]. Sending audio again in every later turn, as images are, does not fit: OpenAI limits one request to 64 MiB of decoded audio **including earlier turns and tool results** [P], and a story's audio files are deleted when their lines change [V]. A note in later turns fits, and the code had this for images until 2026-12-20 (`images_note()`). There is a simpler seam for the first step: one call of its own through `complete()` with the audio in a user message. It works for every agent whatever its model, puts only text into the conversation, and needs one new branch in one adapter. [V, P; the fit is I]

## Evidence

### The path of an image, from a tool to the next turn

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | A tool returns `ToolText(text, metadata, images=[…])`. Each image is an `image_url` part with a data URL and, under `_file`, where it comes from | [V] | `backend/llm/tools.py::ToolText`, `backend/services/tools/file_tools.py::image_content` |
| E2 | `tool_message_content()` makes the tool message's content a list: the text, then `ToolText.images`, unchecked. The step the chat shows has only the text | [V] | `backend/llm/tools.py::tool_message_content`, `backend/llm/agent_loop.py::_run_tools` |
| E3 | Before each model call `limit_images()` leaves out the oldest images. The answer's own history keeps all of them, so every later call of the same answer gets them again | [V] | `backend/llm/agent_loop.py::run_agent` |
| E4 | Chat Completions: the tool message gets the text. The images go into one user message after the tool results, headed by a note about "the images" | [V] [T] | `backend/llm/openai_chat.py::prepare_messages`, `_split_tool_content`, `TOOL_IMAGES_NOTE`; `backend/llm/tests/test_openai_loop.py::test_tool_result_images_follow_in_a_user_message` |
| E5 | Responses API: text and images go into the `output` list of the `function_call_output` | [V] [T] | `backend/llm/openai_responses.py::prepare_input`, `_input_content`; `backend/llm/tests/test_responses_loop.py::test_images` |
| E6 | Anthropic: they go into the `tool_result` block | [V] [T] | `backend/llm/anthropic_chat.py::_tool_result_block`, `_user_blocks`; `backend/llm/tests/test_anthropic_loop.py::test_tool_result_with_image` |
| E7 | All three go through `sendable_parts()`, which puts a caption before a named image and removes keys that start with `_` | [V] [T] | `backend/llm/images.py::sendable_parts`; `backend/llm/tests/test_images.py::test_images_are_sent_after_their_captions` |
| E8 | The record keeps an image as a reference to its file (`image_file`), never its data. Every other part that is no text counts as an image without a name and becomes `images_note()` | [V] [T] | `backend/llm/tool_record.py::_stored`; `backend/llm/tests/test_images.py::test_record_keeps_images_as_references` |
| E9 | Next turn: `build_entries()` reads the record. `_record_images()` keeps a reference, or puts a note for a model without vision or a file the owner doesn't have. `limit_entry_images()`, `assemble()`, `limit_images()`, then `resolve_images()` loads the data | [V] [T] | `backend/services/conversation_history.py`, `backend/api/messages.py` (stream-generate); `backend/llm/tests/test_history.py::test_tool_images_come_back` |

### What an audio part does today

There is no audio part anywhere in the code. An uploaded audio file goes as a transcript (latest user message) or a placeholder (`ConversationHistoryBuilder._attachment_content`) [V]. If a tool put an `input_audio` part into `ToolText.images` without any other change:

| # | Place | What happens | Label | Source |
|---|---|---|---|---|
| E10 | Chat Completions, tool result | Neither text nor `image_url`: dropped, no log line | [V] | `backend/llm/openai_chat.py::_split_tool_content` |
| E11 | Chat Completions, user message | Passes through unchanged, so a model that hears gets it **today**. One that doesn't would get a request it can't take | [V], the second half [I] | `backend/llm/openai_chat.py::prepare_messages`, `backend/llm/images.py::sendable_part` |
| E12 | Responses API, both places | "Skipping unsupported content part", dropped | [V] | `backend/llm/openai_responses.py::_input_content` |
| E13 | Anthropic, both places | "Skipping unsupported content part", dropped | [V] | `backend/llm/anthropic_chat.py::_user_blocks` |
| E14 | The record | The data is not stored (good). The note says "This result came with the image itself: you saw it" (wrong words) | [V] | `backend/llm/tool_record.py::_stored`, `images_note` |
| E15 | Token estimate | 2,000 per part of another kind, whatever its length. The comment calls it the "Estimate per audio part" | [V] | `backend/services/conversation_history.py::estimate_tokens`, `MEDIA_PART_TOKENS` |
| E16 | Summary | `[input_audio]`, without a name | [V] | `backend/services/conversation_summary.py::_part_text` |

So nothing fails loudly. The model would read "the audio follows" and get none, which invites it to make up what it heard [I].

### What the providers take

| # | Finding | Label | Source |
|---|---|---|---|
| E17 | OpenAI documents audio in user messages and in function tool outputs, as a base64 data URL (`audio_url`) or an uploaded file (`file_id`), never a web address. This confirms our own test | [P] | https://developers.openai.com/api/reference/resources/responses/methods/create.md |
| E18 | "Only GPT-6.3 Astra currently supports audio understanding in the Responses API" | [P] | https://developers.openai.com/api/docs/guides/audio-understanding |
| E19 | Limits: 20 minutes per recording, 50 MiB per data URL, and 64 MiB of **decoded** audio per request "across all recordings, including audio from earlier turns and tool results". Above it the request fails (`audio_too_large`) | [P] | same guide |
| E20 | About 600 tokens of context per minute, billed as 1,200 input tokens per minute at $8 per million, $0.40 cached | [P] | same guide, https://developers.openai.com/api/docs/pricing |
| E21 | Audio can be part of a cached prefix. The whole prefix has to match. The guide advises: to check a quote or a tone of voice, keep the audio in context "or resend just that segment" | [P] | https://developers.openai.com/api/docs/guides/prompt-caching, audio guide |
| E22 | Claude's Messages API has no audio block. A tool result takes text, images, documents and a few others | [P] | https://platform.claude.com/docs/en/api/messages/create, `anthropic/types/tool_result_block_param.py` (installed SDK) |
| E23 | vLLM takes `input_audio` (`data`, `format`) and its own `audio_url` in a user message. Too many parts: "At most {limit} {modality}(s) may be provided in one prompt" | [P] | https://raw.githubusercontent.com/vllm-project/vllm/main/docs/features/multimodal_inputs.md, https://raw.githubusercontent.com/vllm-project/vllm/main/vllm/multimodal/processing/context.py |
| E24 | Gemini's OpenAI-compatible API takes `input_audio` with `data` and `format`. 32 tokens per second. 20 MB per request with inline files (native API's page) | [P] | https://ai.google.dev/gemini-api/docs/openai, https://ai.google.dev/gemini-api/docs/audio |
| E25 | The installed `openai` 2.14.0 has no type for the `audio_url` form or for audio in a tool output. It leaves keys it doesn't know as they are, so the dict goes out. The types came with 3.67.0 and 3.73.0 | [V] for the code, [P] for the versions | `openai/_utils/_transform.py::_async_transform_typeddict`, https://github.com/openai/openai-python/blob/main/CHANGELOG.md |

One format is enough inside the runtime: the Chat Completions part `{"type": "input_audio", "input_audio": {"data", "format"}}`. It is the runtime's own message format, and OpenAI, vLLM and Gemini take it as it is. Only `_input_content()` has to turn it into `audio_url` for the Responses API [I].

### Which functions take a second kind, which assume images

| Function | State | What audio needs | Label |
|---|---|---|---|
| `tool_message_content()`, `_run_tools()`, `replayed_record()`, `capped_message()`, `assemble()`, `fit()` | Neutral: they keep parts they don't know | Nothing (`ToolText` needs a field `audio`, or `images` a wider name) | [V] |
| `sendable_parts()`, `sendable_part()` | Pass other parts through, without `_` keys | A caption for audio (scene, lines, length) | [V] |
| `openai_chat._split_tool_content()`, `TOOL_IMAGES_NOTE` | Images only | Collect audio too, wording for both | [V] |
| `openai_responses._input_content()` | Text and images | One branch | [V] |
| `anthropic_chat._user_blocks()` | Text and images | A note instead of dropping it | [V] |
| `tool_record._stored()`, `images_note()` | Everything that is no text is an image | A note of its own for audio | [V] |
| `is_image()`, `image_tokens()`, `limit_images()`, `limit_entry_images()`, `refused_image_limit()`, `learn_image_limit()` | Images by design, counted by number | Leave them. A limit for audio would be in seconds, not in pieces | [V], the advice [I] |
| `_record_images()`, `_readable_file_ids()`, `resolve_images()`, `_image_data()` | Images from `uploaded_files` or scaled copies | Only if audio goes again in later turns | [V] |
| `estimate_tokens()` | 2,000 for any other part | Count by seconds | [V] |

### Later turns: again, or a note

| | Again, like images | A note, like images until 2026-12-20 |
|---|---|---|
| What the code offers | References, `resolve_images()`, a limit that leaves out the oldest. All for images | `images_note()` in the record, which `_stored()` already writes for a part without a file [V] |
| Where the bytes come from | A story's part is `story_<conversation>_<key>.mp3`, not a row in `uploaded_files`. `_readable_file_ids()` would not find it. `_tidy_files()` deletes parts no scene needs any more. So every cut would have to be stored as a file of its own [V] | Not needed |
| Provider's limit | 64 MiB decoded adds up over the turns (E19). At 44.1 kHz, 16 bit, mono that is about 12.7 minutes, at 24 kHz about 23 [I: OpenAI doesn't say which format it counts]. Above it **every** further answer fails, since the runtime only recognises refusals about images (`refused_image_limit()`) [V, I] | Can't add up over turns. Within one answer it still can |
| Upload | 16,000 bytes per second (`speech/audio.py::BYTES_PER_SECOND`), so about 1.28 MB of base64 per minute of audio, in every model call [V, I] | Only in the answer that listened |
| Tokens | 600 per minute of audio in every request. Cheap when cached: about $0.0005 per minute, $0.0096 when not [P, I] | A sentence |
| Cache | Stays whole if the bytes are the same each time | Breaks once per turn that listened, from the first audio on. What came before stays cached. What is read anew is the rest of that answer [I] |
| Use | Compare a take with the one before without a new call | The model has what it wrote about the audio, and calls the tool again |

Within one answer the audio stays in all model calls either way (E3).

### When the conversation goes on with a model without audio input

- **Today:** can't happen, there are no audio parts [V].
- **With references built like the images, but no check:** `is_image()` is false for them, so `_record_images()` would let them through, and the adapters would drop them silently (E10, E12, E13) [I]. Images have a note there ("an image, which this model doesn't see") [V] [T] (`test_history.py::test_tool_images_come_back`).
- **With a note in the record:** the same text for every model, nothing to check [I].

### Places a new model column has to be added to

Taken from every use of `supports_vision` and `max_images` [V]:

| Where | Symbols |
|---|---|
| Database | `schema.sql`: `create_llm_models_table`, and an `ALTER TABLE llm_models ADD COLUMN IF NOT EXISTS` like `add_model_image_columns`; `tables.py::llm_models` |
| API models | `backend/models/catalog.py::ModelBase` (`ModelCreate` and `ModelOut` inherit it), `ModelUpdate`, `PublicModel` |
| Catalog service | `backend/catalog/service.py::MODEL_FIELDS`, `model_out`, `model_public`; `MODEL_NULLABLE` if it may be empty |
| Catalog file | `backend/catalog/catalog_file.py::MODEL_EXPORT_COLUMNS` (`MODEL_KEYS` follows from `MODEL_FIELDS`), `FILLED_COLUMNS`; `catalog/models.json` |
| Resolver and runtime | `backend/catalog/resolver.py::build_model_config`; `backend/llm/types.py::ModelConfig`, `model_from_env` |
| Where it is used | `backend/api/messages.py::_answer_parts`, `_builder_parts`, `_agent_tools`; `story_tools()`, which gets no model today |
| Only if audio goes again | `build_history()`, `build_entries()`, `_entries()` and their callers: stream-generate, `ask_after_message()`, `summarize_conversation()`, `context_size()`, `backend/services/llm.py::generate_reply` |
| Smoke test | `backend/llm/smoke_test.py::check_vision` as the pattern, `CHECKS`, `print_report` |
| Browser | `catalog.model.ts::IModelBase`, `IPublicModel`; `catalog-admin.store.ts::addFetchedModels`; `model-dialog.component.ts` (form and `save()`) and its HTML; `ModelCapabilitiesComponent` and its three uses (two in `model-select.component.ts`, one in `models-tab.component.ts`); `en.json` and `de.json` (`catalog.capability`) |
| Docs and tests | `docs/model_catalog_api.md`; `backend/catalog/tests/catalog_api_test.py` (it checks the exact field names of `PublicModel`) |

**A trap:** seeding leaves existing models alone. `_fill_new_columns()` fills only columns that are `NULL`. A column with `DEFAULT FALSE` is never `NULL`, so an existing installation's GPT-6.3 Astra would stay deaf until an admin switches it on. Without a default, and named in `FILLED_COLUMNS`, the catalog file sets it [V for the code, I for the effect].

### Tests to extend

| Test | For |
|---|---|
| `test_responses_loop.py::test_images` | Audio in a tool output and in a user message |
| `test_openai_loop.py::test_tool_result_images_follow_in_a_user_message` | Audio after the tool results |
| `test_anthropic_loop.py::test_tool_result_with_image`, `test_conversion` | The note instead of audio |
| `test_images.py::test_record_keeps_images_as_references`, `test_requests_have_no_runtime_keys` | No base64 in a record, the right note |
| `test_history.py::test_tool_images_come_back`, `test_summary.py::test_every_request_continues_the_one_before` | The next turn |
| `story_test.py::test_builder` | The tool itself, with the fake model server |
| `catalog_api_test.py` | The column: create, update, export, import, public fields |

`FakeOpenAIServer` records every request and serves both OpenAI APIs, so all of this can be tested offline [V].

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "Not every model can listen, but some can" needs a switch per model (Problem, Proposal) | Yes. The catalog has no audio capability: no column, no field, nothing in `models.json` or the fetched model lists. `api: responses` doesn't tell either: GPT-6 Astra uses it too and refused audio in our test | [V] | `backend/llm/types.py::ModelConfig`, `catalog/models.json`, `docs/story_agent.md` "Measured" |
| "Audio parts in requests … built like the images" | Fits. The same carrier, one new branch per adapter | [V] | E2, E4 to E7 |
| "… and the history, built like the images" | Doesn't fit well. The files aren't in `uploaded_files` and get deleted, the limit is in seconds of decoded audio and adds up over turns | [V] [P] | E9, E19, `backend/services/story/runs.py::_tidy_files` |
| Is a call of its own through `complete()` simpler? | Yes. `complete()` takes any messages, has no history and no record. On Chat Completions an `input_audio` part in a user message already goes through. The Responses API needs the branch in `_input_content()` | [V] | `backend/llm/agent_loop.py::complete`, E11, E12 |
| GPT-6.3 Astra takes audio only through the Responses API, also in a tool result (Measured) | Yes, documented | [P] | E17, E18 |

## Fit to our constraints

- **Quality first:** a model that hears for itself knows the whole story while it listens. A listener of its own hears without knowing what the text should sound like, unless it is told. Which one judges better isn't known (the note's own open question).
- **No redundant tools:** both ways fit behind one `story_listen`. The registry binds what the model can, as `read_file` has `vision` bound.
- **Voices cost money:** listening makes no voices. A play of an hour is 72,000 billed tokens, about $0.58 with GPT-6.3 Astra, uncached [I from E20].
- **A private chat:** a listener at another provider gets the audio of a chat that the chat's own provider may not be. For this the choice of the model should be the user's.
- **One developer:** the call through `complete()` touches one adapter, one tool and the catalog. Audio in the history like images touches many more functions (the tables above).
- **One MP3 format:** a cut out of a `standard()` file can be made from whole frames, without ffmpeg (`speech/audio.py::_frames`) [I].

## Not found

- Which sample format OpenAI counts for the 64 MiB of decoded audio.
- Whether `usage.input_tokens` counts audio as context tokens (10 per second) or as billed ones (20). If the first, the cost the app shows for audio is half of the real one (`ModelConfig.cost()` multiplies `input_tokens`).
- Whether OpenAI drops or refuses its encrypted reasoning when an earlier tool output changed to a note. Nothing about it in the pages read.
- A test in the repository that sends audio to a model.
- An OpenAI-compatible provider that documents audio inside a `tool` message. vLLM's and Gemini's examples show user messages only.

## Recommendation

1. **Start with the call of its own.** `story_listen` cuts the audio and asks a model that hears through `complete()`: the audio, the lines with their times, and the agent's question. The answer is text, so record, history, cache and model changes need nothing. It works for every agent from the first day.
2. **Add `supports_audio`** as a column without a default and in `FILLED_COLUMNS`. It says who may listen. Pick the listener as `resolve_speech_model()` picks its model: the user's choice, else the first usable model that hears.
3. **Then let a model that hears get the cut itself,** behind the same tool, if tests show it judges better with the whole story in mind. For this: a field `audio` on `ToolText`, the Chat Completions part as the one inner format, a caption that names scene, lines and length, and a branch in each adapter.
4. **In later turns a note, not the audio.** It should name the scene, the lines and the take, and say that `story_listen` plays it again. To compare two takes, the tool gives both in one call.
5. **Never drop audio silently.** Where an adapter can't send it, a note says so. Otherwise a model reports on something it never heard.
6. **Limit it in seconds,** per call and per answer, well under 12 minutes in all, and count tokens by seconds.

## New questions

- Does GPT-6.3 Astra judge the acting better inside the builder's conversation, or asked alone with the cut and the script? This decides whether step 3 is worth building.
- Should `read_file` later give an uploaded audio file itself to a model that hears, as it does with images? Not part of this feature, but the same part and the same switch.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| From GPT-6.2 on (Astra and Sol named), OpenAI puts `instructions` **after** `input`, outside the cache, and bills them at the full input price in every request. The adapter sends the whole system prompt as `instructions`, and the story's builder has the whole chat in its system prompt. So with GPT-6.3 Astra every model call of the builder would pay the whole chat anew. The guide's way out: a `developer` message at the beginning of `input` | [P] and [V], the effect not measured | https://developers.openai.com/api/docs/guides/prompt-caching ("How prefix matching works"), `backend/llm/openai_responses.py::_request`, `backend/services/tools/story_tools.py::builder_prompt` |
| `requirements.txt` has `openai[realtime]>=2.14.0` without an upper bound, and the image is built from it. The local environment has 2.14.0, the newest is 3.76.1, a major version further | [V] [P] | `requirements.txt`, `docker/backend.Dockerfile`, https://pypi.org/project/openai/ |
| `_split_tool_content()` drops parts it doesn't know without a log line. The other two adapters warn | [V] | `backend/llm/openai_chat.py::_split_tool_content` |

## Confidence

High for the code paths and for OpenAI's limits: all of them were read in the source or in OpenAI's own pages. Medium for the recommendation: how well a model judges speech, alone or inside the conversation, was not measured, and nothing here was run.
