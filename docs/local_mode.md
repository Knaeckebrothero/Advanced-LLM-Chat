# Local mode: the app without a server

**Status (2026-12-31): a concept, nothing of it is built.** The storage part was tried with a small script ([vault_trial.mjs](research/local_mode/vault_trial.mjs)). The names "local mode", "vault" and "code" are working names. What the owner has to decide is under [Decisions](#decisions-for-the-owner).

## Where to pick up

1. **Next is step 1,** chatting without a server ([Steps](#steps)). It needs none of the open decisions except number 4, which has a recommendation. Decisions 1 and 2 are needed before others get the link, 3 and 5 before step 2.
2. **Start with a clickable mockup** of the first screen (enter a key, pick a model) and of the settings for the storage, as with other new pages.
3. **Where to begin in the code** is listed under [Places in the code](#places-in-the-code).
4. **To repeat the storage trial:** `docs/research/local_mode/garage_trial.sh` starts a throwaway storage server, runs the checks and removes it. With a page's address it also allows that page, to repeat them in a browser.

**Decided by the owner (2026-12-31):**
- The app comes from GitHub Pages, as the first version did: anybody opens the link and enters their own API key.
- Chats sync in the background without having to trust the storage and without backups by hand.
- No backend may be needed. Several kinds of storage are supported, the backend being one of them, and a NAS matters because it is what most people have.
- It is an option and an experiment beside the server app, not its successor.

## The idea

Hosting the app for family and friends has a problem that no setting solves: whoever hosts it can read everything, and it's somebody they know. Many people mind that more than an AI provider that could read their chats too, because nobody there knows them.

The first version of this app (2024) had no such problem. It was a page on GitHub Pages that sent its requests from the phone straight to OpenAI, and the chats stayed in the browser. Its weakness was that a lost phone or cleared browser data meant lost chats.

Local mode goes back to that and fixes the weakness:

1. Anybody opens the GitHub Pages link and enters an API key. That is enough to chat.
2. Whoever wants their chats on several devices, or safe, adds a storage they have: an S3 bucket, a NAS, or this app's backend at somebody who hosts it. The app encrypts everything before it leaves the device.

**No backend is needed,** and where one is used, it is only a storage. A storage keeps files it can't read.

**Not a goal:** replacing the server app, matching its features, hiding chats from the AI provider, or protecting them from somebody who holds the unlocked phone.

## In short

- **Most of the way is there.** Every push to `develop` is already deployed to [GitHub Pages](https://knaeckebrothero.github.io/Advanced-LLM-Chat/). The page has no server address, so it looks for one at `https://localhost:8443` and is of no use to anybody yet.
- **The browser can do both jobs.** The AI providers accept requests from a web page, and so does S3 storage once its bucket has a CORS rule. Both were tried.
- **Every device writes only its own files.** So two devices can never overwrite each other, and the storage needs no special abilities. That is why many kinds of storage can be supported.
- **The price is everything that needs a server:** answers that go on while the phone is locked, the memory that tidies itself at night, stories, most tools.

## Who can see what

| Who | Sees | Could do |
|---|---|---|
| The AI provider | Everything sent to it | The same as with any use of its API |
| Whoever runs the storage | How many chats there are, their sizes, when they change, internet addresses | Delete files, hold them back or put back an older one. Not read them, and not change them unnoticed |
| GitHub | That somebody opened the page | Serve other code |
| The owner of this repository | Nothing | Publish bad code, but in public and for everybody at once |
| Somebody with the unlocked device | Everything | Everything |

**Why the page has to come from GitHub Pages:** a web app is loaded from its server, so whoever runs that server can change it, also for one person only. That the source is public doesn't help, since nobody can see whether the server runs that source. With Pages, everybody gets the same files, built in public from the public repository.

## How it works

### One app, two modes

It is the same frontend and the same build. The page loads `assets/env.js` before it starts, which the Docker image fills with the server's address and which is missing on Pages today. The Pages workflow would write one that says `mode: 'local'`.

In local mode, the pages that need the server are hidden: stories, agents, MCP servers, the knowledge base and the login. About 40 files of the frontend call the server today, but the chat itself has a narrow place to cut: `AnswerFollower` only consumes a stream of events (`message_start`, `step_delta`, `token`, `done` and so on). A runtime in the browser that produces the same events can use the chat as it is.

**What must change underneath:** in the server app the browser's copy of the chats is a cache, and the login clears it when another user or a new guest signs in. In local mode it is the original, so nothing may clear it but the user. Ids and times come from the server's clock today; here a new message takes the device's time, but always one later than the newest message of its chat.

### Answers from the browser

- **Providers:** OpenAI, Anthropic, and any OpenAI-compatible address that allows requests from web pages. The user enters a key for each.
- **Models:** the list comes with the build, made from `catalog/models.json` (name, context window, price). Any other model id can be typed in.
- **History:** the newest messages that fit the model's context window. No summary and no tools at first. The rules exist in Python only (`backend/services/conversation_history.py`), so the browser's version should stay simple instead of following each of them.
- **A locked phone** can cut an answer off. The app stores what has arrived every few seconds and offers to go on from there. OpenAI's [background mode](https://developers.openai.com/api/docs/guides/background) could later close the gap for its models: the answer is written on their side and can be fetched afterwards, for which they store it for a while.

### The vault

The vault is what lies in the storage:

| File | Holds |
|---|---|
| `v1/chats/<chat>/<device>` | One chat with all its messages, as this device knows it |
| `v1/settings/<device>` | Settings, own prompts, the API keys |
| `v1/files/<file>` | An image or other attachment, written once (later) |

- **Writing:** after an answer or a change, the device packs the whole chat, encrypts it and writes its own file. That is cheap. In a copy of real use (83 chats, 3,389 messages, text and thinking) half of the chats are under 16 KB packed, the largest is 174 KB, and all together are 2.8 MB.
- **Reading:** one request lists all files with their fingerprints (ETag). The device loads only those that changed.
- **Merging:** messages are joined by their id. If two devices changed the same message, the later change wins, counted by a number that rises with every change and not by the clock. A deleted message or chat leaves a mark, so another device doesn't bring it back.
- **When:** when the app opens or comes back, after every change, and every minute while it is open. A closed app doesn't sync.
- **A file that can't be read** (another code, damaged) is skipped and reported. In the trial, one such file stopped the whole sync at first.

**Encryption:** AES-256-GCM with a new random number for each file, through the browser's own WebCrypto. The keys are derived from one random secret. The names of the chats in the storage are derived too, so they say nothing. Each file is bound to its name, so the storage can't pass one off as another.

### The code

The first device creates the secret and shows a code, as text and as a QR code. It holds everything a second device needs: the kind of storage, its address and access key, and the secret. It is never a password somebody thought up.

- **Losing it:** as long as one device still works, it can show the code again. With all devices and the code gone, the chats are gone. The app has to say that plainly when it creates the code and ask the user to keep it, for example in a password manager.
- **A link with the code** carries it after the `#`, which browsers don't send to GitHub.
- **A lost phone:** replace the access key at the storage, and the phone gets nothing new. What it had already loaded stays on it.

### Which storage

The vault asks four things of a storage: list the files, read one, write one, delete one. Each kind of storage is a small adapter with these four, and the rest of the app doesn't know which one it is. The user picks the kind when they set up the vault, and the code carries it to their other devices. One vault has one storage at first. Because the devices merge what they find, a second one as a backup would be possible later.

| Storage | For whom | What it takes |
|---|---|---|
| **S3** (Cloudflare R2, AWS, Backblaze, Hetzner, or an own server such as Garage) | People with a bucket, or who want nothing at home | The bucket needs a CORS rule once. Tried with [Garage](https://garagehq.deuxfleurs.fr/); no provider was tried. R2 has a [free tier](https://developers.cloudflare.com/r2/pricing/) of 10 GB and a million writes and listings a month; a device open day and night lists about 43,000 times |
| **This app's backend** | Whoever hosts the app already, also for family and friends | A few new endpoints (below). Nothing to set up for the users but the code |
| **A NAS** | What most people have at home | One of the others, running on it: the small server below or Garage in a container, or the WebDAV it brings along |
| **WebDAV** (many NAS, Nextcloud) | People who don't want to install anything | Works only if the server allows requests from web pages, which many don't without a proxy in front. Not tried |
| **Dropbox, Google Drive** | Family, who most likely have one of them | The app must be registered with each of them, and users sign in there. Not looked into |

A NAS's file share itself (SMB, NFS) can't be used, since a web page can't open one. MinIO isn't recommended any more: its community edition [has ended](https://www.docker.com/blog/minio-end-of-life-how-to-stay-patched-and-audit-ready-with-docker-els/).

**The backend as a storage** only keeps encrypted files, like a bucket. It never answers, never has the API key and can't read anything, so its owner doesn't have to be trusted, as long as the page comes from GitHub Pages.
- **Files in a folder,** not in Postgres. So the same code can also run alone, as one small container with one folder, which is the simplest way for a NAS: no database and no bucket to set up, and the folder is in the NAS's own backups.
- **Access** by a key in the code, not by the app's login: an admin creates a vault with a size limit and hands out its address and key, as with a bucket. Vaults have nothing to do with the app's users.
- **Requests from other pages:** these endpoints allow any page, but without cookies. The rest of the API stays closed to other pages as it is today.
- **Off by default** (a setting), so nobody who hosts the app offers storage without knowing.

**For anything at home:** it needs HTTPS with a certificate browsers trust, and an address that can be reached from outside, or it syncs only at home.

Somebody who offers storage to others gives each person a bucket or vault and a key of their own.

## Places in the code

As of `06d3fba`:

| Place | What it means for local mode |
|---|---|
| `src/app/environments/environment.ts` | Reads the server's address from `assets/env.js` (missing on Pages, 404), else the last one used, else `https://localhost:8443`. The mode would be read here |
| `.github/workflows/deploy-gh-pages.yml` | Builds every push to `develop` with the repository's name as base path and pushes it to the branch `gh-pages`, with the secret `DEPLOY_GH_PAGES`. Would write `env.js` and `404.html`. An organization of its own needs a token of its own |
| `src/app/services/answer-follower.ts`, `streaming.service.ts` | The place to cut: the follower takes `StreamEvent`s, whoever makes them. Following an answer again and Stop on the server have no counterpart; Stop ends the request |
| `src/app/services/api.service.ts` | What the chat calls besides answers: storing, editing, deleting and inserting messages, titles, settings, the catalog. Needs a counterpart that works on IndexedDB |
| `src/app/auth/auth.service.ts` | `initializeAuthFlow()` makes a guest at the start, and `autoGuestLogin()`, `claimLocalData()` and the logout clear all chats in the browser. None of it may run in local mode |
| `src/app/repositories/conversation.repository.ts` | The sync with the server, which deletes what the server no longer has. The vault replaces it. `cleanupExpiredConversations()` deletes chats after 30 days; nothing calls it today, and nothing should |
| `src/app/data/objects/message.ts` | Stored messages have positive ids from the server's clock and are sorted by them, `Message.localId()` gives negative ones for messages that weren't sent. Local mode makes positive ones itself |
| `src/app/chat-search/search-terms.ts` | The search in the browser, there already for guests |
| `src/index.html` | The content policy as a meta tag, since Pages can't send headers. `connect-src https:` already allows every provider and storage, but only with HTTPS: it refuses a storage at `http://localhost`, so trials use a page without the policy |
| `backend/main.py` | One CORS rule for the whole API, with cookies, for the addresses in `CORS_ORIGINS`. The backend as a storage needs a rule of its own, for any page and without cookies |

## What works in local mode

| From the start | Can come later | Not in local mode, also with the backend as storage |
|---|---|---|
| Chat with streaming and thinking, Stop | Images, voice input, read aloud | Answers that go on without the app |
| Choice of model, own system prompt | Versions of messages, side chats | Memory review and nightly consolidation |
| Edit, delete, regenerate, rename | Own agents (name, prompt, model) | Stories |
| Search (the browser's own, as for guests) | Web search by the provider itself | `web_fetch`, most MCP servers |
| Export and import of conversation files | A memory note, summaries of long chats | |

Export and import use the [conversation file](conversation_file.md), so chats can move between the server app and local mode. The server writes those files today, so the browser needs its own code for it.

## What can go wrong

- **The API key lies in the browser.** Code that gets into the page, such as a bad npm package, could send it away. The content policy allows only the app's own scripts, but it has to allow connections to any HTTPS address, since users choose their storage and provider. The app should advise a key of its own with a spending limit.
- **Pages of one account share their storage.** All project pages under `knaeckebrothero.github.io` count as the same site to a browser, so the account's other pages could read this app's chats and keys. See decision 1.
- **iPhones:** the installed app has its own storage, separate from Safari's. A scanned link opens Safari, so the installed app needs a field to paste the code or a scanner of its own. Safari also deletes the data of sites that aren't used for seven days of browsing. [WebKit says](https://webkit.org/blog/10218/full-third-party-cookie-blocking-and-more/) this isn't meant to happen to installed apps. To be checked on a real iPhone.
- **A storage at home:** Chrome may ask for permission before a public page reaches an address in the home network. Not tried.
- **Deleted by mistake:** whoever has the code can delete everything. Versioning of the bucket helps where the provider has it; Garage doesn't, and the backend could keep deleted files for some days.
- **Two histories to maintain:** the rules for what the model gets exist twice, in Python and in TypeScript. That is the lasting cost of local mode and the reason to keep its version small.
- **Setting it up** takes an API account and maybe a bucket. That is a lot for family. Somebody could hand out both, a provider key with a limit and a bucket, but should check first whether the provider shows the contents of requests to the account's owner.

## Steps

1. **Chat without a server.** Local mode, API keys, answers from the browser, export and import. Useful by itself.
   *Go on if* the owner likes using it on a phone although answers can break off and there is no memory. This is the real question of the experiment.
2. **The vault.** The code, encryption, merging, and the first storage: S3, since it was tried and needs no server code. A part of its own that knows nothing of the server app.
   *Done when* a phone and a computer keep the same chats through edits, deletions, being offline and writing at once, and a new device gets everything from the code.
3. **More storages.** The backend next, together with the small server for a NAS, then WebDAV. Every adapter has to pass the same checks as S3 (the trial script is their start).
4. **More features,** chosen by what is missed: probably images first.

Before the link goes to others: decisions 1 and 2, a `404.html` (a direct link such as `/settings` gives GitHub's error page today), and a short guide for the API key and the bucket.

## Decisions for the owner

| # | Decision | Options | Recommendation | Why |
|---|---|---|---|---|
| 1 | The address | a) stay at `knaeckebrothero.github.io`; b) a GitHub organization only for this app | b, before others use it | Keeps the other pages away from the chats. Moving later means every user has to enter the code again, and without a storage to export and import |
| 2 | What Pages deploys | a) every push to `develop`, as today; b) releases from `main` | b | Strangers shouldn't get unfinished work, least of all where the browser has the only copy |
| 3 | API keys in the vault | a) yes; b) only on each device | a, with a switch | Setting up a second device is then only the code |
| 4 | Regenerate and edit in step 1 | a) replace the old text, after asking; b) versions from the start | a | Versions with branches are a lot of logic that lives on the server. The conversation file already has a format for them |
| 5 | The order of the storages | a) S3, backend, WebDAV; b) the backend first | a | S3 shows whether the vault holds up before any server code is written. b if you want to offer it to your family soon |
| 6 | The name in the app | "Local mode", "Private", something else | open | "Private" promises more than it keeps, since the AI provider still reads along |

