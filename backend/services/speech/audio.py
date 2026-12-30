"""
Joins the parts of a speech into one MP3 with ffmpeg, and keeps every speech in a format whose
files can be put one after the other (docs/read_aloud.md).

The parts are decoded and encoded once: copied as files, the joined one has wrong timestamps and
players show a wrong length, since each file begins with a frame that says how long it is.
standard() takes that frame out. What is left has the same number of bytes for every second, so
speeches joined byte by byte are one right MP3: that is how the app plays a story
(docs/stories.md).
"""

import asyncio
import logging
import re
import tempfile
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

FFMPEG_TIMEOUT = 300

# The format of every speech: 128 kbit/s MP3, 44.1 kHz, mono
RATE = 44100
KBITS = 128
BYTES_PER_SECOND = KBITS * 1000 // 8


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


async def join(
    parts: list[bytes], pcm_rate: int = 0, gap: float = 0.0
) -> tuple[bytes, list[Optional[float]]]:
    """
    The parts one after the other as one MP3 (44.1 kHz, mono, 128 kbit/s), and the second each
    of them starts at (None after a part whose length can't be read).

    :param pcm_rate: The parts are raw 16-bit mono PCM at this rate; 0: files such as MP3.
    :param gap: Seconds of silence after each part but the last.
    """
    if len(parts) == 1 and not pcm_rate:
        return parts[0], [0.0]
    with tempfile.TemporaryDirectory(prefix="speech-") as folder:
        command = ["ffmpeg", "-y", "-loglevel", "error"]
        chains = []
        starts: list[Optional[float]] = [0.0]
        for number, part in enumerate(parts):
            path = Path(folder) / f"{number}.{'pcm' if pcm_rate else 'mp3'}"
            path.write_bytes(part)
            seconds = len(part) / 2 / pcm_rate if pcm_rate else await _seconds(path)
            begun = starts[-1]
            starts.append(
                None if begun is None or seconds is None else begun + seconds + gap
            )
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
        return out.read_bytes(), starts[:-1]


def _frames(data: bytes) -> Optional[list[bytes]]:
    """The frames of an MP3 without its tags; None if one of them isn't in the format above."""
    position = 0
    if data[:3] == b"ID3" and len(data) > 10:
        size = 0
        for byte in data[6:10]:
            size = size << 7 | byte & 0x7F
        position = 10 + size
    end = len(data) - (128 if data[-128:-125] == b"TAG" else 0)
    frames = []
    while position + 4 <= end:
        # MPEG 1 layer 3 (with or without a checksum), 128 kbit/s, 44.1 kHz, mono
        head = data[position : position + 4]
        if (
            head[0] != 0xFF
            or head[1] | 1 != 0xFB
            or head[2] & 0xFC != 0x90
            or head[3] >> 6 != 3
        ):
            return None
        size = 144 * KBITS * 1000 // RATE + (head[2] >> 1 & 1)
        frame = data[position : position + size]
        if len(frame) == size:  # The last one can be cut off
            frames.append(frame)
        position += size
    return frames


async def standard(data: bytes) -> bytes:
    """A speech in the format above, without a frame that says how long the file is."""
    frames = _frames(data)
    if not frames:
        with tempfile.TemporaryDirectory(prefix="speech-") as folder:
            source, target = Path(folder) / "in", Path(folder) / "out.mp3"
            source.write_bytes(data)
            command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source)]
            command += ["-ar", str(RATE), "-ac", "1", "-b:a", f"{KBITS}k", str(target)]
            await _run(*command)
            frames = _frames(target.read_bytes())
        if not frames:
            raise RuntimeError("ffmpeg made another format than the one asked for")
    if any(mark in frames[0][:64] for mark in (b"Xing", b"Info", b"VBRI")):
        frames = frames[1:]
    return b"".join(frames)


# An MP3 is made of frames of so many samples. What an encoder writes begins with so much silence, and
# with a frame more than the sound takes (measured with ffmpeg's libmp3lame, 2026-12-30)
FRAME = 1152
DELAY = 1105


def border(seconds: float) -> float:
    """The nearest place between two frames."""
    return round(seconds * RATE / FRAME) * FRAME / RATE


# Quieter than this for so many seconds is silence. The voice service leaves a pause before every line,
# of 0.2 s or more (measured with eleven_v4, 2026-12-30)
SILENT_DB = -45
SILENT_SECONDS = 0.05


