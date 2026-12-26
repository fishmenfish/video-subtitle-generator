"""Command line interface for the Video Subtitle Generator."""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

from . import __version__
from .core import (
    AUDIO_CODECS,
    Segment,
    collect_inputs,
    decode_audio,
    extract_audio,
    format_timestamp,
    output_paths,
    render_srt,
    render_transcript,
    render_vtt,
)

RENDERERS = {"srt": render_srt, "vtt": render_vtt, "txt": render_transcript}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="subtitle-generator",
        description="Generate subtitles for videos that don't have any, "
                    "using Whisper locally. No uploads, no API keys.",
    )
    parser.add_argument("inputs", nargs="+", help="Video/audio files, or folders of them")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="Search folders recursively")
    parser.add_argument("-o", "--output-dir", type=Path, default=None,
                        help="Where to write subtitles (default: beside each video)")
    parser.add_argument("-m", "--model", default="small",
                        help="Whisper model: tiny, base, small, medium, large-v3 "
                             "(default: small, a good CPU balance)")
    parser.add_argument("-l", "--language", default="auto",
                        help="Spoken language code, e.g. en, id, ja (default: auto-detect)")
    parser.add_argument("--translate-to", metavar="LANGS", default=None,
                        help="Also translate subtitles to these languages, comma-separated, "
                             "e.g. id,ja,es,ko,zh-CN. Any language code the translation "
                             "service supports. Requires the optional 'translate' extra.")
    parser.add_argument("-f", "--formats", default="srt,txt",
                        help="Comma-separated output formats: srt, vtt, txt (default: srt,txt)")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"],
                        help="Inference device (default: auto)")
    parser.add_argument("--prompt", default=None,
                        help="Names/terms Whisper should expect, e.g. character names")
    parser.add_argument("--max-chars", type=int, default=42,
                        help="Maximum characters per subtitle line (default: 42)")
    parser.add_argument("--extract-audio", metavar="FMT", default=None, choices=sorted(AUDIO_CODECS),
                        help="Also save the extracted 16 kHz mono audio beside the video: "
                             "mp3, opus, m4a, or wav. Opus is smallest.")
    parser.add_argument("--audio-only", action="store_true",
                        help="Only convert to audio (default mp3), skip transcription entirely")
    parser.add_argument("--audio-bitrate", default=None,
                        help="Bitrate for extracted audio, e.g. 24k (default: 24k opus, 32k mp3/m4a)")
    parser.add_argument("--low-memory", action="store_true",
                        help="Transcribe from a temporary small opus file instead of holding "
                             "the whole decoded audio in RAM. Best for long videos on weak PCs.")
    parser.add_argument("--overwrite", action="store_true",
                        help="Regenerate subtitles that already exist (default: skip)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def parse_languages(raw: str | None) -> list[str]:
    """Parse a comma-separated language list like 'id, ja, zh-CN'."""
    if not raw:
        return []
    languages = []
    for part in raw.split(","):
        code = part.strip()
        if not code:
            continue
        if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z]{2,4})?", code):
            sys.exit(f"Invalid language code: {code!r}. Use codes like id, en, ja, es, zh-CN.")
        if code not in languages:
            languages.append(code)
    return languages


