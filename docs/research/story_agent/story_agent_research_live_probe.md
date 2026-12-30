# story_agent: live probe report (Q0)

- **Question:** Which models take audio, does one of them hear how a line is acted or read it off the words, and does it find faults in a scene?
- **Lens:** Live probe
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 254312e
- **Searched:** the OpenAI API, a vLLM server with Gemma 4, ElevenLabs `eleven_v4`. All texts were invented for this.

## Answer

GPT-6.3 Astra hears audio, also inside a tool's result, and hears the acting: with words that say the opposite it named the acted mood in 28 of 30 answers. It checked a scene of 40 s against its script without a false alarm and found every fault that was there. It can tell which of two takes fits a direction better, but its points from 1 to 10 are worth nothing. The older `gpt-audio-1.5` mostly goes by the words. [measured here, one voice service, few voices]

## Evidence

All rows were measured in this probe. The samples are small: read them as "works" or "doesn't", not as rates.

| # | Finding | Result |
|---|---|---|
| E1 | GPT-6.3 Astra, Responses API, `{"type": "input_audio", "audio_url": "data:audio/mpeg;base64,…"}`, MP3 and WAV | Works, also in the `output` list of a `function_call_output` |
| E2 | The same model on Chat Completions | 400: only text and `image_url` |
| E3 | GPT-6 Astra, GPT-6.2 Sol, Responses API | 400 "Audio input is not supported by this model." |
| E4 | Gemma 4 26B-A4B on vLLM | 400 "does not have an audio tower" |
| E5 | Audio tokens of GPT-6.3 Astra | About 20 per second (a line through three scenes of 37 to 42 s; 284 s took 6,176 with the prompt) |
| E6 | Mood of a line against its words: 3 texts (neutral, happy, sad) × whisper, angry, laughing, crying, flat; asked twice, five words to pick from | GPT-6.3 Astra 28 of 30 (its two misses are one clip); `gpt-audio-1.5` 14 of 30, mostly following the words |
| E7 | Subtle moods: 4 texts (one German) × teasing, nervous, tender, sarcastic, tired | GPT-6.3 Astra 32 of 40. Every miss was between neighbours: sarcastic heard as teasing, tender as tired. Whether the voice or the listener was wrong isn't known |
| E8 | A scene of 12 lines (40 s) against its script, two clean recordings, asked four times each | No false alarm in 8 answers. `gpt-audio-1.5` invented faults in 3 of 4 |
| E9 | The same scene with faults: a line missing, a line in the wrong voice, a whisper spoken loudly, a changed word | All four found in 4 of 4 answers, and one that wasn't planted: "Rio" for "Leo" |
| E10 | "Rio" checked | `gpt-transcribe` hears "Rio" too. Whisper large-v3 writes "Leo": it corrects names |
| E11 | The fault inside 284 s (the scene seven times in a row) | The four planted ones found at the right place, no false alarm, "Rio" missed. 21 to 26 s |
| E12 | Two takes, one with the direction and one without it, both orders | The directed one picked in 32 of 32 |
| E13 | Two takes with the same direction, both orders, no "same" allowed | The same choice in 5 of 6 pairs, always called "slight". Better asked in E29 |
| E14 | Points from 1 to 10, three times per take | 8 for every directed take, 6 to 7 without a direction: no difference between takes |
| E15 | When each line begins | Within 0.3 s up to second 18, then up to 1.9 s too late |
| E16 | An intimate, not explicit scene between two adults | Described without a refusal, each line's acting named, one line proposed for another take with a reason |
| E17 | The same request to `eleven_v4` again, without a seed | Another take each time, billed again |
| E18 | Time per question | About 2 s for a line, 5 s for a scene of 40 s |

### Does it admit that two takes are equal?

Four texts, the direction [nervous], three takes each, and two takes each without a direction. The question allowed "same" and said that a third take costs money.

| # | Finding | Result |
|---|---|---|
| E29 | Two takes with the same direction, 12 pairs, both orders | "same" in 15 of 24 answers, a winner in 9. The winner was the second one heard in 7 of the 9 |
| E30 | The same, counted only if both orders name the same take | A winner in 1 of 12 pairs |
| E31 | A take with the direction against one without it, 24 pairs, both orders | The directed one in 48 of 48 |

So a comparison has to be asked in both orders, and a winner counts only if both agree.

### Other listeners, over Cortecs (EU)

Chat Completions with `input_audio`. The scene of E8 and E9 once clean and once with its faults, and five clips of E6, each asked once:

