"""
Offline test of the conversation history builder (OpenAI message format).

    python -m backend.llm.tests.test_history

Uses a fake database and a temporary FILES_DIR: images go to vision models as
image_url parts, those of earlier messages too, text-only models get the
attachment placeholder (so they can call read_file), empty
assistant messages are skipped, regenerating cuts the history at the
message being regenerated, also within the same second, the history is
cut to the newest messages that fit the model's context window,
attachments of files the conversation's owner didn't upload are left out,
system messages become instructions in the system prompt instead, and an
answer that called tools goes back with its tool calls and their results
(its tool record): whole or not at all, with long results cut, its images
again (a note for a text-only model or a file of another user). Images:
at most a model's images per request, the oldest left out with a note, an
upload scaled like a tool's image (or as it was with scale_uploads off),
counted by its size.
"""

import asyncio
import json
import os
import sys
import tempfile
import traceback

from backend import config as settings
from backend.config import DEFAULT_CONTEXT_WINDOW
from backend.llm.images import CAPTION_TOKENS
from backend.llm.prompts import INSTRUCTIONS_HEADING, with_instructions
from backend.llm.smoke_test import _png
from backend.llm.types import ModelConfig
from backend.services import file_utils
from backend.services.conversation_history import (
    CHARS_PER_TOKEN,
    ConversationHistoryBuilder,
    OUTPUT_RESERVE,
    RESULT_CUT_NOTE,
    TOOL_RECORD_KEY,
    entry_tokens,
    estimate_tokens,
    history_token_budget,
)

# The config is loaded before this module runs, so point the file lookup at a temporary directory
FILES_DIR = tempfile.mkdtemp(prefix="history-test-")
file_utils.FILES_DIR = FILES_DIR


# Who uploaded which file; the conversations belong to user 1
FILE_OWNERS = {
    "img1": 1,
    "img2": 1,
    "img3": 2,
    "img4": 1,
    "img5": 1,
    "img6": 1,
    "big1": 1,
}


class FakeDB:
    """
    get_messages_by_conversation, with the real query's filters (ties in time come
    back unordered), get_system_messages, the owner lookups for conversations and
    files, the tool records of answers ({message id: record}), and no summary.
    """

    def __init__(self, rows, tool_records=None):
        self.rows = rows
        self.tool_records = tool_records or {}

    def get_tool_records(self, conversation_id):
        return self.tool_records

    def get_messages_by_conversation(
        self, conversation_id, before_timestamp=None, limit=30
    ):
        rows = [
            r
            for r in self.rows
            if before_timestamp is None or r["time"] < before_timestamp
        ]
        # ORDER BY time DESC leaves ties unordered; return them in the worst order
        return sorted(rows, key=lambda r: (r["time"], -r["id"]), reverse=True)[:limit]

    def get_system_messages(self, conversation_id, before_id=None):
        return sorted(
            (
                r
                for r in self.rows
                if r["roleName"] == "system"
                and (before_id is None or r["id"] < before_id)
            ),
            key=lambda r: r["id"],
        )

    def get_conversation_owner(self, conversation_id):
        return 1

    def get_conversation_summary(self, conversation_id):
        return None

    def get_fork(self, conversation_id):
        return None  # No side chats here (backend/services/tests/side_chats_test.py)

    def get_owned_file_ids(self, user_id, file_ids):
        return {file_id for file_id in file_ids if FILE_OWNERS.get(file_id) == user_id}


def user(id, time, text, attachments=None):
    content = (
        json.dumps({"content": text, "attachments": attachments})
        if attachments
        else text
    )
    return {
        "id": id,
        "time": time,
        "roleName": "user",
        "content": content,
        "type": "text",
    }


def assistant(id, time, text):
    return {
        "id": id,
        "time": time,
        "roleName": "Assistant",
        "content": text,
        "type": "agent",
    }


def system(id, time, text):
    return {
        "id": id,
        "time": time,
        "roleName": "system",
        "content": text,
        "type": "text",
    }


IMAGE = {
    "fileId": "img1",
    "fileName": "red.png",
    "mimeType": "image/png",
    "fileSize": 100,
}
ROWS = [
    user(1000_000, 1000, "Look at this", [IMAGE]),
    assistant(1000_500, 1000, "It is red."),
    assistant(1001_000, 1001, ""),  # a failed answer without text
    user(1002_000, 1002, "And this one?", [{**IMAGE, "fileId": "img2"}]),
    assistant(1002_400, 1002, "Also red."),  # same second as its question
]


