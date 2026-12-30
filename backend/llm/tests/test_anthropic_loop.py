"""
Offline tests of the agent loop on the Anthropic path, with a mock HTTP transport.

    python -m backend.llm.tests.test_anthropic_loop

Covers the message conversion (system prompt, image data URLs, tool_use and
tool_result blocks, history that starts with an assistant message), the request
settings (adaptive thinking with summarized display and the binding setting
drop_block with its beta header, output_config.effort, no temperature/top_p,
max_tokens default, no forced tool_choice), thinking blocks with signatures passed
back unchanged, within an answer and in later turns through the tool record (the
next turn continues the last request word for word), a changed text in place of
the kept one, only this answer's thinking without thinking in the request, no
thinking in complete(), all tool results in one user message, the image of a tool
result inside its tool_result block, the step limit, refusals, usage with cache
reads, and complete().
"""

import asyncio
import json
import sys
import traceback
from dataclasses import replace

import anthropic
import httpx2

from backend.llm.agent_loop import REFUSAL_NOTE, STEP_LIMIT_NOTE, complete, run_agent
from backend.llm.anthropic_chat import (
    BLOCK_BINDING_BETA,
    DEFAULT_MAX_TOKENS_STREAMING,
    HISTORY_START_PLACEHOLDER,
    to_anthropic_messages,
)
from backend.llm.tool_record import images_note, with_text
from backend.services.conversation_history import capped_message
from backend.llm.tools import Tool, ToolRegistry, ToolText
from backend.llm.types import KIND_ANTHROPIC, ModelConfig

PNG_DATA = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg=="


def make_config(**overrides) -> ModelConfig:
    config = ModelConfig(
        id=3,
        display_name="Claude (test)",
        model_id="claude-opus-5-5",
        provider_id=2,
        provider_name="Anthropic",
        kind=KIND_ANTHROPIC,
        base_url=None,
        api_key="test-key",
        supports_tools=True,
        supports_vision=True,
        reasoning="always",
        reasoning_effort="high",
        temperature=0.2,
        top_p=0.9,
    )
    return replace(config, **overrides)


async def lookup(key: str) -> dict:
    return {"key": key, "value": key.upper()}


async def broken() -> str:
    raise ValueError("no connection")


TOOLS = ToolRegistry(
    [
        Tool(
            name="lookup",
            description="Look up a key",
            parameters={
                "type": "object",
                "properties": {"key": {"type": "string"}},
                "required": ["key"],
            },
            func=lookup,
        ),
        Tool(
            name="broken",
            description="Always fails",
            parameters={"type": "object", "properties": {}},
            func=broken,
        ),
    ]
)


# ---------------------------------------------------------------------------
# Mock Messages API
# ---------------------------------------------------------------------------


def sse(events: list[dict]) -> bytes:
    return "".join(
        f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events
    ).encode()


