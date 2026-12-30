"""
Offline tests of the agent loop on the Responses API (openai_responses.py), against a fake server.

    python -m backend.llm.tests.test_responses_loop

Covers: the request (input items, the system prompt as the first of them, store false, reasoning effort and summaries,
encrypted reasoning, flat tools with strict false, tool_choice none on the last call), Thinking
steps from reasoning summaries, tool calls and their results, the reasoning items sent back as
they came within an answer and in later turns through the tool record (the next turn's request
continues the last one word for word), only to the model that wrote them, a changed text in
place of the kept message, the request made once more without reasoning the provider can't
decrypt, images in tool results and user messages, an answer cut at the output limit, a
refusal, a failed response, complete(), the token estimate of kept reasoning, and that Chat
Completions never sends the kept items.
"""

import asyncio
import sys
import traceback
from dataclasses import replace

from backend.llm.agent_loop import STEP_LIMIT_NOTE, TRUNCATED_NOTE, complete, run_agent
from backend.llm.client import create_openai_client
from backend.llm.common import REASONING_TOKENS_KEY, RESPONSES_KEY
from backend.llm.openai_chat import prepare_messages
from backend.llm.openai_responses import ResponseFailed
from backend.llm.tests.fake_openai_server import (
    FakeOpenAIServer,
    HTTPError,
    function_call_item,
    message_item,
    reasoning_item,
    response_object,
    responses_stream,
)
from backend.llm.tool_record import images_note, with_text
from backend.llm.tools import Tool, ToolRegistry, ToolText
from backend.llm.types import API_RESPONSES, KIND_OPENAI_COMPATIBLE, ModelConfig
from backend.services.conversation_history import capped_message, message_tokens


def make_config(base_url: str, **overrides) -> ModelConfig:
    config = ModelConfig(
        id=9,
        display_name="Fake Astra",
        model_id="fake-astra",
        provider_id=1,
        provider_name="Fake",
        kind=KIND_OPENAI_COMPATIBLE,
        base_url=base_url,
        api_key="test",
        api=API_RESPONSES,
        supports_tools=True,
        supports_vision=True,
        reasoning="always",
        reasoning_effort="xhigh",
        input_price_per_mtok=8.0,
        output_price_per_mtok=40.0,
        cached_input_price_per_mtok=0.4,
    )
    return replace(config, **overrides)


async def lookup(key: str) -> dict:
    return {"key": key, "value": f"value-of-{key}"}


TOOLS = ToolRegistry(
    [
        Tool(
            name="lookup",
            description="Look up a key",
            title="Looking Up",
            parameters={
                "type": "object",
                "properties": {"key": {"type": "string"}},
                "required": ["key"],
            },
            func=lookup,
        ),
    ]
)

QUESTION = {"role": "user", "content": "Find alpha"}
# Not as instructions: OpenAI's cache doesn't have those
SYSTEM = {"role": "developer", "content": "You are a test."}
REASONING_1 = reasoning_item("Plan: look up alpha.", encrypted="enc-one", id="rs_1")
CALL_1 = function_call_item("call_1", "lookup", '{"key": "alpha"}')
REASONING_2 = reasoning_item("", encrypted="enc-two", id="rs_2")
ANSWER_2 = message_item("Alpha is value-of-alpha.")


async def collect(config, messages, server, **kwargs):
    client = create_openai_client(config).with_options(max_retries=0)
    events = []
    async for event in run_agent(
        config, messages, system_prompt="You are a test.", client=client, **kwargs
    ):
        events.append(event)
    assert not server.errors, server.errors
    return events


def tokens_of(events):
    return "".join(data for kind, data in events if kind == "token")


def record_of(events):
    kinds = [kind for kind, _ in events]
    assert kinds.count("tool_record") == 1 and kinds[-2:] == ["tool_record", "usage"], (
        kinds
    )
    return events[-2][1]


def kept(item: dict) -> dict:
    """An output item as the adapter keeps and sends it back."""
    if item["type"] == "reasoning":
        return {
            key: item[key] for key in ("type", "id", "summary", "encrypted_content")
        }
    if item["type"] == "function_call":
        return {key: item[key] for key in ("type", "call_id", "name", "arguments")}
    return {
        "type": "message",
        "role": "assistant",
        "phase": item["phase"],
        "content": [{"type": "output_text", "text": item["content"][0]["text"]}],
    }


