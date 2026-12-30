"""
OpenAI Responses API adapter.

The rest of the runtime uses Chat Completions messages; this module converts them to the
Responses API's input items and its stream back to the adapter events (common.py), as
anthropic_chat.py does for Claude. A model uses it when its catalog entry says api
"responses" (ModelConfig.api): OpenAI's GPT-6 models reject tools together with reasoning
on Chat Completions and take them here.

Specifics, as tested with gpt-6.3-astra and gpt-6-astra on 2026-12-16:
- The system prompt goes as the first message of the input, with the role developer, and not as
  `instructions`: since GPT-6.2 OpenAI puts those behind the input, where its cache never has
  them (2026-12-30: 0 of 5,020 tokens read in the second turn, against all of them this way).
- Nothing is stored at the provider: every request sends store false and the whole history.
- Effort: config.reasoning_effort becomes reasoning.effort (GPT-6.3 Astra: low to max).
- Thinking: models that reason get reasoning.summary "auto"; the summaries become the
  Thinking step. The model writes one only now and then, and its reasoning itself only
  comes encrypted.
- Reasoning goes back: the output items of a model call (its reasoning with the encrypted
  content, the message with its phase, the function calls) are kept on the assistant message
  under RESPONSES_KEY (the tokens of its reasoning under REASONING_TOKENS_KEY) and sent back as they came: within one answer, and in later turns
  through the tool record (tool_record.py). The models read the reasoning of earlier turns
  (reasoning.context "all_turns" is their default). Reasoning goes back only to the model
  and provider that wrote it: another OpenAI model ignores it, but content another account
  encrypted fails the request (400 invalid_encrypted_content), and then the request is
  made once more without the reasoning of earlier calls.
- A message whose text changed since (edited, or cut to the history's limit) goes back with
  its new text in place of the kept message items; its reasoning and calls stay.
- Images of tool results go into the function_call_output itself.
- Audio goes as a data URL (input_audio with audio_url, tested with gpt-6.3-astra on 2026-12-30;
  gpt-6-astra and gpt-6.2-sol refuse it), whatever Chat Completions calls it.
- Tools are sent with strict false: the tools' schemas (MCP servers' too) are not strict.
"""

import logging
from typing import Any, AsyncIterator, Optional

import openai
from openai import AsyncOpenAI

from .common import (
    REASONING_TOKENS_KEY,
    RESPONSES_KEY,
    STOP_END,
    STOP_MAX_TOKENS,
    STOP_REFUSAL,
    STOP_TOOL_CALLS,
    UNHEARD,
    ModelTurn,
    ToolCall,
)
from .openai_chat import apply_extra_body
from .images import sendable_parts
from .tools import ToolRegistry
from .types import ModelConfig, Usage

log = logging.getLogger(__name__)

# The error of a request whose kept reasoning the provider can't decrypt (another account's)
INVALID_REASONING_CODE = "invalid_encrypted_content"

# Item fields kept for sending back; the rest (ids of other items, status, annotations) is left out
_KEPT_FIELDS = {
    "reasoning": ("type", "id", "summary", "encrypted_content"),
    "function_call": ("type", "call_id", "name", "arguments"),
}


class ResponseFailed(RuntimeError):
    """The provider reported the response as failed (response.failed or an error event)."""


# =========================================================================
# Request
# =========================================================================


def request_options(
    config: ModelConfig,
    max_output_tokens: Optional[int] = None,
    *,
    summaries: bool = True,
) -> dict:
    """
    Request settings from the config; only the ones that are set.

    Args:
        summaries: Ask a model that reasons for reasoning summaries and its encrypted
            reasoning (both only matter for streamed answers).
    """
    options: dict[str, Any] = {}
    if config.temperature is not None:
        options["temperature"] = config.temperature
    if config.top_p is not None:
        options["top_p"] = config.top_p
    limit = max_output_tokens or config.max_output_tokens
    if limit:
        options["max_output_tokens"] = limit
    reasoning: dict[str, Any] = {}
    if config.reasoning_effort:
        reasoning["effort"] = config.reasoning_effort
    if summaries and config.reasoning != "none":
        reasoning["summary"] = "auto"
        options["include"] = ["reasoning.encrypted_content"]
    if reasoning:
        options["reasoning"] = reasoning
    return options


def tool_schemas(tools: ToolRegistry) -> list[dict]:
    """The tools as Responses API function tools."""
    return [
        {
            "type": "function",
            "name": schema["function"]["name"],
            "description": schema["function"].get("description") or "",
            "parameters": schema["function"].get("parameters")
            or {"type": "object", "properties": {}},
            "strict": False,
        }
        for schema in tools.openai_schemas()
    ]


