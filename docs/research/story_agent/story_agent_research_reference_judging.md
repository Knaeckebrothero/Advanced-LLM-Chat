# Audio models as judges of acting: reference report 1 (Q6)

- **Question:** Can audio language models judge how a line is acted (emotion, whisper or shout, irony, pace, fit to the scene, naturalness), well enough that an agent can act on it, and how do they have to be asked so that the answer is worth something?
- **Lens:** Reference
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 254312e, note `docs/story_agent.md` @ 254312e
- **Searched:** arXiv, ACL Anthology, Hugging Face, GitHub, OpenAI's and Google's docs; `docs/story_agent.md`, `docs/read_aloud.md`, `backend/services/speech/`; the live probe of the same day (`story_agent_research_live_probe.md`, "the probe" below). No model was called for this report.

## Answer

Partly, and it depends on the model. GPT-6.3 Astra hears plain things in one clip well: wrong or missing words, a whisper, hesitation, the stressed word, two different voices. It is very good at saying **which** of two takes has more of something when they really differ (263 of 266), and bad at saying **whether** they differ: it named a winner in 108 of 134 pairs that were made alike. So an agent can act on plain faults, and can use a comparison after it changed the direction. It can't use the model to decide that a take "could be better". Points, irony, subtle moods, fit to the scene and the choice between two good takes stay with the user. Nearly all older audio models are far weaker and mostly follow the words, so "takes audio" must not mean "may judge". [P] for the benchmarks, [V] for the probe; that this carries over to our own voices is [I].

## Evidence

### GPT-6.3 Astra, the one model that can listen in our stack

EARS-bench is a public multiple-choice benchmark by PolyAI. PolyAI ran Astra itself, one request per question, at default reasoning. The rows marked † are my own count from the published answers and predictions, grouped by the field `task_type`. "Words only" is the benchmark's entry of a transcript plus a text model: it shows what can be guessed without hearing.

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | Track "delivery" (1,200 questions): Astra 0.792, Gemini Decision 2 0.626, `gpt-realtime-2.1` 0.521, words only 0.443. With the clips replaced by silence, Astra fell from 0.895 to 0.307 on 114 questions, so it does listen | [P] | https://github.com/PolyAI-LDN/EARS-bench/blob/main/RESULTS.md, https://github.com/PolyAI-LDN/EARS-bench/pull/2 |
| E2 † | One clip, 50 questions each. Whisper 96% (all 11 whispers found, 2 false ones), hesitant 94%, speaking rate in given bands 96%, sarcastic yes/no 76%, sincere/sarcastic with a third option 60%, one of seven emotions 52%, raised voice 52% (chance is 50%) | [P] | `submissions/gpt-6-3-astra/predictions.jsonl` in that repository, https://huggingface.co/datasets/PolyAI/EARS-bench |
| E3 † | Its misses go one way. A raised voice was heard in 1 of 25 clips. Of 27 sarcastic clips it found 16, with 1 false alarm in 23. Of its 24 wrong emotions, 18 were "neutral" | [P] | as E2 |
| E4 † | Two clips of the same words, "which one is more …, or the same?". Really different: right in 263 of 266, the wrong way in 2. Made alike: "the same" in only 26 of 134, for styles (happy, sad, whispered, …) in 6 of 67. The false winners are spread evenly over first and second | [P] | as E2, set `compare_delivery` |
| E5 † | Two clips, which is faster, higher or louder: right in 83% when they differ, "the same" in 19% when they don't | [P] | as E2, set `compare_pitch_speed_loudness` |
| E6 † | Stressed word 95.5%. Same speaker in two clips 97%. Which of several known people speaks 80%, is it one of them at all 73%. Speech read correctly from a given text 93%, and which kind of mistake 87.5% | [P] | as E2, sets `prosody`, `speaker_id`, `tts_errors` |
| E7 | Mood against the words, five very different moods: 28 of 30. Subtle moods: 32 of 40, all misses between neighbours. A scene against its script: every planted fault found, no false alarm | [V] | the probe, E6 to E9 |
| E8 | A take with the direction against one without: 32 of 32 in both orders. Two takes with the same direction: the same choice in both orders in 5 of 6 pairs, always called "slight". Points: 8 for every directed take | [V] | the probe, E12 to E14 |
| E9 | Asked if a line had been cut in, it was wrong about the untouched recording in 2 of 3. Beside the original it named the exchanged line in 3 of 4 | [V] | the probe, E23 |

E4, E8 and E9 say the same from two independent sides: a question that assumes a difference gets one.

### Points against comparisons