async def test_vision_model_gets_image():
    messages, attachments = await ConversationHistoryBuilder(
        FakeDB(ROWS[:4])
    ).build_history("c", supports_vision=True)
    assert [m["role"] for m in messages] == ["user", "assistant", "user"], messages
    # Every message keeps its image, the earlier one too (docs/files.md, "Images in the history")
    for message, text, file_id in (
        (messages[0], "Look at this", "img1"),
        (messages[2], "And this one?", "img2"),
    ):
        content = message["content"]
        assert content[0] == {"type": "text", "text": text}, content
        assert content[1]["type"] == "image_url" and content[1]["image_url"][
            "url"
        ].startswith("data:image/")
        assert (
            content[1]["_file"]["id"] == file_id
            and content[1]["_file"]["upload"] is True
        ), content[1]["_file"]
    assert len(attachments) == 2


async def test_text_model_gets_placeholder():
    messages, _ = await ConversationHistoryBuilder(FakeDB(ROWS[:4])).build_history(
        "c", supports_vision=False
    )
    latest = messages[2]["content"]
    assert isinstance(latest, str) and "(fileId: img2)" in latest, latest


async def test_regenerate_cuts_at_message():
    builder = ConversationHistoryBuilder(FakeDB(ROWS))
    messages, _ = await builder.build_history(
        "c", before_message=ROWS[4], supports_vision=False
    )
    # The question from the same second is kept, the answer being regenerated is not
    assert messages[-1]["role"] == "user" and messages[-1]["content"].startswith(
        "And this one?"
    ), messages
    assert all(m["content"] != "Also red." for m in messages)


async def test_other_users_files_are_left_out():
    theirs = {**IMAGE, "fileId": "img3", "fileName": "theirs.png"}
    rows = [
        user(900_000, 900, "Earlier", [theirs]),
        assistant(900_500, 900, "Ok."),
        user(901_000, 901, "Mine and theirs", [IMAGE, theirs]),
    ]
    messages, attachments = await ConversationHistoryBuilder(
        FakeDB(rows)
    ).build_history("c", supports_vision=True)
    # img3 exists on disk but belongs to user 2: no image part, no placeholder
    assert (
        "img3" not in messages[0]["content"]
        and "theirs.png" not in messages[0]["content"]
    ), messages[0]
    latest = messages[2]["content"]
    assert [part["type"] for part in latest] == ["text", "image_url"], latest
    assert "img3" not in latest[0]["text"]
    assert [a.file_id for a in attachments] == ["img1"], attachments
    messages, _ = await ConversationHistoryBuilder(FakeDB(rows)).build_history(
        "c", supports_vision=False
    )
    assert (
        "(fileId: img1)" in messages[2]["content"]
        and "img3" not in messages[2]["content"]
    ), messages[2]


async def test_system_messages_become_instructions():
    rows = [
        system(
            800_000, 800, "You are a helpful assistant."
        ),  # e.g. an imported conversation's
        user(800_500, 800, "Hi"),
        assistant(801_000, 801, "Hello!"),
        system(801_500, 801, json.dumps({"content": "  Answer in German.  "})),
        system(801_600, 801, "   "),
        user(802_000, 802, "How are you?"),
        assistant(802_500, 802, "Gut, danke!"),
    ]
    builder = ConversationHistoryBuilder(FakeDB(rows))
    messages, _ = await builder.build_history("c")
    assert [m["role"] for m in messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ], messages
    assert builder.system_instructions("c") == [
        "You are a helpful assistant.",
        "Answer in German.",
    ]
    # Regenerating an answer: only the instructions before it
    assert builder.system_instructions("c", before_message=rows[2]) == [
        "You are a helpful assistant."
    ]
    prompt = with_instructions("Base prompt.", builder.system_instructions("c"))
    assert (
        prompt
        == f"Base prompt.\n\n{INSTRUCTIONS_HEADING}\nYou are a helpful assistant.\n\nAnswer in German."
    ), prompt
    assert with_instructions("Base prompt.", []) == "Base prompt."


def config(**overrides):
    return ModelConfig(
        id=1,
        display_name="Test",
        model_id="test",
        provider_id=1,
        provider_name="Test",
        kind="openai_compatible",
        base_url=None,
        **overrides,
    )