def message_events(
    blocks: list[dict],
    stop_reason: str,
    input_tokens=100,
    output_tokens=50,
    cache_read=0,
    thinking_tokens=None,
    input_transformations=None,
) -> list[dict]:
    """Stream events for a response made of these blocks (thinking, text, tool_use)."""
    events = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-5",
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {
                    "input_tokens": input_tokens,
                    "output_tokens": 1,
                    "cache_read_input_tokens": cache_read,
                    "cache_creation_input_tokens": 0,
                },
            },
        }
    ]
    if input_transformations is not None:
        events[0]["message"]["input_transformations"] = input_transformations
    for index, block in enumerate(blocks):
        if block["type"] == "thinking":
            events.append(
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {
                        "type": "thinking",
                        "thinking": "",
                        "signature": "",
                    },
                }
            )
            for piece in block["pieces"]:
                events.append(
                    {
                        "type": "content_block_delta",
                        "index": index,
                        "delta": {"type": "thinking_delta", "thinking": piece},
                    }
                )
            events.append(
                {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {
                        "type": "signature_delta",
                        "signature": block["signature"],
                    },
                }
            )
        elif block["type"] == "text":
            events.append(
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {"type": "text", "text": ""},
                }
            )
            for piece in block["pieces"]:
                events.append(
                    {
                        "type": "content_block_delta",
                        "index": index,
                        "delta": {"type": "text_delta", "text": piece},
                    }
                )
        elif block["type"] == "tool_use":
            events.append(
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {
                        "type": "tool_use",
                        "id": block["id"],
                        "name": block["name"],
                        "input": {},
                    },
                }
            )
            text = json.dumps(block["input"])
            for start in range(0, len(text), 7):
                events.append(
                    {
                        "type": "content_block_delta",
                        "index": index,
                        "delta": {
                            "type": "input_json_delta",
                            "partial_json": text[start : start + 7],
                        },
                    }
                )
        events.append({"type": "content_block_stop", "index": index})
    usage = {"output_tokens": output_tokens}
    if thinking_tokens is not None:
        usage["output_tokens_details"] = {"thinking_tokens": thinking_tokens}
    events.append(
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": usage,
        }
    )
    events.append({"type": "message_stop"})
    return events


class MockMessagesAPI:
    """Answers POST /v1/messages from a script and records the request bodies and headers."""

    def __init__(self, *responders):
        self.responders = list(responders)
        self.requests: list[dict] = []
        self.headers: list[dict] = []
        self.errors: list[str] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        self.headers.append(dict(request.headers))
        if not self.responders:
            self.errors.append("unexpected request")
            return httpx2.Response(
                500,
                json={
                    "type": "error",
                    "error": {"type": "api_error", "message": "no script"},
                },
            )
        try:
            result = self.responders.pop(0)(body)
        except AssertionError as e:
            self.errors.append(str(e))
            return httpx2.Response(
                400,
                json={
                    "type": "error",
                    "error": {"type": "invalid_request_error", "message": str(e)},
                },
            )
        if isinstance(result, dict):
            return httpx2.Response(200, json=result)
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=sse(result)
        )

    def client(self) -> anthropic.AsyncAnthropic:
        return anthropic.AsyncAnthropic(
            api_key="test-key",
            max_retries=0,
            http_client=anthropic.DefaultAsyncHttpxClient(
                transport=httpx2.MockTransport(self.handler)
            ),
        )


async def collect(config, messages, api, **kwargs):
    events = []
    async for event in run_agent(
        config, messages, system_prompt="You are a test.", client=api.client(), **kwargs
    ):
        events.append(event)
    assert not api.errors, api.errors
    return events