def load_model(name: str, device: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("faster-whisper is not installed. Run: pip install video-subtitle-generator")
    if device == "auto":
        try:
            import ctranslate2
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    compute = "float16" if device == "cuda" else "int8"
    print(f"Loading Whisper model '{name}' on {device} (first run downloads it)...", flush=True)
    return WhisperModel(name, device=device, compute_type=compute)


def transcribe(model, source: Path, language: str, prompt: str | None,
               low_memory: bool = False) -> tuple[list[Segment], str]:
    if low_memory:
        # Whisper streams the small opus file itself, so RAM stays flat
        # no matter how long the video is.
        with tempfile.TemporaryDirectory(prefix="subtitle-generator-") as tmp:
            small = extract_audio(source, Path(tmp) / "audio.opus", "opus")
            size_mb = small.stat().st_size / 1_000_000
            print(f"  {source.name}: extracted {size_mb:.1f} MB opus, transcribing (low-memory)...", flush=True)
            return _transcribe_audio(model, str(small), language, prompt)
    audio = decode_audio(source)
    duration = len(audio) / 16000
    print(f"  {source.name}: {duration:.0f}s of audio, transcribing...", flush=True)
    return _transcribe_audio(model, audio, language, prompt)


def _transcribe_audio(model, audio, language: str, prompt: str | None) -> tuple[list[Segment], str]:
    segments, info = model.transcribe(
        audio,
        language=None if language == "auto" else language,
        beam_size=5,
        vad_filter=True,
        initial_prompt=prompt,
    )
    detected = getattr(info, "language", None) or language
    result: list[Segment] = []
    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        result.append(Segment(seg.start, seg.end, text))
        if len(result) % 50 == 0:
            print(f"  ...{len(result)} lines, up to {format_timestamp(seg.end)}", flush=True)
    return result, detected


def translate_segments(segments: list[Segment], target: str) -> list[Segment]:
    try:
        from deep_translator import GoogleTranslator
    except ImportError:
        sys.exit("Translation needs the optional extra: pip install 'video-subtitle-generator[translate]'")
    translator = GoogleTranslator(source="auto", target=target)
    translated = []
    for seg in segments:
        try:
            text = translator.translate(seg.text) or seg.text
        except Exception:
            text = seg.text  # keep the original line rather than losing it
        translated.append(Segment(seg.start, seg.end, text))
    return translated


def write_outputs(segments, paths: dict[str, Path], max_chars: int) -> None:
    for fmt, path in paths.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        renderer = RENDERERS[fmt]
        content = renderer(segments) if fmt == "txt" else renderer(segments, max_chars)
        path.write_text(content, encoding="utf-8")
        print(f"  wrote {path}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    unknown = [f for f in formats if f not in RENDERERS]
    if unknown:
        sys.exit(f"Unknown format(s): {', '.join(unknown)}. Choose from srt, vtt, txt.")
    if shutil.which("ffmpeg") is None:
        sys.exit("ffmpeg is required but was not found on PATH. Install it first: https://ffmpeg.org/download.html")
    try:
        inputs = collect_inputs(args.inputs, recursive=args.recursive)
    except FileNotFoundError as error:
        sys.exit(str(error))
    if not inputs:
        sys.exit("No media files found in the given inputs.")

    audio_format = args.extract_audio or ("mp3" if args.audio_only else None)
    if args.audio_only:
        failures = 0
        for source in inputs:
            dest = (args.output_dir or source.parent) / f"{source.stem}.{audio_format}"
            if dest.exists() and not args.overwrite:
                print(f"Skipping {source.name} ({dest.name} already exists, use --overwrite to redo)")
                continue
            try:
                extract_audio(source, dest, audio_format, args.audio_bitrate)
                print(f"{source.name} -> {dest} ({dest.stat().st_size / 1_000_000:.1f} MB)")
            except Exception as error:
                failures += 1
                print(f"FAILED {source.name}: {error}", file=sys.stderr)
        return 1 if failures else 0

    # Decide what actually needs work before loading the model, so a fully
    # subtitled folder exits instantly instead of downloading weights.
    jobs = []
    for source in inputs:
        paths = output_paths(source, args.output_dir, args.language, formats)
        if not args.overwrite and all(p.exists() for p in paths.values()):
            print(f"Skipping {source.name} (subtitles already exist, use --overwrite to redo)")
            continue
        jobs.append((source, paths))
    if not jobs:
        print("Nothing to do.")
        return 0

    model = load_model(args.model, args.device)
    failures = 0
    for source, paths in jobs:
        try:
            if audio_format:
                dest = (args.output_dir or source.parent) / f"{source.stem}.{audio_format}"
                if args.overwrite or not dest.exists():
                    extract_audio(source, dest, audio_format, args.audio_bitrate)
                    print(f"  extracted audio: {dest} ({dest.stat().st_size / 1_000_000:.1f} MB)")
            segments, detected = transcribe(model, source, args.language, args.prompt,
                                            low_memory=args.low_memory)
            if not segments:
                print(f"  {source.name}: no speech detected, nothing written")
                continue
            if args.language == "auto":
                # Rename outputs with the detected language, e.g. Movie.en.srt
                paths = output_paths(source, args.output_dir, detected, formats)
            write_outputs(segments, paths, args.max_chars)
            for target in parse_languages(args.translate_to):
                if target == detected:
                    continue
                print(f"  translating to {target}...", flush=True)
                translated = translate_segments(segments, target)
                write_outputs(translated, output_paths(source, args.output_dir, target, formats), args.max_chars)
            print(f"  done: {len(segments)} subtitle lines ({detected})")
        except Exception as error:
            failures += 1
            print(f"  FAILED {source.name}: {error}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