def turn1(body):
    return responses_stream(
        REASONING_1, CALL_1, input_tokens=100, output_tokens=30, reasoning_tokens=20
    )


def turn2(body):
    output = body["input"][-3:]
    assert output[0] == kept(REASONING_1), output[0]
    assert output[1] == kept(CALL_1), output[1]
    assert output[2] == {
        "type": "function_call_output",
        "call_id": "call_1",
        "output": '{"key": "alpha", "value": "value-of-alpha"}',
    }, output[2]
    return responses_stream(
        REASONING_2,
        ANSWER_2,
        input_tokens=150,
        output_tokens=40,
        reasoning_tokens=25,
        cached_tokens=100,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_tool_loop_with_reasoning(server):
    """Thinking from the summary, the tool call and its result, the reasoning sent back in the loop."""
    server.script(turn1, turn2)
    config = make_config(server.base_url, max_output_tokens=4000)
    events = await collect(config, [QUESTION], server, tools=TOOLS)

    assert all(path.endswith("/responses") for path in server.paths), server.paths
    first = server.requests[0]
    assert "messages" not in first and "instructions" not in first, first
    assert first["input"] == [SYSTEM, QUESTION], first
    assert first["store"] is False and first["stream"] is True
    assert first["reasoning"] == {"effort": "xhigh", "summary": "auto"}, first[
        "reasoning"
    ]
    assert first["include"] == ["reasoning.encrypted_content"]
    assert first["max_output_tokens"] == 4000 and "max_completion_tokens" not in first
    assert first["tools"] == [
        {
            "type": "function",
            "name": "lookup",
            "description": "Look up a key",
            "parameters": TOOLS.openai_schemas()[0]["function"]["parameters"],
            "strict": False,
        }
    ], first["tools"]
    assert "tool_choice" not in first

    steps = [data for kind, data in events if kind == "step"]
    thinking = [step for step in steps if step.title == "Thinking"]
    assert (
        thinking[0].content == "" and thinking[-1].content == "Plan: look up alpha."
    ), thinking
    assert (
        thinking[0].id == thinking[-1].id and len({step.id for step in thinking}) == 1
    ), "one Thinking step: the second call had no summary"
    deltas = "".join(data["delta"] for kind, data in events if kind == "step_delta")
    assert deltas == "Plan: look up alpha.", deltas
    calls = [step for step in steps if step.type == "tool_call"]
    results = [step for step in steps if step.type == "tool_result"]
    assert [step.callId for step in calls] == ["call_1"] and [
        step.callId for step in results
    ] == ["call_1"]
    assert tokens_of(events) == "Alpha is value-of-alpha."

    usage = events[-1][1]
    assert (
        usage.input_tokens,
        usage.output_tokens,
        usage.reasoning_tokens,
        usage.cached_input_tokens,
        usage.calls,
    ) == (250, 70, 45, 100, 2), usage
    cost = config.cost(usage)
    assert abs(cost - (150 * 8.0 + 100 * 0.4 + 70 * 40.0) / 1_000_000) < 1e-12, cost


async def test_next_turn_starts_with_the_last_request(server):
    """With the record in the history, the next request continues the last one, reasoning included."""
    server.script(turn1, turn2)
    config = make_config(server.base_url)
    tool_record = record_of(await collect(config, [QUESTION], server, tools=TOOLS))
    assert [message["role"] for message in tool_record] == [
        "assistant",
        "tool",
        "assistant",
    ], tool_record
    assert tool_record[0][RESPONSES_KEY]["items"] == [kept(REASONING_1), kept(CALL_1)]
    assert tool_record[0][RESPONSES_KEY]["model"] == "fake-astra"
    assert tool_record[0][REASONING_TOKENS_KEY] == 20
    assert tool_record[2][RESPONSES_KEY]["items"] == [kept(REASONING_2), kept(ANSWER_2)]
    last_request = server.requests[-1]["input"]
    follow_up = {"role": "user", "content": "Did you look it up?"}

    def next_turn(body):
        assert body["input"][: len(last_request)] == last_request, body["input"]
        assert body["input"][len(last_request) :] == [
            kept(REASONING_2),
            kept(ANSWER_2),
            follow_up,
        ], body["input"]
        return responses_stream(message_item("Yes."))

    server.script(next_turn)
    events = await collect(
        config, [QUESTION, *tool_record, follow_up], server, tools=TOOLS
    )
    assert tokens_of(events) == "Yes."
    assert record_of(events) == [], (
        "an answer without tool calls or reasoning has no record"
    )


async def test_answer_without_tools_keeps_its_reasoning(server):
    """An answer that reasoned has a record of its text with its reasoning items."""
    server.script(
        lambda body: responses_stream(
            reasoning_item("", encrypted="enc-x"), message_item("Hello.")
        )
    )
    config = make_config(server.base_url)
    tool_record = record_of(await collect(config, [QUESTION], server, tools=TOOLS))
    assert len(tool_record) == 1 and tool_record[0]["content"] == "Hello.", tool_record
    assert [item["type"] for item in tool_record[0][RESPONSES_KEY]["items"]] == [
        "reasoning",
        "message",
    ]
    # Edited: the reasoning that led to the old text goes with it
    assert with_text(tool_record, "Hi.") == []


async def test_reasoning_only_to_its_model(server):
    """Another model (or provider) gets the messages rebuilt, without the reasoning."""
    server.script(turn1, turn2)
    config = make_config(server.base_url)
    tool_record = record_of(await collect(config, [QUESTION], server, tools=TOOLS))
    follow_up = {"role": "user", "content": "And now?"}

    def other_model(body):
        assert not [
            item for item in body["input"] if item.get("type") == "reasoning"
        ], body["input"]
        assert body["input"] == [
            SYSTEM,
            QUESTION,
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "lookup",
                "arguments": '{"key": "alpha"}',
            },
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"key": "alpha", "value": "value-of-alpha"}',
            },
            {"role": "assistant", "content": "Alpha is value-of-alpha."},
            follow_up,
        ], body["input"]
        return responses_stream(message_item("Done."))

    for other in (
        make_config(server.base_url, model_id="fake-astra-2"),
        make_config(server.base_url, provider_name="Other host"),
    ):
        server.script(other_model)
        events = await collect(
            other, [QUESTION, *tool_record, follow_up], server, tools=TOOLS
        )
        assert tokens_of(events) == "Done."