# 30 exchanges of 300 characters each (about 100 tokens per message)
LONG_ROWS = [
    row
    for n in range(30)
    for row in (
        user(2000_000 + n * 1000, 2000 + n, f"Question {n:02d} " + "q" * 288),
        assistant(2000_500 + n * 1000, 2000 + n, f"Answer {n:02d} " + "a" * 290),
    )
]


async def test_history_fits_token_budget():
    builder = ConversationHistoryBuilder(FakeDB(LONG_ROWS))
    everything, _ = await builder.build_history("c", token_budget=None)
    assert len(everything) == 60
    messages, _ = await builder.build_history("c", token_budget=1000)
    # The newest messages that fit, in order, and nothing older than what was dropped
    assert sum(estimate_tokens(m["content"]) for m in messages) <= 1000
    assert len(messages) == 1000 // estimate_tokens(LONG_ROWS[0]["content"]), len(
        messages
    )
    assert messages == everything[-len(messages) :]


async def test_latest_question_survives_tiny_budget():
    rows = LONG_ROWS[:-1]  # ends with an unanswered question
    messages, _ = await ConversationHistoryBuilder(FakeDB(rows)).build_history(
        "c", token_budget=10
    )
    assert len(messages) == 1 and messages[0]["content"].startswith("Question 29"), (
        messages
    )


async def test_budget_from_context_window():
    big = history_token_budget(config(context_window=524288))
    assert big == 524288 - OUTPUT_RESERVE - 52428, big
    # max_output_tokens is reserved for the answer, the system prompt and tools are subtracted
    prompt = "x" * 3000
    assert (
        history_token_budget(
            config(context_window=524288, max_output_tokens=64000), prompt
        )
        == 524288 - 64000 - 52428 - 3000 // CHARS_PER_TOKEN
    )
    # Models without a context window get DEFAULT_CONTEXT_WINDOW, the answer at most a quarter of it
    assert history_token_budget(
        config()
    ) == DEFAULT_CONTEXT_WINDOW - DEFAULT_CONTEXT_WINDOW // 4 - int(
        DEFAULT_CONTEXT_WINDOW * 0.1
    )


