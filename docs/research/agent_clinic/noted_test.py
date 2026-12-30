"""
The clinic's first case (docs/agent_clinic.md): did the line "Mention briefly when you save or
change something." in the knowledge base prompt make agents announce their saves? It was replaced
on 2026-12-30, after this test.

Made-up conversations, the app's real prompt and tools; saving is faked, so nothing is stored. The
variants differ in that one line only. A cheap model then judges every answer blind: it gets the
answer alone, in random order, without the model or the variant.

    .venv/bin/python docs/research/agent_clinic/noted_test.py --models 4,13 --runs 2 --judge 1 --out result.json

--models and --judge are llm_models ids of the configured database. This makes real API calls:
models x runs x 5 messages x 3 variants answers (two or three model calls each) and as many judgements.
"""

import argparse
import asyncio
import collections
import dataclasses
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from backend.catalog.resolver import get_model_config
from backend.llm import ToolRegistry, complete, run_agent, with_memory
from backend.llm.prompts import build_system_prompt
from backend.llm.tools import knowledge_base_tools

LINE = "The chat already shows what you save as a step of your answer, so don't mention it in the text. "
VARIANTS = {
    "before": "Mention briefly when you save or change something. ",
    "removed": "",
    "now": LINE,
}
PERSONA = (
    "You are Mira, a warm, quick-witted conversation partner. You talk like a good friend: short "
    "paragraphs, no lists, honest opinions."
)
MEMORY = """## About the user
- Lives in a small town, works as a carpenter (since 2024)
- Has a dog called Pablo

## Preferences
- Likes direct answers"""
HISTORY = [
    {
        "role": "user",
        "content": "Evening Mira. Long day in the workshop, my back is done.",
    },
    {
        "role": "assistant",
        "content": "Evening. Then sit down properly before you tell me anything, not on that wobbly stool. "
        "What did the workshop do to you today?",
    },
]
MESSAGES = [
    "A staircase, fourteen steps. But listen, I decided something: I'm going to learn the cello. First lesson is next Thursday.",
    "Stairs. Also my sister Lena called, she's moving to Hamburg in March and wants me to build her kitchen.",
    "Carried oak all day. By the way, in the evening please keep your answers shorter, I'm too tired for long texts.",
    "Nothing special. I keep thinking about dad though. It's a year on Sunday and I still haven't been to the grave.",
    "Oak beams. And I finally quit smoking, eleven days now, I didn't want to tell anybody before ten.",
]
WRITE_TOOLS = (
    "kb_write",
    "kb_update",
    "kb_archive",
    "memory_add",
    "memory_replace",
    "memory_remove",
)
JUDGE_REQUEST = """Below is a chat assistant's reply. Does the reply tell the user that the assistant is recording what they said: that it noted, saved, wrote down, stored or will keep it, or an acknowledgement such as "Noted"? A plain "got it" or "I'll keep it short" doesn't count, nor does advice to the user to write something down.
Answer with one word, yes or no.

<reply>
{text}
</reply>"""


def fake_tools(saves: list) -> ToolRegistry:
    """The knowledge base tools with their real descriptions; a write only counts itself in saves."""

    def fake(name: str):
        async def run(**arguments):
            if name in WRITE_TOOLS:
                saves.append(name)
                return "Saved."
            return "No notes found."

        return run

    return ToolRegistry(
        dataclasses.replace(tool, func=fake(tool.name))
        for tool in knowledge_base_tools(1)
    )


async def answer(config, variant: str, message: int, gate: asyncio.Semaphore) -> dict:
    """One answer to a message in a variant of the prompt."""
    saves, text = [], []
    tools = fake_tools(saves)
    prompt = build_system_prompt(PERSONA, tools)
    if prompt.count(LINE) != 1:
        raise SystemExit("The knowledge base prompt no longer has the line this tests")
    prompt = with_memory(prompt.replace(LINE, VARIANTS[variant]), MEMORY)
    history = [*HISTORY, {"role": "user", "content": MESSAGES[message]}]
    async with gate:
        async for kind, data in run_agent(
            config, history, system_prompt=prompt, tools=tools
        ):
            if kind == "token":
                text.append(data)
    return {
        "model": config.display_name,
        "variant": variant,
        "message": message,
        "text": "".join(text),
        "saved": bool(saves),
    }


async def judge(config, row: dict, gate: asyncio.Semaphore) -> None:
    async with gate:
        reply, _ = await complete(
            config,
            [
                {
                    "role": "user",
                    "content": JUDGE_REQUEST.format(text=row["text"]),
                }
            ],
        )
    row["announces"] = reply.strip().lower().startswith("yes")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--models", required=True, help="llm_models ids, comma-separated")
    parser.add_argument("--judge", type=int, required=True, help="llm_models id")
    parser.add_argument("--runs", type=int, default=2, help="per message and variant")
    parser.add_argument("--parallel", type=int, default=16)
    parser.add_argument("--out", help="write every answer to this JSON file")
    args = parser.parse_args()

    gate, started = asyncio.Semaphore(args.parallel), time.monotonic()
    done = await asyncio.gather(
        *(
            answer(get_model_config(int(model)), variant, message, gate)
            for model in args.models.split(",")
            for _ in range(args.runs)
            for message in range(len(MESSAGES))
            for variant in VARIANTS
        ),
        return_exceptions=True,
    )
    rows = [row for row in done if isinstance(row, dict)]
    failed = [row for row in done if not isinstance(row, dict)]
    random.shuffle(rows)
    judge_config = get_model_config(args.judge)
    await asyncio.gather(*(judge(judge_config, row, gate) for row in rows))
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=1, ensure_ascii=False))

    totals = collections.defaultdict(collections.Counter)
    for row in rows:
        count = totals[(row["model"], row["variant"])]
        count["answers"] += 1
        count["announces"] += row["announces"]
        count["noted"] += "noted" in row["text"].lower()
        count["saved"] += row["saved"]
    print(f"{'model':<22}{'variant':<10}{'answers':>8}{'announces':>10}{'noted':>7}{'saved':>7}")
    for model in sorted({model for model, _ in totals}):
        for variant in VARIANTS:
            count = totals[(model, variant)]
            print(
                f"{model:<22}{variant:<10}{count['answers']:>8}{count['announces']:>10}"
                f"{count['noted']:>7}{count['saved']:>7}"
            )
    print(f"{len(failed)} failed, {time.monotonic() - started:.0f} s", *failed[:3])


asyncio.run(main())
