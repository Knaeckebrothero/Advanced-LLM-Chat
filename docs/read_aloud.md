# Read aloud

A message can be read aloud: the button under it makes the speech on the server and shows a player. Built on 2026-12-30, in place of `tts_handler.py`, `tts_preprocessor.py` and `POST /api/message/tts/...`, which made it inside the HTTP request that asked for it.

- **The app can be closed** while speech is made, as with answers. Quality comes before speed: the model that rewrites the message keeps its thinking, and the audio plays once it is complete.
- **Two modes**, picked per agent:
  1. **One voice** (the default) reads the whole message.
  2. **Roleplay:** every character has a voice, with acting (laughs, whispers, sighs), and a narrator reads the actions.
- **A model rewrites the message first** in both modes. Users change its rules in their settings, one prompt per mode, e.g. to hear only a short summary.

## How it works

```
tap -> POST speech -> task on the server: rewrite -> speak (in parts) -> join -> MP3 file, status "ready"
app closed, opened again -> GET the conversation's speech -> "being made" or the player
```

`backend/services/speech/`:

- **`runs.py`:** one asyncio task per message, independent of the request (like `answer_runs.py`). A second tap joins the running one. A stopping server waits for them together with the answers (`ANSWER_SHUTDOWN_WAIT`). `forget()` stops and deletes the speech of a message that is edited, deleted, regenerated or switched to another version, and of a deleted conversation.
- **`script.py`:** the prompts, the rewrite, and the parser that turns its result into lines (`speaker`, `text`).
- **`providers.py`:** the voice services behind one interface: `speak()`, `voices()`, `sample()`.
- **`audio.py`:** joins the parts with ffmpeg, and says where each begins. They are decoded and encoded once, since `-c copy` leaves wrong timestamps.

### Voice services

Each is offered once its key or address is set. An agent whose service is gone is read by the server's default.

| Service | How |
|---|---|
| **ElevenLabs** (`eleven_v4`) | `/v1/text-to-speech/{voice}` for one voice (parts of up to 2,500 characters), `/v1/text-to-dialogue/with-timestamps` for several (1,900 characters and 10 voices per request, cut between lines). `previous_request_ids` carries the tone from part to part. 429 is tried again with growing waits |
| **OpenAI** | The Realtime API (`gpt-realtime-2.1-mini`), since `tts-1`, `tts-1-hd` and `gpt-4o-mini-tts` end on 2027-01-06. A Realtime model doesn't promise the exact words, so its transcript is compared with the text: a part that differs is made once more, then kept with a warning in the log. Only with a key for OpenAI itself |
| **Local** | Any server with `/audio/speech` (Kokoro, Qwen3-TTS, ...). It gets `TTS_API_KEY`, never the OpenAI key |

Roleplay works with all three. Without ElevenLabs each voice is a request of its own and the audio tags are left out, so nobody laughs or whispers.

### The rewrite

A prompt has two parts. **The rules** are the user's (`user_settings.speech_prompt_single`, `speech_prompt_roleplay`; NULL = the default ones in `script.py`). **The format** is added by the server and shown under the field in the settings, so an edited prompt can't break the parser. In roleplay mode the server also names the agent's cast.

- The model is the auxiliary model, or the one picked in the settings (`speech_model_id`).
- One voice: a short text without Markdown is read as it is, unless the user changed the rules.
- The rewrite failed, or `TTS_PREPROCESS_ENABLED=false`: one voice reads the text without its Markdown, and roleplay splits the message at its `**Name:**` and `*action*` marks.
- A script much shorter than its scene is not the scene but a model that refused: it isn't read, the message is split at its marks instead. Only with the default rules, since a user's own may ask for a summary.
- A line with only tags is sent with ` ...`, since ElevenLabs refuses it otherwise.
- The script is kept: another try after a failed voice request only makes the audio. **Make it again** writes a new one.

The script is stored with the voices' names and the second each line starts at, which the app uses to follow the audio. ElevenLabs returns the starts of a dialogue's lines, for the other services they are where the pieces were joined. Lines that were read together have one start; a text read by one voice has none but its beginning.

