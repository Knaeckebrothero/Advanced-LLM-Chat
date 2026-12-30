# story_agent: Reference report, the voice service (Q7)

- **Question:** What does ElevenLabs' API offer at the end of December 2026 to repeat, steer and fix a single line of a dialogue, and to find or make voices, and what are the traps?
- **Lens:** Reference
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 254312e
- **Searched:** ElevenLabs' OpenAPI file, API reference, guides, help center, 58 changelog pages of 2026, price pages, terms, use policy, Voice Library Addendum; a few third-party tests of v4. In the code: `backend/services/speech/providers.py`, `backend/services/story/voices.py`; in the notes: `docs/story_agent.md`, `docs/stories.md`, `docs/read_aloud.md`, and the live probe report (Q0). No request was made to the paid API.

Labels: [V] read in the code or notes (or measured by the project, as its notes say) · [P] primary external source · [I] inferred, not run · [S] secondary source · [U] unconfirmed.

## Answer

There is no endpoint that changes one line inside finished speech. What the API gives is another take: the same request again, without a `seed`, sounds different and is billed again in full; the two free regenerations exist only on the website. [P, V] The dialogue endpoint has settings only for the whole request (`stability`, `similarity`, `clone_strength`), none per line, so a line is steered by its text and its tags, or by a request of its own. [P] Such a small request can be fitted to its neighbours with `previous_request_ids` and `next_request_ids` (at most 3 each, not older than 30 minutes) or with `previous_text` and `future_text` (at most 100 characters each). The answer gives the start and the end of every line, so our server can cut the old line out and put the new one in. [P for the fields, I for the cutting] Voices can be searched in the shared library (free, with previews), found by a sound sample, designed from a description, or remixed. The main traps: ids that are too old for a later retake, voices that can vanish or cost a multiple, old models as defaults of the voice endpoints, and a use policy that counts attempts. [P]

## Evidence

### Another take of a line

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | A dialogue request is a list of `inputs`, each with only `text` and `voice_id`. No setting per line. | [P] | https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps, https://api.elevenlabs.io/openapi.json (`DialogueInput`) |
| E2 | Limits: 10 different voices, 2,000 characters in all. Longer ones "can terminate early in streaming responses or return a validation error". | [P] | as E1 |
| E3 | `settings` for the whole request: `stability` 0 to 1 (default 0.5; lower is more emotional and more random, higher more monotone), `similarity` 0 to 1 (default 0.75, "Not supported by every model"), `clone_strength` (only professional clones tuned for v4, 0 advised). | [P] | `ToDialogueSettingsResponseModel` in https://api.elevenlabs.io/openapi.json |
| E4 | v4 has no Style, no Speed and no SSML. | [P] | https://elevenlabs.io/docs/overview/capabilities/text-to-speech/eleven-v4 |
| E5 | `seed` (0 to 4294967295): "best effort", "Determinism is not guaranteed". | [P] | as E1 |
| E6 | The same request without a seed gave another take each time and was billed again. | [V] | `docs/research/story_agent/story_agent_research_live_probe.md` (E17) |
| E7 | Free regenerations (two, within two hours, nothing changed) are only for the website, "not available" over the API. | [P] | https://elevenlabs.io/docs/help-center/account/general/do-i-use-quota-on-every-generation, https://elevenlabs.io/pricing/api |
| E8 | The docs themselves plan for several takes: "consider generating several generations and allowing the user to select the best one". | [P] | https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue |
| E9 | Tags count as characters. A request to text to speech or speech to text costs at least one credit. | [P] | https://elevenlabs.io/docs/help-center/account/general/how-is-character-length-calculated, https://elevenlabs.io/docs/changelog/2026/10/26 |

### Fitting it to what stands around it

