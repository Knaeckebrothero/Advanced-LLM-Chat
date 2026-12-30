# Story agent: framing report 1 (Q9)

- **Question:** Q9 (Framing). How do existing products help a person who isn't a sound engineer to make an audio play, audiobook, podcast, song or video with an AI assistant, and what do their users like and hate about it? What are the alternatives, including no agent and doing nothing, and when would each be the better choice?
- **Lens:** framing (written without knowing the proposal: `docs/story_agent.md` was not opened and the repository was not read)
- **Date:** 2026-12-30 · **Checkouts:** none read
- **Searched:** the vendors' help pages, changelogs and blogs (ElevenLabs, Descript, Wondercraft, Suno, Google Flow, Flow Music and Gemini Notebook, Riverside, Adobe, Image-Line, Runway, Sudowrite, NovelAI), review collections (usefulai.com), blogs of audiobook makers, two user studies on arXiv, and threads of r/Descript, r/SunoAI, r/ElevenLabs and r/SillyTavernAI
- **How the forum threads were read:** Reddit refuses automated requests, so the threads come from the public archive PullPush. The links go to Reddit. Archived scores can be out of date.

## Answer

By late 2026 most of these products put a chat agent beside the timeline or text, and the good ones have grown the same five parts: the user points at a place instead of describing it, the agent asks or shows a plan before large work, it asks before it spends, each turn of the agent can be taken back as a whole, and new versions stand beside the old one [P]. Users praise the agent for the first draft, for tedious work across many places, and as a second pair of eyes [S]. They leave it for four reasons: it says "done" when it isn't, retries eat credits, it is slower than a button for a small fix, and it replaced buttons they had [S]. People who make long narrated audio describe a different main problem: listening through it, finding the bad lines and trying them again takes most of the time, and the wrong emotion is a common fault [S]. So for the person in the problem statement a chat box alone is the weaker half [I]. Good direct controls come first: listen, mark, try the line again, compare, go back. The agent is then worth adding for what buttons can't do: judging, rewriting, and the same change in many places [I]. Doing nothing is right for a story that is heard once [I].

## Evidence

### The products

"Not stated" means that the pages read don't say it.

| Product | What the assistant does | Proposes, or acts at once | Pointing at a place | Hears or sees the result | Takes and variants | Going back | Cost shown |
|---|---|---|---|---|---|---|---|
| **ElevenLabs Studio 4.0** [P1] | Studio Agent: first draft, voices, effects, captions. Described as built into **video** projects. Audio projects have buttons: Enhance text, Actor Mode (you speak the line as a guide), voice changer | Asks about length, tone and structure first. Plan mode changes nothing, Create mode edits | Not stated for the agent. By hand: select a paragraph or some words | Sees the video frame by frame. Hearing speech for quality: not stated | Generation history per paragraph, Restore; two free regenerations if text and voice are unchanged | Undo, Redo, Restore generation, Lock paragraph | The agent's chat costs credits by tokens. Export and Actor Mode show their credits first |
| **Descript Underlord** [P2–P7] | Edits, clips, captions, levels, translation, plans, saved "skills" | Mostly acts; describes the finished video when it makes a plan; previews generated media before it is applied | `@`, `+` or right-click: scenes, script passages, layers, speakers, the playhead, a time range | The help offers "tell me what you hear" (is the guest quieter?). A second pass checks each edit against the request | Preview options for generated media | **Revert** under each answer; it also undoes manual edits made after it | Per run, afterwards, in the usage list. Descript says costs are hard to predict |
| **Wondercraft Wonda** [P8–P11] | Script, voices, music, effects, speed and volume | With Auto-generate off it shows a storyboard (video projects). The help says to keep it off "at all times" | Name the clip in words; a pointer is not stated | Not stated | Two free regenerations for changes under 25 characters | Not stated | Variable per message, and it grows with the chat's length |
| **Suno Studio 2.x chat** [P12, P13] | Edits tracks, makes parts, takes and effects | Acts; asks with tappable options when a request is unclear | It sees the selection and the focused track: "make this louder" | Reads tracks, settings and tempo. Listening to the audio: not stated | Two clips per generation in Take Lanes, with Audition and Commit | Cmd+Z undoes a chat change like one's own | Not stated for chat |
| **Google Flow agent** [P14, P15] | Plans, generates, edits, sorts files | **Asks before anything that uses credits, by default** | Drag media in, or select it | Not stated | Several outputs per request | Not stated | Chat itself uses no credits, but has a daily limit |
| **Google Flow Music** [P16] | Songs made and changed in chat; an editor for sections | Acts | Select a section, then describe the change | Not stated | **Compare** with the previous version, **Make another** | By version | Not stated |
| **Gemini Notebook** (was NotebookLM) [P17] | A finished talk from sources and a prompt | Acts | None. Editing the script or one passage is not described | Not applicable | New previews for "Immersive" audio, up to a daily limit | Make it again | Daily limits |
| **Riverside agents** [P18] | Producer, Editor, Clipper, Marketer | The Editor shows a plan and goes through it step by step; "They never apply or post anything without your approval" | Not stated | Not stated | Not stated | Not stated | Not stated |
| **Premiere AI Assistant** (beta) [P19, S1] | Sorting, naming, rough assembly | A switch: always ask permission, or auto approve | Not stated | Uses transcripts and media analysis | Not yet: "versioning" is named as missing | An Undo button for the whole last turn, plus the history | Daily free credits in the beta |
| **FL Studio Gopher** [P20] | Mixer, notes, names, routing | Approve or Deny before it may open the project | Name the channel | Inspects the project's data. A user asks that it could listen [S2] | None stated | Not stated | Not stated |
| **Runway Agent** [P21] | Multi-shot video from an idea | Asks questions, shows options | Drag something back into the chat | Not stated | Options side by side are the main view | Not stated | Not stated |
| **Sudowrite Chat** [P22, P23] | Edits the manuscript, gives feedback, long jobs | A switch: **Ask for approval** or **Approve for me** | Highlight a paragraph or name a scene; the rest stays untouched | Reads the text | Older versions stay in the chat: "use the first one" | Undo | Credits; the fast mode uses about 75% fewer than the old mode |
| **NovelAI editor** [P24] | No agent in the editor page: write, Send, Retry | Acts, one step at a time | The cursor in the text | Not applicable | History: choose which generation to go on from | Undo and Redo along a branching history. Colours show who wrote what | Not stated |
| **SillyTavern voice add-ons** [P25] | No agent. A play button beside each spoken line; a model may add emotion tags but not change the words | Makes nothing until the click | The button at the line | Not applicable | Audio is cached | Not applicable | Not stated |

