# Files of a conversation

Every file in the chat is handled the same way, whether the user uploaded it or a tool created it (an image an MCP server generated, for example). It is stored once, belongs to one conversation, and the agent of that conversation lists and reads it with two tools, `list_files` and `read_file`, and shows it to the user by placing it in the text of its answer.

- **Stored:** in `FILES_DIR` as `<file ID><extension>`, with a row in `uploaded_files`. A file ID is `file_<milliseconds>_<hex>`. An upload has at most 10 MB (`MAX_FILE_SIZE`), a file a tool brings in at most 32 MB (`MAX_TOOL_FILE_SIZE`): the original of a generated image is often a PNG of 15 MB and more, and it is the one worth keeping.
- **Owner:** the user who uploaded it, or the user a tool created it for. Only the owner gets it from the files API.
- **Conversation:** the one it was attached or created in. Only that conversation's agent sees it. A file belongs to one conversation.
- **Kept by a note:** an agent with the knowledge base can keep a file of the conversation with a note, under a name of its own (`docs/knowledge_base.md`, "Files"). The same stored file is then also a file of the knowledge base: the agent reads and shows it in any conversation, and it stays when its conversation is deleted.

`backend/services/file_store.py` is the store; `backend/services/tools/file_tools.py` has the tools; `backend/services/mcp/media.py` gets the media out of MCP tool results; `backend/services/web_fetch.py` and `backend/services/tools/web_fetch_tools.py` fetch files (and pages) from web addresses.

## How a file gets its conversation

- **Uploads:** `POST /api/files/upload` stores the file with its name, type, size (and pixels, for images) for the uploader, in no conversation yet. When the message that attaches it is stored (`db.create_message()`, also a conversation import), the file gets that conversation and message (`_link_message_files()` in `backend/database/db.py`). Only files of the conversation's owner are linked, and only ones that are in no conversation yet: the first conversation keeps the file.
- **Files of tools:** `file_store.save_tool_file()` stores them straight into the conversation of the answer, with the answer's message id, the tool's title (`origin`) and the call's arguments (`details`, cut at 2000 characters), so a later answer can tell how an image was made. They are named `<server slug>-<n>.<ext>` (`civitai-1.png`), unique in the conversation. A file fetched from a web address keeps its name there (`fox.jpg`, then `fox-2.jpg`), with `Web: <host>` as its origin and its address as the details.
- **Deleted messages:** when a message is deleted (alone, or with a version it follows), its files leave the conversation: the agent no longer sees them. The files themselves stay, and their owner can still open them.
- **Versions of a message** (`docs/answer_versions.md`): all versions of a message keep its id, so their files are linked to the same message. Deleting one version leaves its files in the conversation; deleting the message takes them all out.
- **Messages that aren't shown,** as they follow another version: their files are in no list of the conversation, and the agent doesn't see them, until their version is shown again. Their names stay taken, so two files of a conversation never share one.