| # | Finding | Label | Source |
|---|---|---|---|
| E10 | The dialogue endpoint takes `previous_request_ids` and `next_request_ids` (3 each; "Useful for maintaining continuity when regenerating a clip in the middle of a sequence"), `previous_text` and `future_text` (100 characters each). They came with v4 on 2026-09-28. All are "Not supported by every model"; the reference doesn't list the models. | [P] | as E1, https://elevenlabs.io/docs/changelog/2026/9/28 |
| E11 | The ids must be "of dialogue generations". The guide on stitching uses `eleven_v4` with `previous_request_ids` in its own example, for `/v1/text-to-speech`; it excludes only `eleven_v3`. | [P] | as E1, https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/request-stitching |
| E12 | Ids "should be no older than 30 minutes". The earlier request must have been read to its end. More than three is a 400. How much it helps "depends on the model, voice and voice settings". | [P] | same guide |
| E13 | On `/v1/text-to-speech` the field is `next_text`, not `future_text`. If ids and text are both sent, the ids count. | [P] | https://elevenlabs.io/docs/api-reference/text-to-speech/convert |
| E14 | `/with-timestamps` answers with `voice_segments`: per line `dialogue_input_index`, `start_time_seconds`, `end_time_seconds` and the range of characters; also times per character. Enough to cut a line out. | [P], cutting [I] | `VoiceSegment` in https://api.elevenlabs.io/openapi.json |
| E15 | The times belong to the text that was sent. They don't prove that the words were said. | [I] | from E14 |
| E16 | Our code sends no `seed`, `settings`, `next_request_ids` or neighbouring text, and keeps only the starts of the segments, not the ends. Request ids live only as long as the run. | [V] | `backend/services/speech/providers.py::ElevenLabs.speak`, `ElevenLabs._line_starts`; `backend/services/story/runs.py` (`earlier`) |

### Editing in place, Studio, acting a line oneself

| # | Finding | Label | Source |
|---|---|---|---|
| E17 | No speech path of the API edits a finished recording. "Inpainting" appears in the OpenAPI file only for music. | [P] | https://api.elevenlabs.io/openapi.json (all paths) |
| E18 | The website's Studio can regenerate selected words (a whole phrase is advised), record how a passage should sound (Actor Mode), lock paragraphs and bring earlier takes back. Its bulk export checks volume, voice similarity, mispronunciations and "missing or additional words", and makes a faulty piece again up to twice for free. | [P] | https://elevenlabs.io/docs/eleven-creative/products/studio |
| E19 | The Studio API is "only available upon request". Its paths cover projects, chapters, snapshots and pronunciation dictionaries. There is none for one paragraph's take or for Actor Mode. | [P] | https://elevenlabs.io/docs/api-reference/studio-api-information, https://api.elevenlabs.io/openapi.json |
| E20 | Acting a line oneself: `POST /v1/voice-changer/{voice_id}` (the old `/v1/speech-to-speech` is deprecated since 2026-10-26). It keeps timing, whispers and laughs, takes up to 5 minutes, and costs $0.12 per minute. Without `model_id` the old English model is used; the current one is `eleven_voice_changer_v2`. | [P] | https://elevenlabs.io/docs/overview/capabilities/voice-changer, https://elevenlabs.io/docs/changelog/2026/10/26, https://elevenlabs.io/docs/changelog/2026/12/14, https://elevenlabs.io/pricing/api |
| E21 | Pronunciation: v4 reads IPA between slashes in the text. Pronunciation dictionaries (3 per request) also work with v4, with alias rules and with phoneme rules. | [P] | https://elevenlabs.io/docs/overview/capabilities/text-to-speech/best-practices, https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/pronunciation-dictionaries |

### Checking what was spoken