### What users say

| # | Finding | Label | Source |
|---|---|---|---|
| E1 | A beginner gave Descript's agent raw takes and the exact script. The order was wrong, cuts were in the wrong place, and two videos of 45 and 75 seconds used half a month's credits. They left | [S] | https://www.reddit.com/r/Descript/comments/1uz0vyg/pretty_disappointed/ |
| E2 | A trial user: the agent insisted a line was replaced when it wasn't, or put it elsewhere. Retries ate the credits. They like the product and will keep "well away" from the agent | [S] | https://www.reddit.com/r/Descript/comments/1qpeinf/underlord_makes_a_terrible_first_impression_for_a/ |
| E3 | Several long-time users stick to single buttons (filler words, gaps, retakes). One won't try the agent because it will cost credits | [S] | https://www.reddit.com/r/Descript/comments/1sdx1xs/how_do_you_use_underlord/ |
| E4 | A production company wants "suggestion mode": changes shown in the script itself like tracked changes, not as a long list in the chat. "Consistency beats magic." If it isn't right early, doing it by hand would have been faster | [S] | https://www.reddit.com/r/Descript/comments/1sdx1xs/how_do_you_use_underlord/oeykbba/ |
| E5 | Even a harsh critic finds it useful as a review layer: it notices sections that drag and small mistakes | [S] | https://www.reddit.com/r/Descript/comments/1sdx1xs/how_do_you_use_underlord/oembspc/ |
| E6 | A Descript employee says the agent takes minute direction far better than vague requests. Their own prompt for steady quality has 3277 words | [S] | https://www.reddit.com/r/Descript/comments/1sdx1xs/how_do_you_use_underlord/oevrcxi/ |
| E7 | Suno turned its context bar into a chat bar. Users: "I don't want to talk to the chatbot. I just want to do my work." and "I just want point and click tools." Another was charged for a song they hadn't asked for | [S]; the change itself [P] | https://www.reddit.com/r/SunoAI/comments/1vo5nqr/what_do_you_think_of_studio_20_is_the_og_12_better/ · https://www.reddit.com/r/SunoAI/comments/1vodijk/studio_10/ · [P12] |
| E8 | Others learned the tool through the chat until they trusted their own hands, or used it for loudness readings. One had good numbers per track and still a bad mix | [S] | https://www.reddit.com/r/SunoAI/comments/1wkrqcy/suno_studio_seems_absolutely_useless_or_is_it/ |
| E9 | An FL Studio user: the assistant does what I can do in a few clicks. I want one that understands my music, listens to it and helps me get better | [S] | https://forum.image-line.com/viewtopic.php?p=2077709 |
| E10 | Sudowrite users praise the prose and complain about credits. One spent over 300,000 credits on splitting a story into chapters, which was never finished | [S], through a review collection | https://usefulai.com/tools/sudowrite/reviews |
| E11 | An author spent well over 100 hours on one audiobook, at times nearly an hour on a few minutes. The voice was right; the emotion was often wrong and changed too fast. Friends didn't notice it was AI, and the author is glad they finished | [S] | https://reneelizbryan.info/elevenlabs-review-ai-audiobook-experience/ |
| E12 | Another author: two to three hours per finished hour, plus one more for changes. About 90% is fine at once, the last 10% "drive you mad". Changing the text helped more than trying again. One changed voice setting cost 153,000 credits at the next export | [S] | https://minu.co.nz/digital-narration-with-elevenlabs-what-i-wish-id-known/ |
| E13 | A book with 13 voices took about 24 hours, ten of them listening back, and $340 | [S], through a review collection | https://usefulai.com/tools/elevenlabs/reviews |
| E14 | A solo creator needs 38 minutes for a 12-minute episode. The largest part, 14 minutes, is listening through and trying three lines again | [S] | https://dev.to/raxxostudios/elevenlabs-studio-workflow-4-patterns-for-12-minute-solo-episodes-49he |
| E15 | Small changes in long narration ripple: one pronunciation is fixed, the next part sounds different, that is fixed too | [S] | https://www.reddit.com/r/ElevenLabs/comments/1wip2xv/would_a_tool_like_this_actually_be_useful_to/ |
| E16 | In the roleplay community, voices are mostly a playback of single messages. One person pastes the chat into a reader app and listens with one voice | [S] (excerpt of the post only) | https://www.reddit.com/r/SillyTavernAI/comments/1ornjov/create_audiobooks_from_silly_tavern_chat_rp/ |

