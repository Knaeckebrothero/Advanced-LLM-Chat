# backend/services/conversation_history.py
"""
Conversation history builder with placeholder support for file attachments.

Builds LLM-ready conversation history in the OpenAI Chat Completions message
format (see backend/llm). Past attachments are replaced with descriptive
placeholders, while the latest user message includes the full content.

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

import json
import logging
from typing import List, Optional, Tuple, Union

from .. import config as settings
from ..config import DEFAULT_CONTEXT_WINDOW, HISTORY_MAX_MESSAGES
from ..llm.common import RESPONSES_KEY
from ..llm.tools import ToolRegistry
from ..llm.types import ModelConfig
from ..models.attachments import (
    AttachmentPlaceholder,
    AttachmentType,
    get_attachment_type
)
from .document_handler import get_pdf_page_paths
from .image_handler import (
    prepare_image_for_llm,
    prepare_document_for_llm,
    is_document,
    is_pdf_page_images_enabled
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
SUMMARY_CONTINUE = "Continue the conversation from there. Do not mention or recap this summary."

# Sent in the user's place when the history ends with the model's own message (Generate after an
# answer, manual editing). No provider answers such a history as it is: Anthropic takes the last
# message as the start of the answer or refuses it, others demand that a user message comes last
CONTINUE_NOTE = ("[No new message from the user. Continue from where your last message ended, "
                 "without mentioning this note.]")


def needs_continue_note(messages: List[dict]) -> bool:
    """The history ends with the model's own message, so it has to be asked to go on (CONTINUE_NOTE)."""
    return bool(messages) and messages[-1].get("role") == "assistant"


def continue_message() -> dict:
    """CONTINUE_NOTE as the message that follows the model's own."""
    return {"role": "user", "content": CONTINUE_NOTE}

# Token estimate without a tokenizer: about 3 characters per token errs on the
# safe side for most tokenizers and languages (English text is closer to 4)
CHARS_PER_TOKEN = 3
MEDIA_PART_TOKENS = 2000       # Estimate per image or audio part
OUTPUT_RESERVE = 32000         # Kept free for the answer when the model has no max_output_tokens
TOOL_RESULT_SHARE = 0.1        # Share of the context window kept free for tool results during a run
MIN_HISTORY_TOKENS = 1024
MESSAGE_WINDOW_SHARE = 0.1     # Share of the context window one message may take at most (message_token_cap())
MESSAGE_HEAD_SHARE = 2 / 3     # Of a message that is cut, its start keeps this share and its end the rest
MESSAGE_CUT_NOTE = "\n\n[{count} characters of this message are left out here to save space.]\n\n"


