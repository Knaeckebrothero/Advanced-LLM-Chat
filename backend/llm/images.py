"""
The images of a request (docs/files.md, "Images in the history").

Every image stays in the history where it was sent: the user's uploads with their message, the
images of tool results (read_file, web_fetch) with their result, also in later turns. An image
part carries where it comes from under IMAGE_FILE_KEY, which only the runtime reads (no adapter
sends it): {"id": the file, "name": its name for the model, "width", "height": the size the model
gets, "full_width", "full_height": the image's own size when the model gets it scaled, and for a
part of an image "region" (left, top, right, bottom as fractions), for a page of a PDF "page", for
an upload "upload" and whether it is "scaled"}. The adapters send each named image after a caption
that names it (image_caption(), sendable_parts()), so that the model can tell the images apart,
refer to them, place them in its answer and look closer at them by their names. A stored tool record and the
history keep an image as a reference without its data, {"type": IMAGE_FILE_TYPE, IMAGE_FILE_KEY: {...}};
conversation_history.resolve_images() turns the references a request keeps into image_url parts.

Some providers refuse more than a number of images per request (ModelConfig.max_images: Kimi K3's
host Arkane takes 20, GLM-5.4's host Mistral 8). limit_images() then replaces the oldest images
with a note that names the file. It leaves out a chunk of half the limit at a time, so what a
request starts with, which the provider caches, changes only every so often, and it counts the
notes of images left out before, so it gives the same request for the same history wherever it
runs (the history, each model call of the agent loop). A provider that refuses a request with
"At most N image(s)" or the like teaches the limit for the rest of the process (learn_image_limit()),
and the agent loop tries once more with it.
"""

import logging
import math
import re
from typing import Any, Iterator, Optional

log = logging.getLogger(__name__)

IMAGE_FILE_KEY = "_file"
IMAGE_FILE_TYPE = "image_file"
# On the text part that stands in for an image left out (limit_images())
LEFT_OUT_KEY = "_left_out"

# Tokens of an image of a known size: about width × height / 750 (Claude's rule; Kimi K3 and GLM
# count about / 784, DeepSeek caps an image at about 1000), else IMAGE_TOKENS
PIXELS_PER_TOKEN = 750
IMAGE_TOKENS = 2000
CAPTION_TOKENS = 20  # The caption before a named image (image_caption())

# The limits providers taught this process (learn_image_limit()): {model key: images per request}
_learned_limits: dict[tuple, int] = {}

# How providers say that a request has too many images; the first group is the limit
_REFUSALS = (
    re.compile(r"at most (\d+) images?", re.IGNORECASE),  # Arkane, OVH, vLLM
    re.compile(
        r"number of images\D{0,40}?(?:maximum|max|limit)\D{0,20}?(\d+)", re.IGNORECASE
    ),  # Mistral
    re.compile(r"too many images\D{0,80}?(\d+)", re.IGNORECASE),
    re.compile(
        r"(?:maximum|max|up to|limit)(?: of| is)?:? (\d+) images?", re.IGNORECASE
    ),
)


def is_image(part: Any) -> bool:
    """A content part that is an image: with its data (image_url) or a reference to a stored file."""
    return isinstance(part, dict) and part.get("type") in ("image_url", IMAGE_FILE_TYPE)


def image_info(part: dict) -> dict:
    """Where an image part comes from (IMAGE_FILE_KEY), {} when nobody said."""
    info = part.get(IMAGE_FILE_KEY)
    return info if isinstance(info, dict) else {}


def image_tokens(part: dict) -> int:
    """About how many input tokens an image part costs, by the size the model gets."""
    info = image_info(part)
    caption = CAPTION_TOKENS if info.get("name") else 0
    width, height = info.get("width"), info.get("height")
    if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
        return max(1, math.ceil(width * height / PIXELS_PER_TOKEN)) + caption
    return IMAGE_TOKENS + caption


def image_label(info: dict) -> str:
    """An image for the model, in a note: its name, the page of a PDF, a part of an image."""
    name = info.get("name") or "an image"
    if info.get("page"):
        name = f"page {info['page']} of {name}"
    if info.get("region"):
        name = f"a part of {name}"
    return name


def _size(info: dict, width_key: str, height_key: str) -> Optional[tuple[int, int]]:
    width, height = info.get(width_key), info.get(height_key)
    if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
        return width, height
    return None


def image_caption(info: dict) -> Optional[str]:
    """
    The caption a named image is sent after, e.g. "[Image: photo.jpg, 4000×3000 px, you see it at
    1568×1176]"; None for an image that names no file. The same for the same image every time.
    """
    if not info.get("name"):
        return None
    seen, full = (
        _size(info, "width", "height"),
        _size(info, "full_width", "full_height"),
    )
    if seen and full and full != seen:
        size = f", {full[0]}×{full[1]} px, you see it at {seen[0]}×{seen[1]}"
    elif seen and info.get("region"):
        size = f", you see it at {seen[0]}×{seen[1]}"
    elif seen:
        size = f", {seen[0]}×{seen[1]} px"
    else:
        size = ""
    return f"[Image: {image_label(info)}{size}]"