def _input_content(content: Any) -> Any:
    """User or tool content as input parts: a string stays a string, the text, image and audio parts are converted."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    # Named images after their captions; an image reference that wasn't resolved becomes a note
    for part in sendable_parts(content):
        if part.get("type") == "text":
            parts.append({"type": "input_text", "text": part.get("text", "")})
        elif part.get("type") == "image_url":
            image = part.get("image_url")
            url = image.get("url") if isinstance(image, dict) else image
            if not url:
                continue
            item = {"type": "input_image", "image_url": url}
            if isinstance(image, dict) and image.get("detail"):
                item["detail"] = image["detail"]
            parts.append(item)
        elif part.get("type") == "input_audio":
            sound = part.get("input_audio") or {}
            kind = "mpeg" if sound.get("format") == "mp3" else sound.get("format")
            url = f"data:audio/{kind};base64,{sound.get('data')}"
            parts.append(
                {"type": "input_audio", "audio_url": url}
                if sound.get("data")
                else {"type": "input_text", "text": UNHEARD}
            )
        else:
            log.warning(
                f"Skipping unsupported content part for the Responses API: {part.get('type')}"
            )
    return parts


def _text_of(content: Any) -> str:
    """The text of an assistant message's content (a string or text parts)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


def _message_item_text(item: dict) -> str:
    """The text of a kept message item."""
    return "".join(
        part.get("text", "")
        for part in item.get("content") or []
        if isinstance(part, dict) and part.get("type") == "output_text"
    )


def kept_for(config: ModelConfig, message: dict) -> Optional[dict]:
    """What a Responses API call of this model returned for an assistant message, if it was this model's."""
    kept = message.get(RESPONSES_KEY)
    if not isinstance(kept, dict) or not kept.get("items"):
        return None
    if (
        kept.get("model") != config.model_id
        or kept.get("provider") != config.provider_name
    ):
        return None
    return kept


def _rebuilt_items(message: dict) -> list[dict]:
    """The input items of an assistant message from another model: its text, then its tool calls."""
    items: list[dict] = []
    text = _text_of(message.get("content"))
    if text:
        items.append({"role": "assistant", "content": text})
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        items.append(
            {
                "type": "function_call",
                "call_id": str(call.get("id") or ""),
                "name": function.get("name") or "",
                "arguments": function.get("arguments") or "{}",
            }
        )
    return items


def _assistant_items(
    config: ModelConfig, message: dict, with_reasoning: bool
) -> list[dict]:
    """
    The input items of an assistant message: the items this model returned for it, as they came,
    else rebuilt from the message. Kept items whose text differs from the message's (edited,
    cut) give way to its text, in the place of their first message or call.
    """
    kept = kept_for(config, message)
    if kept is None:
        return _rebuilt_items(message)
    items = [
        dict(item)
        for item in kept["items"]
        if with_reasoning or item.get("type") != "reasoning"
    ]
    text = _text_of(message.get("content"))
    kept_text = "".join(
        _message_item_text(item) for item in items if item.get("type") == "message"
    )
    if kept_text.strip() == text.strip():
        return items
    place = next(
        (
            i
            for i, item in enumerate(items)
            if item.get("type") in ("message", "function_call")
        ),
        len(items),
    )
    items = [item for item in items if item.get("type") != "message"]
    if text:
        items.insert(place, {"role": "assistant", "content": text})
    return items


def prepare_input(
    config: ModelConfig, messages: list[dict], *, with_reasoning: bool = True
) -> list[dict]:
    """
    The messages as Responses API input items.

    Args:
        with_reasoning: Send the kept reasoning back (False after the provider couldn't decrypt it).
    """
    items: list[dict] = []
    for message in messages:
        role = message.get("role")
        if role == "assistant":
            items.extend(_assistant_items(config, message, with_reasoning))
        elif role == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": str(message.get("tool_call_id") or ""),
                    "output": _input_content(message.get("content")),
                }
            )
        elif role in ("user", "system", "developer"):
            items.append(
                {"role": role, "content": _input_content(message.get("content"))}
            )
        else:
            log.warning(f"Skipping a message with the unknown role {role!r}")
    return items


def _request(
    config: ModelConfig,
    messages: list[dict],
    system_prompt: Optional[str],
    options: dict,
    with_reasoning: bool = True,
) -> dict:
    items = prepare_input(config, messages, with_reasoning=with_reasoning)
    if system_prompt:
        items.insert(0, {"role": "developer", "content": system_prompt})
    kwargs: dict[str, Any] = {
        "model": config.model_id,
        "input": items,
        "store": False,
        **options,
    }
    return apply_extra_body(config, kwargs)


