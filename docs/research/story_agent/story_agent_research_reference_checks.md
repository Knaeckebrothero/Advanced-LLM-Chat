# Checks of generated speech without a language model: reference report 8 (Q8)

- **Question:** Q8. Which automatic checks of generated speech find real faults cheaply and reliably, without a language model judging it? How do people who make synthetic speech in quantity do quality control, and which thresholds and pitfalls do they report?
- **Lens:** Reference
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 254312e, `docs/story_agent.md` @ 254312e
- **Searched:** `backend/services/speech/`, `backend/services/story/`, `backend/services/audio_handler.py`, `docs/read_aloud.md`, `docs/stories.md`. Source of tts-audiobook-tool, Chatterbox-TTS-Extended, epub2tts, AllTalk, Kokoro-FastAPI, ttsproof, openai-whisper, faster-whisper, WhisperX and vLLM. Papers on TTS evaluation, corpus filtering, Whisper's faults, word times and speaker verification. Docs of ElevenLabs, OpenAI, ffmpeg, EBU, Apple and Google Play Books. Reports by people who run such checks

## Answer

One check does most of the work: transcribe each part, align the transcript with the script, and look at every **line**, not at one score for the part. It finds missing lines, cut ends, repeated or added words, and audio tags read as words. People who make audiobooks with TTS all do a form of this [P]. Its weak side is false alarms from the recognizer: names, numbers, compounds and very short lines. In one evaluation 55% of the uncertain cases were the recognizer's fault [P]; another maker's check rejected 4 of 8 good clips until it only warned [S]. So a finding should need a second witness, which here is free: the time the line took. Long silences are cheap and safe to check with ffmpeg. Loudness should be measured but hardly ever reported. The right speaker, clicks and pitch are not worth building now: they need new models or give mostly false alarms on short, whispered or acted lines [P]/[S]. No source has thresholds for acted dialogue in German and English, so nearly all of them need calibration on audio that already exists. `likeness()` is not good enough here: it gives one score for a whole part, and a missing line barely moves it (probe below).

## Evidence

### What we have

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | `likeness(said, text)` lowercases both, takes the words, and returns `difflib`'s similarity ratio. It is symmetric, so added words lower it as missing ones do. It gives no place and no line. It doesn't remove tags, unify numbers or contractions, or normalise Unicode; its only caller removes the tags first | [V] | `backend/services/speech/providers.py::likeness`, `::_words`, `::OpenAISpeech._speak_piece` |
| E2 | That caller tries again below 0.9 and gives up below 0.5, on pieces of up to 1,800 characters. The transcript it compares is the Realtime model's own, not that of an independent listener | [V] | `backend/services/speech/providers.py::OpenAISpeech` (`ALIKE`, `REFUSED`, `_say`), `::_PieceByPiece.PIECE_CHARS` |
| E3 | Stories with ElevenLabs get no check of the audio at all | [V] | `backend/services/story/voices.py::make_part` |
| E4 | A dialogue request returns, per line, start **and end**, and times for every character. The code keeps only the starts | [P] / [V] | https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps · `providers.py::ElevenLabs._line_starts` |
| E5 | A part where all lines have one voice (often the narrator) is sent as one text without timestamps, so only its first line has a start. The same endpoint exists with character times and also takes `previous_request_ids` | [V] / [P] | `providers.py::ElevenLabs.speak` · https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps |
| E6 | The transcription helper returns only text. It sends no names (`prompt`), asks for no times, and uses one language for the whole server (`WHISPER_LANGUAGE`). Without an endpoint of its own it goes to OpenAI | [V] | `backend/services/audio_handler.py::_transcribe_with_openai`, `backend/config.py` (`WHISPER_BASE_URL`) |
| E7 | openai-whisper is already a requirement and brings numpy, torch and Whisper's text normalizers. scipy, librosa, jiwer and torchaudio aren't installed | [V] | `requirements.txt`; packages of the local virtual environment |
| E8 | A tag is `[…]` with at most 80 characters. A longer one, or one in round brackets, isn't seen as a tag by the code. ElevenLabs says a tag is usually read aloud when it isn't formatted correctly, and asks for square brackets | [V] / [P] | `backend/services/speech/script.py::TAG` · https://elevenlabs.io/blog/elevenlabs-audio-tags-list |

### How others do it