async def test_changed_text_replaces_the_kept_message(server):
    """An edited or cut text goes back in place of the kept message items; reasoning and calls stay."""
    commentary = message_item("Let me look.", phase="commentary", id="msg_0")

    def first(body):
        return responses_stream(REASONING_1, commentary, CALL_1)

    def second(body):
        assert body["input"][-3] == kept(commentary), body["input"]
        return responses_stream(REASONING_2, ANSWER_2)

    server.script(first, second)
    config = make_config(server.base_url)
    events = await collect(config, [QUESTION], server, tools=TOOLS)
    assert tokens_of(events) == "Let me look.\n\nAlpha is value-of-alpha."
    tool_record = record_of(events)
    assert tool_record[0]["content"] == "Let me look."

    # Edited answer: the text between the calls goes, the calls and their reasoning stay
    edited = with_text(tool_record, "Alpha: found.")
    assert edited[0][RESPONSES_KEY]["items"] == [kept(REASONING_1), kept(CALL_1)], (
        edited[0]
    )
    assert RESPONSES_KEY not in edited[-1] and edited[-1]["content"] == "Alpha: found."

    # The final text cut to the history's limit: the reasoning goes back, then the cut text
    long_answer = message_item("x" * 300)
    server.script(lambda body: responses_stream(REASONING_2, long_answer))
    answer = record_of(await collect(config, [QUESTION], server, tools=TOOLS))[0]
    cut = capped_message(answer, 20)
    assert (
        cut["content"] != answer["content"]
        and cut[RESPONSES_KEY] == answer[RESPONSES_KEY]
    )
    follow_up = {"role": "user", "content": "Shorter?"}

    def after_cut(body):
        assert body["input"] == [
            SYSTEM,
            QUESTION,
            kept(REASONING_2),
            {"role": "assistant", "content": cut["content"]},
            follow_up,
        ], body["input"]
        return responses_stream(message_item("Yes."))

    server.script(after_cut)
    await collect(config, [QUESTION, cut, follow_up], server, tools=TOOLS)