def _invalid_reasoning(error: Exception) -> bool:
    """The provider refused the request because it couldn't decrypt kept reasoning."""
    return isinstance(error, openai.BadRequestError) and (
        getattr(error, "code", None) == INVALID_REASONING_CODE
        or INVALID_REASONING_CODE in str(error)
    )


def _has_kept_reasoning(config: ModelConfig, messages: list[dict]) -> bool:
    return any(
        item.get("type") == "reasoning"
        for message in messages
        if message.get("role") == "assistant"
        for item in (kept_for(config, message) or {}).get("items", [])
    )


async def _create(
    client: AsyncOpenAI,
    config: ModelConfig,
    messages: list[dict],
    system_prompt: Optional[str],
    options: dict,
) -> Any:
    """responses.create(); once more without the kept reasoning if the provider can't decrypt it."""
    try:
        return await client.responses.create(
            **_request(config, messages, system_prompt, options)
        )
    except openai.BadRequestError as e:
        if not (_invalid_reasoning(e) and _has_kept_reasoning(config, messages)):
            raise
        log.warning(
            f"{config.model_id}: the kept reasoning could not be decrypted (another account's?); "
            "sending the request without it"
        )
        return await client.responses.create(
            **_request(config, messages, system_prompt, options, with_reasoning=False)
        )


# =========================================================================
# Response
# =========================================================================


def _as_dict(item: Any) -> dict:
    if isinstance(item, dict):
        return item
    return item.model_dump(exclude_none=True)


def kept_item(item: Any) -> Optional[dict]:
    """An output item as it is kept for sending back, or None for kinds that aren't sent back."""
    data = _as_dict(item)
    kind = data.get("type")
    if kind in _KEPT_FIELDS:
        return {
            key: data[key] for key in _KEPT_FIELDS[kind] if data.get(key) is not None
        }
    if kind == "message":
        kept = {
            "type": "message",
            "role": "assistant",
            "content": [
                {"type": "output_text", "text": part.get("text", "")}
                for part in data.get("content") or []
                if part.get("type") == "output_text"
            ],
        }
        if data.get("phase"):
            kept["phase"] = data["phase"]
        return kept
    return None


def _usage_of(usage: Any) -> Usage:
    """Convert a Responses API usage object (one model call); usage.cost as in openai_chat._usage_of()."""
    if usage is None:
        return Usage(calls=1)
    input_details = getattr(usage, "input_tokens_details", None)
    output_details = getattr(usage, "output_tokens_details", None)
    cost = getattr(usage, "cost", None)
    if cost is None:
        cost = (getattr(usage, "model_extra", None) or {}).get("cost")
    reported = (
        isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0
    )
    return Usage(
        input_tokens=getattr(usage, "input_tokens", 0) or 0,
        output_tokens=getattr(usage, "output_tokens", 0) or 0,
        reasoning_tokens=getattr(output_details, "reasoning_tokens", None),
        cached_input_tokens=getattr(input_details, "cached_tokens", None),
        calls=1,
        reported_calls=1 if reported else 0,
        reported_cost=float(cost) if reported else 0.0,
    )


def _stop_reason(response: Any, refused: bool, tool_calls: list) -> str:
    if response is not None and getattr(response, "status", None) == "incomplete":
        reason = getattr(getattr(response, "incomplete_details", None), "reason", None)
        return STOP_REFUSAL if reason == "content_filter" else STOP_MAX_TOKENS
    if refused:
        return STOP_REFUSAL
    return STOP_TOOL_CALLS if tool_calls else STOP_END


def _error_text(error: Any) -> str:
    if error is None:
        return "unknown error"
    code = getattr(error, "code", None)
    message = getattr(error, "message", None) or str(error)
    return f"{code}: {message}" if code else message


def build_assistant_message(
    config: ModelConfig,
    text: str,
    tool_calls: list[ToolCall],
    items: list[dict],
    usage: Usage,
) -> dict:
    """The assistant message to append to the history after a model call, with its kept items."""
    message: dict[str, Any] = {"role": "assistant", "content": text}
    if tool_calls:
        message["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in tool_calls
        ]
    if items:
        message[RESPONSES_KEY] = {
            "model": config.model_id,
            "provider": config.provider_name,
            "items": items,
        }
        if usage.reasoning_tokens:
            message[REASONING_TOKENS_KEY] = usage.reasoning_tokens
    return message


