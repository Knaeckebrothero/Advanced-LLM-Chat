"""
The agent loop: stream a completion, run the requested tools, repeat.

run_agent() streams one answer as events for the SSE endpoint:
- ("step", AgentStep): a new step, or a replacement for a step with the same id
- ("step_delta", {"id": str, "delta": str}): text appended to an earlier step (live reasoning)
- ("token", str): text of the answer
- ("tool_record", list[dict]): once, before the usage: the answer's tool calls and their results
  as the model got them (tool_record.py), to store with the answer; [] when it called no tool,
  unless the model gets its reasoning passed back (then the record keeps the answer's reasoning:
  reasoning_content, Claude's thinking blocks or the Responses API's encrypted reasoning items).
  An answer that is stopped (its task is cancelled) can't yield any more: its record is put into
  the list given as stopped_record
- ("usage", Usage): exactly once, last, summed over all model calls

Reasoning becomes a "Thinking" step: sent once empty when it starts, grown
through step_delta events, and sent again complete (same id) when it ends.
Tool calls become a tool_call and a tool_result step, linked by the model's
tool call id in their callId.

Each model call gets the history with at most the images the model's provider takes
(images.limit_images()); one its provider refuses for its images ("At most 20 images ...") is
made once more with the limit the provider named, which the process then keeps.

complete() is one call without tools or streaming, for titles, speech
preprocessing and the non-streaming endpoints.
"""

import asyncio
import json
import logging
import time
import uuid
from typing import Any, AsyncIterator, Optional

from ..config import AGENT_MAX_STEPS
from ..models.message import AgentStep
from . import anthropic_chat, openai_chat, openai_responses
from .client import get_client
from .common import STOP_MAX_TOKENS, STOP_REFUSAL, TOOL_ERROR_KEY, ModelTurn, ToolCall
from .images import (
    count_images,
    image_limit,
    learn_image_limit,
    limit_images,
    reads_files,
    refused_image_limit,
)
from .tool_record import record as tool_record
from .tools import (
    ToolError,
    ToolInputError,
    ToolRegistry,
    ToolText,
    tool_message_content,
    with_step_sink,
)
from .types import API_RESPONSES, KIND_ANTHROPIC, ModelConfig, Usage

log = logging.getLogger(__name__)

THINKING_TITLE = "Thinking"


class IncompleteAnswer(RuntimeError):
    """A single call stopped before the answer was finished: cut off at the output limit, refused, or at a tool."""

    def __init__(self, stop_reason: str):
        super().__init__(f"The model stopped early ({stop_reason})")
        self.stop_reason = stop_reason


# Longest step content shown for a tool result
MAX_RESULT_STEP_LENGTH = 1000

# Added before the last allowed model call when the model still wants tools
STEP_LIMIT_NOTE = (
    "[The limit of tool calls for this answer has been reached. Answer now with the information "
    "you have, without calling any more tools.]"
)
# The result of a tool that was still running when the answer was stopped
STOPPED_NOTE = (
    "[The answer was stopped before this tool was done. What it had begun may be done in part.]"
)
TRUNCATED_NOTE = "\n\n[The answer was cut off at the output token limit.]"
REFUSAL_NOTE = "[The model declined to answer this request.]"


def _now_ms() -> int:
    return int(time.time() * 1000)


class _ReasoningStep:
    """A Thinking step that grows while the model reasons."""

    def __init__(self):
        self.id = str(uuid.uuid4())
        self.started = _now_ms()
        self.parts: list[str] = []

    def start(self) -> AgentStep:
        return AgentStep(
            id=self.id,
            type="thought",
            title=THINKING_TITLE,
            content="",
            timestamp=self.started,
        )

    def finish(self) -> AgentStep:
        return AgentStep(
            id=self.id,
            type="thought",
            title=THINKING_TITLE,
            content="".join(self.parts),
            timestamp=self.started,
            duration=_now_ms() - self.started,
        )


def _adapter(config: ModelConfig) -> Any:
    """The adapter module for the config's provider kind and API."""
    if config.kind == KIND_ANTHROPIC:
        return anthropic_chat
    return openai_responses if config.api == API_RESPONSES else openai_chat


def _stream_turn(
    client: Any, config: ModelConfig, messages: list[dict], **kwargs
) -> AsyncIterator[tuple[str, Any]]:
    """Stream one model call with the adapter for the config."""
    return _adapter(config).stream_turn(client, config, messages, **kwargs)


def _parse_arguments(call: ToolCall) -> tuple[Any, Optional[str]]:
    """The call's arguments as JSON, or an error message when they don't parse."""
    try:
        return json.loads(call.arguments or "{}"), None
    except (TypeError, ValueError) as e:
        return None, f"The arguments are not valid JSON ({e}): {call.arguments}"