Databases from before files had a conversation are migrated by the run that adds `uploaded_files.conversation_id` (the backend's start, or `app_init --prod`): `backfill_file_conversations()` gives every file the conversation of the oldest message that attaches it.

## The agent's tools

The tool group `files` (`TOOL_GROUPS` in `backend/llm/tools.py`). The tools are built per answer for the user, the conversation and the model; none of these is an argument the model can pass. Files of other conversations and other users are "not found", like missing ones.

| Tool | What it does |
|---|---|
| `list_files()` | The conversation's files, oldest first: name, type, pixels, size, where each comes from ("uploaded by the user", "created by Civitai: Run step") and when |
| `read_file(file, query?, pages?, region?)` | A file's content: text, a PDF's extracted text and page descriptions (`pages` for some of them), an audio transcript. **Images:** a model that takes images (`supports_vision`) gets the image itself, scaled to at most 1568 pixels; a text-only model gets a description from the vision helper (`VISION_MODEL`), or its answer to `query`. `region` looks closer at a part of an image (below). For a file a tool made, the result ends with the arguments it was made with |

A file is named by its name (case doesn't matter) or by its file ID; when several files have the same name, `list_files` shows their IDs and the name alone is refused.

For an agent that also has the knowledge base, `read_file` reads the files its notes keep as well, by their names there (`red-fox.png`), in any conversation: a name the conversation has no file for is looked up among them (of the agent's knowledge base only, and without the hidden ones on a device in family mode). `list_files` stays the conversation's list; the kept files are found through the notes (`kb_search`, `kb_list`, `kb_read`).

### Looking closer: `region`

A model never gets an image at its full size: every image is scaled to at most 1568 pixels on its longer edge (`MODEL_IMAGE_EDGE`), which is all most models take and keeps an image at about 1,600 tokens. Of a generated image of 2690 by 4000 pixels the model sees 1055 by 1568, which is enough to say what it shows and not enough to judge a face, a hand or small text.

`read_file(file, region={"left": 50, "top": 0, "right": 100, "bottom": 50})` gives a part of the image instead: its edges in percent of the image's width and height, from the top left corner (here the top right quarter). The part is cut from the image at its own resolution and then scaled like a whole image, so a part of up to 1568 pixels is the image's own pixels, and the smaller the part, the closer the look. The result says which pixels it is and at what scale.

- **Told when it matters:** the result of `read_file` and `web_fetch` for an image larger than the model gets says so ("You see it scaled down to 1055×1568 px"), and `read_file` names `region`. The prompt of the file tools has an example.
- **A text-only model** gets the vision helper's description of the part, or its answer to `query` about it, kept per part and query.
- **What a model sends:** shares of the image (0 to 1) are taken as such, edges past the image are the image's, and a part under 1 % of the width or height is refused. Models that send an object as its JSON text are understood (`_as_object()` in `backend/llm/tools.py`).
- **Turned images:** the part is the one of the image as it is shown, whatever EXIF orientation it is stored with (`_stored_region()` in `file_store.py`).
- **Cost:** `image_part_for_model()` decodes the image at full size, within the limit of 25 megapixels (below). A camera's JPEG over that is decoded at the half, quarter or eighth of its size that fits, so its parts come closer but not to full size; any other image over it has no parts.

### Showing a file: placed in the answer's text

No tool shows a file. The agent writes a Markdown image whose address is the file's name or file ID, where it talks about the file: `![A red fox in the snow](fox-1.png)`. The chat shows the file at that place (below, "In the chat"): an image as the picture, any other file as a card. The prompt of the file tools (`FILE_ACCESS_PROMPT`) says so, and the note under an MCP result that saved files gives the exact line to write.

- **Why not a tool:** the text can say "the second draft" right next to the image, it costs no extra model call, and there is one way to show a file instead of two. The `show_file` tool (until November 2026) put files into one block above the text. Its results in stored answers still show that way (`shownFiles`).
- **Only stored files:** the address is resolved against the conversation's files, never loaded as an address. An image at a web address becomes a link: the page may only load images from the app's own address (Content-Security-Policy), and an address a model writes can carry data out of the conversation (a planted instruction makes the model put it into the address).
- **Tested on 2026-11-13**, one run each, all right on the first try: DeepSeek V4.1 Flash, Kimi K3 and Claude Haiku 5.5 placed two images they had just generated (a demo MCP server), DeepSeek V4.1 Flash and Mistral Large 4 placed two uploaded images they were asked to show again.

What the model sees without calling a tool: every user message with its attachments as it was sent (images only for models that take them, the text of documents; audio as its transcript in the latest message, since a voice message's text already is its transcript), and earlier answers with their tool calls and results (`docs/model_catalog_api.md`, "Tool calls of earlier answers"), the images of those results included (below, "Images in the history"). So the model sees that a tool saved `civitai-1.png`, that it read it, and the image itself; `list_files` finds it in any later turn. A text-only model gets placeholders (`[Attachment: report.pdf (fileId: …)]`) and calls `read_file`.

### Images in tool results (`ToolText.images`)

A tool returns an image to the model as `ToolText(text, images=[image_url part])`. The agent loop turns that into a tool message with a content list (`tool_message_content()`), and the adapters put the image where their API takes it:

- **Anthropic:** inside the `tool_result` block.
- **OpenAI-compatible:** a tool message only takes text, so the images of a model call's tool results follow them in one user message (`prepare_messages()` in `backend/llm/openai_chat.py`), marked as not from the user.

The image stays in the result in later turns too (below). A result's image part carries the file it shows (`IMAGE_FILE_KEY` in `backend/llm/images.py`: its id, name, the size the model gets, and for a part of an image its `region`), which only the runtime reads; no adapter sends it. Tool records from before 2026-12-20 have a note in the images' place (`images_note()` in `backend/llm/tool_record.py`), and so does an image that names no file.

### Images in the history

Every image goes to the model with every later request, where it was sent: the user's uploads with their message, the images of tool results (`read_file`, `web_fetch`, a part of an image) with their result, the pages of a PDF with MODEL_RECEIVE_IMAGES_PDF. Until 2026-12-20 an image went to the model only in the turn it came in, so a model could not compare the image it made with the one before, or keep a character consistent over several turns.

- **Kept as references:** a tool record keeps an image as `{"type": "image_file", "_file": {...}}`, without its data, and the history builds the uploads the same way (`backend/services/conversation_history.py`). Entries count an image by the size the model gets, about width × height / 750 tokens (`images.image_tokens()`), so the history's budget, the summary at 80 % and the input token indicator count images too. `resolve_images()` loads only the images a request keeps, after the cut to the window and the limit below.
- **The same bytes each time:** the scaled copy is made once and kept next to the file (`<file ID>_model.jpg` or `.png`, `file_store.image_for_model()`), and so is a part of an image (`<file ID>_part_<region>.jpg`, `image_part_data()`): the provider's cache needs the request to start with the same bytes, and scaling or cutting again would cost the decoding each turn.
- **Uploads are scaled:** an upload goes to the model at most 1568 pixels on its longer edge, like the images of tools (`scale_uploads`, on for every model by default). A phone's photo of 4000 × 3000 pixels costs Kimi K3 15,457 tokens as it is and about 2,100 scaled (measured 2026-12-17), and it goes with every request now. Switched off on the Agents page ("Scale uploaded images to 1568 px"), a model gets an upload as it is (up to 7 MB, so that its base64 stays under Claude's 10 MB; a larger one goes scaled), for detail a model's own scaling keeps (Claude scales to its own limit, DeepSeek caps an image at about 1,000 tokens).
- **Only the owner's files:** an image of a tool record whose file the conversation's owner doesn't have becomes a note, like an attachment of another user's file; one whose file was deleted becomes "no longer available".
- **A text-only model** gets a note in a result's image's place ("an image, which this model doesn't see"), and calls `read_file`, which gets it the vision helper's description.
- **The summary** names an image by its file's name (`[Image: fox-1.png]`), so after the oldest messages were folded in, the model can still read the image again.
- **Every image is named before it:** the adapters send a named image after a caption, `[Image: photo.jpg, 4000×3000 px, you see it at 1568×1176]` (`images.image_caption()`, `sendable_parts()`): an upload, the image of a tool result, a part of an image (`a part of fox.png`), a PDF's page (`page 3 of plan.pdf`). Anthropic's vision guide recommends a label before each image, and multi-image benchmarks show models mixing images up. Without it a model didn't learn an upload's file name at all, so it could neither place the upload nor look closer at it, and on Chat Completions the images of several tool results, which follow them in one user message, were tied to their results only by their order. The caption is the same for the same image every time (the cache), and counts 20 tokens.

### What the model is told about images

The files section of the system prompt (`file_access_prompt()` in `backend/llm/prompts.py`, for agents with the file tools) has its image lines by the model (`build_system_prompt(..., vision=)`):

- **A model that sees images** (`VISION_ATTACHMENTS`, `VISION_IMAGES`): attachments stay in their message, every image comes after a caption that names it, and it refers to images by that name, also when it compares two. Images reach it scaled down: before it states what it can't see clearly (small text, a count, hands, a face, whether it matches an earlier image), it looks closer with `region`; if it still can't make it out, it says so instead of guessing; what an image shows wins over what was asked for or expected; and `read_file` shows an image that a note says is left out. Research on visual tool use found that models rarely zoom on their own (DeepEyes) and that pushing them for detail makes them invent it, so the prompt says when to look closer and that "I can't make it out" is an answer.
- **A text-only model** (`TEXT_ATTACHMENTS`, `TEXT_IMAGES`): images come as placeholders, `read_file` gives a vision model's description, `query` asks it what matters, `region` has a part looked at closer, and it says what a description says, not more.
- **The skill `image-generation`** checks faces, hands and text of every generated image with `region`, and compares a new image of a character with its reference by name, not from memory. A skill is seeded only when it is missing: an existing installation imports the new `SKILL.md` on the Agents page.
- **Tested on 2026-12-20** through the dev app: asked what a small label in the corner of an uploaded 4000 × 3000 photo said, Kimi K3 and DeepSeek V4.1 Flash each called `read_file` on the upload by its name with a region around the corner and read the 7-character code right, and placed the photo by its name when asked. Given three images of one step (read in parallel), Kimi K3, DeepSeek and GLM-5.4 named each file's letter and colour right, also in the next turn without a tool. Later turns read 98 % of their input from the cache.

### Looking closer: what helps

Measured on 2026-12-20 with four 6-character codes in 6 and 7 pixel text on a 1568-pixel image, four images each (characters read right out of 96 per size): the whole image, the region at the image's own pixels, and the region enlarged to 1024 and to 1568 pixels.

| | Whole | Region | Region at 1024 px | Region at 1568 px |
|---|---|---|---|---|
| Kimi K3, 6 px / 7 px | 23 / 62 | 46 / 81 | 38 / 88 | 13 / 68 |
| DeepSeek V4.1 Flash, 6 px / 7 px | 16 / 42 | 62 / 73 | 36 / 84 | 41 / 67 |

A region helps a lot, even of an image that isn't scaled down (DeepSeek shrinks every image to about 1,000 tokens itself). Enlarging it doesn't: a bit better at 7 pixels, worse at 6, much worse at 1568, for about ten times the tokens (1,300 instead of 140 on Kimi). So `region` gives the part at the image's own pixels, scaled down only past 1568. A 2026 study ("Why Looking Again Works") attributes the gain of looking again mostly to enlargement, for the models it audited; these two models read better without it.

### Images per request

Some providers refuse a request with more than a number of images (tested on 2026-12-17 and 2026-12-20 through Cortecs with small PNGs): Arkane at most 20 (Kimi K3, Kimi K3.1 Pro, DeepSeek V4.1 Flash), Mistral at most 8 for GLM-5.4 and 100 for Mistral Large 4, OVH at most 10, vLLM's default 999; Claude's API takes 100 for models with a 200k window and 600 for the others. Nebius, Tensorix, Entrim, Inceptron and Berget took hundreds. A model's **images per request** (`llm_models.max_images`, on the Agents page; none: no limit) says how many it gets:

- **The oldest are left out** (`images.limit_images()`), each replaced by a note that names the file: `[civitai-12.png is left out here: this model gets at most 20 images per request. read_file shows it again.]` (the last sentence only for an agent with `read_file`).
- **In chunks of half the limit:** with a limit of 20, 21 to 30 images keep the newest 11 to 20. The notes of images left out count as images, so the same history always gives the same request, in the history and in every model call of the agent loop, and what a request starts with (the provider's cache) changes only when another chunk goes.
- **In the agent loop too:** each model call of an answer gets the history with at most the limit, while the answer's own history and its tool record keep every image. An answer that fetched 22 comic pages (which broke on Arkane on 2026-12-17) now gets the newest of them.
- **A provider that says so:** a request refused with the limit in its error ("At most 20 images are supported per request", "At most 10 image(s) may be provided in one prompt", "Total number of images exceeds the maximum allowed of 8") is made once more with that limit (`images.refused_image_limit()`), which the server keeps for the model until it restarts, and logs with the advice to set it on the Agents page. Only before anything of the answer came back, and only for a refusal that names fewer images than the request had.
- **Cortecs tries the next host:** a request with several allowed hosts that one host refuses for its images goes to the next (tested 2026-12-20: OVH, Arkane, Entrim with 25 images was answered by Entrim). So a model only needs a limit when every allowed host has one.
- **Seeding** fills in a model's images per request from the catalog file while it has none, like the cached price (`_fill_new_columns()` in `backend/catalog/catalog_file.py`).

## Files from MCP servers

`backend/services/mcp/tools.py` keeps the binary content of a tool's result as files of the conversation (at most 20 per result) and tells the model their names in place of the content: `[Image saved as file "civitai-1.png" (1024×1024 px, 143 KB)]`. `backend/services/mcp/media.py` gets the bytes:

- **In the result itself:** image and audio blocks, and embedded resources, as base64.
- **Linked** (`resource_link`): images, audio and PDFs are read from the server (`resources/read`). Text and video are not fetched; they stay links.
- **Linked, but not deliverable:** when the read fails, or what comes back is no base64, the web address in the result that ends in the resource's file name is downloaded instead (of several, the largest). Civitai needs this: its `resources/read` returns an image's bytes as text, which destroys them, and names the image's signed address in the result's text (seen 2026-11-12). Downloads follow only https, only to public addresses (unless `MCP_ALLOW_PRIVATE_URLS`), send none of the server's headers, take only images, audio and PDFs, and stop at 32 MB.

What can't be kept never fails the tool call (the tool ran, and may have cost something): the model is told `not kept` and why.

An agent with the `files` tool group is told that the user sees only a small preview and how to place a file in its answer. An agent without it isn't told, so everything its tools create is shown.

## Web addresses (`web_fetch`)

An image that exists only as a web address is nothing a model can look at, and nothing the chat can show (below, "Only stored files"). A tool's result often names images that way (Civitai's image search, a web search), and so does a user who pastes a link. The tool group `web_fetch` gives the agent one tool for that:

| Tool | What it does |
|---|---|
| `web_fetch(url, start?)` | Opens a web address. **A page** comes back as text. **An image, a PDF or an audio file** is saved to the conversation's files, like any file a tool creates. Other text (JSON, plain text, SVG) comes back as it is |

- **A fetched image** goes to a model that takes images (scaled as for `read_file`); a text-only model gets the vision helper's description. The chat shows it as a small preview with the answer, and the agent places it in its text by its name to show it. `list_files` and `read_file` find it again in any later turn. A PDF comes back with its extracted text, an audio file is only saved. A file the conversation already has from the web is not saved a second time: an agent that opens an address again, to look once more, gets the same file.
- **A page** is its title, description and preview image (`og:image`), then its text in the manner of Markdown: headings, lists, links, and every image with its address, so the agent can fetch the ones worth looking at. Of a page with a `<main>` part only that is read (else its `<article>`s, else all of it); menus, footers and scripts are left out, and links to the same site are written as paths. Scripts don't run: a page that builds itself in the browser has little text, and the result says so. A text longer than 40,000 characters is cut, and `start` reads on from where it was cut.
- **The type is the content's.** A server's word for what it sends is often wrong (a `.jpeg` address that returns WebP, a sign-in page in place of an image), so an image is one that Pillow can read (JPEG, PNG, WebP, GIF, AVIF, also animated ones), and it is stored under its real type: Civitai's `optimized=true` addresses end in `.jpeg` and return WebP.

The group is **opt-in** and only for signed-in users, never for guests: the server opens whatever address is named, and for an anonymous visitor it won't. An agent gets it when it is picked on the Agents page ("Web addresses").

What the server does with an address a model names (`backend/services/web_fetch.py`):

- **Only public addresses**, http or https. The host's name is resolved once, all of its addresses must be public (no loopback, private, link-local or other reserved range), and the connection goes to an address that was checked, under the host's name (`Host` header, and the certificate is checked against it). A name that resolves to something else a moment later therefore leads nowhere else. Each redirect is checked the same way, at most 5 of them. No setting allows private addresses.
- **Nothing goes along:** no cookies, no credentials (an address with a user name is refused), no proxy settings of the server, a fixed `User-Agent`. Sites that turn away automated requests answer 403, which the model is told.
- **Limits:** 10 seconds to connect, 20 between two pieces of the answer, 60 in all. A file may be as large as the store takes from a tool (32 MB); of a page or text the first 2 MB are read. Video and types it can't read are refused before their content is loaded.
- **Not in the log:** the HTTP library's request lines are switched off for these requests (an address can carry a signature or a search); the tool logs the host, the type and the size.

**What it can be used for against the user.** An agent that opens any address can also send something out with one: text planted in a page, a file or a tool's result can tell the model to fetch an address that carries what it knows (the memory, the conversation). The chat never loads an image address a model writes for this reason; this tool is the same door on the server's side, which is why an agent has to be picked for it. Nothing checks yet that an address came from the conversation rather than from the model.

## In the chat

The tool result steps of an answer carry the files in their metadata:

- `files`: the files a tool created (`[{fileId, name, mimeType, size, width, height}]`, `file_store.file_ref()`).
- `shownFiles`: all files of an agent without the file tools (and what `show_file` showed in older answers).

**Files placed in the text.** `answerParts()` (`src/app/chat-ui/chat-ui-message/answer-parts.ts`) splits a message's text at every Markdown image (and Obsidian's `![[fox-1.png]]`) that names a file, outside of code. The message is then drawn as parts: Markdown, a row of files, Markdown. While an answer is written only its last part is drawn again, and a reference that isn't complete yet is held back.

- **Which file:** `findFile()` looks in the answer's own steps first (what its tools just created, and the kept files its knowledge base tools named: `metadata.kbFiles`), then in the conversation's files (`ConversationFilesService`, `GET /api/files?conversationId=`, loaded when an answer first needs it and once more for a name it doesn't have). Of several files with one name it takes the newest the answer could know. Names match whatever their case, with spaces and brackets, and as `sandbox:/mnt/data/fox-1.png`. A name the conversation has no file for may be a file a note keeps: with that second look the service also loads the kept files the conversation's answers can place (`GET /api/kb/files?conversationId=`), which are looked through last.
- **Next to each other:** references with nothing between them (one per line, or a list of them) are one row. A file in a list ends the list item before it; in a table it is a link that opens the file, since a table row can't be split.
- **Not found:** "(File not found: name)" in the text. An image at a web address is a link. `![[Some note]]` that names no file stays a link to the note.

`AnswerFilesComponent` (between the steps and the answer's text) shows what the answer doesn't place: the `shownFiles` large and, under them, the other created files as a row of small previews. So nothing a tool made stays hidden in a collapsed step, and it appears as soon as the tool's result arrives. The step itself shows its files in place of the metadata. Since this comes from the steps, it is stored with the message.

`FileTileComponent` is one file: an image as its preview, anything else as a card with its name (a PDF with its first page); a click opens the existing preview dialog (zoom, download).

**From one image to the next.** An image opened from a message with several images steps to the others in the preview, without closing it in between: buttons at the screen's left and right edges, the arrow keys, or a swipe across an image that isn't zoomed in; the header says "2 of 3". The images are the message's own, in the order they stand on the page (`gallery` in `ChatUiMessageComponent`): what stands above an answer's text, then what the text places; for your own message, the images it attaches. Each message steps through its own images only. At the first and the last one the button that leads no further is dimmed. Previews come from `GET /api/files/{id}/thumbnail` and are loaded with the session (`FilePreviewsService`), since the page may only show images from its own address or ones it loaded itself. Uploaded images in messages that came from the server use the same previews.

**Files of this chat.** A dialog lists every file of a conversation, to open and to download: what the user attached and what the agent's tools created, newest first (`ConversationFilesDialogComponent` in `src/app/components/conversation-files/`, loaded from `GET /api/files?conversationId=` each time it opens). It opens from **Files** in a conversation's menu in the sidebar, and from **Files of this chat** in the composer's attach menu once the server has the conversation.

- **Images** are a gallery of tiles in rows of one height (128 px, 96 px on phones), each as wide as its shape makes it. A tile's preview is loaded when it comes into view (`lazy`). A click opens the preview dialog, which steps through the listed images: buttons at the screen's edges, the arrow keys, or a swipe across an image that isn't zoomed in.
- **Any other file** is a row with its size, where it comes from ("Uploaded", "Created by Civitai: Run step") and when. A click opens it in the preview dialog (a document as its extracted text, audio in a player).
- **Download:** a button in each row, a button over each image for devices with a pointer (on a touch screen a tap opens the image, with Download there), and in the preview dialog. A document's preview shows only its text, so its download fetches the file.
- **Filter:** in a conversation with files of both kinds, "All", "Uploaded" and "Created by the agent".
- **Not in it:** files of deleted messages (they left the conversation), and files attached in the composer but not sent yet.

**All files.** The same dialog lists the files of all the user's conversations, from **All files** in the settings (`GET /api/files/all`). They are grouped by conversation: the conversation with the newest file first, each under its name, its images as a gallery and its other files as rows under them. A click on a conversation's name closes the dialog and the settings and opens that conversation. The preview steps through the images of all listed conversations. The files arrive 100 at a time, with "Show more" for the next ones; the filter asks the server, since not all files are in the browser. Files in no conversation (of deleted messages and deleted conversations) are not listed; one that a note keeps is on the Knowledge base page.

**Never cropped.** Every image is shown whole, everywhere:

- **A file tile** is as high as its place says (320 px alone, 200 px in a row, 72 px as a small preview; less on phones) and as wide as the image's shape makes it. In a column narrower than that it is as wide as the column and lower. Its space is reserved from the stored width and height, so nothing jumps when the image loads.
- **A message's only image** is shown large, as in a messenger: scaled down to fit 320 by 420 px (300 by 380 px on phones, and at most 68 % of the screen's width). With a caption (up to 200 characters) the bubble is as wide as the image, and the text wraps under it (`message-body--photo`). A longer text would be a narrow column there, so the image then stands on its own above the bubble of its text, which is as wide as any message (`message-body--photo-wide`, as in Open WebUI and ChatGPT). On phones the whole message is the bubble, with its time and actions: the message is a grid there, and the bubble a layer behind the rows after the image. Your own long texts are folded after ten lines with **Read more** (`CLAUDE.md`, Message System).
- **Several attachments of a message** are tiles: each image is scaled down to fit a square of 160 px (120 px on phones), and the tile is as large as the image then is.
- **In the composer** a preview is as high as the row (80 px, 70 px on phones) and as wide as its shape makes it.
- **Very long and very wide images** would become slivers, so a tile stays within 1:3 and 3:1 (an attachment at least 64 px wide and high), and a blurred copy of the image fills what the image leaves of it.

**Attaching.** Files are picked, dropped anywhere on the window (the composer says so while they are dragged), or pasted into the message (a screenshot; text copied from an office program stays text). They are uploaded right away. A message sent while one is still uploading waits and goes out with it, and files alone are a message. A file over 10 MB is not attached, and the chat says so.

## HTTP API

All under `/api/files`, for the file's owner only (404 otherwise):

- `POST /upload`: store files (multipart `files`); returns `[{fileId, transcript?}]`. PDFs get their text and pages extracted, audio is transcribed.
- `GET /{id}`: the file.
- `GET ?conversationId=…`: the files of a conversation, oldest first, as `[{fileId, name, mimeType, size, width, height, source, origin, createdAt}]` (`file_store.file_entry()`): `source` is `upload` or `tool`, `origin` the tool's title (files of tools only), `createdAt` UTC. None for a conversation of somebody else.
- `GET /all?offset=0&limit=100&source=upload|tool`: the files of all the user's conversations (at most 200 at once), as `{files, counts, size}`. `files` are entries as above with `conversationId` and `conversationName`, the conversations by their newest file, each conversation's files together, newest first. `counts` is `{upload, tool}` for all of them whatever `source` asks for, `size` the bytes they take. Files in no conversation are not among them.
- `GET /{id}/thumbnail?size=small|large`: a preview of an image, or of a PDF's first page (rendered at the upload), as WebP, at most 256 or 1024 pixels on its longer edge. Made on the first request and kept next to the file (`<file ID>_thumb_<size>.webp`); cached by the browser for good, since a file never changes. 404 for any other file.
- `GET /{id}/text`: a document's extracted text, or an audio file's transcript.
- `DELETE /{id}`: the file with everything derived from it.

## Limits

A file comes from anybody (a guest, an MCP server), so nothing that reads one may cost more than a fixed amount, whatever the file claims to be.

- **PDFs** are read in a process of their own, never in the server (`document_handler.process_pdf_safely()`, `backend/services/pdf_worker.py`): at most 60 seconds, at most 512 MB allocated by the worker and by the `pdftoppm` it starts, at most 2 at once. Up to 4 more wait their turn; beyond that a PDF is not processed. Of a PDF, the first 20 pages are rendered, each scaled to 1754 pixels on its longer edge (an A4 page at 150 dpi) whatever its size on paper, and at most 500,000 characters of text are kept. The page images of one PDF may take 32 MB together; the pages past that are not kept (pages of text take a few hundred KB each). A PDF that takes too long, or whose text needs more memory than that, is still stored, but without text and pages; one that only `pdftoppm` fails on keeps its text. The worker gets none of the server's settings (no keys, no passwords), only where programs are and the language. It is limited, not locked in: it runs as the server's user. The call blocks, so it runs in a thread (`asyncio.to_thread`). In the backend image `tini` is the first process, so the `pdftoppm` of a worker that was killed doesn't stay behind as a dead process.
- **Images** are decoded only up to 25 megapixels (`file_store.MAX_IMAGE_PIXELS`), two at a time. A larger one is stored and served, but has no preview and is not shown to a model. The vision helper gets an image scaled like a model of the chat does, not the file as it is. A camera's JPEG is the exception: it is decoded at a fraction of its size, so photos of any size get both. Reading an image's size (`image_size()`) never decodes it.
- **Audio:** the local Whisper model is loaded into the server and transcribes on its CPU for as long as the audio takes, one file at a time in a thread of its own. `WHISPER_LOCAL_FALLBACK=false` keeps a failed API transcription from starting it; a public deployment should set that.

## Data

`uploaded_files`: `file_id`, `user_id`, `created_at`, `conversation_id` (null: in no conversation), `message_id` (the message it came with: the user's, or the answer a tool made it in), `name`, `mime_type`, `size_bytes`, `width`, `height`, `source` (`upload` or `tool`), `origin` and `details` (files of tools).

## Tests

- `python -m backend.llm.tests.run_all`: `test_images.py` covers the images of a request (the captions in every adapter, the limit, its chunks and notes, the same request for the same history, the limits providers name, tool records with references, the agent loop's calls with the model's images and its try again with a named limit) and `test_history.py` the images in the history (earlier uploads and tool results again, another user's file and a text-only model as notes, the limit in the history, an upload scaled and kept, or as it was); the file tools on a fake file table (the conversation's files only, names and IDs, a vision model gets the scaled image, a text-only model the description, a PDF's preview), looking closer at an image (`region`: a part at the image's own resolution for both kinds of model, in all eight EXIF orientations, of a photo with more pixels than are decoded), lists that models send as text, the vision helper's errors not cached, and images in tool results for both adapters. `test_web_fetch.py` plays the web with a server on 127.0.0.1: which addresses are fetched (public ones only, also a name that resolves to a private address next to a public one), the connection to the checked address, redirects, the limits on size and time, a file's type by its content, a page as text, and the tool (a file saved under its name for the answer, the image for a vision model, the description for another, reading on in a long text).
- `ng test advanced-llm-chat --include='src/app/chat-ui/chat-ui-message/answer-parts.spec.ts'`: the files placed in an answer's text: where the text is split, rows, lists and tables, names in every spelling, files that don't exist, web addresses, code, an answer still being written, a file a note of the knowledge base keeps.
- `python backend/services/tests/mcp_test.py` (`test_files`, `test_media`): against a real Postgres and real MCP servers: images of a result saved with unique names, linked resources, the download fallback and its limits, uploads linked and unlinked with their messages, the migration's backfill, previews, the files API (with where each listed file comes from, and the list of all files: its order, pages and filter).
- `python backend/services/tests/knowledge_base_test.py` (`test_notes_keep_files`, `test_hidden_files`, `test_files_api_and_export`): the files notes keep (`docs/knowledge_base.md`, "Files"), also `read_file` finding a kept file from another conversation.
- `python backend/services/tests/upload_safety_test.py`: the limits above, offline, with files it builds itself: PDFs with pages of 200 inches, PDFs that take poppler minutes or pdfminer gigabytes, PNGs that claim millions of pixels, a camera's JPEG, the local Whisper model as a fake.

## Not built yet

- **More to do with a listed file.** The lists open and download single files. There is no download of all files at once, no deleting a file from a list, and no jump from a file to its message (only to its conversation, from "All files"). Files in no conversation show in no list.
- **Deleting files with their conversation.** Deleting a conversation, or a message, leaves its files on disk (as uploads always were; only an expired guest's files are deleted). They are in no conversation then, so a cleanup can find them (`conversation_id IS NULL`); it has to spare the ones a note keeps (`kb_files`), which are deleted with their note.
- **One conversation per file.** A conversation imported into the account that already has its original shows the attachments, but its agent can't open them: they stay with the first conversation.
- **Video, and media a result only names by address.** Videos are not fetched, linked or by `web_fetch`. A server that returns nothing but a web address in its text (no image block, no resource link) gets no file on its own; an agent with `web_fetch` fetches the ones it wants to see.
- **Pages that need a browser.** `web_fetch` runs no scripts and signs in nowhere, and sites behind a check for automated requests refuse it (Civitai's own pages do; its image addresses don't).
- **Passing a file to a tool.** The agent can read and show a file, but not hand it to an MCP tool (as the start image of an image-to-image run, say): tools take JSON arguments, and the files are not reachable from outside.
- **The model isn't told about a wrong name.** A reference to a file that doesn't exist shows "(File not found)" to the user; the model learns of it only if the user says so.
- **Which images matter.** The limit leaves out the oldest images, not the least important: an approved character design from the start of a long chat goes before the newest batch. A note of the knowledge base keeps such an image for every chat (`docs/knowledge_base.md`, "Files"), and `read_file` shows a left-out image again.
- **More than 1568 pixels for models that take more.** Every model gets the same size. Some take larger images; the catalog has no field for that, and `region` gets a model the detail at any size.
- **`region` without the file tools.** An agent with `web_fetch` but without the group `files` sees fetched images scaled down and can't look closer.