async def stream_turn(
    client: AsyncOpenAI,
    config: ModelConfig,
    messages: list[dict],
    *,
    system_prompt: Optional[str],
    tools: Optional[ToolRegistry] = None,
    tool_choice: Optional[str] = None,
) -> AsyncIterator[tuple[str, Any]]:
    """
    Stream one Responses API call.

    Yields ("reasoning", str), ("reasoning_end", None) after a reasoning item with a summary,
    ("text", str) and finally ("turn", ModelTurn).
    """
    options: dict[str, Any] = {"stream": True, **request_options(config)}
    if tools:
        options["tools"] = tool_schemas(tools)
        if tool_choice:
            options["tool_choice"] = tool_choice
    log.debug(
        f"Responses API request: model={config.model_id}, messages={len(messages)}, "
        f"tools={len(tools) if tools else 0}, settings={[k for k in options if k != 'tools']}"
    )

    text_parts: list[str] = []
    reasoning_parts: list[str] = []
    items: list[dict] = []
    tool_calls: list[ToolCall] = []
    response = None
    refused = False
    summary_open = False  # a summary of the current reasoning item was streamed
    new_paragraph = False  # the next summary text starts a new part of it

    stream = await _create(client, config, messages, system_prompt, options)
    try:
        async for event in stream:
            kind = getattr(event, "type", "")
            if kind in (
                "response.reasoning_summary_text.delta",
                "response.reasoning_text.delta",
            ):
                delta = event.delta or ""
                if not delta:
                    continue
                if new_paragraph and summary_open:
                    delta = "\n\n" + delta
                new_paragraph = False
                summary_open = True
                reasoning_parts.append(delta)
                yield ("reasoning", delta)
            elif kind == "response.reasoning_summary_part.added":
                new_paragraph = True
            elif kind == "response.output_text.delta":
                if event.delta:
                    text_parts.append(event.delta)
                    yield ("text", event.delta)
            elif kind == "response.refusal.delta":
                refused = True
                if event.delta:
                    text_parts.append(event.delta)
                    yield ("text", event.delta)
            elif kind == "response.output_item.done":
                data = _as_dict(event.item)
                if data.get("type") == "reasoning" and summary_open:
                    summary_open = False
                    if reasoning_parts:
                        reasoning_parts.append("\n\n")
                    yield ("reasoning_end", None)
                elif data.get("type") == "function_call":
                    tool_calls.append(
                        ToolCall(
                            id=data.get("call_id") or data.get("id") or "",
                            name=data.get("name") or "",
                            arguments=data.get("arguments") or "{}",
                        )
                    )
                kept = kept_item(data)
                if kept:
                    items.append(kept)
            elif kind in ("response.completed", "response.incomplete"):
                response = event.response
            elif kind == "response.failed":
                raise ResponseFailed(
                    f"The response failed: {_error_text(getattr(event.response, 'error', None))}"
                )
            elif kind == "error":
                raise ResponseFailed(f"The response failed: {_error_text(event)}")
    finally:
        await (
            stream.close()
        )  # also when a failed response raises: the connection goes back at once

    text = "".join(text_parts)
    if not text:
        text = "".join(
            _message_item_text(item) for item in items if item.get("type") == "message"
        )
    usage = _usage_of(getattr(response, "usage", None))
    yield (
        "turn",
        ModelTurn(
            text=text,
            reasoning="".join(reasoning_parts).strip(),
            tool_calls=tool_calls,
            assistant_message=build_assistant_message(
                config, text, tool_calls, items, usage
            ),
            usage=usage,
            stop_reason=_stop_reason(response, refused, tool_calls),
        ),
    )


async def complete_once(
    client: AsyncOpenAI,
    config: ModelConfig,
    messages: list[dict],
    *,
    system_prompt: Optional[str] = None,
    max_output_tokens: Optional[int] = None,
) -> tuple[str, Usage, str]:
    """One non-streaming call without tools; returns the answer text, usage and stop reason."""
    options = request_options(config, max_output_tokens, summaries=False)
    response = await _create(client, config, messages, system_prompt, options)
    if getattr(response, "status", None) == "failed":
        raise ResponseFailed(
            f"The response failed: {_error_text(getattr(response, 'error', None))}"
        )
    output = [_as_dict(item) for item in getattr(response, "output", None) or []]
    text = "".join(
        part.get("text", "")
        for item in output
        if item.get("type") == "message"
        for part in item.get("content") or []
        if part.get("type") == "output_text"
    )
    refused = any(
        part.get("type") == "refusal"
        for item in output
        if item.get("type") == "message"
        for part in item.get("content") or []
    )
    return (
        text.strip(),
        _usage_of(getattr(response, "usage", None)),
        _stop_reason(response, refused, []),
    )
