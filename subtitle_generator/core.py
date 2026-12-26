"""Core helpers: audio decoding, subtitle formatting, and file writing.

Everything in this module is importable without faster-whisper installed,
so the formatting logic stays easy to test.
"""
from __future__ import annotations

import subprocess
import textwrap
from dataclasses import dataclass
from pathlib import Path

MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".ts", ".m4v", ".wmv", ".flv",
    ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".opus",
}


@dataclass
class Segment:
    start: float
    end: float
    text: str


def format_timestamp(seconds: float, separator: str = ",") -> str:
    """Format seconds as HH:MM:SS,mmm (SRT) or HH:MM:SS.mmm (VTT)."""
    total_millis = int(round(max(0.0, float(seconds)) * 1000))
    hours, rem = divmod(total_millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def wrap_text(text: str, max_chars: int = 42, max_lines: int = 2) -> str:
    """Wrap a subtitle cue to at most ``max_lines`` lines of ``max_chars``."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    lines = textwrap.wrap(text, width=max_chars, break_long_words=False, break_on_hyphens=False)
    if len(lines) <= max_lines:
        return "\n".join(lines)
    # Keep the first lines and fold the rest into the last one rather than
    # dropping words; a slightly long cue beats a missing sentence.
    return "\n".join(lines[: max_lines - 1] + [" ".join(lines[max_lines - 1 :])])


def clean_segments(segments: list[Segment]) -> list[Segment]:
    """Drop empty cues, fix inverted ranges, and sort by start time."""
    cleaned = []
    for seg in segments:
        text = " ".join(str(seg.text).split())
        if not text:
            continue
        start = max(0.0, float(seg.start))
        end = max(start + 0.1, float(seg.end))
        cleaned.append(Segment(start, end, text))
    return sorted(cleaned, key=lambda s: s.start)


def render_srt(segments: list[Segment], max_chars: int = 42) -> str:
    blocks = []
    for i, seg in enumerate(clean_segments(segments), 1):
        blocks.append(
            f"{i}\n{format_timestamp(seg.start)} --> {format_timestamp(seg.end)}\n"
            f"{wrap_text(seg.text, max_chars)}\n"
        )
    return "\n".join(blocks)


def render_vtt(segments: list[Segment], max_chars: int = 42) -> str:
    blocks = ["WEBVTT\n"]
    for seg in clean_segments(segments):
        blocks.append(
            f"{format_timestamp(seg.start, '.')} --> {format_timestamp(seg.end, '.')}\n"
            f"{wrap_text(seg.text, max_chars)}\n"
        )
    return "\n".join(blocks)


def render_transcript(segments: list[Segment]) -> str:
    return "\n".join(
        f"[{format_timestamp(seg.start)}] {seg.text}" for seg in clean_segments(segments)
    ) + "\n"


def output_paths(source: Path, out_dir: Path | None, language: str, formats: list[str]) -> dict[str, Path]:
    """Map each format to its output path, e.g. ``Movie.en.srt`` beside the video."""
    folder = out_dir if out_dir is not None else source.parent
    suffix = f".{language}" if language and language != "auto" else ""
    return {fmt: folder / f"{source.stem}{suffix}.{fmt}" for fmt in formats}


def collect_inputs(paths: list[str], recursive: bool = False) -> list[Path]:
    """Expand files and folders into a sorted list of media files."""
    found: list[Path] = []
    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_dir():
            pattern = "**/*" if recursive else "*"
            found.extend(p for p in sorted(path.glob(pattern)) if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS)
        elif path.is_file():
            found.append(path)
        else:
            raise FileNotFoundError(f"Input not found: {raw}")
    # Deduplicate while keeping order, so batch runs never process a file twice.
    seen: set[Path] = set()
    unique = []
    for path in found:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    return unique


def decode_audio(path: Path):
    """Decode any media file to 16 kHz mono float32 samples via ffmpeg.

    Going through ffmpeg directly avoids PyAV version issues and handles
    containers like .ts that some decoders choke on.
    """
    import numpy as np

    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
         "-ar", "16000", "-f", "f32le", "-"],
        capture_output=True,
    )
    if result.returncode != 0:
        tail = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"ffmpeg could not decode {path.name}: {tail[-1] if tail else 'unknown error'}")
    return np.frombuffer(result.stdout, dtype=np.float32).copy()


AUDIO_CODECS = {
    "mp3": ("libmp3lame", "32k"),
    "opus": ("libopus", "24k"),
    "m4a": ("aac", "32k"),
    "wav": ("pcm_s16le", None),
}


def audio_command(source: Path, dest: Path, fmt: str, bitrate: str | None = None) -> list[str]:
    """Build the ffmpeg command that extracts small 16 kHz mono audio.

    Whisper only ever listens at 16 kHz mono, so anything above that is
    wasted bytes: a 1.2 GB episode becomes roughly 8 MB of opus.
    """
    if fmt not in AUDIO_CODECS:
        raise ValueError(f"Unsupported audio format: {fmt}. Choose from {', '.join(AUDIO_CODECS)}.")
    codec, default_bitrate = AUDIO_CODECS[fmt]
    command = ["ffmpeg", "-v", "error", "-y", "-i", str(source),
               "-vn", "-ac", "1", "-ar", "16000", "-c:a", codec]
    chosen = bitrate or default_bitrate
    if chosen:
        command += ["-b:a", chosen]
    command.append(str(dest))
    return command


def extract_audio(source: Path, dest: Path, fmt: str, bitrate: str | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(audio_command(source, dest, fmt, bitrate), capture_output=True)
    if result.returncode != 0:
        tail = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"ffmpeg could not extract audio from {source.name}: {tail[-1] if tail else 'unknown error'}")
    return dest