| # | Finding | Label | Source |
|---|---|---|---|
| E10 | Hume's table of judges, rank correlation of points with single human votes. "Acting / role fit": best model 0.20, `gpt-audio-1.5` 0.09. Some judges, `gpt-audio-1.5` among them, gave the same points to everything in at least one test | [P] | https://huggingface.co/spaces/HumeAI/slm-judge-leaderboard |
| E11 | The same words in two tones. One clip and "which reply fits": Gemini 3 Pro 55%, 65% with a hint to mind the voice. Both clips to be matched with both replies: 84% and 91%. GPT-4o stayed near chance in both | [P] | https://arxiv.org/abs/2608.06718 |
| E12 | Naming one emotion out of a long list: best 22.7%. Which of two clips has more of a named emotion: 88.5% (Gemini 3.1 Pro) | [P] | https://arxiv.org/abs/2607.14846 |
| E13 | GPT-4o-Audio: comparisons right in 65 to 70%, points turned into comparisons 55 to 59% | [P] | https://arxiv.org/abs/2507.12705 (appendix E) |
| E14 | Which of two clips is more natural, only pairs on which people agreed: Gemini 2.5 Flash 69%, GPT-4o Audio 67%, a judge trained for it 77%. Gemini 3.8 Flash, tested later by others: 63% | [P] | https://arxiv.org/abs/2511.07931, https://arxiv.org/abs/2612.38581 |
| E15 | Audio drama scenes of about 43 s, two versions, agreement with the majority of people: follows the instruction 66%, prosody 68%, expression of single lines 72%, immersion 76%, flow 77%, interaction 82%. A single person agrees with the majority in 65 to 73% | [P] | https://arxiv.org/abs/2610.31796 |

### Fit to the scene

| # | Finding | Label | Source |
|---|---|---|---|
| E16 | Does the delivery fit the story, on real audiobooks (Mandarin): GPT-4o-Audio and Gemini 3 Pro correlate with people at 0.06 to 0.22. A model trained for it reaches 0.72 | [P] | https://arxiv.org/abs/2605.09413 |
| E17 | There, a little context helped and more than about 300 characters hurt, since the model then judged the text. A text model that first wrote a short plan of how the line should sound helped: Gemini 3 Pro from about 26% to 51% within one point | [P] | as E16 |
| E18 | Roleplay speech: untrained judges 0.23 to 0.35. The trained one reached 0.63, but -0.14 on real actors | [P] | https://arxiv.org/abs/2511.01261 |
| E19 | People disagree too. Roleplay style: two people correlate at 0.25, a stated style at 0.60. On pairs they agree in 69%, and in 51% when a tie is allowed | [P] | https://arxiv.org/abs/2506.05984, https://arxiv.org/abs/2511.07931 |

### The words instead of the voice

| # | Finding | Label | Source |
|---|---|---|---|
| E20 | Neutral words in an emotional voice, eight emotions: Gemini 2.5 Pro 35%, always guessing the commonest 17% | [P] | https://arxiv.org/abs/2510.10444 |
| E21 | Clips whose words say the opposite of the voice: seven models follow the text. A misleading hint in the prompt makes it worse, for most of them down to nearly 0. GPT-4o-Audio acts like a transcript plus a text model | [P] | https://arxiv.org/abs/2603.18048 |
| E22 | "Trust the audio" in the prompt helps little. Having the model write a transcript first makes it follow the text more (19% to 33%) | [P] | https://arxiv.org/abs/2508.15407, https://arxiv.org/abs/2602.11488 |
| E23 | Sarcasm: models use a cliché, high pitch and odd pauses. Changing only those two made up to 60% of sincere clips "sarcastic". In German, Gemini 2.5 Flash is better from the text (F1 82) than from the audio (67) | [P] | https://arxiv.org/abs/2608.30204, https://arxiv.org/abs/2510.24178 |

### How the question is asked