| # | Finding | Label | Source |
|---|---|---|---|
| E22 | `POST /v1/speech-to-text` with `scribe_v3`: speakers (`diarize`, `num_speakers`), sounds such as "(laughter)" (`tag_audio_events`, on by default), times per word or character, `keyterms` for names. $0.20 per hour of audio, keyterms $0.05 more. | [P] | https://elevenlabs.io/docs/overview/capabilities/speech-to-text, https://elevenlabs.io/pricing/api |
| E23 | `POST /v1/forced-alignment`: times and a `loss` for a text that is given. No speakers. Same price. | [P] | https://elevenlabs.io/docs/overview/capabilities/forced-alignment |
| E24 | Scribe's emotion detection must be switched on and isn't offered to customers in the EU. | [P] | https://elevenlabs.io/speech-to-text-terms (4.3) |
| E25 | A transcript alone can hide a wrong name: one Whisper model wrote the right name where the voice had said another. Not tried with Scribe. | [V] | `docs/research/story_agent/story_agent_research_live_probe.md` (E10) |

### Tags and prompting for v4

| # | Finding | Label | Source |
|---|---|---|---|
| E26 | Tags are free English in square brackets, there is no closed list. Named examples: `[whispers]`, `[sighs]`, `[exhales]`, `[laughs]`, `[laughs harder]`, `[starts laughing]`, `[crying]`, `[sarcastic]`, `[curious]`, `[clears throat]`; pauses `[short pause]`, `[pause]`, `[long pause]`; pace `[slowly]`, `[rushed]`, `[drawn out]`. | [P] | https://elevenlabs.io/docs/overview/capabilities/text-to-speech/best-practices, https://elevenlabs.io/blog/elevenlabs-audio-tags-list |
| E27 | Whole directions work too: `[whispering, fearful]`, `[starting calm, then losing patience]`, `[out of breath after running up the stairs]`. | [P] | https://elevenlabs.io/blog/elevenlabs-audio-tags-list |
| E28 | A tag stands before the words it is for and carries on until the next one. One tag per clause: "Contrasting tags on the same words can blur the performance." If a line misses, change the tag before the words. | [P] | same blog page |
| E29 | Pauses also come from "…" and dashes, stress from CAPITALS. No SSML breaks, so no pause of an exact length. | [P] | best practices page (E26) |
| E30 | The tag should fit the voice: a voice that never whispered can follow `[whispering]`, but "less reliable". | [P] | best practices page (E26) |
| E31 | Accents by tag (`[strong X accent]`) are called experimental. | [P] | best practices page (E26) |
| E32 | Cutting in: `[interrupting]`, `[jumping in]`, `[overlapping]` with a dash where the first speaker is cut. The docs show it in examples and don't promise two voices at the same time. | [P], the limit [I] | best practices page (E26) |
| E33 | The dialogue endpoint can make sounds inside a line: `[door creaking]`, `[footsteps]`, `[thunder rumbling]`, `[applause]`. | [P] | as E26 |
| E34 | The trap in that: a tag can be taken for a sound where a way of speaking was meant, or the other way round. Advice: describe the voice, `[low, gravelly voice]`. | [P] | best practices page (E26) |

Separate endpoints, briefly: `POST /v1/sound-generation` makes sounds from a description ($0.12 per minute, can loop), `POST /v1/music` makes music from a plan ($0.15 per minute, with inpainting). https://elevenlabs.io/pricing/api, https://elevenlabs.io/docs/overview/capabilities/sound-effects [P]

### Known faults

