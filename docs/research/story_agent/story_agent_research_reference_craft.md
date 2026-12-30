# The craft of an audio play: reference report 1 (Q12)

- **Question:** What makes an audio play good, said so that a language model can work by it: writing for the ear, scene openings and endings, narrator against dialogue, who is speaking, pace and silence, directing actors, order of the work from first draft to final listen, and what a director listens for in a finished take?
- **Lens:** Reference
- **Date:** 2026-12-30 · **Checkouts:** this repository @ 254312e, note `docs/story_agent.md` @ 254312e
- **Searched:** `backend/services/story/prompts.py`, `voices.py`, `backend/services/tools/story_tools.py`, `backend/services/speech/`, `backend/api/messages.py`, `docs/stories.md`, `docs/read_aloud.md`, `docs/skills.md`, the live probe (`story_agent_research_live_probe.md`). Web: BBC Writersroom, a Johns Hopkins textbook, a 1946 production handbook, writers and directors of audio drama, games and audiobooks, ACX/Audible, CBC, German radio play directors, papers on listening, the guides of ElevenLabs, Google and Hume.

## Answer

The advice of people who make audio plays agrees on a small core. Start in the action and hook the listener at once. Give every scene one job, enter it late and leave it early. Say where we are after every jump. Keep the voices few, different and named. Let the narrator tell only what can't be heard. Vary pace, length and energy, and use silence. Cast before you direct. Give the situation before the adjective, and one note at a time. Listen twice: once as a listener for the performance, once with the script for faults. [P] They disagree on whether a narrator belongs in a play at all, how many voices a scene bears, and how fast to play. [P] Our writer's prompt already covers seams, freedom towards the chat, reactions in dialogue, and tags. It lacks the hook, a job per scene, the number and naming of voices, sentences for the ear, variety over the whole play, silence, and everything after the text: casting, listening, polishing, when to stop. [V] Synthetic voices take over most of the writing advice but little of the directing advice, since a voice model gets only words, tags and a few neighbours, and remembers no note. [P, I]

## Evidence

**How to read the last column of the craft tables:** *everywhere* means several independent sources say it. *One* means one practitioner's view. *Contested* means good sources disagree.

### Writing: openings, scenes, endings

| # | Finding | Label | Source | Spread |
|---|---|---|---|---|
| E1 | "Most listeners of radio drama switch off in the first 3 minutes. Don't bother with exposition or set up. Kick off in action." (The number has no source there.) | [P] | https://www.bbc.co.uk/blogs/writersroom/entries/5063d080-bc08-483d-a4c0-69528c84d4e2 | everywhere, see E2 and E3 |
| E2 | A scene opens with a hook, may slow down in the middle, and "gathers momentum towards the end". Its first and last speeches are short. It ends on suspense or an open question. | [P] | https://www.park.edu/wp-content/uploads/2018/01/HOW-TO-WRITE-RADIO-DRAMAS.pdf (de Fossard, ch. on scenes) | everywhere |
| E3 | Begin in the middle of things, and when the scene's job is done "get out of there". The BBC asks: "Are you starting late and finishing early? Does the middle build" | [P] | https://www.goodreads.com/author_blog_posts/14739435-top-tips-for-creating-an-audio-drama, BBC as E1 | everywhere |
| E4 | Decide a scene's purpose and its emotion before writing it. Keep to one aspect of the story. | [P] | de Fossard as E2 | everywhere |
| E5 | "If no one changes then there's probably no story." | [P] | BBC as E1 | everywhere, in other words |
| E6 | A sequence "should never go beyond its natural length". Radio "can most easily create boredom — and is fatally easy to switch off". Vary "lengths of sequences, number of people speaking, pace of dialogue", volume and place. | [S], a copy of BBC notes of 1981 | https://room11creativewriters.blogspot.com/2009/05/bbc-issued-some-notes-on-writing-for.html | everywhere |
| E7 | Several short scenes, or one in short sequences, hold attention better than one long one. An audio novelist aims at about five minutes per scene. | [P] | Thorpe as E3; https://audible.com/blog/in-search-of-kopfkino-writing-to-be-heard | everywhere, the lengths are taste |
| E8 | Every jump needs a signpost: prepare the change near the end of a scene, confirm it at the start of the next. "Always, always make it clear at the beginning of the scene where we are". | [S], [P] | BBC 1981 as E6; Hewson as E7 | everywhere |
| E9 | Time jumps and flashbacks are "speed bumps" for a listener. | [P] | Hewson as E7 | one, but fits E38 |