def tool_call(call_id, name, arguments="{}"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


# An answer that looked at an image, as the agent loop records it (Kimi's ids)
LOOKED = [
    {
        "role": "assistant",
        "content": "Let me look.",
        "reasoning_content": "The user wants the picture described.",
        "tool_calls": [tool_call("read_file:0", "read_file", '{"file": "fox.png"}')],
    },
    {
        "role": "tool",
        "tool_call_id": "read_file:0",
        "content": "fox.png (image/png). The image follows.",
    },
    {"role": "assistant", "content": "A fox in the snow."},
]
TOOL_ROWS = [
    user(3000_000, 3000, "What is in fox.png?"),
    assistant(3000_500, 3000, "Let me look.\n\nA fox in the snow."),
    user(3001_000, 3001, "Did you really look at it?"),
]


async def test_answer_goes_back_with_its_tool_calls():
    builder = ConversationHistoryBuilder(FakeDB(TOOL_ROWS, {3000_500: LOOKED}))
    messages, _ = await builder.build_history("c")
    assert [m["role"] for m in messages] == [
        "user",
        "assistant",
        "tool",
        "assistant",
        "user",
    ], messages
    assert messages[1:4] == LOOKED, messages[1:4]
    assert all(TOOL_RECORD_KEY not in m for m in messages)
    # Code that reads entries gets the answer's whole text, and its size with the calls and results
    entries, _ = await builder.build_entries("c")
    answer = entries[1][1]
    assert (
        answer["content"] == "Let me look.\n\nA fox in the snow."
        and answer[TOOL_RECORD_KEY] == LOOKED
    )
    assert entry_tokens(answer) > estimate_tokens(answer["content"]) + estimate_tokens(
        LOOKED[1]["content"]
    )

    # Switched off: the answer's text only
    settings.HISTORY_TOOL_CALLS = False
    try:
        messages, _ = await builder.build_history("c")
    finally:
        settings.HISTORY_TOOL_CALLS = True
    assert [m["role"] for m in messages] == ["user", "assistant", "user"], messages
    assert messages[1] == {
        "role": "assistant",
        "content": "Let me look.\n\nA fox in the snow.",
    }


async def test_answer_with_tool_calls_fits_whole_or_not():
    big = [
        {**LOOKED[0]},
        {**LOOKED[1], "content": "r" * 3000},
        LOOKED[2],
    ]  # about 1000 tokens
    rows = [
        *TOOL_ROWS,
        assistant(3001_500, 3001, "Yes."),
        user(3002_000, 3002, "Thanks"),
    ]
    builder = ConversationHistoryBuilder(FakeDB(rows, {3000_500: big}))
    everything, _ = await builder.build_history("c", token_budget=5000)
    assert [m["role"] for m in everything] == [
        "user",
        "assistant",
        "tool",
        "assistant",
        "user",
        "assistant",
        "user",
    ]
    # Too small for the answer with its result: it is left out whole, never a result without its call
    messages, _ = await builder.build_history("c", token_budget=500)
    assert [m["role"] for m in messages] == ["user", "assistant", "user"], messages
    assert messages[0]["content"] == "Did you really look at it?"


async def test_long_tool_results_are_cut_in_later_turns():
    long = [LOOKED[0], {**LOOKED[1], "content": "r" * 50_000}, LOOKED[2]]
    builder = ConversationHistoryBuilder(FakeDB(TOOL_ROWS, {3000_500: long}))
    messages, _ = await builder.build_history("c")
    limit = settings.HISTORY_TOOL_RESULT_CHARS
    assert messages[2]["content"] == "r" * limit + RESULT_CUT_NOTE.format(
        count=50_000 - limit
    ), messages[2]["content"][-200:]
    assert long[1]["content"] == "r" * 50_000, "the stored record is not changed"
    settings.HISTORY_TOOL_RESULT_CHARS = 0
    try:
        messages, _ = await builder.build_history("c")
    finally:
        settings.HISTORY_TOOL_RESULT_CHARS = limit
    assert messages[2]["content"] == "r" * 50_000


async def test_loaded_skills_are_never_cut():
    # A skill the agent loaded (docs/skills.md) goes back whole; another result of the same answer is cut
    limit = settings.HISTORY_TOOL_RESULT_CHARS
    record = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                tool_call("use_skill:0", "use_skill", '{"name": "image-generation"}'),
                tool_call("read_file:1", "read_file", '{"file": "fox.png"}'),
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "use_skill:0",
            "content": "s" * (limit + 5000),
        },
        {
            "role": "tool",
            "tool_call_id": "read_file:1",
            "content": "r" * (limit + 5000),
        },
        {"role": "assistant", "content": "A fox in the snow."},
    ]
    messages, _ = await ConversationHistoryBuilder(
        FakeDB(TOOL_ROWS, {3000_500: record})
    ).build_history("c")
    assert messages[2]["content"] == "s" * (limit + 5000)
    assert messages[3]["content"] == "r" * limit + RESULT_CUT_NOTE.format(count=5000)


async def test_failed_answer_keeps_its_tool_calls():
    # The answer failed after its tool ran: no text, but the model should know the tool ran
    rows = [TOOL_ROWS[0], assistant(3000_500, 3000, ""), TOOL_ROWS[2]]
    messages, _ = await ConversationHistoryBuilder(
        FakeDB(rows, {3000_500: LOOKED[:2]})
    ).build_history("c")
    assert [m["role"] for m in messages] == ["user", "assistant", "tool", "user"], (
        messages
    )


def ref(file_id, **info):
    return {
        "type": "image_file",
        "_file": {"id": file_id, "name": f"{file_id}.png", **info},
    }


async def test_tool_images_come_back():
    # An answer that looked at two images: its record keeps them as references to their files
    record = [
        LOOKED[0],
        {
            **LOOKED[1],
            "content": [
                {"type": "text", "text": "fox.png. The image follows."},
                ref("img1", width=8, height=8),
                ref("img3"),
            ],
        },
        LOOKED[2],
    ]
    builder = ConversationHistoryBuilder(FakeDB(TOOL_ROWS, {3000_500: record}))
    messages, _ = await builder.build_history("c", supports_vision=True)
    content = messages[2]["content"]
    assert content[0]["text"] == "fox.png. The image follows."
    assert content[1]["type"] == "image_url" and content[1]["image_url"][
        "url"
    ].startswith("data:image/")
    assert content[1]["_file"]["id"] == "img1"
    assert content[2] == {"type": "text", "text": "[img3.png: not available]"}, (
        "another user's file"
    )
    messages, _ = await builder.build_history("c", supports_vision=False)
    assert messages[2]["content"][1] == {
        "type": "text",
        "text": "[img1.png: an image, which this model doesn't see]",
    }
    # Its tokens are counted by the size the model gets
    entries, _ = await builder.build_entries("c", supports_vision=True)
    assert entry_tokens(entries[1][1]) >= 1 + estimate_tokens(LOOKED[0]["content"])


