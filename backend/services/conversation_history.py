# backend/services/conversation_history.py
"""
Conversation history builder in the OpenAI Chat Completions message format (see backend/llm).

Every user message goes with its attachments as it went when it was sent (docs/files.md, "Images
in the history"): images (for vision models), the text of documents, and for the latest message
the transcript of audio (a voice message's text already is its transcript); what a model can't
take is a placeholder that names the file, for read_file. Images go as references to their files
(backend/llm/images.py), and so do the images of earlier tool results: the entries carry them
without their data, their tokens counted by their size, and resolve_images() loads the ones a
request keeps, after limit_images() left out what the model's provider refuses.

The history holds as many recent messages as fit the model's context window
(history_token_budget), at most HISTORY_MAX_MESSAGES. When the conversation has
a summary of its oldest messages (conversation_summary.py), the history starts
with the summary instead of the messages it covers. No message takes more than
message_token_cap() tokens: a longer one goes as its start and its end, also when
it is the one the model answers, so a summary and the newest message always fit the
window (the summarizer reads it whole). Attachments of files the
conversation's owner didn't upload are left out, so a message can't make the
model read another user's file. System messages are not part of the history:
they are instructions to the model and go into the system prompt
(system_instructions()), so they are never cut or summarized.

An earlier answer that called tools goes back with its tool record (backend/llm/tool_record.py):
the tool calls and their results as real messages, then its text. Its entry carries them under
TOOL_RECORD_KEY, and assemble() puts them in place of the entry; entry_messages() and
entry_tokens() are for code that reads entries. With HISTORY_TOOL_CALLS off, only the text.
"""

import asyncio
import base64
import json
import logging
import re
from pathlib import Path
from typing import List, Optional, Tuple, Union

from .. import config as settings
from ..config import DEFAULT_CONTEXT_WINDOW, HISTORY_MAX_MESSAGES
from ..llm.common import REASONING_TOKENS_KEY
from ..llm.images import (
    IMAGE_FILE_KEY,
    IMAGE_FILE_TYPE,
    image_info,
    image_label,
    image_tokens,
    is_image,
    limit_images,
)
from ..llm.tools import ToolRegistry
from ..llm.types import ModelConfig
from . import file_store, file_utils
from ..models.attachments import (
    AttachmentPlaceholder,
    AttachmentType,
    get_attachment_type,
)
from .document_handler import get_pdf_page_paths
from .image_handler import (
    prepare_document_for_llm,
    is_document,
    is_pdf_page_images_enabled,
)
from .audio_handler import prepare_audio_for_llm

logger = logging.getLogger(__name__)

# One message of the history: its id (the order of the conversation) and the message in the OpenAI format
HistoryEntry = Tuple[int, dict]

# On the entry of an answer that called tools: the messages it stands for (its tool record,
# long results cut). The entry's own content is the answer's whole text, as for other answers.
TOOL_RECORD_KEY = "_tool_record"
RESULT_CUT_NOTE = (
    "\n\n[The rest of this result ({count} more characters) is not kept in later turns. "
    "Call the tool again to see it.]"
)

# The summary goes back as a user message, ahead of the messages that follow it word for word
SUMMARY_LEAD_IN = (
    "Earlier messages of this conversation were summarized to save space. The summary below "
    "records them; the messages after it continue the conversation word for word."
)
SUMMARY_CONTINUE = (
    "Continue the conversation from there. Do not mention or recap this summary."
)

# Sent in the user's place when the history ends with the model's own message (Generate after an
# answer, manual editing). No provider answers such a history as it is: Anthropic takes the last
# message as the start of the answer or refuses it, others demand that a user message comes last
CONTINUE_NOTE = (
    "[No new message from the user. Continue from where your last message ended, "
    "without mentioning this note.]"
)


def needs_continue_note(messages: List[dict]) -> bool:
    """The history ends with the model's own message, so it has to be asked to go on (CONTINUE_NOTE)."""
    return bool(messages) and messages[-1].get("role") == "assistant"


def continue_message() -> dict:
    """CONTINUE_NOTE as the message that follows the model's own."""
    return {"role": "user", "content": CONTINUE_NOTE}


# Token estimate without a tokenizer: about 3 characters per token errs on the
# safe side for most tokenizers and languages (English text is closer to 4)
CHARS_PER_TOKEN = 3
MEDIA_PART_TOKENS = (
    2000  # Estimate per audio part (images: images.image_tokens(), by their size)
)
OUTPUT_RESERVE = (
    32000  # Kept free for the answer when the model has no max_output_tokens
)
TOOL_RESULT_SHARE = (
    0.1  # Share of the context window kept free for tool results during a run
)
MIN_HISTORY_TOKENS = 1024
MESSAGE_WINDOW_SHARE = 0.1  # Share of the context window one message may take at most (message_token_cap())
MESSAGE_HEAD_SHARE = (
    2 / 3
)  # Of a message that is cut, its start keeps this share and its end the rest
MESSAGE_CUT_NOTE = (
    "\n\n[{count} characters of this message are left out here to save space.]\n\n"
)