### Writing: narrator and dialogue

| # | Finding | Label | Source | Spread |
|---|---|---|---|---|
| E10 | "The writer's first instinct should be against including a narrator". It "slows the action and breaks the sense of reality". The British tradition has argued since 1926 about the narrator method against the self-contained method, and most prefer the second. | [P] | de Fossard as E2; https://research.gold.ac.uk/id/eprint/30423/3/TheAudioDramatist%27sCriticalVocabularyinGreatBritainbyTimCrookNov2020.pdf (Crook, on Lea) | contested |
| E11 | In the form that is ours, narrator plus cast: narrate little, "avoid long stretches of narration", don't explain a clear sound, and "cut narration first". | [P] | Thorpe as E3 | everywhere, once there is a narrator |
| E12 | A narrator gives distance and a slower, "fireside" pace. Without one it is faster and closer. Choose per scene, "or even sentence to sentence". Fights are hard to follow without one. | [P] | https://writingexcuses.com/?p=20727 | one panel of writers |
| E13 | Give enough for the listener's own pictures, "but never so many that they become restricted or confused". Too much description is a beginner's mistake. Detailed physical choreography doesn't work. | [S], [P] | BBC 1981 as E6; https://www.uncannymagazine.com/article/the-ear-the-eye-and-the-arm-audio-writing/; https://www.bbc.co.uk/blogs/writersroom/entries/dc3dc934-4287-36da-8d9a-2f5def642772 | everywhere |
| E14 | Violent and sexual scenes are "often more disturbing on radio" than on a screen, since listeners fill them from their own experience. So less detail does more. | [P], the conclusion [I] | Wyatt as E13 | one |
| E15 | Avoid lines that say exactly what is meant, and people telling each other what both know. "Pause. Silence. Subtext. The listeners are smart". Backstory in dialogue is ponderous. | [P] | BBC as E1; https://suttonelms.org.uk/mharris-article.html | everywhere |
| E16 | Write for one breath. Alternate short and long sentences. Use concrete images. Read it aloud. | [P] | https://www.cbc.ca/radio/docproject/blog/the-craft-of-writing-for-radio-16-tips-from-a-veteran-script-writer-1.3562474 | everywhere |
| E17 | Contractions take a line "off the paper": "I'll go when I'm through", not "I will go when I am through". | [P] | https://worldradiohistory.com/Bookshelf/Business/Radio-Drama-Production-Handbook-Krulevitch-1946.pdf | one, common sense |

### Writing: who is speaking

| # | Finding | Label | Source | Spread |
|---|---|---|---|---|
| E18 | Voices at once: "more than three people in any given scene" is too many (Wyatt), usually no more than four (*Archive 81*). In the whole play: at most six (BBC), three or four big roles and six at most (Thorpe). | [P] | Wyatt as E13; https://electricliterature.com/how-to-write-a-fiction-podcast/; BBC as E1; Thorpe as E3 | the idea everywhere, the number contested |
| E19 | One producer rejects the limit, if the characters are rounded and the listener is reminded of their names. | [P] | https://www.edrants.com/?p=62291 | one |
| E20 | Somebody who neither speaks nor is spoken to by name isn't there for the listener. | [S], [P] | BBC 1981 as E6; Wyatt as E13 | everywhere |
| E21 | Name a character in the narration just before the line, above all a new voice. In dialogue, use names more than people really do, while voices are new. | [P] | Thorpe as E3; de Fossard as E2 | everywhere |
| E22 | Characters must differ in words, sentence length and tone, not only in the voice. | [P] | Hewson as E7; BBC as E1 | everywhere |

### Pace and silence