def tokens_of(events):
    return "".join(data for kind, data in events if kind == "token")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_conversion():
    history = [
        {"role": "system", "content": "Extra system note."},
        {"role": "assistant", "content": "Hello! How can I help?"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "What is in this image?"},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{PNG_DATA}"},
                },
                {
                    "type": "image_url",
                    "image_url": {"url": "https://example.com/cat.jpg"},
                },
            ],
        },
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "toolu_1",
                    "type": "function",
                    "function": {"name": "lookup", "arguments": '{"key": "a"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "toolu_1", "content": "result a"},
        {
            "role": "tool",
            "tool_call_id": "toolu_2",
            "content": "Error: boom",
            "_is_error": True,
        },
        {"role": "user", "content": "And now?"},
    ]
    system, messages = to_anthropic_messages(history, "Base prompt.")
    assert system == "Base prompt.\n\nExtra system note."
    assert messages[0] == {
        "role": "user",
        "content": [{"type": "text", "text": HISTORY_START_PLACEHOLDER}],
    }
    assert messages[1] == {
        "role": "assistant",
        "content": [{"type": "text", "text": "Hello! How can I help?"}],
    }
    image, url_image = messages[2]["content"][1], messages[2]["content"][2]
    assert image == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": PNG_DATA},
    }
    assert url_image == {
        "type": "image",
        "source": {"type": "url", "url": "https://example.com/cat.jpg"},
    }
    assert messages[3] == {
        "role": "assistant",
        "content": [
            {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "lookup",
                "input": {"key": "a"},
            }
        ],
    }
    # Both tool results and the next user text land in one user message, results first
    assert messages[4]["role"] == "user" and len(messages) == 5
    assert [b["type"] for b in messages[4]["content"]] == [
        "tool_result",
        "tool_result",
        "text",
    ]
    assert (
        messages[4]["content"][1]["is_error"] is True
        and "is_error" not in messages[4]["content"][0]
    )

    # Tool call ids of other models (Kimi's "read_file:0") are cleaned, the same way on both sides
    _, messages = to_anthropic_messages(
        [
            {"role": "user", "content": "Look"},
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "Thinking of another model",
                "tool_calls": [
                    {
                        "id": "read_file:0",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "read_file:0", "content": "a fox"},
        ]
    )
    assert messages[1]["content"] == [
        {"type": "tool_use", "id": "read_file_0", "name": "read_file", "input": {}}
    ]
    assert messages[2]["content"][0]["tool_use_id"] == "read_file_0", messages[2]


async def test_tool_loop_with_thinking_passback():
    def turn1(body):
        assert body["system"] == "You are a test."
        assert body["thinking"] == {
            "type": "adaptive",
            "display": "summarized",
            "block_binding": {"prefix_mismatch_behavior": "drop_block"},
        }, body.get("thinking")
        assert body["output_config"] == {"effort": "high"}
        assert body["max_tokens"] == DEFAULT_MAX_TOKENS_STREAMING
        assert "temperature" not in body and "top_p" not in body, (
            "sampling parameters must not be sent"
        )
        assert "tool_choice" not in body
        assert body["cache_control"] == {"type": "ephemeral"}
        assert [t["name"] for t in body["tools"]] == ["lookup", "broken"]
        assert body["tools"][0]["input_schema"]["required"] == ["key"]
        return message_events(
            [
                {
                    "type": "thinking",
                    "pieces": ["I should ", "look up a and b."],
                    "signature": "sig-1",
                },
                {
                    "type": "tool_use",
                    "id": "toolu_a",
                    "name": "lookup",
                    "input": {"key": "a"},
                },
                {"type": "tool_use", "id": "toolu_b", "name": "broken", "input": {}},
            ],
            "tool_use",
            input_tokens=100,
            output_tokens=40,
            cache_read=0,
            thinking_tokens=12,
        )

    def turn2(body):
        assistant = body["messages"][1]
        assert assistant["role"] == "assistant"
        # The thinking block comes back unchanged, with its signature, before the tool_use blocks
        assert assistant["content"][0] == {
            "type": "thinking",
            "thinking": "I should look up a and b.",
            "signature": "sig-1",
        }
        assert [b["type"] for b in assistant["content"]] == [
            "thinking",
            "tool_use",
            "tool_use",
        ]
        results = body["messages"][2]
        assert results["role"] == "user" and [
            b["tool_use_id"] for b in results["content"]
        ] == ["toolu_a", "toolu_b"]
        assert json.loads(results["content"][0]["content"]) == {
            "key": "a",
            "value": "A",
        }
        assert (
            results["content"][1]["is_error"] is True
            and "no connection" in results["content"][1]["content"]
        )
        return message_events(
            [
                {
                    "type": "thinking",
                    "pieces": ["b failed; answer with a."],
                    "signature": "sig-2",
                },
                {"type": "text", "pieces": ["The value ", "is A."]},
            ],
            "end_turn",
            input_tokens=40,
            output_tokens=20,
            cache_read=150,
        )

    api = MockMessagesAPI(turn1, turn2)
    events = await collect(
        make_config(),
        [{"role": "user", "content": "Look up a and b"}],
        api,
        tools=TOOLS,
    )

    assert tokens_of(events) == "The value is A."
    steps = [data for kind, data in events if kind == "step"]
    thinking = [s for s in steps if s.type == "thought"]
    assert [s.content for s in thinking] == [
        "",
        "I should look up a and b.",
        "",
        "b failed; answer with a.",
    ]
    assert thinking[0].id == thinking[1].id
    calls = [s for s in steps if s.type == "tool_call"]
    results = [s for s in steps if s.type == "tool_result"]
    assert [c.callId for c in calls] == ["toolu_a", "toolu_b"] and sorted(
        r.callId for r in results
    ) == ["toolu_a", "toolu_b"]
    usage = events[-1][1]
    assert events[-1][0] == "usage"
    # input = uncached input + cache reads; reasoning from output_tokens_details
    assert (
        usage.input_tokens,
        usage.output_tokens,
        usage.cached_input_tokens,
        usage.reasoning_tokens,
    ) == (290, 60, 150, 12), usage
    # The cost: the 150 cache reads at their price, the other 140 input tokens at the input price
    priced = make_config(
        input_price_per_mtok=4.0,
        output_price_per_mtok=20.0,
        cached_input_price_per_mtok=0.2,
    )
    assert (
        abs(priced.cost(usage) - (140 * 4.0 + 150 * 0.2 + 60 * 20.0) / 1e6) < 1e-12
    ), priced.cost(usage)

    # Preserved thinking: the beta header with the binding setting
    assert BLOCK_BINDING_BETA in api.headers[0].get("anthropic-beta", ""), api.headers[
        0
    ]
    # The tool record keeps the thinking blocks: a later turn gets them back, as tool_use and tool_result
    # blocks after the thinking that led to them, and the answer's text after its thinking
    assert [kind for kind, _ in events][-2:] == ["tool_record", "usage"]
    tool_record = events[-2][1]
    assert (
        tool_record[0]["_anthropic_content"][0]["signature"] == "sig-1"
        and tool_record[0]["_reasoning_tokens"] == 12
    )
    _, later = to_anthropic_messages(
        [
            {"role": "user", "content": "Look up a and b"},
            *tool_record,
            {"role": "user", "content": "Which tools did you use?"},
        ]
    )
    assert [m["role"] for m in later] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
    ], later
    assert [b["type"] for b in later[1]["content"]] == [
        "thinking",
        "tool_use",
        "tool_use",
    ]
    assert [b["tool_use_id"] for b in later[2]["content"]] == ["toolu_a", "toolu_b"]
    assert later[2]["content"][1]["is_error"] is True
    assert later[3]["content"] == [
        {
            "type": "thinking",
            "thinking": "b failed; answer with a.",
            "signature": "sig-2",
        },
        {"type": "text", "text": "The value is A."},
    ]
    version = api.headers[0].get("anthropic-version")
    print(f"      (anthropic-version sent: {version})")