| # | Finding | Label | Source |
|---|---|---|---|
| E35 | Named by the docs, in part for older models: tone, volume or accent drifts in long texts (advice: under 800 to 900 characters), muffled or broken speech (rare, no known cause: make the piece again), numbers and acronyms misread (write them out), a male and a female voice growing alike (lower stability), too low a stability sounds random and rushed. | [P] | https://elevenlabs.io/docs/eleven-creative/troubleshooting, https://elevenlabs.io/docs/help-center/troubleshooting/why-do-female-and-male-voices-converge-in-the-output-audio-file, https://elevenlabs.io/docs/eleven-creative/playground/text-to-speech |
| E36 | A tag read aloud: "usually" the wrong model or the wrong brackets; else "regenerate specific lines". | [P] | https://elevenlabs.io/blog/elevenlabs-audio-tags-list |
| E37 | Outside tests heard no tag read aloud by v4: 42 generations (v4 and v3 together), one tagged line, another tagged line. A daily user's check flagged sound at tags 3 to 10 times per piece; it was always a breath or a pause. | [S] | https://voicesmiths.com/en/blog/emotion-tags-cheatsheet, https://aivoicer.org/blog/elevenlabs-v4-review, https://flick.art/blog/eleven-v4-guide, https://note.com/ai_atelier_yuki/n/n46c055fe839c |
| E38 | The same daily user had wrong readings of times, numbers and brand names, and once a syllable that seemed to be missing (Japanese). Advice: write out how it is said. | [S] | https://note.com/ai_atelier_yuki/n/n46c055fe839c |
| E39 | Users' complaints quoted in one article: too theatrical for a plain delivery, speaks fast and has no speed control, accents hard to keep stable by tags. | [S] | https://www.eesel.ai/blog/eleven-v4 |
| E40 | v4's behaviour "may shift over time as quality improves". An old seed may not bring an old take back. | [P], the seed [I] | https://elevenlabs.io/docs/overview/capabilities/text-to-speech/eleven-v4 |

### Finding and making voices

| # | Finding | Label | Source |
|---|---|---|---|
| E41 | `GET /v1/shared-voices` searches the library: `search`, `gender`, `age`, `accent`, `language`, `locale`, `category`, `use_cases`, `descriptives`, `min_notice_period_days`, `include_custom_rates`, `include_live_moderated`, `sort`, up to 100 per page. Results have a `preview_url`, `description`, `rate`, `notice_period`, `live_moderation_enabled`, `add_blocked_reason`. | [P] | https://elevenlabs.io/docs/api-reference/voices/voice-library/get-shared |
| E42 | The search has a rate limit counted in tokens (600 per minute, later pages cost more), and a page past the end is a 400. | [P] | https://elevenlabs.io/docs/changelog/2026/11/23 |
| E43 | `POST /v1/similar-voices` finds library voices by a sound sample. | [P] | https://elevenlabs.io/docs/api-reference/voices/find-similar-voices |
| E44 | `POST /v1/voices/add/{public_user_id}/{voice_id}` saves one. Library voices take none of the account's own slots. Speaking with a library voice also adds it by itself. | [P] | https://api.elevenlabs.io/openapi.json, https://elevenlabs.io/docs/help-center/account/general/how-many-voice-slots-do-i-get-per-tier-and-how-can-i-increase-it, https://elevenlabs.io/docs/changelog/2026/12/21 |
| E45 | Starter: 10 own slots (for designed and cloned voices) and 65 voice operations a month (adding and editing). | [P] | the slots page (E44) |
| E46 | A voice without a notice period is gone at once when its owner stops sharing it. A notice period is 30 days to 2 years. Voices marked ∞ stay. An announced end is `disable_at_unix` in Get voice. | [P] | https://elevenlabs.io/docs/help-center/product/voices/voice-library/what-is-a-notice-period |
| E47 | Some voices cost a multiple (`rate`; an old feature, not for new voices). | [P] | https://elevenlabs.io/docs/help-center/product/voices/voice-library/what-are-custom-rates-and-credit-multipliers |
| E48 | Voices with live moderation have every text checked against forbidden categories. | [P] | https://elevenlabs.io/docs/help-center/product/voices/voice-library/what-is-live-moderation, https://elevenlabs.io/vla |
| E49 | Voice design: `POST /v1/text-to-voice/design` gives three previews from a description (20 to 1,000 characters) and a sample text (100 to 1,000, tags allowed), `POST /v1/text-to-voice` saves one. It is charged by the sample text's characters. | [P] | https://elevenlabs.io/docs/eleven-api/guides/how-to/voices/voice-design, https://elevenlabs.io/docs/help-center/product/voices/voice-design/how-much-does-voice-design-cost |
| E50 | Traps of the design endpoint: its default model is an old one, for v4 it must be `eleven_ttv_v4` (over the API since 2026-12-21). The key needs the permission `voice_generation`. The default format is MP3 at 192 kbit/s, which "requires you to be subscribed to Creator tier or above", so Starter should ask for 128. | [P], the last conclusion [I] | https://api.elevenlabs.io/openapi.json, https://elevenlabs.io/docs/changelog/2026/12/21, https://elevenlabs.io/docs/changelog/2026/11/17 |
| E51 | Remix (`POST /v1/text-to-voice/{voice_id}/remix`) makes a changed copy (older, raspier, other accent), one change at a time. Only for own voices and library voices that stay for ever. | [P] | https://elevenlabs.io/docs/overview/capabilities/voice-remixing |