| # | Finding | Label | Source | Spread |
|---|---|---|---|---|
| E23 | Speed comes from the pickup of cues, not from faster words: start the line right after the one before, and keep it understandable. Tension comes from pauses "not only between lines but within them". | [P] | Krulevitch as E17 | everywhere |
| E24 | A BBC World Service head of drama hates "ping-pong dialogue": A, B, A, B, without a pause or an overlap. He names the pause before a confession and the silence after a revelation. | [P] | https://suttonelms.org.uk/articles91.html | everywhere |
| E25 | Play it "just a shade too fast". | [P] | https://ruyasonic.com/prd_dir_1.htm | one; another director says too slow is the more common fault, but too fast sounds "like a machine gun": https://studio.blender.org/blog/advice-voice-direction/ |
| E26 | Mix levels of energy. Too much of it tires the listener. | [P] | CBC as E16 | everywhere |

### Directing and listening

| # | Finding | Label | Source | Spread |
|---|---|---|---|---|
| E27 | "Casting makes or breaks your production." An audition text has several characters talking and one key emotional moment, with what worries you most. | [P] | Palermo as E25; https://www.acx.com/mp/blog/on-the-same-page-communication-for-audiobook-success | casting first: everywhere |
| E28 | Give the situation or an intention ("comfort her", "intimidate him"), not a result ("be sad"). Adjectives and speaking the line for the actor are the last means. "Don't give five different directions at once." | [P] | https://www.splashdamage.com/?p=4988; https://howtowriteagame.substack.com/p/how-to-direct-your-games-voice-actors | everywhere |
| E29 | No notes before the first take, since the actor's own reading is often better. A producer of audio dramas gives few, "because often you get too much of what you asked for". | [P], a forum post for the second | Kraak as E28; https://www.thefedoralounge.com/threads/notes-of-radio-audio-drama-schedules.104689 | common |
| E30 | Work from large to small: whole scene in several takes, then a piece around a turn, then single lines. Done when every line is "honest and heartfelt". | [P], forum post | as E29 | common |
| E31 | What they listen for: does it sound read; do all lines have the same tune; does the reaction come before the line; subtext, mood, pace; does each voice stay the same and differ from the others. | [P] | Splash Damage as E28; Gordon House as E24; https://www.audiblecareers.com/get-to-know-sara-pagluica | everywhere |
| E32 | Audible's studio listens twice from start to end with the text: one pass for sound and pace, one for exact words, names and voices. A repaired sentence is recorded with the ones before and after it. A narrator's first 15 minutes are checked before the rest is made. | [P] | https://www.acx.com/mp/blog/how-to-review-your-final-audio-the-audible-studios-way; https://www.acx.com/mp/blog/all-ears-a-comprehensive-guide-to-reviewing-your-audio | everywhere in audiobooks |
| E33 | A German radio play director tells the cast before each scene what came before and what follows, interrupts little, and offers another way instead of criticism. | [S], reportage | https://www.freitag.de/autoren/sabine-wollowski/am-weissen-tisch | one, fits E28 |
| E34 | A handbook's questions after a production: was the mood of the script caught, were the climaxes realised, did it move "at a regular, monotonous rate", did it drag anywhere, is there contrast between scenes. Its advice is to wait a day or two before judging. | [P] | Krulevitch as E17 | common |

### What research on listeners adds

| # | Finding | Label | Source |
|---|---|---|---|
| E35 | In 8,854 volunteer audiobooks the narration explains a small but real share of the appeal. Two readings of one title differ nearly as much as two titles. More **variation of the speaking rate** goes with more appeal. No single feature decides. (Correlation only.) | [P] | https://www.isca-archive.org/interspeech_2026/elisha26_interspeech.pdf |
| E36 | Pauses at the ends of meaningful units brought the recall of a speeded-up story back to about the normal level. (Young adults, fast speech only.) | [P] | https://pmc.ncbi.nlm.nih.gov/articles/PMC10637151 |
| E37 | Several talkers cost recall compared with one, more so at speed. (Digits, not stories.) | [P] | https://pmc.ncbi.nlm.nih.gov/articles/PMC6752734 |
| E38 | A jump in time makes earlier information harder to reach. A change of people or place is felt as a new event. (Readers, not listeners.) | [P] | https://pmc.ncbi.nlm.nih.gov/articles/PMC2667942, https://pmc.ncbi.nlm.nih.gov/articles/PMC8684441 |
| E39 | In ten languages people leave very little silence between turns. So a long, even gap after every line isn't neutral. | [P], the conclusion [I] | https://pmc.ncbi.nlm.nih.gov/articles/PMC2705608 |

