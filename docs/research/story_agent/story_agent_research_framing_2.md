# Audio plays made with language models: framing report 2 (Q10)

- **Question:** Q10. What have researchers and open-source projects built to make audio plays, audiobooks, podcasts or voiced stories with language models and agents, how are these systems put together, and what was measured to help (and what wasn't)? In particular: does a loop of making, listening and correcting beat making once, how many rounds help, when does it get worse, and does it help more than picking the best of several takes?
- **Lens:** Framing (without knowledge of the existing proposal)
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 254312e (not read, on purpose; `docs/story_agent.md` was not opened)
- **Searched:** WebSearch for audio drama, audiobook and podcast agents, critic and director agents, listening models as judges, best-of-n for speech, images and video, self-critique in story writing, tools for voice direction, open-source audiobook makers. The full texts of the papers cited below were read in their result, ablation and limitation parts, except where only an abstract is named. The READMEs of the open-source projects were read, and the retry loop in the code of AuDirector. Nothing was run and no audio was listened to.

## Answer

About a dozen systems exist, and they look alike: a model writes a structured script (one entry per line with speaker, text and direction), voices are cast from character profiles, a speech model speaks line by line, and code puts the lines on a timeline. Since 2025 the newer ones add a model that listens. **A loop of making, listening and correcting did beat making once in every study that tested it, but the gain is small to moderate, comes mostly from the first one or two rounds, and sits in the lines that were bad to begin with.** Later rounds make the voice drift, and emotion and voice consistency trade against each other. One study with very hard cases still gained until round 4 and then got worse. Two results matter most here. First, listening to the assembled scene helped more clearly than judging lines alone: people preferred it in 73 of 90 judgments and disliked it in 6. Second, how the correction is made decides the gain: with a speech model that can edit a take, "yes, follows the direction" rose from 85.2% to 95.5%, but with new takes only, just to 87.0%. A hosted voice service that only makes new takes is in the second case. Against picking the best of several takes, a targeted correction won in one speech study at equal budget (77% and 72% of listener preferences against a blind retry), and best-of-5 added little there, though that part was measured by machine only. Image and video studies point the same way. No study compared a loop with best-of-n on speech with human listeners, and none tested a whole hour of drama. The simplest design with support is one agent, a good script before any audio, one listening pass per scene, findings shown to the user, one targeted correction (a second at most), the old take kept, and the user's ear as the last judge. [P] for the numbers, [I] for the transfer to this app.

## The systems

"Person" says how a person can step in. "Judged by" names who judged and the weak spot.

### Research systems for stories, plays and podcasts

| System | Roles and tools | What goes between them | Does anything listen? | Person | Judged by, numbers, weak spots |
|---|---|---|---|---|---|
| [WavJourney](https://arxiv.org/abs/2307.14335) (2023) | One script-writing model, voice mapping, a hand-written compiler, models for speech, effects and music | A JSON list of audio elements with type, foreground or background, character and text or description. The compiler turns it into a program | No | Asks for changes of the script in a dialogue. Shown as a case study, not tested | Crowd workers, at least 10 per clip. Story benchmark, 1 to 5: engaging 3.28 against 2.09 and 2.12, pace only 2.97. The rivals were plain text-to-audio models, so beating them says little |
| [PodAgent](https://arxiv.org/abs/2503.00455) (2025) | Host, guests and writer agents, a voice pool with matching, a speaking style per line | Outline, then dialogue script with a style per line | No | No | Voice fits the role in 87.4% (6 people, 40 segments). 9 people preferred speech with the predicted styles (+0.2 to +0.9 on a scale of -3 to 3). The script was judged by GPT-4 and text statistics only. More guests was not better, two was best |
| [DialogueAgents](https://arxiv.org/abs/2504.14482) (2025) | Script writer, speech model, **critic that listens** (Qwen2-Audio) | Script with emotion and sound tags. The critic answers per line in words. The writer rewrites the tags and the text | Yes, the whole short dialogue. Everything is then spoken again | No | 20 people, 30 dialogues (the dataset's average is about half a minute). See E1, E2 and E8. No comparison with simply speaking it again |
| [Dopamine Audiobook](https://arxiv.org/abs/2504.11002) (2025) | One model in two roles (speech designer, audio designer), choice among five speech models | Text with tags for sounds and effects tied to words, word timestamps | Only to filter reference voices and to score the result | No | User study against rivals. The ablation used predicted scores only. No loop |
| [AudioGenie](https://arxiv.org/abs/2505.22053) (2025) | Generation team and supervisor team, a tree of tries per sound | JSON per event | Yes, per sound event, with retries | No | Without self-correction the predicted "enjoyment" fell from 6.643 to 5.965. Predicted scores only, mostly effects, not acting |
| [AI4Reading](https://arxiv.org/abs/2512.23300) (2025) | 11 agents: topics, cases, editors, narrator, four proofreaders | Text drafts. Proofreaders send work back | No, only the text is reviewed | No | 7 students. The text beat a human-made version on all four text questions. The audio was behind on most. Not fiction, by its own limits |
| [MultiActor-Audiobook](https://arxiv.org/abs/2505.13082) (2025) | A persona (face and voice) per speaker, a direction per sentence by GPT-4o | Sentence plus direction | No | No | 5 people. ElevenLabs kept the best voice consistency and quality. On voice consistency a model as judge put the paper's own system first instead |
| [Spatial audiobook framework](https://arxiv.org/abs/2505.04885) (2025) | Speech, spatial narration, spatial audio and mixing agents | Not specified in detail | No | No | No listening test found in the paper. Claims only |
| [AudioStory](https://arxiv.org/abs/2508.20088) (2025) | One trained model that plans events and makes the audio. Not agents | Its own internal tokens | No | No | 30 people, 150 clips, better than two rivals. Sound scenes, not acted dialogue |
| [AuDirector](https://arxiv.org/abs/2605.11866) (2026) | Director, casting (320 voices), sound production, **critic**, mixing, interaction agent | JSONL script, then a production script with timestamps | Yes, per line, then the best-scored take is kept | Says what to change in plain language. Only that part is made again. 90% of 200 such requests were carried out rightly (level 96, speech 92, sounds 88, inserting and deleting 84) | 10 people, from a set of 100 scenarios. See E3. The gain is small and no significance is given |
| [Audio-Oscar](https://arxiv.org/abs/2606.07397) (2026) | Roles, voice design, timeline, tools per sound type, post-production, final mix review | A timeline with measured speech lengths, small patches for the mix | Effects per clip, then the whole mix once | No | 10 people, 20 samples, only against WavJourney. No test of the critic on its own found |
| [From Script to Drama](https://arxiv.org/abs/2609.33362) (2026) | Planner, own speech model that can speak **and edit**, **listening critic** for lines and for scenes | A dialogue plan with speaker, text, direction and context per turn. Findings become actions: edit, speak again, change the pause | Yes, first each line, then the assembled scene. At most 10 rounds | No | See E6, E7 and E10. Clips under a minute. People never compared it with the one-shot version |

### Speech loops without a story around them

| System | How it works | Result |
|---|---|---|
| [LoopTTS](https://arxiv.org/abs/2608.28970) (2026) | Cheap checks (word errors, quality), then a listening model scores the line and writes a correction, then a specially trained model speaks it again with the first take as reference | The best controlled study found. 10 paid listeners, blind. See E4, E5, E9 and E13 to E15 |
| [Listen, Critique, and Refine](https://arxiv.org/abs/2609.24163) (2026) | One trained model speaks, criticises itself and speaks again | Judge score 61.5 untrained, 64.2 trained without the critique, 65.9 with it. Machine-judged only |

### Open-source audiobook makers

| Project | Put together as | Checks and repair | Listening model? |
|---|---|---|---|
| [Alexandria](https://github.com/Finrandojin/alexandria-audiobook) | A model turns the book into JSON with speaker, text and direction. An optional second pass reviews the script for typical mistakes | A person listens in order, edits text, speaker or direction of a line and makes only that line again | No |
| [audiobook-creator](https://github.com/prakharsr/audiobook-creator) | Speaker per line in JSONL, characters, designed voices, emotion tags | Optional check for silence, clipping, repetition, stretching, flat pitch and odd length. Failing lines are made again | No, signal checks |
| [Audiobook Maker (DigiJoe79)](https://github.com/DigiJoe79/audiobook-maker) | Segments with a speaker | Whisper transcript and voice activity per segment. The person makes bad segments again | No, transcript |
| [TTS-Story](https://github.com/Xerophayze/TTS-Story) | Speaker tags, voice direction per chunk, a "ready" mark per speaker | Review by chapter, make only the needed lines or speakers again | No |
| [ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook) | Sentences to one book file with subtitles | A separate tool lists sentences that don't say their text. "Report only: the audiobook is not changed, you decide what to redo" | No, transcript |

These projects publish no listening studies in their READMEs. What they show is what people who make long audio ended up needing: a list of lines, repair of one line, and a transcript check. [P] for the features, [I] for the reading.

## The parts that come back in most of them

1. **A structured script in the middle.** Everybody has it. It is the thing agents, code and people all edit. [P]
2. **A direction per line** (style, emotion, tags), taken from the scene and not only from the line. [P]
3. **Casting before speaking**, from written character profiles. [P]
4. **Speech first, then the timeline**, because the length of speech is only known afterwards (AuDirector, Audio-Oscar). [P]
5. **Repair of one line or part**, never the whole piece. [P]
6. **Two kinds of checks:** cheap ones for broken audio (transcript, silence, length) and, in the newer research, a listening model for the acting. [P]
7. **Small limits on retries.** AuDirector's public code tries a line of speech once more and keeps the best-scored take (`tts_max_retry: 1`), and sound effects up to four times. [P]
8. **Rare: a person in the loop.** Only AuDirector measured it, and it measured if the request was carried out, not if the result got better or if the person enjoyed it. [P]
9. **Not found: a memory of the characters** that a script agent keeps and that was tested in audio. Profiles are written once per piece. [P]

## Evidence

### Does listening and correcting beat making once?

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | DialogueAgents, 20 people. Without critic: emotion 3.64, turn-taking 3.59, overall 3.63. With one round: 3.79, 3.71, 3.71. One round was preferred over none in 75.8% of pairs | [P] | https://arxiv.org/abs/2504.14482 |
| E2 | In the same study the writer also improved its script **without** hearing it. The model that judged the text liked it much more (emotion 2.69 to 3.42). The people who listened heard no difference (3.64 against 3.62) | [P] | https://arxiv.org/abs/2504.14482 |
| E3 | AuDirector, 10 people, with against without critic: emotion 4.17 against 4.00, fit of sounds 3.74 against 3.65, overall appeal 4.01 against 3.92, quality 3.86 against 3.83, voice match 4.00 against 4.01. The spread between scores is 0.3 to 0.5 and no significance test is given | [P] | https://arxiv.org/abs/2605.11866 |
| E4 | LoopTTS, 10 people, only lines the judge had marked as bad. Naturalness 3.21 to 4.17 (neutral) and 3.01 to 4.01 (emotional). Preferred over the first take in 85.7% | [P] | https://arxiv.org/abs/2608.28970 |
| E5 | In LoopTTS only 237 of 3,000 lines (7.9%) were marked by the listening model. After one correction 103 still were. So most of the audio is not touched by the loop | [P] | https://arxiv.org/abs/2608.28970 |
| E6 | From Script to Drama: judging the assembled scene as well as the lines was preferred by people in 73 of 90 judgments, 11 ties, 6 losses. The clips were under a minute, with at least six turns and three speakers | [P] | https://arxiv.org/abs/2609.33362 |
| E7 | Same paper: following the direction rose from 85.2% (once) to 87.0% (loop that speaks again) and 95.5% (loop that can edit the take). The judge was a Gemini model, and a Gemini model also ran the loop | [P] | https://arxiv.org/abs/2609.33362 |

### How many rounds, and when does it get worse?

| # | Finding | Label | Source |
|---|---|---|---|
| E8 | DialogueAgents: emotion 3.79, 3.96, 3.91 after one, two and three rounds. Turn-taking 3.71, 3.78, 3.76. Overall still rose a little (3.71, 3.75, 3.78). Word errors in English were lowest at two rounds and highest at three. The authors blame over-optimization. The steps are within the error margins | [P] | https://arxiv.org/abs/2504.14482 |
| E9 | LoopTTS: a second round changed nothing for neutral lines (4.17 to 4.16) and helped emotional ones a little (4.01 to 4.17). A third round added nothing in word errors, while likeness to the speaker fell from 0.66 to 0.60 and from 0.65 to 0.58. The authors call one or two rounds the practical limit | [P] | https://arxiv.org/abs/2608.28970 |
| E10 | From Script to Drama, 17 hard cases: issues per dialogue fell from 9.74 to 5.30 by round 4 with editing, and to 7.16 when lines were only spoken again. At round 5 both rose again. Fixing the emotion hurt the voice, and fixing the voice hurt the emotion | [P] | https://arxiv.org/abs/2609.33362 |
| E11 | Essays edited in a loop by the same model as writer and judge: the judge's scores rose or stayed, the human scores fell in the last round with GPT-3.5. The gap was no longer significant when writer and judge did not see the same history | [P] | https://arxiv.org/abs/2407.04549 |
| E12 | Models favour their own text, and refining their own text makes that stronger. Feedback from outside reduces it (translation, constrained text and maths) | [P] | https://arxiv.org/abs/2402.11436 |

### Against picking the best of several takes

| # | Finding | Label | Source |
|---|---|---|---|
| E13 | LoopTTS at equal budget (one more generation): the targeted correction was preferred over a blind new take in 77.0% (CosyVoice2) and 72.3% (EmoVoice) of judgments, 30 samples each | [P] | https://arxiv.org/abs/2608.28970 |
| E14 | Same study, best of five by a listening judge: "little improvement over a single retry", and below the loop. Measured only with word errors and a predicted quality score, not by people | [P] | https://arxiv.org/abs/2608.28970 |
| E15 | Same study, a caution. With only general directions (emotion, speed, pitch) and no word-level ones, the correction reached 3.96 and 3.72. A blind new take from the better speech model reached 3.90 and 3.85. So a **general** direction was no clear win over another take | [P] | https://arxiv.org/abs/2608.28970 |
| E16 | SpeechJudge: the best of **100** takes, picked by a judge trained on 99,000 human comparisons, beat a random take in 43.0%, lost in 30.2%, tied in 26.8% | [P] | https://arxiv.org/abs/2511.07931 |
| E17 | Images, equal compute: iterating was preferred by people over the best of many (58.7% to 41.3%). At 16 steps the best mix was 8 rounds with 2 parallel tries. The loop there edits the image | [P] | https://arxiv.org/abs/2601.15286 |
| E18 | Images, trained reflection: 53.3% to 32.3% over best of 20 in human judgments | [P] | https://arxiv.org/abs/2503.12271 |
| E19 | Video through a closed service that only takes a prompt (the closest case to a voice service). VISTA rewrites the prompt after criticism and picks winners in pairs. Win rate over prompting directly went from 35.5% to 45.9% over five steps in single scenes, the rest being ties and losses. Without the pairwise picking it ended at 33.3%. Taking more samples alone did not keep improving. Cost: about 28 videos per step | [P] | https://arxiv.org/abs/2510.15831 |

### How far a listening model can be trusted

| # | Finding | Label | Source |
|---|---|---|---|
| E20 | Its findings are mostly right when it names one: people confirmed 89.5% of the marked issues (style 91.9%, voice 90.2%, pauses 84.1%). How many issues it missed was not measured | [P] | https://arxiv.org/abs/2609.33362 |
| E21 | The best model tested (Gemini 3 Pro) matched people's view "mostly" (3.3 to 3.4 of 4), but found word stress with F1 0.673 and pauses with 0.532 | [P] | https://arxiv.org/abs/2608.28970 |
| E22 | On scripted drama, a Gemini judge agreed with the human consensus in 66 to 82% (ties count half), more on scenes than on single lines | [P] | https://arxiv.org/abs/2610.31796 |
| E23 | Judges reward louder audio, more content and livelier delivery, mostly in pairwise comparison, and their reasons rarely name the cue that moved them | [P] | https://arxiv.org/abs/2609.36979 |
| E24 | Judges are swayed by order and length, and hear speaking rate much worse than people (55.3% against 77.8%) | [P] | https://arxiv.org/abs/2507.12705 |
| E25 | People differ too. On role-play style, two people correlate with only 0.253, and Gemini with people above 0.30 | [P] | https://arxiv.org/abs/2506.05984 |
| E26 | A panel of five automatic quality scores ranked commercial voices against human votes rightly in 1 of 13 cases. The scores followed the voice, not the quality | [P] | https://arxiv.org/abs/2612.08475 |
| E27 | Long audio: models do poorly at locating things in recordings of about 51 minutes, and fall sharply from short to long audio (abstracts read) | [P] | https://arxiv.org/abs/2505.03054, https://arxiv.org/abs/2601.04876 |

### Scene context, text and people

| # | Finding | Label | Source |
|---|---|---|---|
| E28 | Giving the same speech model the global scene context raised its scene immersion score from 45.9 to 55.7 in English (64.4 to 75.7 in Chinese). Qwen3-TTS, which speaks line by line, did well on Chinese lines (59.7) and badly on whole scenes (27.7). Judged by a model | [P] | https://arxiv.org/abs/2610.31796 |
| E29 | In a listening test of podcasts, natural speech mattered most. PodAgent did poorly in it, which the authors put down to speaking one sentence at a time | [P] | https://arxiv.org/abs/2510.00485 |
| E30 | Story plans revised by critics with a leader who picks **one** criticism beat a baseline in human judgments (interesting 85.0 against 57.6). Over the rounds creativity and coherence traded off, so a picker chooses among the rounds. When a person was the leader, 83% of the revisions followed the criticism | [P] | https://arxiv.org/abs/2410.02428 |
| E31 | 427 stories in chains of plan, write, review, revise, review, revise. In chains of AI only, two rounds of review and revision did **not** change the creativity people saw. One person in the chain helped variety most at the plan or the last revision. People enjoyed reviewing less than writing. The model was GPT-4 Turbo | [P] | https://arxiv.org/abs/2610.37916 |
| E32 | Repeated review makes a script "safer but flatter", say the authors of a drama system. They keep a list of removed strong ideas and bring some back at the end. Measured gain only 0.1 to 0.2 of 10, by a model. Patches instead of full rewrites | [P] | https://arxiv.org/abs/2605.22144 |
| E33 | SpeakEasy: 12 video creators reached the performance they wanted better when they could give context first, say in plain words what to change for one sentence, compare takes side by side and ask for a "surprise take", than with ElevenLabs or Speechify at the time. Less mental load than ElevenLabs. Weak spot: the takes were recorded by people behind the scenes | [P] | https://arxiv.org/abs/2504.05106 |
| E34 | The voice actors interviewed there work the same way: context first, then short, high-level feedback, then a few different takes to choose from | [P] | https://arxiv.org/abs/2504.05106 |
| E35 | Many agents against one: at equal thinking budget one agent matched or beat several on multi-step reasoning. Not tested on creative work. None of the audio papers controls for the extra compute of its agents | [P] for the first part, [I] for the last | https://arxiv.org/abs/2604.02460 |
| E36 | Anthropic's guide: a loop of generator and evaluator fits where criteria are clear and iterating brings measurable value, and complexity should be added only when it demonstrably helps | [P] | https://www.anthropic.com/research/building-effective-agents |

## What has evidence and what is only claimed

| Part | State | Based on |
|---|---|---|
| A direction per line, from the scene's context | **Evidence**, people | PodAgent, E28 (model) |
| Listening once and correcting what is bad | **Evidence**, people, small to moderate | E1, E3, E4 |
| Listening to the assembled scene, not only to lines | **Strong for its size**, one study, people | E6 |
| A targeted correction beats a blind new take | **Evidence**, one study, people, with a speech model trained for it | E13. Weaker for general directions (E15) |
| One or two rounds, not more | **Evidence**, two studies. A third gained until round 4 on 17 very hard cases, counted by its own critic | E8, E9, E10 |
| Best of many takes by an automatic judge | **Weak gain** for its price | E14, E16 |
| Improving the script again and again without hearing it | **No gain that listeners heard** | E2, E31 |
| Many specialized agents instead of one | **Only claimed.** Stages help, separate agents were not isolated | E35 |
| A predicted quality score as judge | **Evidence against** | E26 |
| A listening model judging a whole hour | **Evidence against** | E27 |
| The person steering in plain words | **Evidence** that it works as a control | AuDirector's 90%, E33 |
| The person's enjoyment of making it | **Hardly studied.** Writing was enjoyed more than reviewing | E31 |
| Music and effects | Raise predicted richness. Nobody showed that a story gets better | Dopamine, AudioGenie |

The studies share weak spots. They use 5 to 30 listeners and clips from seconds to a few minutes. Most of the loops use open speech models that are less stable than a commercial one, so there is more to repair. The judge is often from the same model family as the critic. The papers are from the systems' own authors.

## Fit to our constraints

- **Voices cost money and are made only when the user asks.** This speaks for one listening pass and a proposal, not for a loop that spends by itself. The evidence supports that: most lines need nothing (E5), and rounds after the second hardly pay (E8, E9).
- **The voice service only makes new takes.** That is the weaker case in E7 and E10. The expected gain is that of "speak again with a better direction", not that of "edit". A correction must therefore say something concrete: a different tag, other punctuation, a shorter or reworded line, a pause, a level. A general "more emotion" was not clearly better than another roll (E15).
- **A refused text is never sent again unchanged.** A blind retry of a refused line is out anyway. A correction changes the text or tag. A new take of a line that was spoken well enough to exist is a different case.
- **An hour in five to ten scenes.** Listening per scene fits both E6 (scenes matter) and E27 (long audio fails). The app knows where each line lies, so the model doesn't have to find the time.
- **One capable tool, no agent framework, one developer.** Nothing in the evidence asks for several agents. A listening call with its own clean context is enough to avoid the shared-history problem (E11).
- **Private, often adult chats.** All the listening models with good numbers are hosted ones (Gemini). The audio goes to one more provider, and its rules on adult content apply. The papers don't touch this.
- **One MP3 format.** Nothing here conflicts with it. A repaired line has to be joined like any other.

## Not found

- A comparison of a listening loop with best-of-n on speech, judged by people. LoopTTS comes closest, with machine scores.
- A comparison of rewriting tags after a listener's criticism with simply speaking the line again, for any commercial voice service. Neither DialogueAgents nor AuDirector ran the plain-retry control.
- A listening loop tested on an audio play of more than a few minutes, or on adult or intimate content.
- A tested script agent with a lasting memory of its characters in audio.
- An open-source audiobook maker that uses a listening model to judge the acting. The five READMEs name transcript, signal and human checks only.
- A study of how much fun or ownership a person has when making an audio play with an agent.

## Recommendation

This is separate from the facts. It is the simplest design the evidence supports.

1. **One agent, from start to finish.** Director, critic and editor are things it does, not separate agents.
2. **Spend the effort before the audio.** The user steers the plan and the tone (E31, E33). The agent then checks the script once against named questions: who speaks, does every line sound like that person, is the direction taken from the scene, is something explained that will be heard. It changes lines by patches and says what strong moment it removed (E32). No endless polishing (E2).
3. **Make the scene's voices when the user asks.** Give the speech service as much of the neighbouring dialogue as it takes (E28, E29).
4. **Check for broken audio in code first**, free or cheap: transcript against text, silence, odd length, loudness. No model opinion is needed for that.
5. **Listen once to the assembled scene**, in a separate call with a clean context. Give it the audio, the script, the directions and the start of every line. Ask for a few findings at most, each with the line, what is heard, what was meant and one concrete change. Ask also about joins, pauses and the relation between neighbouring lines. "Nothing to change" must be a normal answer (E5).
6. **Show the findings as suggestions beside the lines.** The user plays the spot and accepts, changes or drops them. The listener is right most of the time, not always (E20 to E24).
7. **One correction per line, a second one at most if the user still isn't happy.** After that, reword the line or leave it. Keep every take and let the user compare old and new by ear. Don't let a model overwrite a take (E8, E9, E23).
8. **No automatic best-of-n.** Offer "another reading" of one key line on request, in a clearly different direction, as directors and actors do (E16, E33, E34).
9. **Measure it on our own material before building more.** Take some ten marked lines, make one take with the corrected direction and one plain new take, and let the user pick blind. That is the comparison nobody has published. If the corrected take doesn't win, drop the listener's rewriting and keep only the finding of bad spots.

What would change this advice: a voice service that can edit a take (E7, E10 then favour a stronger loop), or a listening model shown to hold up over a whole hour.

## New questions

- Can the voice service speak one line again with its neighbours as context, so that a repaired line still fits its scene?
- Which listening model takes adult audio, and how many of our bad spots does it miss? The studies give the share of right findings, not the share it misses.
- How large is the voice drift when the service speaks a line again? In the studies the later rounds built on the previous take. A fresh take may not drift that way.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| About 1,000 US listeners rated an AI version with several voices higher than one human narrator (favourable 61% to 53%). For passages without several characters the human won. Announced by the company that sells the AI version, one genre, excerpts only | [P], interested party | https://podnews.net/press-release/edison-spoken |
| AuDirector's paper describes its repeated attempts for speech with a free limit. Its public settings allow one retry | [P] | https://github.com/Riddae/AuDirector |
| In a test of listening judges for voice agents, another model of the same family rated several points clearly lower than people did, though it ranked alike. So a judge must be checked again when its model changes | [P] | https://arxiv.org/abs/2607.07985 |

## Confidence

**Medium.** The common shape of the systems is well supported. So is the gain of listening once, in three papers with human listeners. The limit of one or two rounds rests on two of them. The size of the gain for this app is uncertain. The studies are small, short and by their own authors, and mostly use weaker, open speech models. The most important comparison for a service that only makes new takes, a corrected direction against a plain new take judged by people, was not found.