| # | Finding | Label | Source |
|---|---|---|---|
| E9 | tts-audiobook-tool (the most worked-out one): Whisper per segment, both texts normalised, words aligned, errors counted as missing, added or replaced. Allowed errors: words ÷ 10, rounded up (one more or less by a setting). Forgiven: words that sound the same, listed equivalents (`did not` = `didnt`), split or joined words, and **every uncommon word**, since those are names the recognizer gets wrong. Word lists exist only for English and Spanish, not German | [P] | https://github.com/zeropointnine/tts-audiobook-tool/blob/master/docs-dev/tts-validation-architecture.md |
| E10 | The same tool also fails a segment that takes longer than 1.5 s + 0.75 s per word + 2 s | [P] | https://github.com/zeropointnine/tts-audiobook-tool/blob/master/tts_audiobook_tool/constants.py |
| E11 | Chatterbox-TTS-Extended: letters compared with the same `difflib` ratio; 0.85 passes, on a retry 0.95; three attempts by default | [P] | https://github.com/petermg/Chatterbox-TTS-Extended/blob/main/Chatter.py |
| E12 | AllTalk's checker wants a likeness over 98 of 100 by default. epub2tts has a ratio the user sets, 0 turns it off | [P] | https://github.com/erew123/alltalk_tts/blob/alltalkbeta/system/tts_diff/tts_diff.py · https://github.com/aedocw/epub2tts |
| E13 | An audiobook studio's maker: a passage passes if 80% of its words appear in order. Passages under 4 words aren't checked. One retry, kept only if better, then the label **Check** with "It sounds right: keep it". Blind spots they name: a repeated sentence still scores 100%, and wrong numbers pass | [S] | https://dev.to/cleora/how-i-check-an-audiobook-for-missing-words-4kjb |
| E14 | A maker of narrated clips: a hard gate rejected 4 of 8 clips that "sounded fine", because Whisper misspelled names. Giving Whisper each line's **names** as its prompt raised the passes from 25 to 37 of 40 labelled lines, and no real misreading got through. A sentence before the names made Whisper invent text at pauses. The gate now only warns | [S] | https://ai-muninn.com/en/blog/voxcpm2-news-shorts-narration-2080ti |
| E15 | ttsproof, 390 samples of a production TTS: 0 faults of the audio itself (silence, clipping, loops, tail). Of 42 cases the recognizer was unsure of, 23 (55%) were its own mistakes and 19 (45%) real ones, all in short letters and acronyms. So it marks them for a person instead of failing them. One service, one rater, hard edge cases | [P] | https://github.com/Mormolykos/ttsproof/blob/main/RESULTS.md |
| E16 | Penguin Random House's tool for recorded audiobooks looks for missing, added, repeated and misread text and for silences **over 3 s**. Digital glitches were only planned. It names the hard part as telling real differences from noise, such as the format of a date | [P] | https://tech.bertelsmann.com/en/blog/articles/orion-qc |
| E17 | Google Play Books checks uploads for skips, repeats, long silence and test tones, and gives no thresholds. The publisher listens at the place and can click "Audio is correct", which removes the finding | [P] | https://support.google.com/books/partner/answer/9550388?hl=en |
| E18 | Google's metrics for TTS robustness: stretches over 1 s that belong to no word (pauses, babble, repeats, failure to stop), and the share of words missing in a transcript. They call these an upper bound, since the recognizer makes mistakes too | [P] | https://arxiv.org/abs/2010.04301 |
| E19 | Filters for speech corpora: samples over 10% character error rate are dropped (MMS, removes 1.7%); a segment is an outlier if its time per character or phone lies 1.5 interquartile ranges outside the quartiles (Emilia) | [P] | https://arxiv.org/abs/2305.13516 · https://arxiv.org/abs/2501.15907 |
| E20 | Invented speech is most common in short texts of one word | [P] | https://arxiv.org/abs/2606.21990 |

### Whisper's faults

| # | Finding | Label | Source |
|---|---|---|---|
| E21 | large-v3 wrote words for 40.3% of 301,317 files without speech (human sounds: 36.7%). Two phrases, "thank you" and "thanks for watching", are about 35% of them | [P] | https://arxiv.org/html/2501.11378v1 |
| E22 | About 1% of transcripts of real speech (mid-2023) had invented phrases, more often with more time without a voice | [P] | https://arxiv.org/html/2402.08021v2 |
| E23 | Whisper's own guards: a segment is decoded again if it compresses by more than 2.4 or its mean log probability is under −1.0. An option skips silences around likely inventions, but it needs word times | [P] | https://github.com/openai/whisper/blob/main/whisper/transcribe.py |
| E24 | Whisper's normalizers drop text in square and round brackets, so `[laughs]` in a transcript does no harm. The English one also drops "hmm" and "uh" and turns number words into digits. There is no German one, so "elf" and "11" stay different | [P] | https://github.com/openai/whisper/tree/main/whisper/normalizers · https://huggingface.co/primeline/whisper-large-v3-turbo-german/discussions/1 [S] |
| E25 | Standard German read by professionals: large-v3 has 9% wrong words but only 3% wrong letters. So comparing letters is much kinder to German than comparing words | [P] for the figures, [I] for the conclusion | https://arxiv.org/pdf/2506.02894 |
| E26 | A recognizer also hides faults. A click inside a word and a noise after the last one passed a perfect transcript | [S] | https://dev.to/bitavu/the-transcript-was-perfect-the-audio-wasnt-3hn2 |