def image_ref(part: dict) -> Optional[dict]:
    """An image part as a reference to its stored file, as a tool record keeps it; None without a file."""
    info = image_info(part)
    if not info.get("id"):
        return None
    return {"type": IMAGE_FILE_TYPE, IMAGE_FILE_KEY: dict(info)}


def left_out_note(info: dict, limit: int, read_file: bool) -> str:
    """Stands in for an image limit_images() left out."""
    again = " read_file shows it again." if read_file and info.get("id") else ""
    return f"[{image_label(info)} is left out here: this model gets at most {limit} images per request.{again}]"


def _image_positions(messages: list[dict]) -> Iterator[tuple[int, int, dict]]:
    """(message index, part index, part) of every image and every note of one left out, in order."""
    for message_index, message in enumerate(messages):
        content = message.get("content")
        if isinstance(content, list):
            for part_index, part in enumerate(content):
                if is_image(part) or (
                    isinstance(part, dict) and part.get(LEFT_OUT_KEY)
                ):
                    yield message_index, part_index, part


def count_images(messages: list[dict]) -> int:
    """The images of these messages (notes of images left out not counted)."""
    return sum(1 for _, _, part in _image_positions(messages) if is_image(part))


def limit_images(
    messages: list[dict], limit: Optional[int], read_file: bool = False
) -> list[dict]:
    """
    The messages with at most `limit` images: the oldest become a note naming the file (left_out_note()).

    Of more than `limit` images (the notes of images left out before count as images), the oldest
    are left out in chunks of half the limit, so that 11 to 20 of 21 to 30 images stay with a limit
    of 20. The same history always gives the same messages, and a request's beginning changes only
    when another chunk goes.

    Args:
        messages: OpenAI-format messages (not modified).
        limit: Images per request; None or 0: no limit.
        read_file: The model has read_file, which shows an image again (the note says so).

    Returns:
        The messages, the same list when nothing is left out.
    """
    if not limit or limit <= 0:
        return messages
    positions = list(_image_positions(messages))
    if len(positions) <= limit:
        return messages
    chunk = max(1, limit // 2)
    drop = min(len(positions), math.ceil((len(positions) - limit) / chunk) * chunk)
    changed: dict[int, list] = {}
    for message_index, part_index, part in positions[:drop]:
        if part.get(LEFT_OUT_KEY):
            continue
        content = changed.setdefault(
            message_index, list(messages[message_index]["content"])
        )
        content[part_index] = {
            "type": "text",
            "text": left_out_note(image_info(part), limit, read_file),
            LEFT_OUT_KEY: True,
        }
    if not changed:
        return messages
    return [
        {**message, "content": changed[index]} if index in changed else message
        for index, message in enumerate(messages)
    ]


def _model_key(config) -> tuple:
    return (config.id, config.base_url, config.model_id)


def image_limit(config) -> Optional[int]:
    """The images per request a model takes: its setting (max_images), or less if its provider said so."""
    limits = [
        limit
        for limit in (config.max_images, _learned_limits.get(_model_key(config)))
        if limit
    ]
    return min(limits) if limits else None


def learn_image_limit(config, limit: int) -> None:
    """Remember for this process that a model's provider refused more than `limit` images per request."""
    _learned_limits[_model_key(config)] = limit
    log.warning(
        f"{config.display_name} takes at most {limit} images per request (its provider refused more); "
        f"set it as the model's images per request on the Agents page to skip the refused request"
    )


def refused_image_limit(error: BaseException, images: int) -> Optional[int]:
    """
    The limit a provider named when it refused a request for its images, if fewer than `images`
    (what the request had); None for any other error.
    """
    if getattr(error, "status_code", None) not in (400, 413, 422):
        return None
    text = str(error)
    for pattern in _REFUSALS:
        match = pattern.search(text)
        if match:
            limit = int(match.group(1))
            return limit if 0 < limit < images else None
    return None


def reads_files(tools) -> bool:
    """The tools include read_file, which shows a file's image again."""
    return bool(tools) and "read_file" in tools.names()


def sendable_parts(parts: list) -> list:
    """
    Content parts as an API takes them (sendable_part()), each named image after its caption
    (image_caption()).
    """
    sent = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "image_url":
            caption = image_caption(image_info(part))
            if caption:
                sent.append({"type": "text", "text": caption})
        sent.append(sendable_part(part))
    return sent


def sendable_part(part: Any) -> Any:
    """A content part as an API takes it: without runtime-only keys; a reference that wasn't resolved as a note."""
    if not isinstance(part, dict):
        return part
    if part.get("type") == IMAGE_FILE_TYPE:
        log.warning(
            "An image reference reached a request without being resolved; sent as a note"
        )
        return {
            "type": "text",
            "text": f"[{image_label(image_info(part))}: not available]",
        }
    if any(isinstance(key, str) and key.startswith("_") for key in part):
        return {
            key: value
            for key, value in part.items()
            if not (isinstance(key, str) and key.startswith("_"))
        }
    return part
