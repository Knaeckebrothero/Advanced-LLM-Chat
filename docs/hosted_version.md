# Hosted version: the app as a small service

**Status (2027-01-01): an idea that was talked through, nothing of it is built, and the owner hasn't given the go to start yet.** This file holds the technical side. Business, payment and legal questions are kept outside this repository.

## Where to pick up

1. **Ask the owner for the go** and about the open [decisions](#decisions-for-the-owner).
2. **Then begin with package 1,** private agents for everybody ([Packages](#packages)). It needs none of the decisions, and it is useful for every installation with more than one user.
3. Start with a clickable mockup of how a normal user makes an agent, as with other new pages.

## The idea

People who like what the app does but don't want to host it themselves could use one that is hosted for them. The source stays open, and hosting it yourself stays possible. The goal is to learn what running such a service takes. It should pay for its own server and doesn't have to earn more.

**What it is:** a private workbench for AI models. Chat, write and roleplay with them, see how each one behaves, and take everything with you. The app already has what that needs: another model for the same message with the versions side by side ([answer_versions.md](answer_versions.md)), a system prompt that can be read and replaced in manual editing, messages written for either side ([generate.md](generate.md)), a knowledge base with memory, and stories with voices.

**What it is not:**
- No sharing between users: no public agents from users, no catalogue.
- No mobile app.

**What may be promised about privacy:** no sharing, no ads, no training on chats by the service, a full export and a real deletion. **Not** that nobody can read the chats: they are plain text in Postgres, and only MCP secrets are encrypted. An app whose host can't read along is [local mode](local_mode.md).

## What is there and what is missing

Checked on 2027-01-01, at `647edf1`:

| Needed | There | Missing |
|---|---|---|
| Sign-up | Login through an OpenID Connect provider ([authentication.md](authentication.md)) | The bundled Keycloak has `registrationAllowed` and `resetPasswordAllowed` off, and no mail server to confirm addresses |
| Own agents | An agent made in the app is only its creator's until **Public** is on (`persona_of_another()`) | Every route that creates or changes one needs an admin (`/admin/personas`, `backend/api/catalog.py`), as does the Agents page. Skills too |
| Keys per user | Providers' keys come from environment variables and are never stored (`backend/catalog/resolver.py`) | A key of the user's own, for the models and for the voices |
| What a call costs | Prices per model, also of cache reads, and the cost an answer had, in `messages.usage` | A balance. The memory review, the consolidation and stories only log their tokens, and the read-aloud rewrite drops them. Voices are paid per character |
| Limits | Guests, counted per client address (`backend/security/guest_limits.py`) | Signed-in users have none: no limit on requests, storage or running answers |
| Export | Conversations as files, the knowledge base with its memory and files as a zip for Obsidian | Everything at once; one agent as a file (only admins, the whole catalog) |
| Import | Conversations | The knowledge base, and one agent for normal users |
| Leaving | `delete_user()` exists, but nothing calls it. Guests are cleaned up | Deleting an account with everything in it: many tables refer to `users` without `ON DELETE CASCADE`, and files and audio lie on the volume |
| More than one server | | Running answers, speech and stories live in the backend's memory (`answer_runs.py`, `speech/runs.py`, `story/runs.py`), so there is one backend process. Fine for a start |

## Packages

In this order, which is a proposal:

1. **Private agents for everybody.** A normal user makes, changes and deletes agents of their own, without the switch **Public**. To settle: which tool groups, MCP servers and skills they may pick.
2. **Credits** ([below](#credits)), with a small taste for free.
3. **Export and import:** one agent as a JSON file, the knowledge base as the zip it already exports, and everything in one download.
4. **The basics:** sign-up, limits for signed-in users (requests, storage, answers at once), deleting an account, a backup that was restored once, monitoring, the legal pages. At the start, an account can be deleted by hand when somebody asks.
5. **The first five minutes:** a world to step into and one finished audio play to listen to. Both have to be written for this, and nothing may come from a private instance.

Later, only if it is asked for: sharing, image generation (with a provider that checks what it makes), a second way to pay.

## Credits

Users pay before they use it, and every answer stops at zero.

- **A ledger of its own,** not `messages.usage`: a deleted message or chat takes its usage with it. One row for each charge and each payment, only ever added to, and the balance is their sum.
- **Every model call is charged,** also those nobody sees: titles, summaries, the memory review, the nightly consolidation, the read-aloud rewrite, stories and their builder, voices. A call without a user to charge is a bug.
- **An answer's cost is known only when it ends.** So check the balance before it starts and after each step of the agent loop, and allow a small overdraft. To find out: what is known of the cost of an answer that was stopped or broke off.
- **Background jobs** of an empty account don't run.
- **The price** is the provider's cost plus a share. Cortecs reports the real cost of each call, other providers are counted by the model's prices.
- **The payment provider stays behind a small interface** (start a payment, be told of it, pay back), so it can be replaced without touching the balances. Balances and mail addresses are in the app's own database.
- **The same notice twice must not count twice:** keep the payment's id unique in the ledger.
- **A pause switch:** no new payments and no new answers, while everybody can still read and export.
- **Numbers from the first day:** how many pay each month, how many pay again, what is left after the cost of the models and the fees.

## Hosting

- **A separate installation,** with its own database, keys and login. Never on top of an existing private one.
- **Size:** the development backend takes about 160 MB with one user, and most of its work is waiting for providers. One machine with 8 GB should do for a start with Postgres and Keycloak. That is a guess: nothing was measured under load. An AWS Lightsail instance of that size costs $44 a month (2026-12).
- **Where:** an EU host fits a service that is about privacy better than AWS. Open.
- **One API key for all users** means that what one of them does can get it blocked for everybody.

## Local mode and this

[Local mode](local_mode.md) is the app without a server: free, with the user's own key, and nobody can read along. The hosted version is for what needs a server: answers that go on with the phone locked, memory that tidies itself, stories, and no API account.

So "bring your own key" may not be needed here at all, since local mode gives exactly that. If it should be, [OpenRouter's login](https://openrouter.ai/docs/guides/overview/auth/oauth) hands the app a key that the user's own OpenRouter credits pay for, without anybody copying keys. Voices would still need an ElevenLabs key.

## Decisions for the owner

| # | Decision | Options | Recommendation | Why |
|---|---|---|---|---|
| 1 | Start at all | go, or leave it as an idea | | Still open |
| 2 | Own keys in the hosted version | a) yes, through OpenRouter's login; b) no, local mode is for that | b at first | Saves a whole part, and the two versions stay easy to tell apart |
| 3 | Free taste | a) none; b) about 20 messages with a cheap model, capped in total | b | Nobody knows the app yet, and 20 messages with DeepSeek V4.1 Flash cost about 3 cents |
| 4 | The host | a) AWS; b) an EU host | b | See [Hosting](#hosting) |
| 5 | The license | a) as it is; b) a clear one | b | `LICENSE.txt` says CC BY 4.0 above a text that is mostly the MIT license, and either lets anybody host and sell the app too |
| 6 | The name and address of the service | open | | |