### Times, silence, loudness, speaker, clicks

| # | Finding | Label | Source |
|---|---|---|---|
| E27 | Whisper's word times are about 150 ms early on average. ElevenLabs' Scribe v2 is off by 32 to 36 ms, WhisperX with the known text by 37 to 52 ms | [P] | https://arxiv.org/abs/2609.32396 |
| E28 | WhisperX needs a model per language and gives no time to words with digits | [P] | https://github.com/m-bain/whisperX (Limitations) |
| E29 | ElevenLabs' forced alignment gives a `loss` per word. Its scale isn't explained. Costs as much as speech to text. Speaker labels in the text aren't supported | [P] | https://elevenlabs.io/docs/api-reference/forced-alignment/create · https://elevenlabs.io/docs/overview/capabilities/forced-alignment.md |
| E30 | Silence limits in use: 2 s under −45 dB (Kokoro-FastAPI), 2 s under an amplitude of 0.003 (ttsproof), 3 s (E16). ffmpeg's `silencedetect` defaults to −60 dB and 2 s | [P] | https://github.com/remsky/Kokoro-FastAPI/blob/master/examples/assorted_checks/validate_wav.py · https://github.com/Mormolykos/ttsproof/blob/main/src/ttsproof/config.py · https://ffmpeg.org/ffmpeg-filters.html#silencedetect |
| E31 | Loudness targets: −23 LUFS for broadcast (EBU R 128), −16 ± 1 for Apple Podcasts; true peak at most −1 dBTP for both. Loudness range means nothing for short pieces | [P] | https://tech.ebu.ch/docs/r/r128s1.pdf · https://podcasters.apple.com/support/audio-requirements |
| E32 | 239 segments of four synthetic voices, all with the same peak: neighbours at a change of voice differed by 1.3 LU (median), 3.9 (90th percentile), 7.9 (most). Loudness within one voice spread more than between voices. The tool evens this out with a gain per segment and names the price: a whisper next to a shout is flattened. `loudnorm` over the whole file didn't help | [P] | https://github.com/zeropointnine/tts-audiobook-tool/blob/master/docs-dev/loudness-leveling.md |
| E33 | Cut end: louder than −20 dBFS in the last 10 ms, on audio whose peak was set first. Hissing sounds give false alarms. There it only counts as one more word error | [P] | https://github.com/zeropointnine/tts-audiobook-tool/blob/master/tts_audiobook_tool/sound/sound_extra_util.py |
| E34 | Telling speakers apart: 2.4% equal error rate with 3 s of speech, 18.4% with 1 s. Whisper against normal voice: 9.8 to 12.8%, against 0.6 to 1.2% for normal speech only | [P] | https://arxiv.org/pdf/2609.25007 · https://arxiv.org/pdf/2305.02147 |
| E35 | A search for stray sounds (under 110 ms between silences) gave three hits, two of them normal speech. It can't find a missing 23 ms | [S] | same page as E26 |

## Probe log

Nothing of the app was run, no service was called. Files were in the session's scratch folder. Machine: desktop with an i9-14900K, ffmpeg 8.1.4.

**1. ffmpeg's cost.** One hour of synthetic speech (espeak-ng, looped) as 128 kbit/s mono MP3, one thread:

| Filters in one pass | Time |
|---|---|
| `silencedetect`, `astats`, `ebur128` with true peak | 7.2 s |
| `silencedetect`, `ebur128` without true peak | 3.0 s |

A server's core is slower. A test silence of 3.0 s was found with `silencedetect=n=-45dB:d=2`.

**2. A cut end in an MP3.** Cut in the middle of a word, the last 60 ms were the encoder's padding (−31 to −180 dB). So E33's window of 10 ms never fires on our stored files. The loudest 10 ms of the last 100 ms were 4 dB under the speech level.

**3. `likeness()`,** copied out of the repository, on an invented part of 128 words (a real one can have more than twice as many):