### What the voice services say about tags

| # | Finding | Label | Source |
|---|---|---|---|
| E40 | Tags must be audible: not [standing], [grinning], [pacing], [music]. They stand right at the words they are for and can be combined. | [P] | https://elevenlabs.io/docs/best-practices/prompting/eleven-v4 |
| E41 | A tag can be taken for a sound where a way of speaking was meant. Describing the voice helps: [low, gravelly voice]. | [P] | same |
| E42 | "A meditative voice shouldn't shout; a hyped voice won't whisper convincingly." The same page says v4 can follow such tags with any voice, only less reliably. | [P] | same |
| E43 | Pauses come from tags, "…", dashes and the structure of the text. There is no pause of an exact length, and v4 has no speed setting. | [P] | same; https://elevenlabs.io/docs/overview/capabilities/text-to-speech/eleven-v4 |
| E44 | Every generation differs. "Generate more than once and select the best". A new try fixes "roughly half" of the quality problems, by their own tests. | [P] | same; https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue |
| E45 | Google advises the opposite of heavy tagging: try the plain text first, "most requests need no `style` instruction at all". Long director's notes are "the most common cause of voice drift". | [P] | https://ai.google.dev/gemini-api/docs/speech-generation.md.txt |
| E46 | Our own experience with ElevenLabs: nearly every character's line gets a tag, taken from the action around it. [low], [quietly] and [softly] come out as a whisper. | [V] | `docs/read_aloud.md`, "Directing the voices"; `backend/services/story/prompts.py::_WRITE` |

### What our prompts already say, and what they lack

| # | Finding | Label | Source |
|---|---|---|---|
| E47 | Covered for the writer: where to cut; scenes that go straight on; an introduction only after a jump; "End on its last strong moment"; nothing told twice; interrupting, answering at once, saying nothing; splitting long speeches; narration only where the voice doesn't say enough; what a tag may be and where; loudness that fits the place; exact names of the cast. | [V] | `backend/services/story/prompts.py::_CUT_RULES`, `STYLES`, `_WRITE`, `_BEGINS`, `_ENDS`, `_MEET` |
| E48 | Not covered: the first minute of the play (the first scene is only told to begin with where and when it is), a job per scene, how many voices at once, naming a new voice, sentences for one breath, variety over the whole play, silence as a means. | [V] | same, `_BEGINS_STORY` |
| E49 | The builder is told to do what the user asks and to make voices only when asked. Nothing about what is good, in which order, or how to judge audio. | [V] | `backend/services/tools/story_tools.py::BUILDER` |
| E50 | The builder without a picked agent has only the story tools and no `use_skill`. A skill never reaches it. The project's own rule is that guidance that must always apply belongs in the prompt. | [V] | `backend/api/messages.py::_builder_parts`; `docs/skills.md`, "Why" |
| E51 | GPT-6.3 Astra finds missing and changed words, a wrong voice and a wrong loudness, names an acted mood, and picks the take that fits a direction. Its points from 1 to 10 say nothing. Subtle moods are confused with their neighbours. Pieces of about a minute work best. | [V], a small probe | `docs/research/story_agent/story_agent_research_live_probe.md` (E6 to E15) |

## Fit to our constraints

- **It fits the pipeline.** The order of work below is the page's order: cut, text, voices, listen. No step needs a new tool beyond those the note proposes.
- **Voices cost money:** the craft says the same as the rule. Settle the text and the casting first, try one hard passage, then make the rest (E27, E32).
- **A refused text is never sent again:** the means for a badly acted line and for a refused line are different. The skill has to keep them apart.
- **Public repository:** the advice is general. The skill needs no example from a real chat.
- **Private, often intimate:** E14 speaks for suggestion over detail. That is advice on craft, not a limit on content, and the user decides.
- **One user on a phone:** directors decide by listening, not by reading a report. The agent should bring two takes and a sentence, not a table.

## Not found