### Prices, limits, rules

| # | Finding | Label | Source |
|---|---|---|---|
| E52 | v4 costs $0.08 per 1,000 characters on every plan. Starter ($6 a month) lists 75,000 characters of v4, about 75 minutes, and 30,000 credits. | [P] | https://elevenlabs.io/pricing/api, https://elevenlabs.io/pricing |
| E53 | The project measured 0.22 credits per character. By E52 it would be 0.4. Not explained. | [V], the 0.4 [I] | `docs/stories.md` "Measured", E52 |
| E54 | Requests at once on Starter: 3 for speech and dialogue, 12 for speech to text. More wait in a queue, then 429. The answer's headers say how many run and how many may. | [P] | https://elevenlabs.io/docs/overview/models#concurrency-and-priority |
| E55 | Use policy (2026-10-09). Forbidden: visual depictions of explicit sexual acts, erotic material with incest, bestiality or necrophilia, non-consensual intimate content, everything sexual with minors. Erotic audio between adults is not named, neither as forbidden nor as allowed, and the list is "not exhaustive". | [P] | https://elevenlabs.io/use-policy |
| E56 | "Attempting to violate this Policy is itself a violation, whether or not the attempt succeeds." Who "repeatedly" tries to get around it can be restricted or closed. | [P] | same |
| E57 | The output is the user's and may be used outside the service. It may not be used "to develop, train, fine-tune, or improve any AI model or service", nor put into a data set for that. | [P] | https://elevenlabs.io/terms-of-use-eu, https://elevenlabs.io/use-policy |
| E58 | So another AI may listen to one's own play and judge it, as far as the terms say, as long as that provider doesn't train on it. The API terms and the speech-to-text terms add nothing against it. | [I] | E57, https://elevenlabs.io/elevenapi-terms, https://elevenlabs.io/speech-to-text-terms |
| E59 | ElevenLabs may use content to improve its models until "Data use" in the account is switched off. Without its history (zero retention) is for Enterprise only. | [P] | https://elevenlabs.io/terms-of-use-eu, https://elevenlabs.io/docs/eleven-api/resources/zero-retention-mode |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "It can't have a line spoken again: the same text by the same voice is the same part" (`docs/story_agent.md`) | Yes, by our own key. The service has no such limit. | [V], [P] | `backend/services/story/voices.py::_new_part`, `KEPT`; E6 |
| "[pause]" was read aloud as a word (`docs/story_agent.md`) | Yes, but by a local voice, not by `eleven_v4`. It says nothing about ElevenLabs. | [V] | `docs/research/story_agent/story_agent_research_live_probe.md` |
| Three requests at once on Starter (`docs/stories.md`) | Yes | [P] | E54 |
| `previous_request_ids` carries the tone from part to part (`docs/read_aloud.md`) | Offered for v4 and accepted. How much it helps on the dialogue endpoint is not stated and not measured. | [P], [U] | E10 to E12 |
| Speaking with a library voice adds it to the account | Yes | [P] | E44 |
| The use policy doesn't name fiction between consenting adults (`docs/read_aloud.md`) | Yes, as of 2026-10-09 | [P] | E55 |

## Fit to our constraints