async def test_tool_result_with_image():
    async def look() -> ToolText:
        return ToolText(
            "fox-1.png. The image follows.",
            images=[
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{PNG_DATA}"},
                }
            ],
        )

    tools = ToolRegistry(
        [
            Tool(
                name="look",
                description="Look at the fox",
                func=look,
                parameters={"type": "object", "properties": {}},
            )
        ]
    )

    def turn1(body):
        return message_events(
            [{"type": "tool_use", "id": "toolu_i", "name": "look", "input": {}}],
            "tool_use",
        )

    def turn2(body):
        # Claude takes the image inside the tool result
        result = body["messages"][2]["content"][0]
        assert result["type"] == "tool_result" and result["tool_use_id"] == "toolu_i", (
            result
        )
        assert result["content"] == [
            {"type": "text", "text": "fox-1.png. The image follows."},
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": PNG_DATA,
                },
            },
        ], result["content"]
        return message_events([{"type": "text", "pieces": ["A fox."]}], "end_turn")

    api = MockMessagesAPI(turn1, turn2)
    events = await collect(
        make_config(reasoning="none"),
        [{"role": "user", "content": "Look"}],
        api,
        tools=tools,
    )
    assert tokens_of(events) == "A fox."
    results = [
        data.content
        for kind, data in events
        if kind == "step" and data.type == "tool_result"
    ]
    assert results == ["fox-1.png. The image follows."], results
    # In a later turn the result is its text and a note: the image is not sent again
    tool_record = events[-2][1]
    assert (
        tool_record[1]["content"]
        == f"fox-1.png. The image follows.\n\n{images_note(1)}"
    ), tool_record[1]
    assert PNG_DATA not in json.dumps(tool_record)