| # | Finding | Label | Source |
|---|---|---|---|
| E24 | Order: the closer two clips are, the more the position decides. GPT-4o-Audio called the second clip faster in 49% of cases in both orders. The drama study counts a win only if it holds in both orders | [P] | E13, E15 |
| E25 | Reasons before the verdict: +1.4 points for Gemini, -7.7 for a small open model. For fit to the story it lowered the accuracy of general models | [P] | E14 (first paper), E16 |
| E26 | Examples in the prompt: mixed. Up to four helped GPT-4o-Audio when joined into one file. In the roleplay study they hurt one task and helped the other | [P] | E13, E18 |
| E27 | Several votes: +2.2 points with ten votes of a trained judge. Astra's two misses in 30 were the same clip asked twice, so votes repeat an error | [P], [V] | E14 (first paper), the probe, E6 |
| E28 | OpenAI's own judge prompt: labels instead of points (`full_pass`, `partial_pass`, `fail`, `insufficient_evidence`), quote what was heard, "Do not infer how it sounds from captions", hide voice names, prompts and earlier scores, calibrate against people | [P] | https://developers.openai.com/cookbook/examples/audio/audio_understanding_voice_tuning_guide |
| E29 | A stated target helps: correlation with people 0.47 with an explicit clue, 0.25 without | [P] | https://arxiv.org/abs/2607.14846 |
| E30 | Time: Astra's line starts are right within 0.3 s up to second 18, then up to 1.9 s late. Older open models were off by up to 25 s in clips of 120 s | [V], [P] | the probe, E15; https://arxiv.org/abs/2510.12185 |

### Without a language model

| # | Finding | Label | Source |
|---|---|---|---|
| E31 | Predictors of quality (UTMOSv2, DNSMOS) hardly tell good voices apart: "only very weak correlations" with naturalness | [P] | https://arxiv.org/abs/2603.24430 |
| E32 | "Does it convey the requested emotion", per clip: a model trained for it 0.76, an emotion recognizer (emotion2vec+) 0.44, Gemini as judge 0.35. It knows five emotions | [P] | https://arxiv.org/abs/2612.00824 |
| E33 | Same speaker: voice embeddings 88 to 89.5%, best general audio model there 69%. Astra wasn't in that test (E6: 97% on another one) | [P] | https://arxiv.org/abs/2607.14846 |
| E34 | Whisper against normal speech, a small classifier: 99.3% and 100% on two corpora (abstract only) | [P] | https://arxiv.org/abs/2408.13746 |
| E35 | Transcripts get worse with acted speech: 1.6% wrong words in the original, 3.7 to 9.4% in emotional TTS | [P] | https://arxiv.org/abs/2601.20319 |
| E36 | Laughs and sighs: how good one sounds, best general judge 0.47, experts among themselves 0.59 to 0.70. Judges miss some and invent others | [P] | https://arxiv.org/abs/2606.15888 |
| E37 | Measured values as words in the prompt (energy, pitch, …) helped two open models by 2 to 4 points. Shuffled values helped one of them a little too | [P] | https://arxiv.org/abs/2606.07309 |

## Claims checked

| Claim (note section) | Holds? | Label | Source |
|---|---|---|---|
| "Whether a model hears the acting, or guesses it from the words, isn't known" (Measured) | No longer. Astra hears plain acting. Older models mostly follow the words | [P], [V] | E1, E7, E20, E21 |
| "An audio model gave nearly the same points to all samples" (Measured) | Yes, and it is typical | [P], [V] | E10, E8 |
| "For any other model, one that can hear listens in its place" (Proposal) | Only if that one is a tested model. `gpt-audio-1.5` hears, but its judgement is worthless | [P], [V] | E10; the probe, E6 and E8 |
| "The takes are kept, and the user or the agent picks one" (Proposal) | The agent only when the direction differs. With the same direction its choice means little | [P], [V] | E4, E8 |

## Fit to our constraints

- **Voices cost money.** This is where E4 hurts. An agent that asks "could this be better?" nearly always hears "yes", and each new take is billed. The rule has to be: a new take needs a named fault or the user's wish, never a comparison.
- **Runtime.** A comparison is one Responses request with two audio parts. No framework and no model on our server is needed.
- **Line starts.** The app has them from the voice service (`backend/services/speech/providers.py::_line_starts`), so nobody has to ask the model for seconds.
- **Private, intimate audio.** All good listeners are cloud services. One open family scored higher than Astra on "delivery" (Dialog-DCN-1, Apache 2.0, from 1.7B up). It only answers multiple-choice questions, and its maker also made the benchmark. [P] https://huggingface.co/PolyAI/Dialog-DCN-1-1.7B
- **Upstream repository.** Which model may judge must be a setting per model, and not a name in the code.

## Not found

