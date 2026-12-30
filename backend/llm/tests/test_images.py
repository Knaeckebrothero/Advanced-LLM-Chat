"""
Offline tests of the images of a request (backend/llm/images.py), against the fake server.

    python -m backend.llm.tests.test_images

Covers: the captions named images are sent after (in user messages, in the message that carries the
images of tool results on Chat Completions, in Claude's tool results and on the Responses API), the
limit of images per request (the oldest left out in chunks of half the limit, notes
that name the file and count as images, the same messages for the same history), reading the
limit a provider names when it refuses a request (Arkane, vLLM, OVH, Mistral), tool records that
keep a result's images as references to their files, requests without the runtime-only keys of
parts, and the agent loop: each model call with at most the model's images, the history of the
answer (and its record) with all of them, one more try with the limit a provider named, which the
process keeps. Also what each API gets of a recording.
"""

import asyncio
import json
import sys
import traceback
from dataclasses import replace

from backend.llm import images
from backend.llm.agent_loop import run_agent
from backend.llm.client import create_openai_client
from backend.llm.common import UNHEARD
from backend.llm.anthropic_chat import _user_blocks
from backend.llm.images import (
    IMAGE_FILE_KEY,
    IMAGE_FILE_TYPE,
    LEFT_OUT_KEY,
    count_images,
    image_caption,
    image_limit,
    limit_images,
    refused_image_limit,
)
from backend.llm.openai_chat import TOOL_IMAGES_NOTE, prepare_messages
from backend.llm.openai_responses import _input_content
from backend.llm.tests.fake_openai_server import (
    FakeOpenAIServer,
    HTTPError,
    chunk,
    tool_call_delta,
    usage_chunk,
)
from backend.llm.tool_record import images_note, record
from backend.llm.tools import Tool, ToolRegistry, ToolText
from backend.llm.types import KIND_OPENAI_COMPATIBLE, ModelConfig

DATA_URL = "data:image/png;base64,iVBORw0KGgo="


def image(number: int, **info) -> dict:
    return {
        "type": "image_url",
        "image_url": {"url": DATA_URL},
        IMAGE_FILE_KEY: {"id": f"file_{number}", "name": f"pic-{number}.png", **info},
    }


def user_with(*numbers: int, text: str = "Look") -> dict:
    return {
        "role": "user",
        "content": [{"type": "text", "text": text}, *(image(n) for n in numbers)],
    }


def kept_ids(messages: list[dict]) -> list[str]:
    return [
        part[IMAGE_FILE_KEY]["id"]
        for message in messages
        if isinstance(message.get("content"), list)
        for part in message["content"]
        if images.is_image(part)
    ]


def notes(messages: list[dict]) -> list[str]:
    return [
        part["text"]
        for message in messages
        if isinstance(message.get("content"), list)
        for part in message["content"]
        if isinstance(part, dict) and part.get(LEFT_OUT_KEY)
    ]


def make_config(base_url: str, **overrides) -> ModelConfig:
    config = ModelConfig(
        id=None,
        display_name="Fake Kimi",
        model_id="fake-images",
        provider_id=1,
        provider_name="Fake",
        kind=KIND_OPENAI_COMPATIBLE,
        base_url=base_url,
        api_key="test",
        supports_tools=True,
        supports_vision=True,
    )
    return replace(config, **overrides)


def sent_images(body: dict) -> int:
    return sum(
        1
        for message in body["messages"]
        if isinstance(message.get("content"), list)
        for part in message["content"]
        if part.get("type") == "image_url"
    )


def answer(text: str = "Done.") -> list:
    return [chunk(content=text), chunk(finish_reason="stop"), usage_chunk(10, 2)]


async def test_oldest_images_are_left_out_in_chunks():
    for total, kept in ((20, 20), (21, 11), (30, 20), (31, 11), (45, 15)):
        messages = [user_with(*range(total))]
        limited = limit_images(messages, 20)
        assert count_images(limited) == kept, (total, count_images(limited))
        assert kept_ids(limited) == [f"file_{n}" for n in range(total - kept, total)], (
            total,
            kept_ids(limited),
        )
        assert len(notes(limited)) == total - kept
        assert count_images(messages) == total, (
            "the messages themselves are not changed"
        )
    assert (
        limit_images([user_with(*range(25))], None)[0]["content"][-1]["type"]
        == "image_url"
    )
    limited = limit_images([user_with(*range(25))], 20, read_file=True)
    first = notes(limited)[0]
    assert (
        first
        == "[pic-0.png is left out here: this model gets at most 20 images per request. read_file shows it again.]"
    ), first
    assert "read_file" not in notes(limit_images([user_with(*range(25))], 20))[0]