| Fault | Score |
|---|---|
| A short line is missing | 0.984 |
| A tag is read aloud (two words) | 0.992 |
| A sentence is missing | 0.955 |
| The end is cut off | 0.959 |
| A sentence is said twice | 0.948 |

All of them pass `ALIKE` (0.9). On a single line it fails the other way, with nothing wrong: `Hafen Mauer` for `Hafenmauer` 0.80, `25` for `fünfundzwanzig` 0.86, `I am` for `I'm` 0.67, a name in a line of four words 0.75. ß and ss are the same to it.

**4. Coverage per line.** Script and transcript as letters without spaces, aligned once with `difflib`, then the share of each line's letters that were found (about 20 lines of Python). Invented transcripts with a misheard name, other spelling and a dropped "Hm.":

| Case | Result |
|---|---|
| Good reading | every line 0.88 to 1.0, only "Hm." 0.0 |
| Line missing | that line 0.0, the others as before |
| Tag read aloud | the word `whispering` as extra text, at its line |
| Sentence said twice | the whole sentence as extra text |
| End cut off | last line 0.36 |
| German: compound split, `25`, name, "Haha" added | 0.79, 0.91, 1.0, nothing extra |

A part of 2,100 characters takes 0.01 s. These are written transcripts, not Whisper's answers to real audio.

