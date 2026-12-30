# The clinic: why an agent does what it does, and how to change it

Feature doc, started on 2026-12-30. **Status: a brainstorm with research and one case worked through by hand. Nothing is built, the [decisions](#open-decisions) are open, and all names are working names.**

An agent (the *patient*) has a habit the user wants gone, or lacks one they want. On a page of its own, the user and a second agent (the *surgeon*) look into the patient: its prompt, its memory and notes with where each line came from, its chats, and what the nightly job did. They collect examples of the habit, find what causes it by testing instead of guessing, change that one thing, and check later whether it helped. Every agent has a *file* that keeps all of this.

## In short

1. **The test is the heart of it.** A model asked "why did it do that?" always has a convincing answer. The clinic takes a suspected cause out, has the same message answered again several times, and counts.
2. **It works.** The first case, agents that keep saying "Noted, …", was worked through by hand on 2026-12-30. The main cause was neither the model nor a buried memory. It was a line in this app's own prompt ([The first case](#the-first-case)).
3. **History comes first, and soon.** What a past answer was told can't be fully rebuilt today: agents' prompts are overwritten, and the background jobs leave almost no trace. Every day without a record is evidence that can't be recovered.
4. **There are more places to treat than the memory:** the agent's prompt, the instructions of the jobs that write its memory, the app's own prompt sections, the model, and the chat itself.

## The first case

**Complaint:** agents say "Noted, …" and the like. The owner suspected Kimi K3, or a memory deep inside an agent.

**Examination** (a local copy of the owner's instance, answers copied into other chats counted once):

- Every kind of model that saved often did it in some form. That speaks against a single model as the cause, and against a single agent's memory.
- The word stood mostly in answers that had also saved something: for Kimi K3 in 7 of 57 answers that saved, and in 2 of 381 that didn't.
- No agent's prompt has the word.
- In their thinking, the models quote an instruction. `kb_prompt()` in `backend/llm/prompts.py` ended with **"Mention briefly when you save or change something."**, and every agent with a knowledge base got it. Kimi K3 noted at least once that it would rather not mention the save, and then did because of this line.
- A second, separate source had been found and fixed a month earlier: a character's card in the notes made that character say "Noted." in its lines.

**Test:** five made-up messages worth saving, the real prompt and tools with faked saving, and three variants that differ in that line only. 30 answers per model and variant, judged blind by a cheap model ([script](research/agent_clinic/noted_test.py)).

| Answers that announce the save, of 30 | The line as it is | Removed | Replaced by "The chat already shows what you save …, so don't mention it" |
|---|---|---|---|
| Kimi K3 | 30 | 11 | 4 |
| GLM-5.3 | 27 | 19 | 12 |
| Side effect: answers that still saved (Kimi K3 / GLM-5.3) | 27 / 30 | 25 / 29 | 26 / 29 |

**Diagnosis:** the line causes most of it. Kimi K3 follows it to the letter, which is why it looked like Kimi's habit. A rest belongs to the models themselves, more in GLM-5.3 than in Kimi K3, mostly as "Noted, short answers from now on" when the user states a preference. Only the replacement works against that rest too.

**Treatment** (2026-12-30, the owner's yes): the line was replaced with the tested one. The chat shows every save as a step anyway. Checked besides: asked outright to remember, save or forget something, both models still confirm it (12 of 12 answers read by hand). An exception for that in the line ("unless the user asked you to save something") changed nothing there.

**What it taught about the feature:**

- **Three causes were plausible, all three existed in some form, and only the test could weigh them.**
- **The thinking is the best lead.** 726 of 866 answers have theirs stored, and it often names the line it follows. The agents' past chat search leaves thinking out; the surgeon has to see it. It is a lead and not proof: in Anthropic's study, reasoning models named a hint they had used in only 25 % (Claude 3.7 Sonnet) and 39 % (DeepSeek R1) of cases ([paper](https://arxiv.org/abs/2505.05410)).
- **The cause can be in the app itself,** where no change to a memory or an agent reaches it.
- **A cheap judge is good enough.** On the first 60 answers its counts matched those made by hand in five of six cells, and were one off in the sixth.
- **10 answers per variant showed a strong effect, 30 were needed for the weaker one.**
- **It is cheap:** about 1.2 million input and 70,000 output tokens, at most about 4 € at list prices without any cache.

What it doesn't show: whether the result holds in long, real chats, where a model also copies its own earlier answers. The test used short, made-up ones.

## What others do (research of 2026-12-30)

No tool was found that covers the whole way from a habit, through its cause in a memory or a prompt, to a tested change and its follow-up. The parts exist:

- **Testing by removal is what the research asks for.** One paper argues that "it did this because of its history" needs the same state run again with only the history changed, beside an unchanged control ([2611.05650](https://arxiv.org/abs/2611.05650)). ReplayRCA scores a diagnosis by whether the fix works when the run is repeated: five runs with the fix and five with a placebo, since some failures go away by chance ([2610.41025](https://arxiv.org/abs/2610.41025)). The models whose diagnoses agreed most with the consensus were often not the ones whose fixes worked (rank correlation 0.43), so a diagnosis that sounds right says little.
- **ContextCite** (MIT) removes random parts of the context, 32 variants or more, and calculates which sentences caused a statement ([2409.00729](https://arxiv.org/abs/2409.00729)). It needs the probability of a given text, which hosted chat APIs generally don't return, so the clinic counts answers instead. Its warning applies here too: when two lines say the same, removing one shows nothing.
- **Deleting a memory doesn't delete its influence.** Two papers found that what a memory caused lives on in answers, summaries and other notes derived from it ([2609.04875](https://arxiv.org/abs/2609.04875), [2608.10502](https://arxiv.org/abs/2608.10502)). In the second, deleting only the retrieved memories fixed 34 % of cases. Both record which entry led to which.
- **Models carry their own style forward.** Conditioned on their earlier replies, they repeat errors and stylistic quirks ([2602.24287](https://arxiv.org/abs/2602.24287)). So a chat's own history is always a suspect.
- **SillyTavern** has a Prompt Itemization icon on every reply that shows what was sent for it ([docs](https://docs.sillytavern.app/usage/prompts/)). That is the right place for it.
- **Langfuse and LangSmith** open a recorded call in a playground to edit and run again, and compare versions of a prompt over a set of examples ([Langfuse](https://langfuse.com/docs/playground), [LangSmith](https://docs.langchain.com/langsmith/observability-studio)). They are made for developers and know nothing of a memory that writes itself.
- **Letta** shows an agent's context window and memory beside the chat, and keeps the memory in git with diffs ([docs](https://docs.letta.com/guides/ade/overview)). Its pages mention no link from a line to the chat it came from.
- **A vendor's loop** (Agnost): collect failures, group them, diagnose, patch, replay 10 to 30 of the chats, merge, monitor ([post](https://agnost.ai/blog/weird-user-chat-to-merged-prompt-fix/)). The clinic's case has the same steps.

Most of these are recent preprints, read in part through summaries. The numbers are theirs.

## What influences an answer, and what we keep of it

| Influence | Kept today | Missing |
|---|---|---|
| The app's own prompt sections (`prompts.py`) | nothing | the text at the time; it changes with releases |
| The agent's prompt, tools, skills | the current state | **every earlier state** |
| The memory in the prompt | one snapshot per conversation, overwritten; every version of the memory note | which version an answer had (can be rebuilt by time, roughly) |
| Changes of the memory told during the chat | yes, `message_memory_notes` | |
| Notes, files, web pages and past chats it read | yes, the tool record and the steps | |
| The chat so far, its own answers included | yes | the state before an edit; the summary in use, once replaced |
| Model, tokens, cost | yes, per answer | effort, temperature, host |
| What it thought | yes, in the steps, if the model shows it | |

And for what writes the memory (the owner's instance, 2026-12-30):

- The memory review made 581 changes, the nightly consolidation 286, the agents 273 and the user 101. The review and the agents name the chat, **the consolidation doesn't**.
- **43 of the 61 lines in the shared memory have their present wording from the consolidation, so for 70 % of them nothing leads to the chat behind them.**
- 602 different lines have been in that memory in eight weeks. It turns over about ten times, with nobody watching.
- It is at 94 % of its size limit.

## The parts

### Patients and their files

- **A patient is an agent with the memory it uses.** Agents that share a memory share that part of their file (see [Group therapy](#group-therapy)).
- **The file** has the agent as it is now (prompt, model, tools, memory), and a **timeline** of everything that changed it: edits of its prompt, a new model, runs of the review and the consolidation, treatments, releases that changed the app's prompt.
- **Habits:** each known one is a case, open, treated or closed.
- **Vital signs** over time: the memory's size against its limit, lines changed per night, the share of lines without a known origin, the length of answers, and how often each known habit shows up.

### A case

1. **Complaint:** what bothers the user, in their words, with examples. A button on any answer in the chat, **Add to a case**, collects them at the moment they annoy.
2. **Examination:** the surgeon turns the complaint into a yes/no question ("Does the reply announce that it saved something?") and searches all of the patient's chats for it: how often, since when, with which model, after what. The start of a habit next to the timeline is often the best lead.
3. **Suspects:** a list with the evidence for and against each one.
4. **Test:** each suspect removed or changed, against the unchanged original.
5. **Diagnosis:** what causes how much, and what stays unexplained.
6. **Treatment:** the change as a diff, applied after the user's yes.
7. **Check-ups:** the same question asked of the new answers. "30 of 57 before, 2 of 40 since." If it comes back, the timeline shows what changed in between.

### The surgeon

An agent beside the page, built like a story's builder (`docs/stories.md`): the same messages, composer and side panel. Its tools:

- **Look:** the patient's file; the memory with each line's origin; notes with their versions; the runs of the background jobs; the chats, with thinking; what a single answer was told.
- **Test:** run variants of an answer, with the expected cost first.
- **Treat:** propose a change to a line, a note, the prompt or the jobs' instructions, with its reason. It never applies one by itself.
- **Write the case,** so a later visit starts from what is known.

Its chats stay out of the patient's memory, the review and the consolidation, as the builder's do (`conversations.story_of`). Otherwise the patient remembers the operation. It can have a knowledge base of its own for what holds across patients, such as "Kimi K3 follows instructions to mention something to the letter".

The patient can be interviewed too (`ask_after_message()` asks a chat's model something after a message without leaving a trace). What it says about its own motives is a lead, never evidence.

### The test bench

- **What runs:** the request of a real answer, built as Regenerate does, with one thing changed: a line, a section, a note, some messages, the model or its effort. Answers go to the case, never into the chat.
- **Tools don't act:** reads get the result that was recorded, writes only pretend, and nothing outside is called.
- **First the original.** If the habit doesn't show in the unchanged request, this example can't test anything, and another one is needed.
- **A scan first, then single lines.** Leave out one block at a time: the app's sections, the agent's prompt, the memory, the notes it read, the earlier answers. Then halve the guilty block until the line is found, about six rounds for 61 lines. If no block alone removes the habit, two of them carry it.
- **Counting:** a cheap model answers the case's yes/no question for every answer, blind. The user can look at every answer and overrule it.
- **How many:** 10 per variant, up to 30 when the result is close. The page shows counts and says "clear", "unclear" or "no difference".
- **Side effects:** a second question for what must not change. In the first case: does it still save?
- **Cost in long chats:** a scan of six variants with 10 answers each, in a chat of 60,000 tokens, sends 3.6 million. If each variant's first answer runs alone and the others follow, they read the provider's cache: about 2 € instead of 10 € with Kimi K3, plus the output.

### Where to treat

| Place | Today | Needed |
|---|---|---|
| A memory line or a note | editable, with history | the case as its reason; a search for what was derived from it |
| The agent's prompt | editable on the Agents page, admins only | history, undo |
| The instructions of the review and the consolidation | fixed in the code | [per memory](#the-background-jobs) |
| The app's own prompt sections | fixed in the code | first only a finding: "the cause is in the app" |
| The model, its effort | per agent and chat | nothing |
| The running chat | manual editing, versions | nothing |

**Aftercare belongs to a treatment.** Removing a memory line leaves the notes and lines derived from it, and running chats that still have the old memory and their own earlier answers. The surgeon lists these.

### The background jobs

If the consolidation writes a bad line, deleting it doesn't help, since it can come back the next night. So each memory gets **instructions of its own** for the review and the consolidation, added to the built-in ones, which the page shows next to them. "Never save how I phrase things", "patterns only after three weeks", "this is a storyteller: keep canon, not moods".

They belong to the memory rather than the agent, since agents can share one. Added rather than replaced, so that improvements of the built-in text still arrive. A trial run ("what would last night have written with this?") uses the test bench with faked writes.

### Group therapy

Two agents share one memory on the owner's instance. So:

- A change to a shared memory names every agent it reaches, and is tested with each of them.
- **Comparing patients is a diagnosis in itself.** A habit that all agents have points to the app or the shared memory, one that follows the model points to the model, and one that a single agent has points to its prompt or its own notes.
- A line that only concerns one agent can move into that agent's prompt. If that happens often, the agent should have its own memory: "separate them" copies the shared one as a start.

## History: what to record

This is the first package, useful without the rest, and the only one that gets worse by waiting.

1. **Agents and skills:** `persona_revisions` and `skill_revisions`, a full copy per change with who, when, why and the case. Agents are written in two places only (`db.create_persona()`, `db.update_persona()`), and the catalog import goes through them. The Agents page gets a history with restore, like the notes. The first revision is the state on the day this arrives.
2. **Runs of the background jobs:** `memory_runs`, one row per run of the review and the consolidation: the memory, the chats it read, the model, the instructions, its thinking and tool calls, its closing line, tokens, result. `kb_note_revisions.run_id` points to it, so a line from the consolidation leads to the chats of that night. Better still, the consolidation names the chat for each line it writes.
3. **What each answer was told:** `message_requests`, per answer and version: the parts of the system prompt (app, agent, skills, MCP servers, memory, the chat's own instructions) and the tool definitions, each stored once in `prompt_texts` under its hash, plus the model's settings, the first message of the history and the summary used. The texts repeat from answer to answer, so this stays small. The history itself is already stored.

With 3, an answer's menu can offer **What it was told**, which is useful on its own. For answers from before, the clinic rebuilds what it can and says that it is a reconstruction.

## The weekly check-up

`docs/memory_checkup.md` (planned on 2026-11-28, not built) becomes the patient's routine visit: it looks at the whole memory without a complaint and proposes. Its proposals would open cases here instead of a conversation of their own, and its mechanical checks (broken links, twins, the origin of each line) are the surgeon's instruments. It should be built on this rather than before it.

## Who may use it

Signed-in users, on their own chats and memory. Changing an agent's prompt needs an admin, as today, and the page says which users have the agent. In family mode, hidden agents, chats and lines are left out, as on the Knowledge base page.

## Packages

1. **History:** the three records above, the agents' history on the Agents page, **What it was told** on an answer.
2. **The file:** a page per agent with the memory and the origin of each line, the timeline, the runs, the chats. Read-only. Mockups first.
3. **The test bench:** variants, faked tools, the judge, side effects. First as a script on real answers, then behind the page.
4. **The surgeon and cases:** its tools, treatments with approval and undo, instructions for the background jobs, **Add to a case** in the chat.
5. **Follow-up:** counting habits in new answers, vital signs, the weekly check-up as a visit, group comparison.

## Open decisions

1. **The names.** "Clinic", "patient", "surgeon", "file", "case". Most treatments change one line, so "doctor" may fit better than "surgeon".
2. **Applying a treatment:** a button per proposal (recommended, since it changes every later chat), or directly with a way back, as the story's builder does.
3. **A budget for tests:** the surgeon always names the cost, and asks above a limit. Recommended: 1 € without asking.
4. **Instructions for the background jobs:** added to the built-in ones (recommended), or replacing them, as the read-aloud prompts do.
5. **Which model is the surgeon?** Any agent the user picks, as in a story, or one fixed strong model. The first case doesn't answer this. It can be tested on cases whose cause is known.

## More ideas

- **Solved cases as a test set.** Each keeps its examples. Before a new prompt or model goes live, all of them run once: "GLM-5.4 would bring back two old habits".
- **An admission test for a new model:** the same patient on the old and the new one, with the differences described.
- **Habits worth keeping.** The same method finds why an answer was especially good, so that a change doesn't lose it. The column `messages.rating` exists and is empty.
- **Second opinion:** another model gets the evidence without the first diagnosis.
- **A twin:** a copy of the patient with the treatment, to chat with before it is applied to the real one.
- **Sleep protocol:** each morning, what the consolidation added, changed and removed last night, as a diff with a one-click undo.
- **Which lines matter at all.** Lines that change no answer when they are left out can go, which helps a memory that is almost full.