async def test_effort_mapping_and_no_thinking():
    def check(body):
        assert body["output_config"] == {"effort": "low"}, body.get("output_config")
        assert "thinking" not in body, "reasoning='none' must not send thinking"
        assert body["max_tokens"] == 4096
        assert "tools" not in body
        return message_events([{"type": "text", "pieces": ["ok"]}], "end_turn")

    api = MockMessagesAPI(check)
    config = make_config(
        reasoning="none",
        reasoning_effort="minimal",
        max_output_tokens=4096,
        supports_tools=False,
    )
    events = await collect(config, [{"role": "user", "content": "x"}], api, tools=TOOLS)
    assert tokens_of(events) == "ok"


async def test_step_limit_uses_tool_choice_none():
    def wants_tool(body):
        return message_events(
            [
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "lookup",
                    "input": {"key": "a"},
                }
            ],
            "tool_use",
        )

    def last_call(body):
        assert body["tool_choice"] == {"type": "none"}
        assert "tools" in body, (
            "tools stay declared (the history contains tool_use blocks)"
        )
        last = body["messages"][-1]
        assert last["role"] == "user" and last["content"][-1] == {
            "type": "text",
            "text": STEP_LIMIT_NOTE,
        }
        return message_events([{"type": "text", "pieces": ["Done."]}], "end_turn")

    api = MockMessagesAPI(wants_tool, last_call)
    events = await collect(
        make_config(), [{"role": "user", "content": "x"}], api, tools=TOOLS, max_steps=2
    )
    assert tokens_of(events) == "Done."


async def test_refusal():
    api = MockMessagesAPI(lambda body: message_events([], "refusal"))
    events = await collect(
        make_config(), [{"role": "user", "content": "x"}], api, tools=TOOLS
    )
    assert tokens_of(events) == REFUSAL_NOTE


async def test_complete():
    def answer(body):
        assert (
            "thinking" not in body and "tools" not in body and "temperature" not in body
        )
        assert body["system"] == "Titles." and body["max_tokens"] == 16000
        return {
            "id": "msg_c",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": [
                {"type": "thinking", "thinking": "", "signature": "s"},
                {"type": "text", "text": "  A Short Title \n"},
            ],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 12, "output_tokens": 30},
        }

    api = MockMessagesAPI(answer)
    text, usage = await complete(
        make_config(),
        [{"role": "user", "content": "x"}],
        system_prompt="Titles.",
        client=api.client(),
    )
    assert not api.errors, api.errors
    assert (
        text == "A Short Title"
        and usage.input_tokens == 12
        and usage.output_tokens == 30
    )


def thinking_answer(signature: str, text: str, thinking: str = "Thought.", **usage):
    """A responder: one thinking block, then the text."""
    return lambda body: message_events(
        [
            {"type": "thinking", "pieces": [thinking], "signature": signature},
            {"type": "text", "pieces": [text]},
        ],
        "end_turn",
        **usage,
    )