- Any study of Astra against human listeners on acted fiction. EARS-bench's answers seem to come mostly from how a clip was made or labelled, and much of the speech is calls and short lines [I].
- Any test with clips of `eleven_v4`, apart from the probe.
- German acting: only the sarcasm set (E23) and one text in the probe.
- Explicit or intimate audio in any benchmark.
- A tested way to stop a judge from finding differences that aren't there. The rules below are built from E4, E8 and E24 and are untested as a whole.
- Public weights of the emotion judge in E32 (I didn't find a statement).

## Recommendation

These are my conclusions, not findings. They hold for GPT-6.3 Astra. Another model starts with nothing in the first list until it passes the calibration.

### Trust: the agent may report it as a fact and propose the repair

| Judgement | Why | Limit |
|---|---|---|
| Words against the script: missing, changed, repeated, a tag read aloud | E6, E7 | Confirm with the transcript or the line's length (E35) |
| A line in the wrong voice | E6 (97% for two clips), E7 | Ask "same voice as this line?", not "who of these five is it?" |
| Whisper or not | E2, E7 | |
| Hesitation, stressed word, question or statement | E2, E6 | |
| A plain mood that is there: angry, laughing, crying | E7 | From a short list of different moods. "Neutral" proves nothing (E3) |
| Pace, loudness, silences | Measure them. The model is weaker at this (E5) | No model needed |

### Ask pairwise only

| Judgement | Why | Limit |
|---|---|---|
| Which of two takes follows the direction better, after the direction was changed | E4, E8 | Only between takes with different directions |
| Which is softer, sadder, more teasing, stresses a word more | E4, E12 | The quality is named in the question |
| Which of two versions of a scene flows better | E15 | A hint: 66 to 82%, about as good as one person |
| Which of two takes is more natural | E14 | A weak hint: 63 to 69% |

### Leave to the user

| Judgement | Why |
|---|---|
| Whether the acting fits the scene or the character | E10, E16, E18, and people disagree too (E19) |
| Irony, sarcasm, mixed and subtle moods | E3, E7, E23. "I hear sarcasm" is a fair hint, "I hear none" is not |
| A raised voice that isn't there | E3. Astra calls it normal |
| Whether a laugh or a sigh is a good one | E36 |
| Two takes with the same direction, two good voices, the choice of a voice | E4, E8, E31 |
| Whether anything should be better at all, and points of any kind | E4, E8, E10 |

### Protocol for asking

1. **Free checks first:** transcript, line lengths, silences, loudness.
2. **Write the target before listening:** one or two sentences on how the line should sound, from the scene, by the writing model (E17, E29). The listener doesn't get the scene's story or the chat.
3. **Cut small:** a line with its neighbours, or a scene in pieces of about a minute. Name places by line number, never by the model's seconds (E30).
4. **One clip: ask before telling.** First "how is line 7 spoken?" with a short list of different moods and "can't tell". The target is in the list but not marked. Only the code compares the answer with the target (E21).
5. **Two takes: name the quality, not the favourite.** Both clips in one request, called 1 and 2. Don't say which one has the new direction. Answers: 1, 2 or no clear difference, and how big: clear or slight (E8, E28).
6. **Ask twice with the order swapped.** It counts only if both answers agree and both say "clear". All else is a tie, and a tie goes to the user. The swap alone isn't enough: false winners can be stable (E8).
7. **Never ask an open "what could be better?"** and never whether there is a difference. Ask for a named fault, with "none" as a normal answer.
8. **Labels, not points:** pass, partly, fail, can't tell, with the words it heard as evidence. No transcript written first (E22), no examples in the prompt, no more votes (E26, E27).
9. **What follows:** the agent acts on its own only where it costs nothing. A new take is a proposal with the reason and a play button. It never replaces the take the user has.

### Calibration, once per listening model

About 30 short invented clips, run from the smoke test and not from the app: the same words with different moods, faults against a script, and clean clips. **At least ten pairs with the same direction** have to be in it, since that is where Astra fails. My suggestion for passing: 9 of 10 faults found, no more than one false alarm in ten clean clips, 9 of 10 clear pairs right in both orders, and at most 2 of 10 same-direction pairs called "clear". A model that fails keeps "takes audio" but isn't offered as a listener.

## New questions

1. Does "clear" or "slight" really sort out the false winners? The probe has only 6 pairs with the same direction. About 20 would settle it, and it decides whether the agent may pick a take at all.
2. Does the user agree with the picks of the probe's E12 and E13? Nobody has listened yet.
3. Is a local listener (Dialog-DCN-1) good enough on our own clips and in German, if the provider's policy rules out intimate audio (Q5)?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| EARS-bench's data is CC BY-NC 4.0: fine to read and test with, not to ship in this repository | [P] | https://github.com/PolyAI-LDN/EARS-bench |

## Confidence

High that points are worthless and that comparisons beat them: many independent papers and our own probe agree. Medium for the "trust" list: one outside benchmark run once, with about 50 questions per kind and from a company with models of its own in the table, plus one small probe with three voices. Low for German, for intimate scenes and for the user's own cast, since next to nothing was tested there.