async def silences(data: bytes) -> list[tuple[float, float]]:
    """The pauses of a speech, as (start, end) in seconds."""
    with tempfile.TemporaryDirectory(prefix="speech-") as folder:
        source = Path(folder) / "in"
        source.write_bytes(data)
        found = await _run(
            *("ffmpeg", "-loglevel", "error", "-i", str(source), "-af"),
            f"silencedetect=noise={SILENT_DB}dB:d={SILENT_SECONDS},"
            "ametadata=mode=print:file=-",
            *("-f", "null", "-"),
        )
    result: list[tuple[float, float]] = []
    begun = None
    for name, value in re.findall(
        r"silence_(start|end)=(-?[\d.]+)", found.decode(errors="replace")
    ):
        if name == "start":
            begun = max(0.0, float(value))
        elif begun is not None:
            result.append((begun, float(value)))
            begun = None
    if begun is not None:  # To the end of the file
        result.append((begun, max(begun, len(data) / BYTES_PER_SECOND)))
    return result


async def cut(data: bytes, pieces: list[tuple[float, float]]) -> list[bytes]:
    """
    These pieces of a speech, (from, to) in seconds, in the format above. Together they are exactly as
    long as they were if they meet at a border(). Their first 25 ms are lost, so cut in a pause: the
    encoder puts that much silence there, and joined pieces would get longer with every cut.
    """
    with tempfile.TemporaryDirectory(prefix="speech-") as folder:
        source = Path(folder) / "in.mp3"
        source.write_bytes(data)
        command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source)]
        names = "".join(f"[s{n}]" for n in range(len(pieces)))
        chains = [f"[0:a]aresample={RATE},asplit={len(pieces)}{names}"]
        for n, (start, end) in enumerate(pieces):
            first = round(start * RATE) + DELAY
            chains.append(
                f"[s{n}]atrim=start_sample={first},asetpts=PTS-STARTPTS,"
                f"{_filling(end - start)}[p{n}]"
            )
        command += ["-filter_complex", ";".join(chains)]
        files = [Path(folder) / f"{n}.mp3" for n in range(len(pieces))]
        for n, path in enumerate(files):
            command += ["-map", f"[p{n}]", "-ac", "1", "-b:a", f"{KBITS}k", str(path)]
        await _run(*command)
        return [await standard(path.read_bytes()) for path in files]


def _filling(seconds: float) -> str:
    """The filters that make a sound as long as it takes for a file of so many seconds."""
    samples = max(1, round(seconds * RATE / FRAME) - 1) * FRAME
    return f"apad=whole_len={samples},atrim=end_sample={samples}"


def _edges(data: bytes, pauses: list[tuple[float, float]]) -> tuple[float, float]:
    """The silence a speech begins and ends with, in seconds."""
    seconds = len(data) / BYTES_PER_SECOND
    before = next((end for start, end in pauses[:1] if start < 0.05), 0.0)
    after = next(
        (seconds - start for start, end in pauses[-1:] if end > seconds - 0.08), 0.0
    )
    return before, max(0.0, after)


async def fit(new: bytes, old: bytes) -> tuple[bytes, float]:
    """
    A speech with the silence another one begins and ends with, so that it can take its place
    without a longer or a shorter pause around it.

    :return: The speech, and by how many seconds everything in it moved.
    """
    pauses = await silences(new)
    seconds = len(new) / BYTES_PER_SECOND
    before, after = _edges(new, pauses)
    if before + after >= seconds:  # Nothing but silence
        return new, 0.0
    wanted = [min(edge, 2.0) for edge in _edges(old, await silences(old))]
    lead = max(0.0, wanted[0] - DELAY / RATE)  # The encoder makes the rest of it
    filters = [
        f"aresample={RATE}",
        f"atrim=start={max(0.0, before - lead):.4f}",
        "asetpts=PTS-STARTPTS",
        _filling(seconds - before - after + sum(wanted)),
    ]
    if lead > before:
        filters.insert(3, f"adelay={round((lead - before) * 1000)}:all=1")
    with tempfile.TemporaryDirectory(prefix="speech-") as folder:
        source, target = Path(folder) / "in.mp3", Path(folder) / "out.mp3"
        source.write_bytes(new)
        command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source)]
        command += ["-af", ",".join(filters), "-ac", "1", "-b:a", f"{KBITS}k"]
        await _run(*command, str(target))
        return await standard(target.read_bytes()), lead + DELAY / RATE - before


def length(data: bytes) -> float:
    """The seconds of a speech in the format above."""
    return round(len(data) / BYTES_PER_SECOND, 1)


_silences: dict[float, bytes] = {}


async def silence(seconds: float) -> bytes:
    """Silence in the format above."""
    if seconds not in _silences:
        pcm = bytes(2 * int(RATE * seconds))
        _silences[seconds] = await standard((await join([pcm], pcm_rate=RATE))[0])
    return _silences[seconds]


async def _seconds(path: Path) -> Optional[float]:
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
        return float(out.decode().strip())
    except (OSError, RuntimeError, ValueError, asyncio.TimeoutError) as e:
        log.warning(f"Could not read the length of {path.name}: {e}")
        return None