### What studies and vendors measured

| # | Finding | Label | Source |
|---|---|---|---|
| E17 | 18 people edited maps with both direct controls and a chat. 14 began with the controls; about 6% of all changes came from chat. Chat was used for repetitive work and for things they couldn't do by hand. Ten gave up on the chat after failures, some after the first one | [P] (map editing with code, not audio) | https://arxiv.org/abs/2608.26359 |
| E18 | Eight people tried an agent for video editing in which they revise a plan and approve each step. They kept a feeling of control and saw it as an assistant or a partner. Some still preferred trimming by hand | [P] (small study, read in part) | https://arxiv.org/html/2402.10294v1 |
| E19 | Descript says projects of agent users are exported 8.6% more often and get almost 50% more edits per export. Eager users may simply use the agent more, so this shows no cause | [P] (vendor's own figure) | https://claude.com/customers/descript |
| E20 | Runway's makers: many people come with a loose idea and need something to react to before they can say what they want. They keep the work, not the chat, in the centre | [P] | https://runway.com/news/engineering/inside-building-runway-agent |
| E21 | Wondercraft: "A one-word message late in a session can cost more than several minutes of finished audio", and small fixes are better made in the editor | [P] | [P11] |

### Patterns that come back

1. **Point, then say.** Descript, Suno, Flow Music and Sudowrite all let the selection carry the "where" [P5, P13, P16, P22].
2. **A switch between "ask first" and "go ahead"**, with asking as a choice the user can always see (Premiere, Sudowrite, ElevenLabs, Flow) [P1, P14, P19, P22].
3. **Spending is a gate of its own.** Flow asks by default before it uses credits [P14]. ElevenLabs shows the credits before an export [P1].
4. **Undo per turn of the agent**, beside the normal undo [P4, P19].
5. **Takes stay.** History with Restore, Audition and Commit, Compare [P1, P13, P16].
6. **The agent checks its own work.** Descript added a second pass after every edit. Sudowrite checks that the text really changed before it says so [P6, P22].
7. **One tap answers its questions** (Suno's options) [P13].
8. **The work stays by hand, too.** Wondercraft, Runway and ElevenLabs all say that some changes are faster by hand [P1, P10, P21].

### Failures that come back

1. It says "done" and it isn't (E2, E10).
2. Retries cost money, and the cost is seen only afterwards (E1, E2, E10).
3. Chat takes the place of a button that worked (E7).
4. A small fix takes a sentence, a wait and a check (E3, E4, E17).
5. The first failure is often the last try (E17, and E1 and E2 as single cases).
6. Going back takes other work with it: Descript's Revert also removes later manual edits [P4]. Sudowrite had to repair its Undo, which could also remove the user's own newer edits [P23].
7. The agent reports on the project's data as if it had heard it. Good numbers didn't mean a good sound (E8).
8. A global setting silently makes everything old, and the next export pays for all of it (E12).
9. Long chats get dear and lose focus [P8, P11].

### The alternatives

These judgements are inferred from the evidence above [I].

| Alternative | Better when | Worse when |
|---|---|---|
| **Do nothing**: write the scenes, make the voices, listen | The story is heard once or twice, by its author. Small faults don't hurt | A single wrong emotion spoils an important scene, or the story is to be kept or shared |
| **Good buttons, no agent**: line by line try again, takes, compare, edit, tags, lock, go back | The user can say which line is wrong and what is wrong with it. This covers most of the work in E11 to E15. It is cheap and predictable | The fault is in the writing, or in twenty places, or the user feels something is off and can't say what |
| **An agent that only reviews**: reads (and, if it can, hears) and lists places with a reason and a suggestion | The user doesn't want to search an hour of audio. Praise for this use is found even among critics (E5) | The user wants it done, not listed |
| **Buttons and an agent on the same operations** | A user who isn't an expert, works for days on a piece and enjoys it. Each part covers the other's weakness | The controls are thin, so that the chat must carry everything (E7) |
| **Full autopilot**: one prompt, finished audio | A quick result from given sources, as in Gemini Notebook | Anything personal: there is no way to fix one place [P17] |

### What would matter most for the person in the problem statement

Inferred [I], in this order.

1. **Finding and marking the bad places while listening.** An hour of audio takes an hour to hear, and makers of long audio name this as the main work (E11 to E14). One tap at a moment, during playback, without stopping, is worth more than any chat command. The marks are then the agent's list of work.
2. **Small fixes without a sentence.** Try this line again, another emotion, change the words, compare, keep, go back: each one touch at the line. The agent uses the same operations, for many places at once or when the user can't name the fault.
3. **Trying must be safe.** Old takes stay, a turn of the agent can be taken back as a whole, and that never removes what the user changed by hand afterwards.
4. **No surprises.** Before voices are made: which lines, about how much, and what a change makes out of date. After it: what really changed, checked and not claimed. And the agent says whether it heard the audio or only read the script.

### Sources of the product table

- [P1] https://elevenlabs.io/docs/eleven-creative/products/studio · https://elevenlabs.io/blog/introducing-studio-agents
- [P2] https://help.descript.com/getting-started/underlord-beta-your-ai-co-editor-in-descript.md
- [P3] https://help.descript.com/billing-payments-plans/track-and-understand-your-media-minutes-and-ai-credits.md
- [P4] https://help.descript.com/ai-assistant/revert.md
- [P5] https://help.descript.com/ai-assistant/prompting.md
- [P6] https://feedback.descript.com/changelog (entries of 14 May 2026 and 12 October 2026)
- [P7] https://feedback.descript.com/changelog/release-roundupmarch-2nd-2026
- [P8] https://support.wondercraft.ai/articles/2456644011
- [P9] https://support.wondercraft.ai/articles/6841806595
- [P10] https://www.wondercraft.ai/blog/what-is-wonda · https://support.wondercraft.ai/articles/7055818809-wonda-skills-prompt-guide
- [P11] https://support.wondercraft.ai/articles/9205283568-how-will-wonda-charges-work
- [P12] https://help.suno.com/en/articles/13670529
- [P13] https://help.suno.com/en/articles/13670721
- [P14] https://support.google.com/labs/answer/17093911?hl=en
- [P15] https://blog.google/innovation-and-ai/models-and-research/google-labs/google-flow-agent-preview/
- [P16] https://support.google.com/flow/answer/17084348
- [P17] https://support.google.com/notebooklm/answer/16212820?hl=en
- [P18] https://riverside.com/university-videos/chat-based-editing
- [P19] https://community.adobe.com/announcements-727/meet-your-new-assistant-editor-ai-assistant-in-premiere-pro-is-now-in-public-beta-1629317
- [P20] https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/gopher/gopher_control.htm
- [P21] https://runway.com/news/engineering/inside-building-runway-agent
- [P22] https://feedback.sudowrite.com/en/changelog (8, 9 and 17 December 2026)
- [P23] https://sudowrite.featurebase.app/changelog/kimi-k3-safer-undo-chat-reliability-and-more-fixes
- [P24] https://docs.novelai.net/en/text/editor
- [P25] https://github.com/Etsuya233/ste-voice
- [S1] https://www.provideocoalition.com/premiere-ai-assistant/
- [S2] https://forum.image-line.com/viewtopic.php?p=2077709

## Fit to our constraints

Judged only against the constraints in the brief; the code was not read.

- **Voices only when the user asks.** This matches the best practice found (Flow's default). The agent may prepare everything and hang a button with the lines and the cost under its message.
- **One capable tool with options.** Suno and Premiere let the agent use the same operations as the user's hands and the same undo. That asks for few tools, not many.
- **A refused text is never sent again unchanged.** Trying again must therefore change something for such a line. The user should see that reason at the line, not only in the chat.
- **iPhone.** Suno Studio and Flow Music's editor need a screen at least 768 pixels wide [P12, P16], and in February 2026 Descript's mobile view could only show and play projects (https://feedback.descript.com/changelog/release-roundupfebruary-10th-2026). There is little to copy for editing on a phone. Fine work by hand is harder there, so marking while listening and the chat may weigh more than on a desktop [I].
- **Private and intimate chats.** The page should not depend on sending the audio to a further service for the agent to be useful [I].

## Not found

- **Udio, CapCut, LTX, Adobe Podcast, Audible and Spotify creator tools, Logic Pro, Claude artifacts:** no page was read that answers the questions of the table. They are left out rather than guessed.
- **ChatGPT canvas:** a guide says it was removed from the newer models on 28 May 2026 and replaced by editable blocks in the chat [S] (https://coldiq.com/university/chatgpt/chatgpt-canvas). OpenAI's release notes were read only in part, without finding it there.
- **Adobe's and Riverside's help pages** refused the request (403). Their rows rest on Adobe's community announcement and Riverside's public page.
- **Independent user reviews of ElevenLabs' Studio Agent and of Riverside's Editor agent.** None were found that go into detail.
- **A product in which an agent listens to finished speech and judges the acting.** Descript's page offers questions about what is heard; its example is about loudness. How well it works was not found.
- **A product with marks made while listening that go to the agent as a list.** The nearest are ElevenLabs' comments at the playhead (for people) [P1] and Descript's timestamps as context [P5].
- **A tool that turns a roleplay chat into an audio play from start to finish.** The search found playback add-ons only.
- **A user study on chat against direct controls for audio.**

## Recommendation

1. Build the direct controls at the line first, and make them complete. Never let the chat be the only way to do something.
2. Add marks while listening. Let the user hand one mark, or all of them, to the agent.
3. Give the agent three jobs: review a scene or the whole story and list places with reasons; carry out marks and wishes over many places; rewrite where the text is the fault.
4. Let it act at once on text in the place the user pointed at, with the change shown there and one tap to take it back. Let it propose first for changes across scenes. Never let it make voices without the user's tap on a button that names the lines and the cost.
5. Keep all takes, with compare. Take back one turn without touching later manual edits.
6. Make the first contact succeed: offer a few requests the agent handles well, such as "find the three weakest places in this scene", instead of an empty box (E17, E20).
7. Test the cheap alternative honestly: if the controls and marks alone make users content, the agent can stay small.

## New questions

- Can a model that is available to the project hear acting well enough to find a wrong emotion? If not, what does the agent say about finished audio?
- How does taking back an agent's turn treat edits the user made by hand afterwards?
- What does one message cost when the whole story and a long chat go with each request, and should the page say so?
- Can a mark be set while the phone is locked, or only with the page open?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| ElevenLabs removes `music_v1` on 31 January 2027 and `eleven_text_to_sound_v2` on 1 March 2027 | [P] | https://elevenlabs.io/docs/eleven-creative/products/studio |
| Before v4, ElevenLabs advised `Multilingual v2` over v3 for long narration with one voice, since v3 varies more between generations | [S] (answer in a thread, apparently by staff) | https://www.reddit.com/r/ElevenLabs/comments/1vdtme9/studio_10k_novella_audiobook_voice_consistency/ |
| A roleplay user believes explicit texts can get an ElevenLabs account banned | [U] | https://www.reddit.com/r/SillyTavernAI/comments/1n850sw/tried_elevenlabs_v3_with_st/ |

## Confidence

Medium. The products' behaviour comes from their own current pages, but nothing was tried by hand, and vendors describe the good case. The users' voices are self-selected forum posts and reviews, mostly about video and music. The accounts of long narrated audio are few (four makers), but they agree. The two studies are small and not about audio. The order of the four things that matter most is a judgement.