| # | Model | Clean scene | Faults | Moods |
|---|---|---|---|---|
| E32 | Gemini 4 Hydrogen | No false alarm | 4 of 4 planted, "Rio" missed | 4 of 5 |
| E33 | Gemini 3.8 Flash | No false alarm | At least the first 3 planted ones (the answer was cut off in our log) | 3 of 5 |
| E34 | Gemini 3.7 Flash | No false alarm | 4 of 4 planted, and "Rio" | 3 of 5 |

### A line spoken again and cut in

| # | Finding | Result |
|---|---|---|
| E19 | A dialogue request with one line, `eleven_v4` | Works. Also with `previous_request_ids` or `next_request_ids` of the whole scene, `future_text`, `seed`, `settings.stability` |
| E20 | `previous_text` | At most 100 characters (422 above that) |
| E21 | A field that doesn't exist (`no_such_field`, `next_text`) | 200, ignored without a word. So "accepted" says nothing about an effect |
| E22 | The same `seed` twice | Same length, but not the same bytes |
| E23 | Line 9 of the scene made again and cut in at the line starts the service returned (decoded and encoded once), "is there a line that was cut in?" asked three times each | The joint wasn't found: 4 of 6 "nothing", twice another line or a place inside the line. The untouched recording got a wrong answer in 2 of 3. Beside the original the exchanged line was named, right in 3 of 4 |
| E24 | Loudness of the new line | 0.5 LU above the old one, with and without the request ids |
| E25 | Every line of the scene has at least 0.2 s below -45 dB before it | Room for a cut at the line starts, except where lines overlap on purpose |
| E26 | Price | **0.40 credits per character**, tags included (650 characters 260, 65 characters 26), for one voice as for a dialogue. The app counts 0.22 (`ElevenLabs.credits_per_char`) |

### The provider's cache and the system prompt

A system prompt of 5,000 tokens of filler, three turns in a row, `prompt_cache_key` set. Tokens read from the cache in turn 1, 2, 3:

| # | Model | As `instructions` (how `openai_responses.py::_request` sends it) | As the first `developer` message of `input` |
|---|---|---|---|
| E27 | GPT-6.3 Astra | 0, 0, 0 | 0, 5,020, 5,035 |
| E28 | GPT-6 Astra | 0, 5,020, 5,035 | 0, 5,020, 5,035 |

So every chat with GPT-6.3 Astra pays its whole system prompt again with every model call. The builder's holds the whole chat.

"[pause]" was read aloud as a word by a local voice, and GPT-6.3 Astra reported that. `eleven_v4` acted "Laughs." instead of reading it.

## Probe log

- Read-only for the app: no database, no file of it was touched. Texts, scripts and clips are in a temporary folder.
- Voices: three premade ones of the account. 50 clips, 2,198 credits, about 550 more for E19 to E26 and 535 for E29 to E31. Cortecs: about 0.07 € for E32 to E34.
- Calls went straight to the services' HTTP APIs with `store: false`, `reasoning.effort` `low` (and `high` for E8, E9 and E11: no difference).
- Teardown: nothing to undo at the services.

## Fit to our constraints

Audio in a tool's result is what `story_listen` needs. Only the Responses adapter has to send audio at first. An hour of a play is about 72,000 tokens. It can't be heard in one request: the provider takes 20 minutes per recording and 64 MiB of decoded audio per request, earlier turns included (Q1, Q13). Short pieces are heard better anyway (E9 against E11).

## Not found

- How it does with explicit scenes. Not tried, since the provider's policy has to be read first (Q5).
- Whether a person agrees with the choices in E12 and E13. The owner has to listen.
- Whether voices of the user's own cast are heard as well as the three premade ones.
- Whether a person hears the cut of E23.

## Recommendation

Ask for faults against the script, for named moods and for a choice between two takes (in both orders, with "same" allowed). Never ask for points. Send a scene in pieces of about a minute, with the line starts from the voice service, since the model's own times drift.

## New questions

None.

## Side-findings

| Finding | Source |
|---|---|
| Whisper large-v3 hides mispronounced names, so a check by transcript alone passes them | E10 |
| The system prompt isn't cached for GPT-6.3 Astra, in every chat | E27 |
| The app shows too low a cost before voices are made | E26, `backend/services/speech/providers.py::ElevenLabs` |

## Confidence

High for "takes audio" and for plain faults. Medium for subtle acting and takes: few texts, three voices, no human listener.