- **What "Bombs Always Beep" (KC Wayland) says.** Only that others use its term "sound point of view".
- **Usable advice from** the Audio Drama Production Podcast, Fred Greenhalgh, Marc Graue, the Audio Publishers Association, or Gimlet. Searches brought nothing that could be opened.
- **NPR's training pages:** the site refuses automated reading. CBC and BBC stand in for them.
- **A German textbook on Hörspiel dramaturgy.** Only reports about directors at work.
- **A study that tests the number of voices, the share of narration or scene length on listeners of a play.** The limits in E18 are experience, not measurement.
- **A study of listeners with multi-voice synthetic drama that isn't paid for by a company in that business.**

## Recommendation

### 1. The order of work

Each step is cheap to change until the next one begins. The agent says at each step what it would do, asks only the question in the last column, and does the rest.

| Step | Questions that belong here | The agent does | The user decides |
|---|---|---|---|
| **1. The story** (before the cut) | What is it about? Who changes, and where does it turn? What do we hear first? Where does it end? | Reads the chat. Says in a few sentences what the play is about, its two or three strongest moments, and what it would leave out. | What it is about, what stays out, how long it may be, how close to the chat |
| **2. The cut and the notes** | Does each scene have a job? Is one a repeat of another? Do quiet and loud scenes alternate? | Merges, drops and orders scenes. Writes the narrator's tone into the notes. | The list of scenes, the narrator's tone |
| **3. Casting** (before the last draft, since tags must fit the voice) | Can each voice do its quietest and its loudest moment? Can the voices be told apart with closed eyes? | Offers two or three voices per open role. First the free samples, then, if the user agrees, the same short text for each: a few lines of everyday talk with a second character and the role's hardest moment. | Every voice, by ear |
| **4. The script** | The script checklist, from large to small: scenes, then lines, then tags last | Reads the whole play once as a listener, then repairs. Shows the opening and the key scene. | Whether the opening and the key scene are right |
| **5. A trial** | Does it work in sound? | Proposes one scene for the voices: the one with the hardest passage, not the easiest. | Yes to the cost. After hearing it: go on, or change voices or tone |
| **6. All voices** | (none) | Makes them once the user says so. | Yes to the cost |
| **7. Listening** | First pass for the play, second pass for faults (the take checklist) | Reports at most the five things that matter most, each with its place. | What bothers them. Their ear outranks the agent's |
| **8. Polish** | Must it be fixed, or would it only be different? | One change per try. Brings two takes when it is a matter of taste. | Which take, and when it is done |

**When to ask and when to go on.** Ask before anything that costs money, removes a scene or changes a character. Ask when two ways are both good and lead to different plays. Otherwise do it, say it in a sentence, and leave a way back.

**When to stop.** Stop when no line pulls a listener out of the story, every word can be understood and the strong moments land. Don't look for a perfect take of an ordinary line (E30). After three tries at one line, change the text or the voice, or leave it. (Three is a proposal, not from a source.)

### 2a. Checklist for reading a script

Every item can be answered with yes or no and a line number.

**The play**
1. Is something happening, or a question open, within the first ten lines?
2. Can you say each scene's job in one sentence, with what is different at its end?
3. Do neighbouring scenes differ in mood, pace or number of people?
4. Is every thread that was opened closed, or left open on purpose?

**Each scene**

5. After a jump: do the first two lines say where, when and who? After no jump: is there no introduction?
6. Do at most three or four people speak at once? Does everybody who is there speak, or get named, early and again after a long silence?
7. Is every new voice named just before or in its first lines?
8. Could the last lines go without a loss? Then the scene should end sooner.

**Lines**

9. Does any narration repeat what the line or the sound beside it says?
10. Is there a long run of narration that a voice could break or carry? (Four sentences is a good point to look, by our judgement.)
11. Can every sentence be said in one breath, and understood when heard once?
12. Does anybody say what both already know, or name a feeling the voice could carry?
13. With the names covered, could you still tell who speaks?
14. Does the most important line of the scene have room: a pause, a short line or silence before or after it?

**Tags**

15. Can every tag be heard? Does it fit the place, the voice and the words?
16. Is the same tag not on line after line, and is there one direction per stretch of words?

A few of these can be counted by code: 6, 10, 11 and 16. The rest needs a reader.