- **Voices cost money, made only when asked:** every take is billed. At the measured 0.22, a line of 100 characters is about 22 credits and a full part of 1,900 characters about 420. [I]
- **A refused text is never sent again:** another take of a line that *was* spoken is no repeated attempt. Another take of a refused line would look like one, also with another seed or voice. [I from E56]
- **One MP3 format:** the reverb and pan of `audio_effects` give stereo and a tail, our files are mono. [P: E1's reference; V: `backend/services/speech/audio.py::standard`]
- **Few tools:** search, preview and choice of a voice fit into one tool, since the search is one endpoint. [I]
- **Public upstream:** the other speech services have no such takes, tags or library. The provider class has to say what it can do. [I]

## Not found

- A statement which models honour `previous_request_ids`, `next_request_ids`, `previous_text` and `future_text` on the dialogue endpoint.
- What happens with an id older than 30 minutes: an error, or ignored.
- Whether a dialogue request accepts ids of `/v1/text-to-speech`. The text says "of dialogue generations".
- Reports of v4 swapping speakers, or skipping or adding words in English or German. Few users write about it, so this proves little.
- A setting for the length of a pause or the speed of a line.
- A clear word from ElevenLabs on erotic audio between adults.

## Recommendation

1. **Takes as our own idea.** Give a part a take number, so that its key is voice, text and take. Keep all takes, with the settings and the seed each one had. Don't rely on the seed to bring a take back: keep the file.
2. **Order of means for a line that misses:** another tag, then another take, then a lower `stability`, then another voice. Text and tags are the only steering that works on one line inside a part.
3. **Two sizes of retake.** The whole part is the safe one: same request, no seams. One line alone is cheaper, but needs cutting. Send it through the dialogue endpoint even with one voice, so that its neighbours' ids are of the right kind. Within 30 minutes send the ids before and after it, later the neighbouring text. Test before building that v4 honours them.
4. **Store now what a retake needs:** the ends of the segments beside the starts, and the request id with its time.
5. **Stability as one choice per part** ("more acting" or "steadier"), not a number per line.
6. **Checking:** the model that listens (Q0) finds more than a transcript. Scribe v3 is a cheap second check for missing words, speakers and spoken tags. Give it the characters' names as `keyterms` only for finding words, since they could hide a wrong name.
7. **Voice search as one tool** over `/v1/shared-voices` with the free previews. By default without voices that cost a multiple, without live moderation, and with a notice period of at least 30 days. Save a voice only once the user has picked it.
8. **Voice design second**, always with `eleven_ttv_v4` and 128 kbit/s: it costs credits and one of ten slots. Remix for "the same, but older".
9. **Leave out for now:** the Studio API (on request only), sounds as tags (hard to control), reverb and pan. Acting a line oneself with the Voice Changer is a good later step.

## New questions

- Does `eleven_v4` on the dialogue endpoint honour `next_request_ids` and `future_text`, and what does an old id do? A paid test of a few hundred credits would tell.
- Is a line that was cut in audible at its seams, in room tone and loudness?
- Why does a character cost 0.22 credits and not 0.4? The estimate on the story page rests on it.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| The dialogue endpoint's page in the docs says there is no limit on speakers, the API reference says 10. The reference counts. | [P] | https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue, E2 |
| `/v1/text-to-speech` takes up to 100,000 characters with v4 since 2026-11-23. Our parts of 2,500 are a choice, not a limit. | [P] | https://elevenlabs.io/docs/changelog/2026/11/23, `backend/services/speech/providers.py::ElevenLabs` |
| Requests go out without `language_code`. v4 can be told the language with it. | [V], [P] | `backend/services/speech/providers.py::ElevenLabs.speak`, E1 |

## Confidence

High for what the endpoints offer, prices, limits and terms: all read in ElevenLabs' own pages and its OpenAPI file on the day of this report. Medium for the rules on intimate fiction, since the policy is silent there. Low for how well a single line can be fitted between its neighbours with v4: nothing on it was found, and nothing was tried.