async def test_undecryptable_reasoning_is_left_out(server):
    """Reasoning the provider can't decrypt (another account's): the request once more without it."""
    server.script(turn1, turn2)
    config = make_config(server.base_url)
    tool_record = record_of(await collect(config, [QUESTION], server, tools=TOOLS))
    server.reset()
    follow_up = {"role": "user", "content": "Again?"}

    def refuse(body):
        assert [item for item in body["input"] if item.get("type") == "reasoning"]
        return HTTPError(
            400,
            {
                "error": {
                    "message": "The encrypted content for item rs_1 could not be verified.",
                    "type": "invalid_request_error",
                    "param": None,
                    "code": "invalid_encrypted_content",
                }
            },
        )

    def without_reasoning(body):
        assert not [
            item for item in body["input"] if item.get("type") == "reasoning"
        ], body["input"]
        assert kept(CALL_1) in body["input"] and kept(ANSWER_2) in body["input"], body[
            "input"
        ]
        return responses_stream(message_item("Again."))

    server.script(refuse, without_reasoning)
    events = await collect(
        config, [QUESTION, *tool_record, follow_up], server, tools=TOOLS
    )
    assert tokens_of(events) == "Again." and len(server.requests) == 2

    # Any other 400 is not retried
    server.reset()
    server.script(
        lambda body: HTTPError(
            400,
            {
                "error": {
                    "message": "Bad tool",
                    "type": "invalid_request_error",
                    "param": None,
                    "code": "invalid_value",
                }
            },
        )
    )
    try:
        await collect(config, [QUESTION, *tool_record, follow_up], server, tools=TOOLS)
        raise AssertionError("expected the 400")
    except AssertionError:
        raise
    except Exception as e:
        assert "Bad tool" in str(e) and len(server.requests) == 1, e


async def test_images(server):
    """A tool result's images go into its output; a user message's images become input_image parts."""
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}

    async def show() -> ToolText:
        return ToolText("The image:", images=[image])

    tools = ToolRegistry(
        [
            Tool(
                name="show",
                description="Show the image",
                parameters={"type": "object", "properties": {}},
                func=show,
            )
        ]
    )

    def first(body):
        assert body["input"][1] == {
            "role": "user",
            "content": [
                {"type": "input_text", "text": "What is this?"},
                {"type": "input_image", "image_url": "data:image/png;base64,AAAA"},
            ],
        }, body["input"][1]
        return responses_stream(function_call_item("call_9", "show", "{}"))

    def second(body):
        assert body["input"][-1] == {
            "type": "function_call_output",
            "call_id": "call_9",
            "output": [
                {"type": "input_text", "text": "The image:"},
                {"type": "input_image", "image_url": "data:image/png;base64,AAAA"},
            ],
        }, body["input"][-1]
        assert not [item for item in body["input"] if item.get("role") == "user"][1:], (
            "no extra user message"
        )
        return responses_stream(message_item("A fox."))

    server.script(first, second)
    question = {
        "role": "user",
        "content": [{"type": "text", "text": "What is this?"}, image],
    }
    events = await collect(
        make_config(server.base_url), [question], server, tools=tools
    )
    assert tokens_of(events) == "A fox."
    result = record_of(events)[1]
    assert result["content"] == "The image:\n\n" + images_note(1), result