### 2b. Checklist for listening to a take

**First pass, without the script: would I keep listening?**
1. Do I know at every moment who speaks and where we are?
2. Is it spoken, or read out? Where does it sound read?
3. Do all lines have the same tune or the same speed?
4. Does each line answer the one before it, or was it said alone in a room?
5. Does the strongest moment land, or does the next line run over it?
6. Where did my attention go away?

**Second pass, with the script: is it right?**

7. Is every word there, none added, and no tag spoken as a word?
8. Is every line in the right voice, and does that voice stay the same through the play?
9. Are names said right, and the same everywhere? (Listen for it. A transcript can hide a wrong name: row E10 of the live probe.)
10. Is the mood the one the tag asks for? Does a whisper or a shout fit the place?
11. Are there odd gaps, cut words, noises, or jumps in loudness, above all where two parts or scenes meet?

**How the agent should use it** (from the probe, E51)
- Listen in pieces of about a minute, with the script and the times of the lines.
- Ask "what is wrong against the script", "which of these moods is it", or "which of these two takes fits the direction better". Never ask for points.
- For two takes, compare in both orders. If the answer changes, call it a tie and let the user choose.
- Items 2 to 6 are opinions. Say them as such, with the place, and offer the moment to the user.
- Without a model that hears, say so. Never describe a sound that nobody heard.

### 2c. A line that doesn't work

One change per try, cheapest and gentlest first:

1. Say what is wrong in one sentence. If you can't, leave the line alone.
2. The words are fine and the reading was unlucky: another take of the same text.
3. The direction was wrong: another tag, more exact or shorter. Often fewer tags are better.
4. The timing: punctuation, a shorter sentence, the pause moved, a line of narration taken out.
5. The line can't be said: reword it, or change the line before it, so that this one has something to answer.
6. The voice can't do it: move the moment to what the voice can do, or cast anew.

**A refused line is another matter:** never another take of the same text. Reword it, let the narrator lead over it, or leave it out.

### 3. Outline of the skill

**Form:** one `SKILL.md`, for example `directing-an-audio-play`, in `catalog/skills/`, well under the limit of 20,000 characters. It should be about as long as `character-writing`.

1. **When to use it** (the description): "Use whenever the user works on an audio play or a story with voices: cutting, casting, writing or reviewing scenes, listening to takes, or asking what would make it better."
2. **What makes a play good.** Ten sentences: the core from the answer above, each with the reason in half a sentence.
3. **The order of work**, with the user's decision at each step (table 1, shortened).
4. **Reading the script** (2a).
5. **Casting:** contrast between the voices, the range each role needs, a sample text for all candidates, the user's ear decides.
6. **Directing with words:** put the situation into the lines around the moment; an audible tag; punctuation; what a tag can't do. One note at a time.
7. **Listening** (2b), and how to speak honestly about what was heard, measured or guessed.
8. **Repairing a line** (2c), and refused lines.
9. **When to ask, when to go on, when to stop.**
10. **Matters of taste** the user can turn round: how much narrator, how fast, how close to the chat, how dense the tags.

**Leave out, since the writer's rules have it (E47):** the script's format, where scenes are cut, seams and introductions between scenes, what a legal tag is in detail, how sounds become tags, the spelling of the cast's names, third person and present tense. One sentence is enough: "The writer of the scenes already follows rules for form, seams and tags. Don't repeat them in a rewrite request, say what should be different." Otherwise two texts will drift apart.

**Where the text has to live.** A skill alone isn't enough (E50). A split that works:
- **In the builder's prompt,** always: the order of work in five or six lines, when to ask, when to stop, and "one change per try".
- **In the skill:** the checklists, casting, and repairing. If the builder alone is to have them, the server can give it this one skill by default, or the same text as a part of its prompt.
- **In the writer's prompt** (`prompts.py`), a few additions, since a good first draft saves repairs: a hook in the first lines of the play, one job per scene, new voices named, at most three or four voices at once, sentences for one breath, and room around the strongest line.

**Try before adopting:** the additions to the writer's prompt on one invented chat, with and without them, compared by a reader who doesn't know which is which. E45 is a reason to test fewer tags on the narrator and on plain lines as well.