async def test_same_history_gives_the_same_request():
    # Over several messages and tool results, oldest first; once more on its own result: no change
    messages = [
        user_with(0, 1, 2),
        {"role": "assistant", "content": "Ok."},
        user_with(3, 4, 5, 6),
        {
            "role": "tool",
            "tool_call_id": "c1",
            "content": [{"type": "text", "text": "r"}, image(7), image(8)],
        },
    ]
    limited = limit_images(messages, 4)  # 9 images: 6 left out (3 chunks of 2), 3 kept
    assert kept_ids(limited) == ["file_6", "file_7", "file_8"], kept_ids(limited)
    assert limit_images(limited, 4) == limited
    # A request built from a history whose oldest images were left out before: the notes count, so the
    # agent loop's next call, with two more images, leaves out the next chunk and no more
    later = limited + [
        {
            "role": "tool",
            "tool_call_id": "c2",
            "content": [{"type": "text", "text": "r"}, image(9), image(10)],
        }
    ]
    direct = limit_images(messages + later[len(messages) :], 4)
    assert limit_images(later, 4) == direct, (
        kept_ids(limit_images(later, 4)),
        kept_ids(direct),
    )
    assert kept_ids(direct) == ["file_8", "file_9", "file_10"], kept_ids(direct)
    # A part of an image and a PDF's page are named as such
    named = limit_images(
        [
            user_with(1),
            {
                "role": "user",
                "content": [
                    {
                        "type": IMAGE_FILE_TYPE,
                        IMAGE_FILE_KEY: {"id": "file_2", "name": "plan.pdf", "page": 3},
                    },
                    image(4, region=[0, 0, 0.5, 0.5]),
                ],
            },
        ],
        1,
    )
    assert [note.split(" is left out")[0] for note in notes(named)] == [
        "[pic-1.png",
        "[page 3 of plan.pdf",
    ], notes(named)


class Refused(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


async def test_limit_a_provider_names():
    texts = {
        20: "Error code: 400 - {'error': {'message': 'BadRequestError: OpenAIException - At most 20 images are supported "
        "per request. Drop older images from the conversation history or start a new conversation.'}}",
        999: "BadRequestError: NebiusException - At most 999 image(s) may be provided in one prompt. (parameter=image)",
        10: 'BadRequestError: OvhcloudException - {"message":"At most 10 image(s) may be provided in one prompt."}',
        8: 'BadRequestError: MistralException - {\\"object\\":\\"error\\",\\"message\\":\\"Total number of images exceeds '
        'the maximum allowed of 8.\\",\\"type\\":\\"invalid_request_invalid_args\\"}',
    }
    for limit, text in texts.items():
        assert refused_image_limit(Refused(text), 1000) == limit, text
        assert refused_image_limit(Refused(text), limit) is None, (
            "not the reason when the request had no more"
        )
    assert refused_image_limit(Refused(texts[20], status_code=500), 30) is None
    assert (
        refused_image_limit(Refused("reasoning_effort none is not supported"), 30)
        is None
    )
    assert refused_image_limit(RuntimeError(texts[20]), 30) is None


async def test_record_keeps_images_as_references():
    calls = [
        {
            "id": "c1",
            "type": "function",
            "function": {"name": "read_file", "arguments": "{}"},
        }
    ]
    messages = [
        {"role": "assistant", "content": "", "tool_calls": calls},
        {
            "role": "tool",
            "tool_call_id": "c1",
            "content": [
                {"type": "text", "text": "pic-1.png. The image follows."},
                image(1, width=800, height=600),
                {"type": "image_url", "image_url": {"url": DATA_URL}},
            ],
        },  # An image that names no file
    ]
    kept = record(messages, "A fox.")
    content = kept[1]["content"]
    assert content == [
        {"type": "text", "text": "pic-1.png. The image follows.\n\n" + images_note(1)},
        {
            "type": IMAGE_FILE_TYPE,
            IMAGE_FILE_KEY: {
                "id": "file_1",
                "name": "pic-1.png",
                "width": 800,
                "height": 600,
            },
        },
    ], content
    assert "base64" not in json.dumps(kept), "no image data in a stored record"
    # Without a file: the note only, as before
    plain = record(
        [
            messages[0],
            {
                **messages[1],
                "content": [
                    {"type": "text", "text": "r"},
                    {"type": "image_url", "image_url": {"url": DATA_URL}},
                ],
            },
        ]
    )
    assert plain[1]["content"] == "r\n\n" + images_note(1), plain[1]["content"]


async def test_requests_have_no_runtime_keys():
    messages = limit_images(
        [
            user_with(1, 2, 3),
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "c1",
                "content": [{"type": "text", "text": "r"}, image(4)],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": IMAGE_FILE_TYPE,
                        IMAGE_FILE_KEY: {"id": "file_5", "name": "lost.png"},
                    }
                ],
            },
        ],
        2,
    )
    config = make_config("http://unused")
    prepared = prepare_messages(config, messages, "System")
    text = json.dumps(prepared)
    assert (
        '"_file"' not in text
        and LEFT_OUT_KEY not in text
        and IMAGE_FILE_TYPE not in text
    ), text
    assert "[lost.png: not available]" in text
    # Of 5 images (the reference counts) 2 stay: the tool's and the reference, which is sent as a note
    assert (
        sum(
            1
            for message in prepared
            if isinstance(message.get("content"), list)
            for part in message["content"]
            if part.get("type") == "image_url"
        )
        == 1
    )