def estimate_tokens(content: Union[str, List[dict], None]) -> int:
    """Rough token count of a message content (a string or a list of parts)."""
    if isinstance(content, str):
        return -(-len(content) // CHARS_PER_TOKEN)
    if isinstance(content, list):
        return sum(
            estimate_tokens(part.get("text", ""))
            if part.get("type") == "text"
            else image_tokens(part)
            if is_image(part)
            else MEDIA_PART_TOKENS
            for part in content
            if isinstance(part, dict)
        )
    return 0


def message_tokens(message: dict) -> int:
    """
    Rough token count of one message: its content, its tool calls and reasoning passed back; for
    reasoning that goes back encrypted or signed (Claude's thinking blocks, the Responses API's
    reasoning items) the tokens it had (REASONING_TOKENS_KEY).
    """
    tokens = estimate_tokens(message.get("content"))
    if message.get("tool_calls"):
        tokens += estimate_tokens(json.dumps(message["tool_calls"], ensure_ascii=False))
    if message.get("reasoning_content"):
        tokens += estimate_tokens(message["reasoning_content"])
    tokens += message.get(REASONING_TOKENS_KEY) or 0
    return tokens


def message_token_cap(config: ModelConfig) -> Optional[int]:
    """
    The most (estimated) tokens one message of the history takes for this model: HISTORY_MESSAGE_TOKENS,
    at most MESSAGE_WINDOW_SHARE of the context window; None without a limit (HISTORY_MESSAGE_TOKENS 0).

    Also how much of the newest messages stays word for word next to a summary
    (conversation_summary.messages_to_summarize()).
    """
    if settings.HISTORY_MESSAGE_TOKENS <= 0:
        return None
    window = config.context_window or DEFAULT_CONTEXT_WINDOW
    return max(
        min(settings.HISTORY_MESSAGE_TOKENS, int(window * MESSAGE_WINDOW_SHARE)), 1
    )


def cut_text(text: str, max_tokens: int) -> str:
    """text cut to about max_tokens (estimated): its start and its end, with a note of how much is left out."""
    max_chars = max_tokens * CHARS_PER_TOKEN
    if len(text) <= max_chars:
        return text
    room = max(max_chars - len(MESSAGE_CUT_NOTE.format(count=len(text))), 0)
    head = int(room * MESSAGE_HEAD_SHARE)
    tail = room - head
    return (
        text[:head]
        + MESSAGE_CUT_NOTE.format(count=len(text) - head - tail)
        + (text[len(text) - tail :] if tail else "")
    )


def capped_message(message: dict, max_tokens: Optional[int]) -> dict:
    """
    A user or assistant message with its text (each text part) and its reasoning cut to max_tokens
    (cut_text()); None: as it is. Tool results keep their own limit (replayed_record()).
    """
    if not max_tokens or message.get("role") not in ("user", "assistant"):
        return message
    cut = {}
    content = message.get("content")
    if isinstance(content, str) and estimate_tokens(content) > max_tokens:
        cut["content"] = cut_text(content, max_tokens)
    elif isinstance(content, list) and any(
        part.get("type") == "text" and estimate_tokens(part.get("text")) > max_tokens
        for part in content
    ):
        cut["content"] = [
            {**part, "text": cut_text(part["text"], max_tokens)}
            if part.get("type") == "text"
            else part
            for part in content
        ]
    reasoning = message.get("reasoning_content")
    if isinstance(reasoning, str) and estimate_tokens(reasoning) > max_tokens:
        cut["reasoning_content"] = cut_text(reasoning, max_tokens)
    return {**message, **cut} if cut else message


def entry_messages(message: dict, max_tokens: Optional[int] = None) -> List[dict]:
    """
    The messages an entry's message stands for: an answer's tool record, else the message itself;
    each cut to max_tokens (message_token_cap(); capped_message()).
    """
    return [
        capped_message(part, max_tokens)
        for part in message.get(TOOL_RECORD_KEY) or [message]
    ]


def entry_tokens(message: dict, max_tokens: Optional[int] = None) -> int:
    """Rough token count of an entry's message as it is sent (entry_messages())."""
    return sum(message_tokens(part) for part in entry_messages(message, max_tokens))


# Results that go back whole: a skill the agent loaded (docs/skills.md) is instructions it keeps following,
# and a cut one would pass for the whole skill
UNCUT_TOOLS = {"use_skill"}


def replayed_record(
    tool_record: List[dict], max_result_chars: Optional[int] = None
) -> List[dict]:
    """
    A stored tool record as it goes back to the model: results longer than max_result_chars
    (HISTORY_TOOL_RESULT_CHARS; 0: no limit) are cut, with a note of how much is missing,
    except those of UNCUT_TOOLS.
    """
    limit = (
        settings.HISTORY_TOOL_RESULT_CHARS
        if max_result_chars is None
        else max_result_chars
    )
    if limit <= 0:
        return tool_record
    uncut = {
        call.get("id")
        for message in tool_record
        if message.get("role") == "assistant"
        for call in message.get("tool_calls") or []
        if (call.get("function") or {}).get("name") in UNCUT_TOOLS
    }

    def cut(text: str) -> str:
        return (
            text[:limit] + RESULT_CUT_NOTE.format(count=len(text) - limit)
            if len(text) > limit
            else text
        )

    replayed = []
    for message in tool_record:
        content = message.get("content")
        if message.get("role") == "tool" and message.get("tool_call_id") not in uncut:
            if isinstance(content, str) and len(content) > limit:
                message = {**message, "content": cut(content)}
            elif isinstance(content, list):  # Its text and its images (tool_record.py)
                message = {
                    **message,
                    "content": [
                        {**part, "text": cut(part["text"])}
                        if part.get("type") == "text"
                        and isinstance(part.get("text"), str)
                        else part
                        for part in content
                    ],
                }
        replayed.append(message)
    return replayed


def summary_message(summary: str) -> dict:
    """The summary of the oldest messages as the user message that starts the history."""
    return {
        "role": "user",
        "content": f"{SUMMARY_LEAD_IN}\n\n{summary.strip()}\n\n{SUMMARY_CONTINUE}",
    }


def history_token_budget(
    config: ModelConfig,
    system_prompt: Optional[str] = None,
    tools: Optional[ToolRegistry] = None,
) -> int:
    """
    How many tokens of conversation history a request to this model may carry.

    The context window (DEFAULT_CONTEXT_WINDOW for models without one) minus room
    for the answer, for tool results during the agent run, and for the system
    prompt and tool definitions.
    """
    window = config.context_window or DEFAULT_CONTEXT_WINDOW
    output = min(config.max_output_tokens or OUTPUT_RESERVE, window // 4)
    fixed = estimate_tokens(system_prompt or "")
    if tools:
        fixed += estimate_tokens(json.dumps(tools.openai_schemas()))
    return max(
        window - output - int(window * TOOL_RESULT_SHARE) - fixed, MIN_HISTORY_TOKENS
    )


def limit_entry_images(
    entries: List[HistoryEntry], limit: Optional[int], read_file: bool = False
) -> List[HistoryEntry]:
    """
    The entries with at most `limit` images, the oldest left out as limit_images() does it for a
    request, so that the history's budget and its summary count only the images a request sends.
    The entries of answers with a tool record count with their record's messages, in the order
    assemble() sends them.
    """
    if not limit:
        return entries
    flat = [
        part
        for _, message in entries
        for part in (message.get(TOOL_RECORD_KEY) or [message])
    ]
    limited = limit_images(flat, limit, read_file)
    if limited is flat:
        return entries
    kept: List[HistoryEntry] = []
    index = 0
    for entry_id, message in entries:
        record = message.get(TOOL_RECORD_KEY)
        if record:
            kept.append(
                (
                    entry_id,
                    {**message, TOOL_RECORD_KEY: limited[index : index + len(record)]},
                )
            )
            index += len(record)
        else:
            kept.append((entry_id, limited[index]))
            index += 1
    return kept


_SAFE_FILE_ID = re.compile(r"[A-Za-z0-9_-]+")


def _region(value) -> Optional[Tuple[float, float, float, float]]:
    """The region of a part of an image, as a record keeps it (fractions), if it is one."""
    try:
        left, top, right, bottom = (float(edge) for edge in value)
    except (TypeError, ValueError):
        return None
    if 0 <= left < right <= 1 and 0 <= top < bottom <= 1:
        return left, top, right, bottom
    return None


def _image_data(info: dict) -> Optional[Tuple[bytes, str]]:
    """The data a vision model gets for an image reference (images.py): (bytes, MIME type), None if it is gone."""
    file_id = info.get("id")
    if not isinstance(file_id, str) or not _SAFE_FILE_ID.fullmatch(file_id):
        return None  # A page's path is made from it
    if info.get("page"):
        try:
            path = (
                Path(file_utils.FILES_DIR) / f"{file_id}_page_{int(info['page'])}.png"
            )
            return (path.read_bytes(), "image/png") if path.is_file() else None
        except (OSError, TypeError, ValueError):
            return None
    region = _region(info.get("region")) if info.get("region") else None
    if region:
        return file_store.image_part_data(file_id, region)
    if info.get("upload") and info.get("scaled") is False:
        return file_store.image_as_uploaded(file_id)
    return file_store.image_for_model(file_id)


def _resolved(messages: List[dict]) -> List[dict]:
    """resolve_images() in a thread of its own: files are read, and an image never seen before is scaled."""
    loaded: dict = {}
    resolved = []
    for message in messages:
        content = message.get("content")
        if not isinstance(content, list) or not any(
            isinstance(part, dict) and part.get("type") == IMAGE_FILE_TYPE
            for part in content
        ):
            resolved.append(message)
            continue
        parts = []
        for part in content:
            if not (isinstance(part, dict) and part.get("type") == IMAGE_FILE_TYPE):
                parts.append(part)
                continue
            info = image_info(part)
            key = json.dumps(info, sort_keys=True, default=str)
            if key not in loaded:
                loaded[key] = _image_data(info)
            data = loaded[key]
            if data is None:
                logger.info(
                    f"Image {info.get('id')} of the history is gone; sent as a note"
                )
                parts.append(
                    {
                        "type": "text",
                        "text": f"[{image_label(info)}: no longer available]",
                    }
                )
            else:
                url = (
                    f"data:{data[1]};base64,{base64.b64encode(data[0]).decode('ascii')}"
                )
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": url},
                        IMAGE_FILE_KEY: info,
                    }
                )
        resolved.append({**message, "content": parts})
    return resolved