def estimate_tokens(content: Union[str, List[dict], None]) -> int:
    """Rough token count of a message content (a string or a list of parts)."""
    if isinstance(content, str):
        return -(-len(content) // CHARS_PER_TOKEN)
    if isinstance(content, list):
        return sum(
            estimate_tokens(part.get("text", "")) if part.get("type") == "text" else MEDIA_PART_TOKENS
            for part in content
        )
    return 0


def message_tokens(message: dict) -> int:
    """
    Rough token count of one message: its content, its tool calls and reasoning passed back; for
    the encrypted reasoning of a Responses API model (RESPONSES_KEY) the tokens it had.
    """
    tokens = estimate_tokens(message.get("content"))
    if message.get("tool_calls"):
        tokens += estimate_tokens(json.dumps(message["tool_calls"], ensure_ascii=False))
    if message.get("reasoning_content"):
        tokens += estimate_tokens(message["reasoning_content"])
    responses = message.get(RESPONSES_KEY)
    if isinstance(responses, dict):
        tokens += responses.get("reasoning_tokens") or 0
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
    return max(min(settings.HISTORY_MESSAGE_TOKENS, int(window * MESSAGE_WINDOW_SHARE)), 1)


def cut_text(text: str, max_tokens: int) -> str:
    """text cut to about max_tokens (estimated): its start and its end, with a note of how much is left out."""
    max_chars = max_tokens * CHARS_PER_TOKEN
    if len(text) <= max_chars:
        return text
    room = max(max_chars - len(MESSAGE_CUT_NOTE.format(count=len(text))), 0)
    head = int(room * MESSAGE_HEAD_SHARE)
    tail = room - head
    return (text[:head] + MESSAGE_CUT_NOTE.format(count=len(text) - head - tail)
            + (text[len(text) - tail:] if tail else ""))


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
    elif isinstance(content, list) and any(part.get("type") == "text" and estimate_tokens(part.get("text")) > max_tokens
                                           for part in content):
        cut["content"] = [{**part, "text": cut_text(part["text"], max_tokens)} if part.get("type") == "text" else part
                          for part in content]
    reasoning = message.get("reasoning_content")
    if isinstance(reasoning, str) and estimate_tokens(reasoning) > max_tokens:
        cut["reasoning_content"] = cut_text(reasoning, max_tokens)
    return {**message, **cut} if cut else message


def entry_messages(message: dict, max_tokens: Optional[int] = None) -> List[dict]:
    """
    The messages an entry's message stands for: an answer's tool record, else the message itself;
    each cut to max_tokens (message_token_cap(); capped_message()).
    """
    return [capped_message(part, max_tokens) for part in message.get(TOOL_RECORD_KEY) or [message]]


def entry_tokens(message: dict, max_tokens: Optional[int] = None) -> int:
    """Rough token count of an entry's message as it is sent (entry_messages())."""
    return sum(message_tokens(part) for part in entry_messages(message, max_tokens))


# Results that go back whole: a skill the agent loaded (docs/skills.md) is instructions it keeps following,
# and a cut one would pass for the whole skill
UNCUT_TOOLS = {"use_skill"}


def replayed_record(tool_record: List[dict], max_result_chars: Optional[int] = None) -> List[dict]:
    """
    A stored tool record as it goes back to the model: results longer than max_result_chars
    (HISTORY_TOOL_RESULT_CHARS; 0: no limit) are cut, with a note of how much is missing,
    except those of UNCUT_TOOLS.
    """
    limit = settings.HISTORY_TOOL_RESULT_CHARS if max_result_chars is None else max_result_chars
    if limit <= 0:
        return tool_record
    uncut = {call.get("id") for message in tool_record if message.get("role") == "assistant"
             for call in message.get("tool_calls") or []
             if (call.get("function") or {}).get("name") in UNCUT_TOOLS}
    replayed = []
    for message in tool_record:
        content = message.get("content")
        if (message.get("role") == "tool" and message.get("tool_call_id") not in uncut
                and isinstance(content, str) and len(content) > limit):
            message = {**message, "content": content[:limit] + RESULT_CUT_NOTE.format(count=len(content) - limit)}
        replayed.append(message)
    return replayed


def summary_message(summary: str) -> dict:
    """The summary of the oldest messages as the user message that starts the history."""
    return {"role": "user", "content": f"{SUMMARY_LEAD_IN}\n\n{summary.strip()}\n\n{SUMMARY_CONTINUE}"}


def history_token_budget(
    config: ModelConfig,
    system_prompt: Optional[str] = None,
    tools: Optional[ToolRegistry] = None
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
    return max(window - output - int(window * TOOL_RESULT_SHARE) - fixed, MIN_HISTORY_TOKENS)


class ConversationHistoryBuilder:
    """
    Builds LLM-ready conversation history with placeholder support.

    - Latest user message: full file content included (images only for vision models)
    - Previous messages: file content replaced with placeholders
    - Files the conversation's owner didn't upload: left out
    - Answers that called tools: with their tool calls and the results (their tool record)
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
            if messages[i].get('roleName') == 'user':
                return i
        return -1

    def _parse_content(self, content: str) -> dict:
        """Parse message content JSON string into a dict with 'content' and 'attachments'."""
        if not content:
            return {'content': '', 'attachments': []}

        if content.startswith('{'):
            try:
                parsed = json.loads(content)
                return {
                    'content': parsed.get('content', content),
                    'attachments': parsed.get('attachments', [])
                }
            except json.JSONDecodeError:
                pass

        return {'content': content, 'attachments': []}

    @staticmethod
    def _attachment_file_id(attachment) -> str:
        """The file ID of an attachment ('fileId'; 'id' in older messages), '' if it has none."""
        file_id = attachment.get('fileId', attachment.get('id', '')) if isinstance(attachment, dict) else ''
        return file_id if isinstance(file_id, str) else ''

    def _readable_file_ids(self, conversation_id: str, raw_messages: List[dict]) -> set:
        """The file IDs attached to these user messages that the conversation's owner uploaded."""
        file_ids = {
            self._attachment_file_id(att)
            for msg in raw_messages if msg.get('roleName') == 'user'
            for att in self._parse_content(msg.get('content', '')).get('attachments') or []
        }
        file_ids.discard('')
        if not file_ids:
            return set()
        owner_id = self.db.get_conversation_owner(conversation_id)
        if owner_id is None:
            return set()
        return self.db.get_owned_file_ids(owner_id, file_ids)

    def _extract_text(self, msg: dict) -> str:
        """Extract plain text content from a message dict."""
        content = msg.get('content', '')
        parsed = self._parse_content(content)
        return parsed.get('content', content)

    def _create_placeholder(self, attachment: dict) -> AttachmentPlaceholder:
        """Create an AttachmentPlaceholder from attachment metadata dict."""
        file_id = self._attachment_file_id(attachment)
        file_name = attachment.get('name', attachment.get('fileName', 'Unknown'))
        mime_type = attachment.get('mimeType', 'application/octet-stream')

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
            duration_seconds=duration_seconds
        )

    async def _build_multimodal_content(
        self,
        text: str,
        attachments: List[dict],
        supports_vision: bool
    ) -> Union[str, List[dict]]:
        """
        Build the content of the latest user message with its attachments.

        Documents and audio transcripts are added as text. Images (and PDF page
        images with MODEL_RECEIVE_IMAGES_PDF) become image_url parts for vision
        models; text-only models get the attachment placeholder instead, so they
        can call read_file. Returns a string when there are no images.
        """
        logger.debug(f"Building multimodal content with {len(attachments)} attachments (vision={supports_vision})")
        image_parts = []
        text_parts = [text]
        include_page_images = supports_vision and is_pdf_page_images_enabled()

        for att in attachments:
            file_id = self._attachment_file_id(att)
            mime_type = att.get('mimeType', '')
            name = att.get('name', att.get('fileName', 'Unknown'))

            if not file_id:
                continue

            loaded = False
            if mime_type.startswith('image/'):
                if supports_vision:
                    image_content = prepare_image_for_llm(file_id, mime_type)
                    if image_content:
                        image_parts.append(image_content)
                        loaded = True

            elif mime_type == 'application/pdf' or is_document(mime_type):
                doc_content = prepare_document_for_llm(file_id, mime_type, name, include_page_images)
                if doc_content:
                    if doc_content.get('text'):
                        text_parts.append(
                            f"\n\n--- Document: {name} ---\n{doc_content['text']}\n--- End ---"
                        )
                    image_parts.extend(doc_content.get('images', []))
                    loaded = True

            elif mime_type.startswith('audio/'):
                audio_content = prepare_audio_for_llm(file_id, name)
                if audio_content and audio_content.get('text'):
                    text_parts.append(
                        f"\n\n--- Audio: {name} ---\n{audio_content['text']}\n--- End ---"
                    )
                    loaded = True

            if not loaded:
                # Not sent as content: the placeholder tells the model to use read_file
                text_parts.append(f"\n\n{self._create_placeholder(att).to_placeholder_string()}")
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
        include_latest_attachments: bool = True,
        supports_vision: bool = False,
        before_message: Optional[dict] = None,
        token_budget: Optional[int] = None,
        message_cap: Optional[int] = None
    ) -> Tuple[List[dict], List[AttachmentPlaceholder]]:
        """
        Build conversation history with placeholders for past attachments.

        The conversation's stored summary replaces the messages it covers (not
        when regenerating a message it covers).

        Args:
            conversation_id: The conversation to build history for
            limit: Maximum number of messages to include
            include_latest_attachments: If True, include full content for latest user message
            supports_vision: Whether the model accepts images (ModelConfig.supports_vision)
            before_message: Only include messages before this one (a message row, when regenerating it)
            token_budget: Drop the oldest messages until the rest fit this many
                (estimated) tokens; see history_token_budget(). The latest user
                message is always kept.
            message_cap: Cut each message to this many tokens; see message_token_cap().

        Returns:
            Tuple of (messages in the OpenAI message format, available_attachments)
        """
        summary = self.history_summary(conversation_id, before_message)
        entries, available_attachments = await self.build_entries(
            conversation_id,
            limit=limit,
            include_latest_attachments=include_latest_attachments,
            supports_vision=supports_vision,
            before_message=before_message,
            summary=summary
        )
        return self.assemble(conversation_id, entries, summary, token_budget, message_cap), available_attachments

    def history_summary(self, conversation_id: str, before_message: Optional[dict] = None) -> Optional[dict]:
        """
        The summary the history starts with: the conversation's own, not when regenerating a message
        it covers (before_message). A side chat has none of its own: its history starts with its
        parent's summary, when that covers only messages up to the one it was forked from
        (docs/side_chats.md).
        """
        fork = self.db.get_fork(conversation_id)
        if fork:
            summary = self.db.get_conversation_summary(fork['parent_id'])
            return summary if summary and summary['covers_until'] <= fork['fork_message_id'] else None
        summary = self.db.get_conversation_summary(conversation_id)
        if summary and before_message is not None and summary['covers_until'] >= before_message['id']:
            return None
        return summary

    async def build_entries(
        self,
        conversation_id: str,
        limit: int = HISTORY_MAX_MESSAGES,
        include_latest_attachments: bool = True,
        supports_vision: bool = False,
        before_message: Optional[dict] = None,
        summary: Optional[dict] = None
    ) -> Tuple[List[HistoryEntry], List[AttachmentPlaceholder]]:
        """
        The conversation's messages in the OpenAI message format, with their ids, oldest first.

        Arguments as in build_history(); without the messages that summary covers.
        Nothing is cut to a token budget here (see assemble()). A side chat's entries start with
        those of its parent up to the message it was forked from (docs/side_chats.md); summary
        is then the parent's (history_summary()).

        Returns:
            Tuple of (history entries, available_attachments)
        """
        before_timestamp = None
        if before_message is not None:
            # Times have second resolution, so the question and its answer often share one;
            # fetch that second too and cut at the message id (a millisecond timestamp)
            before_timestamp = before_message['time'] + 1
        raw_messages = self.db.get_messages_by_conversation(
            conversation_id,
            before_timestamp=before_timestamp,
            limit=limit + 1 if before_message is not None else limit
        )
        if before_message is not None:
            raw_messages = [msg for msg in raw_messages if msg['id'] < before_message['id']][:limit]

        # The order the server stored them in: the id is its clock in milliseconds. Older
        # user messages carry the time of the sender's device, which may be off.
        raw_messages = sorted(raw_messages, key=lambda msg: msg.get('id') or 0)
        if summary:
            raw_messages = [msg for msg in raw_messages if (msg.get('id') or 0) > summary['covers_until']]
        logger.debug(f"Building history for conversation {conversation_id}: {len(raw_messages)} messages")
        entries, available_attachments = await self._entries(
            conversation_id, raw_messages, include_latest_attachments, supports_vision)

        fork = self.db.get_fork(conversation_id)
        if fork:
            # A side chat: its parent's messages up to the fork come first, chosen by id (a regenerated
            # answer keeps its id and place, but its time is when it was written again)
            parent_messages = self.db.get_newest_messages(
                fork['parent_id'], limit=limit, before_id=fork['fork_message_id'] + 1)
            if summary:
                parent_messages = [msg for msg in parent_messages if msg['id'] > summary['covers_until']]
            parent_entries, parent_attachments = await self._entries(
                fork['parent_id'], parent_messages, False, supports_vision)
            entries = parent_entries + entries
            available_attachments = parent_attachments + available_attachments

        logger.debug(f"Built history: {len(entries)} messages, {len(available_attachments)} attachments")
        return entries, available_attachments

    async def _entries(
        self,
        conversation_id: str,
        raw_messages: List[dict],
        include_latest_attachments: bool,
        supports_vision: bool
    ) -> Tuple[List[HistoryEntry], List[AttachmentPlaceholder]]:
        """The history entries of these messages of the conversation (oldest first), see build_entries()."""
        entries: List[HistoryEntry] = []
        available_attachments = []
        latest_user_idx = self._find_latest_user_message_idx(raw_messages)
        readable_file_ids = self._readable_file_ids(conversation_id, raw_messages)
        tool_records = self.db.get_tool_records(conversation_id) if settings.HISTORY_TOOL_CALLS else {}

        for idx, msg in enumerate(raw_messages):
            is_latest_user = (idx == latest_user_idx)

            if msg.get('roleName') == 'user':
                content, attachments = await self._process_user_message(
                    msg,
                    include_full_content=is_latest_user and include_latest_attachments,
                    supports_vision=supports_vision,
                    readable_file_ids=readable_file_ids
                )
                entries.append((msg['id'], {"role": "user", "content": content}))
                available_attachments.extend(attachments)
            elif msg.get('roleName') == 'system':
                # Instructions to the model: they go into the system prompt (system_instructions())
                continue
            else:
                # AI/assistant message: its text, and the tool calls it made with their results.
                # Skip empty ones (failed answers), unless tools ran: the model should know they did
                text = self._extract_text(msg)
                tool_record = tool_records.get(msg['id'])
                if tool_record:
                    entries.append((msg['id'], {"role": "assistant", "content": text or "",
                                                TOOL_RECORD_KEY: replayed_record(tool_record)}))
                elif text and text.strip():
                    entries.append((msg['id'], {"role": "assistant", "content": text}))
        return entries, available_attachments

    def system_instructions(self, conversation_id: str, before_message: Optional[dict] = None) -> List[str]:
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
            rows += self.db.get_system_messages(fork['parent_id'], before_id=fork['fork_message_id'] + 1)
        rows += self.db.get_system_messages(
            conversation_id, before_id=before_message['id'] if before_message is not None else None)
        return [text for text in (self._extract_text(row).strip() for row in rows) if text]

    def fit(
        self,
        conversation_id: str,
        entries: List[HistoryEntry],
        summary: Optional[dict] = None,
        token_budget: Optional[int] = None,
        message_cap: Optional[int] = None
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
        summary_tokens = estimate_tokens(summary_message(summary['content'])["content"]) if summary else 0
        fitting = self._fit_to_budget(messages, token_budget - summary_tokens, message_cap)
        if len(fitting) < len(messages):
            logger.info(f"History of {conversation_id} trimmed to the newest {len(fitting)} of "
                        f"{len(messages)} messages (budget {token_budget} tokens)")
        return fitting

    def assemble(
        self,
        conversation_id: str,
        entries: List[HistoryEntry],
        summary: Optional[dict] = None,
        token_budget: Optional[int] = None,
        message_cap: Optional[int] = None
    ) -> List[dict]:
        """
        The history to send: the summary (if any) and the newest entries that fit token_budget,
        an answer that called tools as its tool calls, their results and its text; each
        message cut to message_cap (message_token_cap()).

        The entries must be the ones after the summary (build_entries() with it).
        """
        prefix = [summary_message(summary['content'])] if summary else []
        fitting = self.fit(conversation_id, entries, summary, token_budget, message_cap)
        return prefix + [part for message in fitting for part in entry_messages(message, message_cap)]

    @staticmethod
    def _fit_to_budget(messages: List[dict], token_budget: int, message_cap: Optional[int] = None) -> List[dict]:
        """
        The newest entry messages that fit token_budget; the latest user message and any after it always stay.
        """
        start = max((i for i, m in enumerate(messages) if m["role"] == "user"), default=len(messages))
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
        readable_file_ids: frozenset = frozenset()
    ) -> Tuple[Union[str, List[dict]], List[AttachmentPlaceholder]]:
        """
        Process a user message, optionally including full attachment content.

        Only attachments in readable_file_ids (the files the conversation's owner
        uploaded) are kept; the others are left out entirely.
        """
        content_obj = self._parse_content(msg.get('content', ''))
        text = content_obj.get('content', '')
        attachments = content_obj.get('attachments') or []

        readable = [att for att in attachments if self._attachment_file_id(att) in readable_file_ids]
        if len(readable) < len(attachments):
            logger.warning(f"Left out {len(attachments) - len(readable)} attachment(s) of message {msg.get('id')}: "
                           f"not uploaded by the conversation's owner")
        attachments = readable

        if not attachments:
            return text, []

        placeholders = [self._create_placeholder(att) for att in attachments]

        if include_full_content:
            # Build multimodal content with actual files
            content = await self._build_multimodal_content(text, attachments, supports_vision)
            return content, placeholders
        else:
            # Build text content with placeholders
            placeholder_text = "\n".join([p.to_placeholder_string() for p in placeholders])
            return f"{text}\n\n{placeholder_text}", placeholders