async def test_each_call_gets_the_models_images():
    async def look(file: str) -> ToolText:
        return ToolText(f"{file}: two images follow.", images=[image(10), image(11)])

    tools = ToolRegistry(
        [
            Tool(
                name="read_file",
                description="Read",
                func=look,
                parameters={
                    "type": "object",
                    "properties": {"file": {"type": "string"}},
                    "required": ["file"],
                },
            )
        ]
    )
    server = FakeOpenAIServer()
    server.script(
        lambda body: [
            chunk(
                tool_calls=[
                    tool_call_delta(
                        0, id="c1", name="read_file", arguments='{"file": "x"}'
                    )
                ]
            ),
            chunk(finish_reason="tool_calls"),
            usage_chunk(10, 2),
        ],
        lambda body: answer(),
    )
    with server:
        config = make_config(server.base_url, max_images=4, model_id="fake-each-call")
        events = [
            event
            async for event in run_agent(
                config,
                [user_with(1, 2, 3)],
                system_prompt="Test",
                tools=tools,
                client=create_openai_client(config),
            )
        ]
    assert not server.errors, server.errors
    # 5 images with a limit of 4: a chunk of 2 is left out
    assert [sent_images(body) for body in server.requests] == [3, 3], [
        sent_images(b) for b in server.requests
    ]
    second = json.dumps(server.requests[1])
    assert (
        "pic-1.png is left out here" in second
        and "pic-2.png is left out here" in second
    )
    assert (
        "read_file shows it again" in second and "pic-3.png is left out" not in second
    )
    # The answer's record keeps both of the tool's images, the limit is only for what a request sends
    kept = next(data for kind, data in events if kind == "tool_record")
    assert [
        part[IMAGE_FILE_KEY]["id"]
        for part in kept[1]["content"]
        if part.get("type") == IMAGE_FILE_TYPE
    ] == ["file_10", "file_11"], kept


async def test_refused_request_is_made_again_with_the_named_limit():
    refusal = {
        "error": {
            "message": "BadRequestError: OpenAIException - At most 2 images are supported per request. "
            "Drop older images from the conversation history or start a new conversation.",
            "type": "invalid_request_error",
            "code": "400",
        }
    }
    server = FakeOpenAIServer()
    server.script(
        lambda body: HTTPError(400, refusal),
        lambda body: answer("Two seen."),
        lambda body: answer(),
    )
    with server:
        config = make_config(server.base_url, model_id="fake-refusing", id=9101)
        events = [
            event
            async for event in run_agent(
                config,
                [user_with(1, 2, 3, 4, 5)],
                system_prompt="Test",
                client=create_openai_client(config),
            )
        ]
        assert "".join(data for kind, data in events if kind == "token") == "Two seen."
        assert [sent_images(body) for body in server.requests] == [5, 2], [
            sent_images(b) for b in server.requests
        ]
        assert image_limit(config) == 2, "the process keeps the limit"
        # The next answer of this model starts with it
        [
            event
            async for event in run_agent(
                config,
                [user_with(1, 2, 3, 4, 5)],
                system_prompt="Test",
                client=create_openai_client(config),
            )
        ]
        assert sent_images(server.requests[2]) == 2
    assert not server.errors, server.errors
    # Any other error is not tried again
    server = FakeOpenAIServer()
    server.script(
        lambda body: HTTPError(
            400, {"error": {"message": "Bad request", "type": "invalid_request_error"}}
        )
    )
    with server:
        config = make_config(server.base_url, model_id="fake-bad", id=9102)
        try:
            [
                event
                async for event in run_agent(
                    config,
                    [user_with(1, 2, 3)],
                    system_prompt="Test",
                    client=create_openai_client(config),
                )
            ]
            raise AssertionError("the error should propagate")
        except Exception as e:
            assert "Bad request" in str(e), e
        assert len(server.requests) == 1


