# backend/services/tts_preprocessor.py
"""
TTS Text Preprocessor - transforms text for optimal speech synthesis.

Uses an LLM to convert markdown-heavy, structured text into clean prose
suitable for text-to-speech. Handles:
- Markdown formatting removal
- Table conversion to descriptive prose
- Code block handling (skip or summarize)
- List conversion to flowing sentences
- Non-vocal character removal
"""

import logging
from typing import Optional

from ..config import TTS_PREPROCESS_ENABLED
from ..llm import ModelConfig, complete
from ..llm.types import auxiliary_model_from_env

logger = logging.getLogger(__name__)

# Preprocessing prompt
TTS_PREPROCESS_PROMPT = """You are a text preprocessor for a text-to-speech system. Convert the following message into clean, natural prose that sounds good when read aloud.

Rules:
1. Remove ALL markdown formatting:
   - Convert **bold** and *italic* markers to plain text
   - Remove # headers, convert to natural sentence starters
   - Remove code fence markers (```)

2. Handle tables:
   - Convert tabular data to natural descriptive sentences
   - Don't read tables cell by cell - describe the key information
   - Example: Instead of reading "Name | Age", say "The data shows names along with ages"

3. Handle code blocks:
   - For short code: briefly mention what it does without reading syntax
   - For longer code: summarize its purpose in one sentence
   - Never read out raw code syntax, variable names, or brackets

4. Handle lists:
   - Convert bullet points to flowing prose using transitional words
   - Example: "- First\n- Second" becomes "First, there is... Additionally, there is..."

5. Remove or convert:
   - URLs: mention "a link" or omit if not important
   - Special characters that can't be spoken naturally
   - Multiple consecutive newlines

6. Preserve:
   - The meaning and tone of the original text
   - Technical terms and proper names
   - Numbers (keep them readable)

Output ONLY the processed text, ready for TTS. Do not include explanations or meta-commentary.

Text to process:
"""


def needs_preprocessing(text: str) -> bool:
    """
    Quick heuristic to determine if text needs LLM preprocessing.

    Returns False for simple text to avoid unnecessary LLM calls.

    Args:
        text: The text to check.

    Returns:
        True if text likely contains markdown or structured content.
    """
    if not text or len(text) < 50:
        return False

    # Check for markdown indicators
    markdown_indicators = [
        "**",
        "```",
        "|",
        "# ",
        "## ",
        "### ",
        "- ",
        "* ",
        "1. ",
        "[",
        "](",
        "<",
        ">",
    ]

    for indicator in markdown_indicators:
        if indicator in text:
            return True

    return False


async def preprocess_for_tts(
    text: str, config: Optional[ModelConfig] = None
) -> Optional[str]:
    """
    Preprocess text using LLM to optimize for TTS.

    Args:
        text: Raw message text (may contain markdown, tables, etc.)
        config: The model to use. Defaults to the environment model
                (with AUXILIARY_REASONING_LEVEL as its reasoning effort).

    Returns:
        Processed text optimized for speech, or None if preprocessing fails or is disabled.
    """
    if not TTS_PREPROCESS_ENABLED:
        logger.debug("TTS preprocessing disabled")
        return None

    if not needs_preprocessing(text):
        logger.debug("Text doesn't need preprocessing (simple text)")
        return None

    try:
        config = config or auxiliary_model_from_env()
        if config is None:
            logger.warning("No model configured for TTS preprocessing")
            return None

        logger.info(
            f"Preprocessing text for TTS with {config.model_id}: {len(text)} chars"
        )

        # The instructions go in the system prompt, the text in the user message
        processed_text, usage = await complete(
            config,
            [{"role": "user", "content": text}],
            system_prompt=TTS_PREPROCESS_PROMPT,
        )

        if processed_text and isinstance(processed_text, str):
            processed_text = processed_text.strip()
            logger.info(
                f"TTS preprocessing complete: {len(text)} -> {len(processed_text)} chars"
            )
            return processed_text

        logger.warning("TTS preprocessing returned empty or invalid response")
        return None

    except Exception as e:
        logger.error(f"TTS preprocessing failed: {e}", exc_info=True)
        return None


def is_preprocessing_enabled() -> bool:
    """Check if TTS preprocessing is enabled."""
    return TTS_PREPROCESS_ENABLED