**5. Whisper's English normalizer** turned `O'Neil` into `0 neil`.

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "Nothing checks the audio either" (What is missing, 1) | Yes for ElevenLabs. With OpenAI's voices the model's own transcript is compared | [V] | E2, E3 |
| "a transcript against the script, silences, loudness, speed per line" (Proposal) | Transcript, time and silence: yes. Loudness: measure, hardly report. Speed: as a second witness, not as a finding of its own | [I] | E10, E16, E32 |
| The voice service gives the start of every line (brief) | Only in parts with more than one voice | [V] | E5 |
| "a part that differs is made once more" ([read_aloud.md](../../read_aloud.md), Voice services) | Only if more than about 10% differs. A missing sentence can pass | [V] and probe 3 | E1, E2 |

## Fit to our constraints

- **No GPU, no new packages.** ffmpeg, `difflib` and the transcription endpoint are enough. Whisper's basic normalizer is 30 lines; importing it loads torch (2 s here), so copying the rules is lighter.
- **Voices cost money.** The other tools make a bad piece again by themselves. Here a finding must not do that. It is shown, and the user decides.
- **Private chat.** If the transcription endpoint is OpenAI's, the audio goes to one more service. This has to be said, or limited to an endpoint of one's own.
- **The server's local Whisper is too slow for this.** openai-whisper's small model takes 7 minutes for 13 minutes of audio on 8 threads [P] (https://github.com/SYSTRAN/faster-whisper), so about 32 minutes for an hour. It has one thread, which voice messages use too. The check should need the endpoint.
- **Not every endpoint has word times.** OpenAI gives them only with `whisper-1`, which ends on 2027-02-26 (https://developers.openai.com/api/docs/deprecations). Checking coverage per line doesn't need them.

## Not found

- Error rates of any of these checks on acted dialogue with laughs, sighs and whispers. The papers on such sounds measure other models.
- Tested thresholds for German. The best open tool has no word list for it.
- A meaning or threshold for `loss` in ElevenLabs' forced alignment.
- Whether ElevenLabs' line times stay right when a line is skipped or a tag is read aloud.
- A measured rate of wrong voices, skipped lines or spoken tags for Eleven v4.
- ACX's current page didn't load as text, so its limits aren't used here.
- How large publishers check AI narration. Only E16 and E17, both for any narration.

## Recommendation

**Principles**

1. **A finding says "listen here", never "broken".** Nothing is made again or blocked because of it (E14, E15, E17).
2. **Two witnesses for a missing or added line:** the transcript and the time. One alone goes only to the agent, marked as unsure.
3. **"Sounds right" stays.** The user can dismiss a finding, and it stays away for that audio. Findings belong with the part, so a new take has its own.
4. **At most a few per scene.** If a part has many, say once that the transcript doesn't fit, since then the recognizer probably failed.

**Checks worth building,** in this order. "Calibrate" means that no source fits our case.

| Check | Method | Threshold | False alarms expected | Cost for an hour of audio |
|---|---|---|---|---|
| **0. Script, before the voices** | Brackets that `TAG` doesn't match (over 80 characters, round, not closed), leftover Markdown | Exact (E8) | Hardly any. Round brackets can be meant | None, and it saves credits |
| **1. Words per line** | One transcript per part, with the language and the names as the prompt. Coverage per line by letters, as in probe 4 (E25). Tags and laughs are left out first | *Missing:* under 50% of a line with 4 words or more; calibrate (others use 80 to 90% for a passage, E9, E11, E13). *Tag read aloud:* extra words that are the words of a tag at that place, exact. *Added or repeated:* 4 or more extra words that aren't one of Whisper's known inventions (E21); calibrate | Names, numbers, dialect, whispers. Apart from a tag's words, a single word is never reported. Lines under 4 words only together with check 2 | About 1.3 to 5 min on a GPU (scaled from faster-whisper's figures for large-v2 on an RTX 3070 Ti). Bought: $0.27 (`gpt-transcribe`), $0.20 to 0.25 (ElevenLabs Scribe) |
| **2. Time per line** | Start and end from the voice service, against the line's words | *Too long:* over 1.5 s + 0.75 s per word + 2 s (E10). *Too short:* far under the voice's usual time per letter; calibrate, with E19's rule as a start | Slow, acted lines, and pauses the script asks for. So only as a witness for 1, or together with 3 | None |
| **3. Long silence** | `silencedetect=n=-45dB:d=3` per part. The pause after a scene isn't in the parts | 3 s (E16), −45 dB (E30) | A pause asked for by a tag. Very soft whispers can be under −45 dB; calibrate | 3 to 7 s for 3, 4 and 5 together (probe 1) |
| **4. Empty or cut part** | Nearly silent as a whole. Or the last line's end is missing in 1 **and** the loudest 10 ms of the last 100 ms are near the speech level | Whole part under −40 dBFS RMS (Kokoro-FastAPI's limit of 0.01). Near: 6 dB; calibrate (E33, probe 2) | A last word that ends in a hiss, if it were used alone | in 3 |
| **5. Loudness of a part** | `ebur128`, a part against the median of its scene | Report over 6 LU; calibrate (E32 has jumps up to 7.9 without a fault) | Whispered scenes. So only for the agent at first. If parts really jump, a gain per part is better than a finding | in 3 |

**Not now**

- **The right speaker.** We send the voice per line, so a wrong voice is mostly a wrong name in the script, which check 0 can catch. Hearing it needs a new model and fails on short and whispered lines (E34).
- **Clicks, pitch, quality scores.** Mostly false alarms, or no fault found (E15, E35). A listening model or the user is better at this.
- **Forced alignment and Whisper's word times.** The voice service's line times are there already.
- **`likeness()` for stories.** Keep it for the OpenAI voices, or replace it there with the coverage per line too.

**What to change for it:** keep the lines' ends as well as their starts, and use the endpoint with timestamps for parts of one voice (E4, E5). Give the check its own transcription call with the story's language and names, apart from the one for voice messages. Send only names as the prompt, no sentence (E14).

**How to calibrate without spending credits:** the owner has a story of 31 parts and 58 minutes ([stories.md](../../stories.md), "Measured").

1. Run the checks over it and listen to every finding.
2. Make faults with known places from the same audio: cut a line out at its start and end, put one in twice, add silence, cut an end.
3. Set the thresholds so that every made fault of a whole line is found, with at most one false finding in ten minutes. The number is a suggestion, for the owner to decide.
4. Do the same with a German story. Until then, report only checks 0 and 3, tags read aloud, and lines missing by both witnesses.

## New questions

- May the audio of a story go to OpenAI for a transcript if the server has no transcription endpoint of its own, or is the check then off?
- Do ElevenLabs' line times show a skipped line? One paid test, or the parts that exist, would tell.
- Does the endpoint in use take `prompt` and `language`? Hosted Whisper does; other servers have to be tried.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| `whisper-1`, the default of `WHISPER_MODEL`, ends on 2027-02-26, as do OpenAI's other transcription models up to `gpt-4o-transcribe`. The replacement is `gpt-transcribe`, which takes `languages` in place of the `language` we send | [P] / [V] | https://developers.openai.com/api/docs/deprecations · https://developers.openai.com/api/docs/guides/speech-to-text · `backend/services/audio_handler.py::_transcribe_with_openai` |
| `OpenAISpeech` can accept a piece with a missing sentence, see "Claims checked" | [V] and probe 3 | `backend/services/speech/providers.py::OpenAISpeech.ALIKE` |

## Confidence

**High** that a transcript per line, time and silence are the right checks, that names and short lines cause the false alarms, and that `likeness()` is too coarse. Several independent makers and papers agree, and the probe shows the last point. **Medium** for the order and for leaving out speaker and clicks. **Low** for every threshold marked "calibrate": no source covers acted dialogue in two languages, and nothing was tried on real audio of this app.