async def test_images_are_sent_after_their_captions():
    assert (
        image_caption(
            {
                "id": "f",
                "name": "photo.jpg",
                "width": 1568,
                "height": 1176,
                "full_width": 4000,
                "full_height": 3000,
            }
        )
        == "[Image: photo.jpg, 4000×3000 px, you see it at 1568×1176]"
    )
    assert (
        image_caption({"id": "f", "name": "fox.png", "width": 800, "height": 600})
        == "[Image: fox.png, 800×600 px]"
    )
    assert (
        image_caption(
            {
                "id": "f",
                "name": "fox.png",
                "region": [0.5, 0, 1, 0.5],
                "width": 1024,
                "height": 768,
            }
        )
        == "[Image: a part of fox.png, you see it at 1024×768]"
    )
    assert (
        image_caption({"id": "f", "name": "plan.pdf", "page": 2})
        == "[Image: page 2 of plan.pdf]"
    )
    assert image_caption({}) is None and image_caption({"id": "f"}) is None

    config = make_config("http://unused")
    named = image(1, width=800, height=600)
    plain = {"type": "image_url", "image_url": {"url": DATA_URL}}
    calls = [
        {
            "id": f"c{n}",
            "type": "function",
            "function": {"name": "read_file", "arguments": "{}"},
        }
        for n in (2, 3)
    ]
    prepared = prepare_messages(
        config,
        [
            {
                "role": "user",
                "content": [{"type": "text", "text": "Look"}, named, plain],
            },
            {"role": "assistant", "content": "", "tool_calls": calls},
            {
                "role": "tool",
                "tool_call_id": "c2",
                "content": [{"type": "text", "text": "pic-2.png follows."}, image(2)],
            },
            {
                "role": "tool",
                "tool_call_id": "c3",
                "content": [{"type": "text", "text": "pic-3.png follows."}, image(3)],
            },
        ],
        None,
    )
    user, _, first, second, images = prepared
    assert user["content"] == [
        {"type": "text", "text": "Look"},
        {"type": "text", "text": "[Image: pic-1.png, 800×600 px]"},
        {"type": "image_url", "image_url": {"url": DATA_URL}},
        plain,
    ], user["content"]
    # The tool messages keep their text only; the images follow in one message, each after its name
    assert (first["content"], second["content"]) == (
        "pic-2.png follows.",
        "pic-3.png follows.",
    )
    assert [part.get("text") for part in images["content"]] == [
        TOOL_IMAGES_NOTE,
        "[Image: pic-2.png]",
        None,
        "[Image: pic-3.png]",
        None,
    ], images["content"]
    # Claude and the Responses API: the caption before the image, where the image is
    assert [block["type"] for block in _user_blocks([named])] == ["text", "image"]
    assert _user_blocks([named])[0]["text"] == "[Image: pic-1.png, 800×600 px]"
    assert [item["type"] for item in _input_content([named])] == [
        "input_text",
        "input_image",
    ]


async def test_audio():
    """A recording goes as each API takes it; where it can't go, the model is told so."""
    sound = {"type": "input_audio", "input_audio": {"data": "QUJD", "format": "mp3"}}
    question = {"role": "user", "content": [{"type": "text", "text": "Hm?"}, sound]}
    result = {
        "role": "tool",
        "tool_call_id": "a",
        "content": [{"type": "text", "text": "The sound:"}, sound],
    }
    # Chat Completions takes it from the user, but not from a tool
    chat = prepare_messages(make_config("http://unused"), [question, result], None)
    assert chat[0]["content"] == question["content"], chat
    assert chat[1]["content"] == f"The sound:\n{UNHEARD}", chat
    assert len(chat) == 2, chat
    assert _input_content(result["content"])[1] == {
        "type": "input_audio",
        "audio_url": "data:audio/mpeg;base64,QUJD",
    }
    assert _user_blocks([sound]) == [{"type": "text", "text": UNHEARD}]


TESTS = [
    test_images_are_sent_after_their_captions,
    test_audio,
    test_oldest_images_are_left_out_in_chunks,
    test_same_history_gives_the_same_request,
    test_limit_a_provider_names,
    test_record_keeps_images_as_references,
    test_requests_have_no_runtime_keys,
    test_each_call_gets_the_models_images,
    test_refused_request_is_made_again_with_the_named_limit,
]


async def main() -> int:
    failures = 0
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