async def resolve_images(messages: List[dict]) -> List[dict]:
    """
    The messages with their image references (images.IMAGE_FILE_TYPE) as image_url parts with the
    images' data: scaled to MODEL_IMAGE_EDGE (made once, file_store.image_for_model()), an upload as
    it is for a model without scale_uploads, a part of an image cut again, a PDF's page as rendered.
    An image whose file is gone becomes a note. Call it after limit_images(), on what a request sends.
    """
    if not any(
        isinstance(part, dict) and part.get("type") == IMAGE_FILE_TYPE
        for message in messages
        if isinstance(message.get("content"), list)
        for part in message["content"]
    ):
        return messages
    return await asyncio.to_thread(_resolved, messages)


class ConversationHistoryBuilder:
    """
    Builds LLM-ready conversation history.

    - User messages: with their attachments as they were sent (images only for vision models, as
      references to their files; audio transcripts only for the latest message), or placeholders
    - Files the conversation's owner didn't upload: left out
    - Answers that called tools: with their tool calls and the results (their tool record), the
      images of the results as references to their files
    """

    def __init__(self, db):
        """
        Initialize the conversation history builder.

        Args:
            db: Database interface for retrieving messages and file owners.
        """
        self.db = db
        logger.debug("ConversationHistoryBuilder initialized")

    def _find_latest_user_message_idx(self, messages: List[dict]) -> int:
        """Find the index of the most recent user message in the list."""
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("roleName") == "user":
                return i
        return -1

    def _parse_content(self, content: str) -> dict:
        """Parse message content JSON string into a dict with 'content' and 'attachments'."""
        if not content:
            return {"content": "", "attachments": []}

        if content.startswith("{"):
            try:
                parsed = json.loads(content)
                return {
                    "content": parsed.get("content", content),
                    "attachments": parsed.get("attachments", []),
                }
            except json.JSONDecodeError:
                pass

        return {"content": content, "attachments": []}

    @staticmethod
    def _attachment_file_id(attachment) -> str:
        """The file ID of an attachment ('fileId'; 'id' in older messages), '' if it has none."""
        file_id = (
            attachment.get("fileId", attachment.get("id", ""))
            if isinstance(attachment, dict)
            else ""
        )
        return file_id if isinstance(file_id, str) else ""

    def _readable_file_ids(
        self, conversation_id: str, raw_messages: List[dict], tool_records: dict
    ) -> set:
        """
        The file IDs attached to these user messages, or shown by the images of their answers' tool
        records, that the conversation's owner has.
        """
        file_ids = {
            self._attachment_file_id(att)
            for msg in raw_messages
            if msg.get("roleName") == "user"
            for att in self._parse_content(msg.get("content", "")).get("attachments")
            or []
        }
        file_ids |= {
            image_info(part).get("id")
            for record in tool_records.values()
            for message in record or []
            if isinstance(message.get("content"), list)
            for part in message["content"]
            if is_image(part)
        }
        file_ids = {
            file_id for file_id in file_ids if isinstance(file_id, str) and file_id
        }
        if not file_ids:
            return set()
        owner_id = self.db.get_conversation_owner(conversation_id)
        if owner_id is None:
            return set()
        return self.db.get_owned_file_ids(owner_id, file_ids)

    def _extract_text(self, msg: dict) -> str:
        """Extract plain text content from a message dict."""
        content = msg.get("content", "")
        parsed = self._parse_content(content)
        return parsed.get("content", content)

    def _create_placeholder(self, attachment: dict) -> AttachmentPlaceholder:
        """Create an AttachmentPlaceholder from attachment metadata dict."""
        file_id = self._attachment_file_id(attachment)
        file_name = attachment.get("name", attachment.get("fileName", "Unknown"))
        mime_type = attachment.get("mimeType", "application/octet-stream")

        attachment_type = get_attachment_type(mime_type)

        # Get additional metadata
        page_count = None
        dimensions = None
        duration_seconds = None

        if attachment_type == AttachmentType.PDF:
            # Count PDF pages if available
            page_paths = get_pdf_page_paths(file_id)
            page_count = len(page_paths) if page_paths else None

        return AttachmentPlaceholder(
            file_id=file_id,
            file_name=file_name,
            mime_type=mime_type,
            attachment_type=attachment_type,
            page_count=page_count,
            dimensions=dimensions,
            duration_seconds=duration_seconds,
        )

    @staticmethod
    def _upload_ref(file_id: str, name: str, scale_uploads: bool) -> Optional[dict]:
        """
        An uploaded image as a reference to its file (images.py), with the size the model gets it
        in; None for a file Pillow can't read (it goes as a placeholder, for read_file).
        """
        path = file_utils.get_file_path(file_id)
        size = file_store.image_dimensions(path) if path else None
        if not size:
            return None
        width, height = file_store.model_size(*size) if scale_uploads else size
        info = {
            "id": file_id,
            "name": name,
            "upload": True,
            "scaled": scale_uploads,
            "width": width,
            "height": height,
        }
        if (width, height) != tuple(size):
            info["full_width"], info["full_height"] = size
        return {"type": IMAGE_FILE_TYPE, IMAGE_FILE_KEY: info}

    @staticmethod
    def _page_refs(file_id: str, name: str) -> List[dict]:
        """The rendered pages of a PDF as references to its file (images.py)."""
        refs = []
        for number, path in enumerate(get_pdf_page_paths(file_id), 1):
            info = {"id": file_id, "name": name, "page": number}
            size = file_store.image_dimensions(path)
            if size:
                info["width"], info["height"] = size
            refs.append({"type": IMAGE_FILE_TYPE, IMAGE_FILE_KEY: info})
        return refs

    async def _attachment_content(
        self,
        text: str,
        attachments: List[dict],
        supports_vision: bool,
        scale_uploads: bool = True,
        transcripts: bool = True,
    ) -> Union[str, List[dict]]:
        """
        The content of a user message with its attachments.

        Documents (and with transcripts, audio transcripts) are added as text. Images (and PDF page
        images with MODEL_RECEIVE_IMAGES_PDF) become references to their files for vision models
        (resolve_images() loads them); text-only models get the attachment placeholder instead, so
        they can call read_file. Returns a string when there are no images.
        """
        image_parts = []
        text_parts = [text]
        include_page_images = supports_vision and is_pdf_page_images_enabled()

        for att in attachments:
            file_id = self._attachment_file_id(att)
            mime_type = att.get("mimeType", "")
            name = att.get("name", att.get("fileName", "Unknown"))

            if not file_id:
                continue

            loaded = False
            if mime_type.startswith("image/"):
                if supports_vision:
                    ref = self._upload_ref(file_id, name, scale_uploads)
                    if ref:
                        image_parts.append(ref)
                        loaded = True

            elif mime_type == "application/pdf" or is_document(mime_type):
                doc_content = prepare_document_for_llm(file_id, mime_type, name, False)
                if doc_content and doc_content.get("text"):
                    text_parts.append(
                        f"\n\n--- Document: {name} ---\n{doc_content['text']}\n--- End ---"
                    )
                    loaded = True
                if mime_type == "application/pdf" and include_page_images:
                    pages = self._page_refs(file_id, name)
                    image_parts.extend(pages)
                    loaded = loaded or bool(pages)

            elif mime_type.startswith("audio/") and transcripts:
                audio_content = prepare_audio_for_llm(file_id, name)
                if audio_content and audio_content.get("text"):
                    text_parts.append(
                        f"\n\n--- Audio: {name} ---\n{audio_content['text']}\n--- End ---"
                    )
                    loaded = True

            if not loaded:
                # Not sent as content: the placeholder tells the model to use read_file
                text_parts.append(
                    f"\n\n{self._create_placeholder(att).to_placeholder_string()}"
                )
                logger.debug(f"Attachment {name} ({file_id}) sent as placeholder")

        full_text = "".join(text_parts)

        if image_parts:
            # Multimodal: text first, then images
            parts = [{"type": "text", "text": full_text}] if full_text.strip() else []
            return parts + image_parts
        return full_text

    async def build_history(
        self,
        conversation_id: str,
        limit: int = HISTORY_MAX_MESSAGES,
        include_attachments: bool = True,
        supports_vision: bool = False,
        before_message: Optional[dict] = None,
        token_budget: Optional[int] = None,
        message_cap: Optional[int] = None,
        scale_uploads: bool = True,
        max_images: Optional[int] = None,
    ) -> Tuple[List[dict], List[AttachmentPlaceholder]]:
        """
        Build the conversation history to send, with its images loaded.

        The conversation's stored summary replaces the messages it covers (not
        when regenerating a message it covers).

        Args:
            conversation_id: The conversation to build history for
            limit: Maximum number of messages to include
            include_attachments: Send the user messages' attachments (else only placeholders)
            supports_vision: Whether the model accepts images (ModelConfig.supports_vision)
            before_message: Only include messages before this one (a message row, when regenerating it)
            token_budget: Drop the oldest messages until the rest fit this many
                (estimated) tokens; see history_token_budget(). The latest user
                message is always kept.
            message_cap: Cut each message to this many tokens; see message_token_cap().
            scale_uploads: The user's images go scaled (ModelConfig.scale_uploads).
            max_images: Images per request (images.image_limit()); None: no limit.

        Returns:
            Tuple of (messages in the OpenAI message format, available_attachments)
        """
        summary = self.history_summary(conversation_id, before_message)
        entries, available_attachments = await self.build_entries(
            conversation_id,
            limit=limit,
            include_attachments=include_attachments,
            supports_vision=supports_vision,
            before_message=before_message,
            summary=summary,
            scale_uploads=scale_uploads,
        )
        entries = limit_entry_images(entries, max_images)
        messages = limit_images(
            self.assemble(conversation_id, entries, summary, token_budget, message_cap),
            max_images,
        )
        return await resolve_images(messages), available_attachments

    def history_summary(
        self, conversation_id: str, before_message: Optional[dict] = None
    ) -> Optional[dict]:
        """
        The summary the history starts with: the conversation's own, not when regenerating a message
        it covers (before_message). A side chat has none of its own: its history starts with its
        parent's summary, when that covers only messages up to the one it was forked from
        (docs/side_chats.md).
        """
        fork = self.db.get_fork(conversation_id)
        if fork:
            summary = self.db.get_conversation_summary(fork["parent_id"])
            # On the way to a message that isn't shown now it holds up to the first message there that
            # shows another version (docs/answer_versions.md)
            until = fork["path"][0][0] - 1 if fork["path"] else fork["fork_message_id"]
            return summary if summary and summary["covers_until"] <= until else None
        summary = self.db.get_conversation_summary(conversation_id)
        if (
            summary
            and before_message is not None
            and summary["covers_until"] >= before_message["id"]
        ):
            return None
        return summary

    async def build_entries(
        self,
        conversation_id: str,
        limit: int = HISTORY_MAX_MESSAGES,
        include_attachments: bool = True,
        supports_vision: bool = False,
        before_message: Optional[dict] = None,
        summary: Optional[dict] = None,
        scale_uploads: bool = True,
    ) -> Tuple[List[HistoryEntry], List[AttachmentPlaceholder]]:
        """
        The conversation's messages in the OpenAI message format, with their ids, oldest first.

        Arguments as in build_history(); without the messages that summary covers.
        Nothing is cut to a token budget here (see assemble()), and images are references to their
        files (resolve_images() loads them). A side chat's entries start with those of its parent
        up to the message it was forked from (docs/side_chats.md); summary is then the parent's
        (history_summary()).

        Returns:
            Tuple of (history entries, available_attachments)
        """
        before_timestamp = None
        if before_message is not None:
            # Times have second resolution, so the question and its answer often share one;
            # fetch that second too and cut at the message id (a millisecond timestamp)
            before_timestamp = before_message["time"] + 1
        raw_messages = self.db.get_messages_by_conversation(
            conversation_id,
            before_timestamp=before_timestamp,
            limit=limit + 1 if before_message is not None else limit,
        )
        if before_message is not None:
            raw_messages = [
                msg for msg in raw_messages if msg["id"] < before_message["id"]
            ][:limit]

        # The order the server stored them in: the id is its clock in milliseconds. Older
        # user messages carry the time of the sender's device, which may be off.
        raw_messages = sorted(raw_messages, key=lambda msg: msg.get("id") or 0)
        if summary:
            raw_messages = [
                msg
                for msg in raw_messages
                if (msg.get("id") or 0) > summary["covers_until"]
            ]
        logger.debug(
            f"Building history for conversation {conversation_id}: {len(raw_messages)} messages"
        )
        entries, available_attachments = await self._entries(
            conversation_id,
            raw_messages,
            include_attachments,
            supports_vision,
            scale_uploads,
            transcripts=True,
        )

        fork = self.db.get_fork(conversation_id)
        if fork:
            # A side chat: its parent's messages up to the fork come first, chosen by id (a regenerated
            # answer keeps its id and place, but its time is when it was written again)
            parent_messages = self.db.get_messages_of_fork(fork, limit=limit)
            if summary:
                parent_messages = [
                    msg
                    for msg in parent_messages
                    if msg["id"] > summary["covers_until"]
                ]
            parent_entries, parent_attachments = await self._entries(
                fork["parent_id"],
                parent_messages,
                include_attachments,
                supports_vision,
                scale_uploads,
                transcripts=False,
            )
            entries = parent_entries + entries
            available_attachments = parent_attachments + available_attachments

        logger.debug(
            f"Built history: {len(entries)} messages, {len(available_attachments)} attachments"
        )
        return entries, available_attachments

    async def _entries(
        self,
        conversation_id: str,
        raw_messages: List[dict],
        include_attachments: bool,
        supports_vision: bool,
        scale_uploads: bool = True,
        transcripts: bool = True,
    ) -> Tuple[List[HistoryEntry], List[AttachmentPlaceholder]]:
        """
        The history entries of these messages of the conversation (oldest first), see build_entries().
        transcripts: the latest user message goes with the transcripts of its audio files.
        """
        entries: List[HistoryEntry] = []
        available_attachments = []
        latest_user_idx = self._find_latest_user_message_idx(raw_messages)
        tool_records = (
            self.db.get_tool_records(conversation_id)
            if settings.HISTORY_TOOL_CALLS
            else {}
        )
        if settings.HISTORY_TOOL_CALLS:
            # A message of a side chat's parent with another version than the one it shows now
            tool_records.update(
                {
                    msg["id"]: msg["tool_record"]
                    for msg in raw_messages
                    if "tool_record" in msg
                }
            )
        readable_file_ids = self._readable_file_ids(
            conversation_id, raw_messages, tool_records
        )

        for idx, msg in enumerate(raw_messages):
            is_latest_user = idx == latest_user_idx

            if msg.get("roleName") == "user":
                content, attachments = await self._process_user_message(
                    msg,
                    include_full_content=include_attachments,
                    supports_vision=supports_vision,
                    readable_file_ids=readable_file_ids,
                    scale_uploads=scale_uploads,
                    transcripts=transcripts and is_latest_user,
                )
                entries.append((msg["id"], {"role": "user", "content": content}))
                available_attachments.extend(attachments)
            elif msg.get("roleName") == "system":
                # Instructions to the model: they go into the system prompt (system_instructions())
                continue
            else:
                # AI/assistant message: its text, and the tool calls it made with their results.
                # Skip empty ones (failed answers), unless tools ran: the model should know they did
                text = self._extract_text(msg)
                tool_record = tool_records.get(msg["id"])
                if tool_record:
                    record = self._record_images(
                        replayed_record(tool_record), supports_vision, readable_file_ids
                    )
                    entries.append(
                        (
                            msg["id"],
                            {
                                "role": "assistant",
                                "content": text or "",
                                TOOL_RECORD_KEY: record,
                            },
                        )
                    )
                elif text and text.strip():
                    entries.append((msg["id"], {"role": "assistant", "content": text}))
        return entries, available_attachments

    @staticmethod
    def _record_images(
        tool_record: List[dict], supports_vision: bool, readable_file_ids: set
    ) -> List[dict]:
        """
        A tool record's images as the model gets them again: references to their files (images.py),
        or a note for a text-only model and for a file the conversation's owner doesn't have.
        """

        def note(part: dict) -> dict:
            info = image_info(part)
            if info.get("id") not in readable_file_ids:
                return {"type": "text", "text": f"[{image_label(info)}: not available]"}
            if not supports_vision:
                return {
                    "type": "text",
                    "text": f"[{image_label(info)}: an image, which this model doesn't see]",
                }
            return part

        kept = []
        for message in tool_record:
            content = message.get("content")
            if (
                message.get("role") == "tool"
                and isinstance(content, list)
                and any(is_image(part) for part in content)
            ):
                message = {
                    **message,
                    "content": [
                        note(part) if is_image(part) else part for part in content
                    ],
                }
            kept.append(message)
        return kept

    def system_instructions(
        self, conversation_id: str, before_message: Optional[dict] = None
    ) -> List[str]:
        """
        The texts of the conversation's system messages, oldest first.

        A system message is an instruction to the model for every answer after it,
        however far back it is (see backend.llm.with_instructions()).

        Args:
            conversation_id: The conversation.
            before_message: Only the ones before this message row (regenerating it).

        A side chat's start with those of its parent up to the message it was forked from.
        """
        rows = []
        fork = self.db.get_fork(conversation_id)
        if fork:
            rows += self.db.get_messages_of_fork(fork, role="system")
        rows += self.db.get_system_messages(
            conversation_id,
            before_id=before_message["id"] if before_message is not None else None,
        )
        return [
            text for text in (self._extract_text(row).strip() for row in rows) if text
        ]

    def fit(
        self,
        conversation_id: str,
        entries: List[HistoryEntry],
        summary: Optional[dict] = None,
        token_budget: Optional[int] = None,
        message_cap: Optional[int] = None,
    ) -> List[dict]:
        """
        The messages of the newest entries that fit token_budget next to the summary (if any),
        one per entry: an answer with a tool record stays whole, or is left out whole. Each
        message counts as cut to message_cap (entry_tokens()).

        The entries must be the ones after the summary (build_entries() with it).
        """
        messages = [message for _, message in entries]
        if token_budget is None:
            return messages
        summary_tokens = (
            estimate_tokens(summary_message(summary["content"])["content"])
            if summary
            else 0
        )
        fitting = self._fit_to_budget(
            messages, token_budget - summary_tokens, message_cap
        )
        if len(fitting) < len(messages):
            logger.info(
                f"History of {conversation_id} trimmed to the newest {len(fitting)} of "
                f"{len(messages)} messages (budget {token_budget} tokens)"
            )
        return fitting

    def assemble(
        self,
        conversation_id: str,
        entries: List[HistoryEntry],
        summary: Optional[dict] = None,
        token_budget: Optional[int] = None,
        message_cap: Optional[int] = None,
    ) -> List[dict]:
        """
        The history to send: the summary (if any) and the newest entries that fit token_budget,
        an answer that called tools as its tool calls, their results and its text; each
        message cut to message_cap (message_token_cap()).

        The entries must be the ones after the summary (build_entries() with it).
        """
        prefix = [summary_message(summary["content"])] if summary else []
        fitting = self.fit(conversation_id, entries, summary, token_budget, message_cap)
        return prefix + [
            part for message in fitting for part in entry_messages(message, message_cap)
        ]

    @staticmethod
    def _fit_to_budget(
        messages: List[dict], token_budget: int, message_cap: Optional[int] = None
    ) -> List[dict]:
        """
        The newest entry messages that fit token_budget; the latest user message and any after it always stay.
        """
        start = max(
            (i for i, m in enumerate(messages) if m["role"] == "user"),
            default=len(messages),
        )
        total = sum(entry_tokens(m, message_cap) for m in messages[start:])
        while start > 0:
            cost = entry_tokens(messages[start - 1], message_cap)
            if total + cost > token_budget:
                break
            total += cost
            start -= 1
        return messages[start:]

    async def _process_user_message(
        self,
        msg: dict,
        include_full_content: bool,
        supports_vision: bool = False,
        readable_file_ids: frozenset = frozenset(),
        scale_uploads: bool = True,
        transcripts: bool = True,
    ) -> Tuple[Union[str, List[dict]], List[AttachmentPlaceholder]]:
        """
        Process a user message, optionally including full attachment content (_attachment_content()).

        Only attachments in readable_file_ids (the files the conversation's owner
        uploaded) are kept; the others are left out entirely.
        """
        content_obj = self._parse_content(msg.get("content", ""))
        text = content_obj.get("content", "")
        attachments = content_obj.get("attachments") or []

        readable = [
            att
            for att in attachments
            if self._attachment_file_id(att) in readable_file_ids
        ]
        if len(readable) < len(attachments):
            logger.warning(
                f"Left out {len(attachments) - len(readable)} attachment(s) of message {msg.get('id')}: "
                f"not uploaded by the conversation's owner"
            )
        attachments = readable

        if not attachments:
            return text, []

        placeholders = [self._create_placeholder(att) for att in attachments]

        if include_full_content:
            content = await self._attachment_content(
                text, attachments, supports_vision, scale_uploads, transcripts
            )
            return content, placeholders
        else:
            # Build text content with placeholders
            placeholder_text = "\n".join(
                [p.to_placeholder_string() for p in placeholders]
            )
            return f"{text}\n\n{placeholder_text}", placeholders