async def test_cut_off_refused_and_failed(server):
    """The output limit, a refusal and a failed response."""
    server.script(
        lambda body: responses_stream(
            message_item("Partial"), status="incomplete", reason="max_output_tokens"
        )
    )
    config = make_config(server.base_url)
    events = await collect(config, [QUESTION], server, tools=TOOLS)
    assert tokens_of(events) == "Partial" + TRUNCATED_NOTE

    refusal = {
        "type": "message",
        "id": "msg_r",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "refusal", "refusal": "I can't help with that."}],
    }
    server.script(
        lambda body: [
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**refusal, "content": []},
                "sequence_number": 0,
            },
            {
                "type": "response.refusal.delta",
                "item_id": "msg_r",
                "output_index": 0,
                "content_index": 0,
                "delta": "I can't help with that.",
                "sequence_number": 1,
            },
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": refusal,
                "sequence_number": 2,
            },
            {
                "type": "response.completed",
                "response": response_object(refusal),
                "sequence_number": 3,
            },
        ]
    )
    events = await collect(config, [QUESTION], server, tools=TOOLS)
    assert tokens_of(events) == "I can't help with that.", tokens_of(events)

    server.script(
        turn1,
        lambda body: [
            {
                "type": "response.created",
                "response": {"id": "resp_fake", "status": "in_progress"},
                "sequence_number": 0,
            },
            {
                "type": "response.failed",
                "sequence_number": 1,
                "response": {
                    "id": "resp_fake",
                    "object": "response",
                    "status": "failed",
                    "output": [],
                    "error": {"code": "server_error", "message": "The model broke"},
                },
            },
        ],
    )
    events = []
    try:
        async for event in run_agent(
            config,
            [QUESTION],
            system_prompt="s",
            tools=TOOLS,
            client=create_openai_client(config).with_options(max_retries=0),
        ):
            events.append(event)
        raise AssertionError("expected the failure")
    except ResponseFailed as e:
        assert "The model broke" in str(e), e
    assert [kind for kind, _ in events][-2:] == ["tool_record", "usage"]
    assert [m["role"] for m in record_of(events)] == ["assistant", "tool"], (
        "the tool that ran is on record"
    )


async def test_last_call_without_tools(server):
    """At the step limit, the last call sends tool_choice none."""

    def again(body):
        return responses_stream(
            function_call_item("call_2", "lookup", '{"key": "beta"}')
        )

    def last(body):
        assert body["tool_choice"] == "none", body.get("tool_choice")
        assert body["input"][-1] == {"role": "user", "content": STEP_LIMIT_NOTE}, body[
            "input"
        ][-1]
        return responses_stream(message_item("Enough."))

    server.script(turn1, again, last)
    events = await collect(
        make_config(server.base_url), [QUESTION], server, tools=TOOLS, max_steps=3
    )
    assert tokens_of(events) == "Enough."


async def test_complete(server):
    """One call without streaming, summaries or the encrypted reasoning."""

    def answer(body):
        assert "stream" not in body and "include" not in body and "tools" not in body, (
            body
        )
        assert body["reasoning"] == {"effort": "low"} and body["store"] is False, body
        assert body["input"][0] == {"role": "developer", "content": "Title it."}, body
        assert body["max_output_tokens"] == 50, body
        return response_object(
            reasoning_item(""),
            message_item("A Title"),
            input_tokens=12,
            output_tokens=8,
        )

    server.script(answer)
    config = make_config(server.base_url, reasoning_effort="low")
    text, usage = await complete(
        config,
        [QUESTION],
        system_prompt="Title it.",
        max_output_tokens=50,
        client=create_openai_client(config),
    )
    assert text == "A Title" and (usage.input_tokens, usage.output_tokens) == (12, 8), (
        text,
        usage,
    )
    assert server.paths[-1].endswith("/responses")


async def test_estimates_and_other_apis():
    """Kept reasoning counts with the tokens it had; Chat Completions never sends the kept items."""
    message = {
        "role": "assistant",
        "content": "abc",
        REASONING_TOKENS_KEY: 120,
        RESPONSES_KEY: {"model": "m", "provider": "p", "items": [kept(REASONING_1)]},
    }
    assert message_tokens(message) == 1 + 120
    chat = make_config("http://127.0.0.1:1/v1", api="chat_completions")
    assert prepare_messages(chat, [message], None) == [
        {"role": "assistant", "content": "abc"}
    ]


TESTS = [
    test_tool_loop_with_reasoning,
    test_next_turn_starts_with_the_last_request,
    test_answer_without_tools_keeps_its_reasoning,
    test_reasoning_only_to_its_model,
    test_changed_text_replaces_the_kept_message,
    test_undecryptable_reasoning_is_left_out,
    test_images,
    test_cut_off_refused_and_failed,
    test_last_call_without_tools,
    test_complete,
    test_estimates_and_other_apis,
]


async def main() -> int:
    failures = 0
    with FakeOpenAIServer() as server:
        for test in TESTS:
            server.reset()
            try:
                if "server" in test.__code__.co_varnames[: test.__code__.co_argcount]:
                    await test(server)
                else:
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