def _json_safe(value: Any) -> Any:
    """A copy of a tool output that json.dumps can always serialize (for step metadata)."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _step_metadata(output: Any) -> Optional[dict]:
    """The metadata of a result step: a dict output itself, or what a ToolText carries."""
    if isinstance(output, dict):
        return _json_safe(output)
    if isinstance(output, ToolText) and output.metadata:
        return _json_safe(output.metadata)
    return None


async def _run_tool(
    registry: ToolRegistry, call: ToolCall, arguments: Any, error: Optional[str]
) -> tuple[Any, bool, int]:
    """Run one tool call; errors become the result so the model can react. Returns (output, is_error, ms)."""
    started = time.monotonic()
    if error is None:
        try:
            output = await registry.call(call.name, arguments)
            return output, False, int((time.monotonic() - started) * 1000)
        except (ToolInputError, ToolError) as e:
            error = str(e)
        except Exception as e:
            log.error(f"Tool {call.name} failed: {e}", exc_info=True)
            hidden = getattr(registry, "hide_errors", False)
            error = (
                f"the tool failed ({type(e).__name__})"
                if hidden
                else f"{type(e).__name__}: {e}"
            )
    log.warning(f"Tool call {call.name} ({call.id}) returned an error: {error}")
    return f"Error: {error}", True, int((time.monotonic() - started) * 1000)


async def _run_tools(
    registry: ToolRegistry,
    calls: list[ToolCall],
    history: list[dict],
) -> AsyncIterator[tuple[str, Any]]:
    """
    Announce the tool calls, run them concurrently, and append their results to
    the history in the order the model requested them. If the answer is stopped meanwhile, the
    tools that were not done get STOPPED_NOTE as their result.
    """
    parsed = [_parse_arguments(call) for call in calls]
    for call, (arguments, error) in zip(calls, parsed):
        content = (
            json.dumps(arguments, indent=2, ensure_ascii=False)
            if error is None
            else call.arguments
        )
        yield (
            "step",
            AgentStep(
                id=str(uuid.uuid4()),
                type="tool_call",
                title=registry.title(call.name),
                content=content,
                timestamp=_now_ms(),
                callId=call.id,
            ),
        )

    async def run(index: int):
        arguments, error = parsed[index]
        return index, await _run_tool(registry, calls[index], arguments, error)

    # Steps the tools send while they run (e.g. an MCP server's question to the user)
    live_steps: asyncio.Queue = asyncio.Queue()
    results: list[Optional[tuple[Any, bool]]] = [None] * len(calls)
    tasks = {
        asyncio.create_task(run(index), context=with_step_sink(live_steps.put_nowait))
        for index in range(len(calls))
    }
    next_step: Optional[asyncio.Task] = None
    try:
        while tasks:
            if next_step is None:
                next_step = asyncio.create_task(live_steps.get())
            done, _ = await asyncio.wait(
                tasks | {next_step}, return_when=asyncio.FIRST_COMPLETED
            )
            if next_step in done:
                yield ("step", next_step.result())
                next_step = None
            while not live_steps.empty():
                yield ("step", live_steps.get_nowait())
            for task in done - {next_step}:
                if task not in tasks:
                    continue
                tasks.discard(task)
                index, (output, is_error, duration) = task.result()
                results[index] = (output, is_error)
                call = calls[index]
                if isinstance(output, (dict, list)):
                    content = json.dumps(
                        output, indent=2, ensure_ascii=False, default=str
                    )
                else:
                    content = str(output)
                if len(content) > MAX_RESULT_STEP_LENGTH:
                    content = content[:MAX_RESULT_STEP_LENGTH] + "..."
                yield (
                    "step",
                    AgentStep(
                        id=str(uuid.uuid4()),
                        type="tool_result",
                        title=f"Result: {registry.title(call.name)}",
                        content=content,
                        timestamp=_now_ms(),
                        duration=duration,
                        metadata=_step_metadata(output),
                        callId=call.id,
                    ),
                )
    finally:
        for task in [*tasks, next_step]:
            if task is not None and not task.done():
                task.cancel()
        # Also when the answer was stopped: the next one has to know what was done
        for call, result in zip(calls, results):
            output, is_error = result or (STOPPED_NOTE, False)
            # Text, or text and image parts for a result with images (the adapters place them)
            message = {
                "role": "tool",
                "tool_call_id": call.id,
                "content": tool_message_content(output),
            }
            if is_error:
                message[TOOL_ERROR_KEY] = True
            history.append(message)


async def run_agent(
    config: ModelConfig,
    messages: list[dict],
    *,
    system_prompt: str,
    tools: Optional[ToolRegistry] = None,
    max_steps: Optional[int] = None,
    client: Any = None,
    stopped_record: Optional[list[dict]] = None,
    run_tools: bool = True,
) -> AsyncIterator[tuple[str, Any]]:
    """
    Stream an answer with tool use.

    Args:
        config: The model to call.
        messages: The conversation in the OpenAI Chat Completions format (not modified).
        system_prompt: The system prompt (see build_system_prompt).
        tools: The tools the model may call; only sent when config.supports_tools is set.
        max_steps: Maximum number of model calls, without it what the tools need
            (ToolRegistry.max_steps) or AGENT_MAX_STEPS. The last one is made without
            tools, so the model answers with what it has.
        client: An SDK client to use instead of the shared one (tests, smoke test).
        stopped_record: Gets the tool record if the answer is stopped before its end.
        run_tools: False for a text that no tool may be called for (a message written in the
            user's place): the tools are only defined, as in the conversation's other requests
            (the provider's cache). A model that calls one anyway, without having written any
            text, is asked once more with the tools off.

    Yields:
        ("step", AgentStep), ("step_delta", dict), ("token", str), then ("tool_record", list)
        and ("usage", Usage) exactly once at the end. If a model call fails, the record and
        the usage so far are yielded and then the exception propagates.
    """
    client = client or get_client(config)
    registry = tools if tools and config.supports_tools else None
    if tools and not config.supports_tools:
        log.info(
            f"{config.display_name} does not support tools; answering without them"
        )
    if max_steps is None:
        max_steps = max(AGENT_MAX_STEPS, tools.max_steps if tools else 0)
    max_steps = max(1, max_steps) if run_tools else 2

    history = list(messages)
    total = Usage()
    answered = False  # any answer text streamed yet
    separate_next_text = False  # put a blank line before the next answer text (text before and after tools)
    call_text: list[str] = []  # the answer text of the current model call
    call_reasoning = (
        ""  # its reasoning, when the model gets it passed back (reasoning_passback)
    )
    call_message: Optional[dict] = (
        None  # its assistant message (its Claude thinking or Responses API reasoning)
    )

    log.info(
        f"Agent run: model={config.model_id} ({config.provider_name}), messages={len(history)}, "
        f"tools={registry.names() if registry else []}, max_steps={max_steps}"
    )

    try:
        for step_index in range(max_steps):
            last_call = step_index == max_steps - 1
            if last_call and registry and step_index > 0 and run_tools:
                log.info(
                    f"Agent reached the step limit ({max_steps}); final call without tools"
                )
                history.append({"role": "user", "content": STEP_LIMIT_NOTE})

            reasoning: Optional[_ReasoningStep] = None
            turn: Optional[ModelTurn] = None
            call_text = []
            call_reasoning = ""
            call_message = None
            for attempt in range(2):
                # At most the images the provider takes; the history itself keeps them all
                sent = limit_images(history, image_limit(config), reads_files(registry))
                started = False
                try:
                    async for kind, data in _stream_turn(
                        client,
                        config,
                        sent,
                        system_prompt=system_prompt,
                        tools=registry,
                        tool_choice="none" if (last_call and registry) else None,
                    ):
                        started = True
                        if kind == "reasoning":
                            if reasoning is None:
                                reasoning = _ReasoningStep()
                                yield ("step", reasoning.start())
                            reasoning.parts.append(data)
                            yield ("step_delta", {"id": reasoning.id, "delta": data})
                        elif kind == "text":
                            if reasoning is not None:
                                yield ("step", reasoning.finish())
                                reasoning = None
                            if separate_next_text:
                                yield ("token", "\n\n")
                                separate_next_text = False
                            answered = True
                            call_text.append(data)
                            yield ("token", data)
                        elif kind == "reasoning_end":
                            if reasoning is not None:
                                yield ("step", reasoning.finish())
                                reasoning = None
                        elif kind == "turn":
                            turn = data
                    break
                except Exception as e:
                    # Refused for its images before anything came: once more with the limit the provider named
                    limit = (
                        None
                        if started or attempt
                        else refused_image_limit(e, count_images(sent))
                    )
                    if limit is None:
                        raise
                    learn_image_limit(config, limit)
            if reasoning is not None:
                yield ("step", reasoning.finish())

            if turn is None:
                raise RuntimeError("The model stream ended without a response")
            total.add(turn.usage)
            call_reasoning = turn.assistant_message.get("reasoning_content") or ""
            call_message = turn.assistant_message
            log.debug(
                f"Model call {step_index + 1}: stop={turn.stop_reason}, tool_calls={len(turn.tool_calls)}, "
                f"text={len(turn.text)} chars, reasoning={len(turn.reasoning)} chars"
            )

            if not run_tools and turn.stop_reason in (STOP_REFUSAL, STOP_MAX_TOKENS):
                # No note of ours in a text that is somebody's message
                if not answered:
                    raise IncompleteAnswer(turn.stop_reason)
                break
            if turn.stop_reason == STOP_REFUSAL:
                if not answered:
                    call_text.append(REFUSAL_NOTE)
                    yield ("token", REFUSAL_NOTE)
                break
            if turn.stop_reason == STOP_MAX_TOKENS:
                # A tool call cut off at the limit has incomplete arguments; don't run it
                log.warning(f"{config.model_id} hit the output token limit")
                call_text.append(TRUNCATED_NOTE)
                yield ("token", TRUNCATED_NOTE)
                break
            if not turn.tool_calls or registry is None:
                break
            if last_call or (answered and not run_tools):
                log.warning(
                    f"{config.model_id} requested tools on the final call; ignoring them"
                )
                break
            if not run_tools:
                log.info(f"{config.model_id} called a tool for a text; asking again")
                continue

            history.append(turn.assistant_message)
            call_reasoning = ""  # It went into the history with the tool calls
            call_message = None
            call_text = []
            async for event in _run_tools(registry, turn.tool_calls, history):
                yield event
            separate_next_text = answered
    except (asyncio.CancelledError, GeneratorExit):
        if stopped_record is not None:
            stopped_record[:] = tool_record(
                history[len(messages) :], "".join(call_text)
            )
        raise
    except Exception:
        yield ("tool_record", tool_record(history[len(messages) :], "".join(call_text)))
        yield ("usage", total)
        raise

    log.info(
        f"Agent run finished: input={total.input_tokens}, output={total.output_tokens} tokens"
    )
    yield (
        "tool_record",
        tool_record(
            history[len(messages) :], "".join(call_text), call_reasoning, call_message
        ),
    )
    yield ("usage", total)


async def ask_in_chat(
    config: ModelConfig,
    messages: list[dict],
    *,
    system_prompt: str,
    tools: Optional[ToolRegistry] = None,
    client: Any = None,
) -> tuple[str, Usage]:
    """
    One model call that is sent the way run_agent() sends an answer's (the same system prompt,
    tool definitions and settings), so that a provider that has the conversation in its cache
    reads it from there. For a request about a conversation that isn't a part of it: nothing is
    streamed, and tools are not run.

    Returns:
        The answer text (reasoning removed) and the usage.

    Raises:
        IncompleteAnswer: The model hit the output limit, refused, or called a tool.
    """
    client = client or get_client(config)
    registry = tools if tools and config.supports_tools else None
    turn: Optional[ModelTurn] = None
    sent = limit_images(messages, image_limit(config), reads_files(registry))
    async for kind, data in _stream_turn(
        client, config, sent, system_prompt=system_prompt, tools=registry
    ):
        if kind == "turn":
            turn = data
    if turn is None:
        raise RuntimeError("The model stream ended without a response")
    log.info(
        f"Asked {config.model_id} in a chat: input={turn.usage.input_tokens} "
        f"({turn.usage.cached_input_tokens} cached), output={turn.usage.output_tokens} tokens"
    )
    if turn.tool_calls or turn.stop_reason in (STOP_MAX_TOKENS, STOP_REFUSAL):
        raise IncompleteAnswer(turn.stop_reason)
    return turn.text.strip(), turn.usage


async def complete(
    config: ModelConfig,
    messages: list[dict],
    *,
    system_prompt: Optional[str] = None,
    max_output_tokens: Optional[int] = None,
    client: Any = None,
    require_complete: bool = False,
) -> tuple[str, Usage]:
    """
    One model call without tools or streaming.

    Args:
        config: The model to call.
        messages: The conversation in the OpenAI Chat Completions format.
        system_prompt: Optional system prompt.
        max_output_tokens: Output limit for this call; defaults to the model's.
            Keep it generous for thinking models, whose reasoning counts toward it.
        client: An SDK client to use instead of the shared one.
        require_complete: Raise IncompleteAnswer when the model hit the output
            limit or refused, instead of returning what it wrote.

    Returns:
        The answer text (reasoning removed) and the usage.
    """
    client = client or get_client(config)
    text, usage, stop_reason = await _adapter(config).complete_once(
        client,
        config,
        messages,
        system_prompt=system_prompt,
        max_output_tokens=max_output_tokens,
    )
    log.debug(
        f"Completion from {config.model_id}: {len(text)} chars, stop={stop_reason}, "
        f"input={usage.input_tokens}, output={usage.output_tokens} tokens"
    )
    if require_complete and stop_reason in (STOP_MAX_TOKENS, STOP_REFUSAL):
        raise IncompleteAnswer(stop_reason)
    return text, usage
