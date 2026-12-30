"""
Joins the parts of a speech into one MP3 with ffmpeg (docs/read_aloud.md).

The parts are decoded and encoded once: copied frame by frame, the joined file has wrong
timestamps and players show a wrong length.
"""

import asyncio
import logging
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

FFMPEG_TIMEOUT = 300


async def _run(*command: str) -> bytes:
    """Run a command to its end, killed if the task is cancelled; its output."""
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(), FFMPEG_TIMEOUT)
    except BaseException:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode != 0:
        raise RuntimeError(
            f"{command[0]} failed: {err.decode(errors='replace')[-400:]}"
        )
    return out


async def join(parts: list[bytes], pcm_rate: int = 0, gap: float = 0.0) -> bytes:
    """
    The parts one after the other as one MP3 (44.1 kHz, mono, 128 kbit/s).

    :param pcm_rate: The parts are raw 16-bit mono PCM at this rate; 0: files such as MP3.
    :param gap: Seconds of silence after each part but the last.
    """
    if len(parts) == 1 and not pcm_rate:
        return parts[0]
    with tempfile.TemporaryDirectory(prefix="speech-") as folder:
        command = ["ffmpeg", "-y", "-loglevel", "error"]
        chains = []
        for number, part in enumerate(parts):
            path = Path(folder) / f"{number}.{'pcm' if pcm_rate else 'mp3'}"
            path.write_bytes(part)
            if pcm_rate:
                command += ["-f", "s16le", "-ar", str(pcm_rate), "-ac", "1"]
            command += ["-i", str(path)]
            pad = f",apad=pad_dur={gap}" if gap and number < len(parts) - 1 else ""
            chains.append(
                f"[{number}:a]aresample=44100,aformat=channel_layouts=mono{pad}[a{number}]"
            )
        joined = "".join(f"[a{number}]" for number in range(len(parts)))
        out = Path(folder) / "out.mp3"
        command += [
            "-filter_complex",
            ";".join(chains) + f";{joined}concat=n={len(parts)}:v=0:a=1[out]",
            "-map",
            "[out]",
            "-b:a",
            "128k",
            str(out),
        ]
        await _run(*command)
        return out.read_bytes()


async def duration(path: Path) -> float | None:
    """The length of an audio file in seconds, or None if it can't be read."""
    try:
        out = await _run(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        )
        return round(float(out.decode().strip()), 1)
    except (OSError, RuntimeError, ValueError, asyncio.TimeoutError) as e:
        log.warning(f"Could not read the length of {path.name}: {e}")
        return None