async def test_next_turn_continues_with_its_thinking():
    """
    Preserved thinking: an answer's thinking is in its record, also without tool calls, and the next
    turn's request continues the last one word for word, its thinking included. Dropped blocks the
    response lists (input_transformations) don't stop the answer.
    """
    question = {"role": "user", "content": "Find a"}
    first = MockMessagesAPI(
        lambda body: message_events(
            [
                {"type": "thinking", "pieces": ["Look up a."], "signature": "sig-1"},
                {
                    "type": "tool_use",
                    "id": "toolu_a",
                    "name": "lookup",
                    "input": {"key": "a"},
                },
            ],
            "tool_use",
            thinking_tokens=5,
        ),
        thinking_answer("sig-2", "a is A.", thinking="Done.", thinking_tokens=7),
    )
    tool_record = (await collect(make_config(), [question], first, tools=TOOLS))[-2][1]
    assert tool_record[-1]["_reasoning_tokens"] == 7, tool_record[-1]
    last_request = first.requests[-1]["messages"]
    follow_up = {"role": "user", "content": "And b?"}

    def next_turn(body):
        assert body["messages"][: len(last_request)] == last_request, body["messages"]
        assert body["messages"][len(last_request) :] == [
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "Done.", "signature": "sig-2"},
                    {"type": "text", "text": "a is A."},
                ],
            },
            {"role": "user", "content": [{"type": "text", "text": "And b?"}]},
        ], body["messages"]
        return message_events(
            [
                {"type": "thinking", "pieces": ["b is unknown."], "signature": "sig-3"},
                {"type": "text", "pieces": ["No b."]},
            ],
            "end_turn",
            thinking_tokens=4,
            input_transformations=[
                {
                    "type": "thinking_dropped",
                    "path": "messages.1.content.0",
                    "reason": "prefix_binding_mismatch",
                }
            ],
        )

    second = MockMessagesAPI(next_turn)
    events = await collect(
        make_config(), [question, *tool_record, follow_up], second, tools=TOOLS
    )
    assert tokens_of(events) == "No b."
    assert BLOCK_BINDING_BETA in second.headers[0].get("anthropic-beta", "")
    # An answer without tool calls that thought has a record: its thinking and its text
    record = events[-2][1]
    assert record == [
        {
            "role": "assistant",
            "content": "No b.",
            "_reasoning_tokens": 4,
            "_anthropic_content": [
                {"type": "thinking", "thinking": "b is unknown.", "signature": "sig-3"},
                {"type": "text", "text": "No b."},
            ],
        }
    ], record
    # Edited: the reasoning that led to the old text goes with it
    assert with_text(record, "Nothing about b.") == []


async def test_changed_text_keeps_the_thinking():
    """A text cut or edited since goes back in place of the kept text; the thinking and tool calls stay."""
    answer = {
        "role": "assistant",
        "content": "x" * 300,
        "_anthropic_content": [
            {"type": "thinking", "thinking": "Long.", "signature": "sig-9"},
            {"type": "text", "text": "x" * 300},
        ],
    }
    cut = capped_message(answer, 20)
    _, messages = to_anthropic_messages([{"role": "user", "content": "Write"}, cut])
    assert messages[1]["content"] == [
        {"type": "thinking", "thinking": "Long.", "signature": "sig-9"},
        {"type": "text", "text": cut["content"]},
    ], messages[1]

    calls = {
        "role": "assistant",
        "content": "Let me look.",
        "tool_calls": [
            {
                "id": "toolu_1",
                "type": "function",
                "function": {"name": "lookup", "arguments": '{"key": "a"}'},
            }
        ],
        "_anthropic_content": [
            {"type": "thinking", "thinking": "", "signature": "sig-1"},
            {"type": "text", "text": "Let me look."},
            {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "lookup",
                "input": {"key": "a"},
            },
        ],
    }
    record = [
        calls,
        {"role": "tool", "tool_call_id": "toolu_1", "content": "A"},
        answer,
    ]
    edited = with_text(record, "a is A.")
    assert [block["type"] for block in edited[0]["_anthropic_content"]] == [
        "thinking",
        "tool_use",
    ], edited[0]
    assert edited[-1] == {"role": "assistant", "content": "a is A."}
    _, messages = to_anthropic_messages(
        [{"role": "user", "content": "Find a"}, *edited]
    )
    assert [block["type"] for block in messages[1]["content"]] == [
        "thinking",
        "tool_use",
    ], messages[1]
    assert messages[-1]["content"] == [{"type": "text", "text": "a is A."}]