### 4. Advice for human actors that doesn't work for synthetic voices

| Advice for people | Why it fails here | What to do instead |
|---|---|---|
| Talk about motive, backstory, "what do you want in this scene?" | The voice gets the text and a short tag. Long notes cause drift at Google (E45), and v4 has no field for them [I from the API's use in `providers.py`] | The agent answers these questions for itself, then turns the answer into words, a tag and the lines around it |
| "As if you were leading troops into battle" | An image is no sound. Longer directions can work, but a tag can also be misread (E41; `story_agent_research_reference_voice_service.md`, E27 and E28) | Say how it sounds: [loud, clipped, out of breath] |
| Avoid adjectives | Adjectives are what tags are made of (E40, E41) | Short adjectives of sound, with a turn in it where the mood turns |
| "Again, but less than last time" | A new request knows nothing of the last take [I from E44] | Change the tag or the text, and compare the two takes |
| Never speak the line for the actor | There is nobody to offend. Acting a line oneself is a real tool, but only on ElevenLabs' website or through its voice changer, and not in our app | Keep it for later |
| Trust the actor to find something better | The voice doesn't read the play. It knows this part and what it is given of the ones before | Several takes are the only surprise there is. The first take without extra notes is still a good habit |
| Overlap, step on each other's lines | Turns are written one after the other. ElevenLabs shows [overlapping] and dashes in its examples (E40's page). We haven't tried how well that works [U] | A broken-off line with a dash and a quick, short answer. Try [overlapping] once and listen |
| Move from the microphone, turn away, whisper into it | No microphone, and the audio is mono (`docs/stories.md`) | Loudness by tag, distance by words |
| "Hold the pause for two seconds" | No exact pauses (E43) | "…", a line of narration, a short line, or the end of a scene. Silence of an exact length is possible only where our own code joins audio (`voices.py::pause_after`) |
| "Faster!" | No speed setting (E43) | Shorter lines, less narration between them, [rushed] as a try |
| Warm up, rest, keep the actor at ease, record in story order | No fatigue and no nerves | Order matters only for the tone: parts are made one after the other with the ones before as a reference (`providers.py`, `previous_request_ids`) |
| One actor for several small roles | A synthetic voice hardly disguises itself, so it is heard as the same person [I] | A voice of its own per role, or the narrator reports the line |

What does carry over: casting first, few notes, one change at a time, small pieces, repairs with their neighbours (our parts do this by themselves, since a part of up to 1,900 characters is made anew), two passes of listening, and a day's distance before the last judgement.

## New questions

- Does the writer's draft get better with the additions of recommendation 3, or only different? It needs a blind comparison.
- Are fewer tags better for the narrator and for plain lines with `eleven_v4`? Our rule and Google's advice point in different directions.
- Should the pause between scenes depend on what follows? It is 1.5 s after every scene that doesn't go on (`voices.py::PAUSE`), while directors treat silence as a means of its own.

## Side-findings

| Finding | Label | Source |
|---|---|---|
| Hume sells an "Audio Decisions" API that answers questions about a clip the way a group of human raters would, and compares takes. It could judge acting, but it is one more service that would get private audio. | [P] | https://dev.hume.ai/audio-decisions/docs/writing-questions.md |
| Its rules for good questions fit any listening model: ask about something a person can hear, one thing at a time, name who, ask neutrally, give the script and the wanted style. | [P] | same |
| ElevenLabs' Studio on the website checks an export for wrong words, voice likeness and volume, and regenerates up to twice. The same checks are in list 2b. | [P] | https://elevenlabs.io/docs/eleven-creative/products/studio |
| A survey for a company that sells AI audio found multi-voice AI rated above a single human narrator (61 % against 53 % favourable). Commercial interest, so weak evidence that the form is liked. | [S] | https://www.digitaltrends.com/?p=5990163 |

## Confidence

**High** for the core advice: independent sources from 1946 to today say the same, and several are first-hand. **High** for what our prompts cover, since they were read. **Medium** for the checklists: they are put together from the sources and the probe, and not yet tried on a story. **Low** for all numbers (voices per scene, minutes per scene, three minutes until people switch off): they are rules of thumb without a measurement behind them.