## Alternatives that lost

- **A private kind of chat in the server app:** the app would still come from the server, so its owner could still change it.
- **A sync server as the only way:** then everybody would need somebody who hosts one. As one storage among several it is part of the plan.
- **One shared file per chat:** devices could overwrite each other unless the storage refuses a write to a file that has changed. Garage ignored such a condition in the trial and answered 200, so messages would be lost without a word.
- **One file per message:** thousands of files to list instead of some hundred, and the storage would see every single message.
- **Existing libraries:** [Evolu](https://github.com/evoluhq/evolu) (encrypted sync for local apps) brings its own database and relay, and [Etebase](https://docs.etebase.com/overview) needs its own server. Judged only by their descriptions.
- **Passkeys instead of a code:** their support for encryption is [uneven](https://www.corbado.com/blog/passkeys-prf-webauthn) between browsers and password managers, and a passkey belongs to one address. Could be added as a convenience.
- **AI in protected hardware,** as [Confer](https://www.scworld.com/brief/signal-founder-launches-confer-an-encrypted-ai-chat-alternative) does: hides the chats from the AI host too, but needs special servers.

## What was tried (2026-12-31)

- **Requests from a web page to the providers:** the browser's preflight request is accepted by OpenAI (both APIs), Anthropic, Cortecs, OpenRouter, Mistral and ElevenLabs. The real answers of the first three allow it too (sent with an invalid key, so no answer of a model was tried). Anthropic wants the header `anthropic-dangerous-direct-browser-access`.
- **The vault:** the trial script against Garage 2.6.0, in Node and in Chrome 159, 8 of 8 checks. A second device gets the chat, two that write at once end up the same without losing a message, an edit and a deletion arrive, a new device gets everything from the secret, the stored files show no text, another secret opens nothing, and a file moved to another name is refused. A chat of 268 messages was packed, encrypted and sent to a server on the same computer in 25 ms.
- **Without a CORS rule** on the bucket, the browser refuses, as expected.
- **Not tried:** Safari and iPhones, a storage provider, a storage at home from the public page, and a real answer streamed into the browser.