async def test_without_thinking_only_this_answers_thinking():
    """
    Without thinking in the request (reasoning none), a block of an earlier answer that failed the
    prefix check couldn't be dropped: only this answer's thinking goes back, and no beta header.
    complete() sends none. Another API's reasoning never reaches Claude.
    """
    earlier = {
        "role": "assistant",
        "content": "Hi.",
        "_anthropic_content": [
            {"type": "thinking", "thinking": "Greet.", "signature": "sig-0"},
            {"type": "text", "text": "Hi."},
        ],
    }
    gpt = {
        "role": "assistant",
        "content": "Hello.",
        "_responses": {
            "model": "gpt-6.3-astra",
            "provider": "OpenAI",
            "items": [{"type": "reasoning", "encrypted_content": "e"}],
        },
    }
    history = [
        {"role": "user", "content": "Hello"},
        earlier,
        {"role": "user", "content": "Hey"},
        gpt,
        {"role": "user", "content": "Find a"},
    ]

    def call1(body):
        assert "thinking" not in body, body.get("thinking")
        assert body["messages"][1]["content"] == [{"type": "text", "text": "Hi."}], (
            body["messages"][1]
        )
        assert body["messages"][3]["content"] == [{"type": "text", "text": "Hello."}], (
            body["messages"][3]
        )
        return message_events(
            [
                {"type": "thinking", "pieces": ["Look up a."], "signature": "sig-1"},
                {
                    "type": "tool_use",
                    "id": "toolu_a",
                    "name": "lookup",
                    "input": {"key": "a"},
                },
            ],
            "tool_use",
        )

    def call2(body):
        assert body["messages"][5]["content"][0] == {
            "type": "thinking",
            "thinking": "Look up a.",
            "signature": "sig-1",
        }, body["messages"][5]
        assert body["messages"][1]["content"] == [{"type": "text", "text": "Hi."}]
        return message_events([{"type": "text", "pieces": ["A."]}], "end_turn")

    api = MockMessagesAPI(call1, call2)
    events = await collect(make_config(reasoning="none"), history, api, tools=TOOLS)
    assert tokens_of(events) == "A."
    assert all(
        BLOCK_BINDING_BETA not in headers.get("anthropic-beta", "")
        for headers in api.headers
    )

    def titles(body):
        assert all(
            block["type"] not in ("thinking", "redacted_thinking")
            for message in body["messages"]
            for block in message["content"]
        ), body["messages"]
        return {
            "id": "msg_c",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": "Greetings"}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 9, "output_tokens": 2},
        }

    api = MockMessagesAPI(titles)
    text, _ = await complete(make_config(), history, client=api.client())
    assert not api.errors, api.errors
    assert text == "Greetings"


TESTS = [
    test_conversion,
    test_tool_loop_with_thinking_passback,
    test_tool_result_with_image,
    test_effort_mapping_and_no_thinking,
    test_step_limit_uses_tool_choice_none,
    test_refusal,
    test_complete,
    test_next_turn_continues_with_its_thinking,
    test_changed_text_keeps_the_thinking,
    test_without_thinking_only_this_answers_thinking,
]


async def main() -> int:
    failures = 0
    print(f"anthropic SDK {anthropic.__version__}")
    for test in TESTS:
        try:
            await test()
            print(f"PASS  {test.__name__}")
        except Exception:
            failures += 1
            print(f"FAIL  {test.__name__}")
            traceback.print_exc()
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