async def test_history_keeps_the_models_images():
    rows = [
        user(4000_000, 4000, "First", [{**IMAGE, "fileId": f"img{n}"} for n in (1, 2)]),
        assistant(4000_500, 4000, "Two."),
        user(
            4001_000, 4001, "More", [{**IMAGE, "fileId": f"img{n}"} for n in (4, 5, 6)]
        ),
    ]
    builder = ConversationHistoryBuilder(FakeDB(rows))
    messages, _ = await builder.build_history("c", supports_vision=True)
    assert (
        sum(
            1
            for m in messages
            if isinstance(m["content"], list)
            for p in m["content"]
            if p["type"] == "image_url"
        )
        == 5
    )
    # At most 4 (a chunk of 2 goes): the first message's two images become notes that name them
    messages, _ = await builder.build_history("c", supports_vision=True, max_images=4)
    first = messages[0]["content"]
    assert [part["type"] for part in first] == ["text", "text", "text"], first
    assert (
        first[1]["text"]
        == "[red.png is left out here: this model gets at most 4 images per request.]"
    ), first[1]
    assert [
        part["_file"]["id"]
        for part in messages[2]["content"]
        if part["type"] == "image_url"
    ] == ["img4", "img5", "img6"]


async def test_uploads_are_scaled_for_the_model():
    big = {
        "fileId": "big1",
        "fileName": "photo.png",
        "mimeType": "image/png",
        "fileSize": 1000,
    }
    rows = [user(5000_000, 5000, "A photo", [big])]
    builder = ConversationHistoryBuilder(FakeDB(rows))
    entries, _ = await builder.build_entries("c", supports_vision=True)
    info = entries[0][1]["content"][1]["_file"]
    assert (info["width"], info["height"]) == (1568, 1045), info
    assert (info["full_width"], info["full_height"]) == (3000, 2000), info
    assert (
        entry_tokens(entries[0][1])
        == estimate_tokens("A photo") + -(-1568 * 1045 // 750) + CAPTION_TOKENS
    )
    messages, _ = await builder.build_history("c", supports_vision=True)
    from PIL import Image
    import base64, io

    url = messages[0]["content"][1]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,"), url[:40]
    with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))) as sent:
        assert sent.size == (1568, 1045), sent.size
    assert os.path.isfile(os.path.join(FILES_DIR, "big1_model.jpg")), (
        "the scaled copy is kept"
    )
    # scale_uploads off: as it was uploaded
    messages, _ = await builder.build_history(
        "c", supports_vision=True, scale_uploads=False
    )
    url = messages[0]["content"][1]["image_url"]["url"]
    with open(os.path.join(FILES_DIR, "big1.png"), "rb") as f:
        assert base64.b64decode(url.split(",", 1)[1]) == f.read()
    assert messages[0]["content"][1]["_file"]["width"] == 3000


TESTS = [
    test_vision_model_gets_image,
    test_text_model_gets_placeholder,
    test_regenerate_cuts_at_message,
    test_other_users_files_are_left_out,
    test_system_messages_become_instructions,
    test_history_fits_token_budget,
    test_latest_question_survives_tiny_budget,
    test_budget_from_context_window,
    test_answer_goes_back_with_its_tool_calls,
    test_answer_with_tool_calls_fits_whole_or_not,
    test_long_tool_results_are_cut_in_later_turns,
    test_loaded_skills_are_never_cut,
    test_failed_answer_keeps_its_tool_calls,
    test_tool_images_come_back,
    test_history_keeps_the_models_images,
    test_uploads_are_scaled_for_the_model,
]


async def main() -> int:
    for file_id in ("img1", "img2", "img3", "img4", "img5", "img6"):
        with open(os.path.join(FILES_DIR, f"{file_id}.png"), "wb") as f:
            f.write(_png(8, 8, (255, 0, 0)))
    with open(os.path.join(FILES_DIR, "big1.png"), "wb") as f:
        f.write(_png(3000, 2000, (0, 128, 255)))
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