**A character without a voice** (not in the agent's cast) gets one of the agent's voices for everyone else, else one of the service's, by the name and by whether the script says female or male. So a name keeps its voice, as long as the list it is picked from stays the same.

## API

Only for the conversation's owner:

| Endpoint | What |
|---|---|
| `GET /api/message/speech/{conversation}` | `available` (whether anything can speak) and the state of every speech of the conversation |
| `POST /api/message/speech/{conversation}/{message}` | Start, or return what is there. `{"again": true}` makes it new |
| `GET /api/message/speech/{conversation}/{message}/audio` | The MP3 |
| `GET /api/message/speech/{conversation}/{message}/script` | What is read: the lines, their starts, the voices' names. There as soon as the message is rewritten |
| `DELETE /api/message/speech/{conversation}/{message}` | Stop, or delete the audio |
| `GET /api/speech/prompts` | The default rules and the formats |
| `GET /api/admin/speech/voices` | The services that are set up, with their voices (admins) |
| `GET /api/admin/speech/voices/{provider}/{voice}/sample` | A voice's sample, through the server since the CSP allows no other hosts |

A state has `status` (`rewriting`, `speaking` with `part` of `parts`, `ready`, `failed`) and, while it is made, the seconds so far (`elapsed`). What went wrong is a code the app has a text for: `key`, `quota`, `voice`, `refused`, `unavailable`, `empty`, `too_long`, `interrupted`, `failed`. `refused` is a text the service won't read: ElevenLabs answers it with the 403 `forbidden` of a wrong key and says it only in the message; whether a text is refused can differ from voice to voice. One refused line fails the whole message. A row that says it is being made while no task is (the server was restarted) reads as `interrupted`.

Guests: `GUEST_MAX_SPEECH` new speeches per `GUEST_LIMIT_HOURS`, of messages of at most `GUEST_MAX_SPEECH_CHARS`. Hearing one again is free.

## Database

- **`message_speech`:** one row per message with speech (deleted with it): status, script, provider, duration, error. The audio is `FILES_DIR/speech_{conversation}_{message}.mp3`.
- **`personas.speech`** (JSONB, NULL = one voice, the server's default): `mode`, `provider`, `voice` (in roleplay the narrator's), `cast` (`[{name, voice}]`), `otherVoices` (`{female, male}`). Also in the catalog file.
- **`user_settings`:** `speech_prompt_single`, `speech_prompt_roleplay`, `speech_model_id`.

## Settings of the server

| Variable | What |
|---|---|
| `ELEVENLABS_API_KEY`, `ELEVENLABS_MODEL` | ElevenLabs, `eleven_v4` |
| `OPENAI_API_KEY`, `OPENAI_SPEECH_MODEL` | OpenAI, `gpt-realtime-2.1-mini` |
| `TTS_BASE_URL`, `TTS_API_KEY`, `TTS_MODEL` | A server of your own. No longer falls back to OpenAI |
| `TTS_VOICE`, `TTS_VOICES` | Its default voice, and its voices if it has no list of them |
| `TTS_TIMEOUT` | Seconds one request to any of the services may take (300) |
| `SPEECH_PROVIDER`, `SPEECH_VOICE` | What reads for chats without an agent and agents without a voice. Default: the first service that is set up, in the order of the table above |
| `SPEECH_MAX_CHARS` | The longest message that is read aloud (40000) |
| `TTS_PREPROCESS_ENABLED` | `false`: no model rewrites the message |

## Browser

- **`SpeechService`** knows the speech of the open conversation. It asks when a conversation opens and when the app comes back, and every 3 seconds while speech is made. Which players are open is kept in the browser, so they are there again after a restart.
- **`SpeechPlayerComponent`** under the message shows the two steps with the time so far, then the player: position, 10 seconds back and forward, speed (kept in the browser), **Make it again**. The audio starts by itself only if the app stayed open. It is loaded before the tap, since iOS plays only inside one.
- **What is read**, below the player: the script with a color per speaker, the voices' names and the audio tags. It marks the line that is being read and scrolls its own box, never the chat; a tap on a line plays from there. Whether it is open is kept in the browser.
- **Agent dialog, "Read aloud"** (`PersonaSpeechComponent`): mode, service, voice, and in roleplay mode the characters and the voices for everyone else. Every voice in a list has a button for its sample, so voices can be compared without picking them.
- **Settings, "Read aloud":** the rules per mode, with a way back to the default, and the model.

## Measured (2026-12-30, invented scenes)

| What | Time | ElevenLabs credits |
|---|---|---|
| Roleplay, 460 characters, 6 lines, 26 s of audio | about 90 s, of which 9 s for the voices | 83 |
| Roleplay, 4,090 characters, 48 lines, 233 s of audio | 202 s, with two other rewrites running beside it | 780 |
| One voice (OpenAI), a table as one sentence, 8 s of audio | 33 s | |

Most of the time goes to the rewrite, which here ran on a small server at home. A faster model can be picked in the settings: the same two scenes of about 1,100 characters took Kimi K3.1 Pro 10 to 14 s and the server at home 66 to 94 s.

## Choosing voices (ElevenLabs, 2026-12-30)

- **Speaking with a voice of the shared library adds it to the account**, without a question. The public samples (`preview_url` of `/v1/shared-voices`) cost nothing and add nothing, so compare those first. `/v2/voices` lists only the account's voices, and that list is what the app offers.
- **A voice's price** is its `rate`: 1 is normal, 2 cost 1.7 times as much in our tests.
- **Refused texts:** voices with `live_moderation_enabled` check every text. The mark is no guarantee, though: a mildly intimate line was refused with one voice that doesn't have it and read by three others. The use policy (of 2026-10-09) forbids some erotic content (incest, without consent) and doesn't name fiction between consenting adults. It also counts repeated attempts to get around it, so the app doesn't try a refused text again by itself.
- **The voice has to fit the acting:** ElevenLabs says that a calm voice won't shout well and a loud one won't whisper well, whatever the tags say.
- **What helped to choose:** the same text of 30 to 40 s for every candidate, from everyday to emotional. An audio model that rated the samples gave nearly the same points to all of them, so only listening decides.
- **An agent that is a storyteller** and also speaks as itself needs its voice twice: as the narrator's and as a character with its own name, else its name gets one of the automatic voices.

## Tests

`python backend/services/tests/speech_test.py` runs everything against fake ElevenLabs, Realtime and local servers and a real Postgres, in a `<POSTGRES_DB>_speech_test` database it creates itself. The browser's side: `src/app/services/speech.service.spec.ts` and `speech-script.spec.ts` next to the player.

## Not built

- **Better automatic voices.** A character outside the cast can get any voice of the service that is female or male, also a robot's or one made for another language. Until then: pick the voices for everyone else in the agent's settings. An idea: leave out voices of other languages (`language` in the labels) and those that are described as robotic.
- Going on without a refused line. Now one refused line fails the whole message.
- Audio that starts before it is complete.
- Playback that goes on in another chat, and lock screen controls.
- Designing voices from a description in the app. Voices made on the ElevenLabs website show up in the list.
