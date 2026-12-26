<div align="center">

![Video Subtitle Generator](docs/assets/banner.svg)

# Video Subtitle Generator

**No subtitles online? Make your own. Locally, for free, in minutes.**

[![Version](https://img.shields.io/badge/version-0.3.0-244b36?style=flat-square)](pyproject.toml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue?style=flat-square)](LICENSE)
[![Whisper](https://img.shields.io/badge/powered%20by-faster--whisper-000000?style=flat-square)](https://github.com/SYSTRAN/faster-whisper)

[Install](#install) · [Usage](#usage) · [Models](#choosing-a-model) · [Translation](#translation) · [FAQ](#faq)

</div>

---

Point it at a video, get a `.srt` subtitle file and a timestamped transcript next to it. Transcription runs **entirely on your machine** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) — no uploads, no API keys, no per-minute billing. Born from subtitling a TV episode that had no subtitles anywhere on the internet.

## Features

- **Batch mode** — files, folders, or whole season directories with `--recursive`
- **Resume-friendly** — videos that already have subtitles are skipped automatically
- **SRT, VTT, and transcript** output, named `Movie.en.srt` so players pick them up automatically
- **Auto language detection**, or pin it with `--language`
- **Optional translation to many languages at once** — Indonesian, Japanese, Spanish, Korean, Chinese, and 100+ more, in a single run
- **Name hints** — `--prompt` tells Whisper the character and place names to expect
- **CPU-friendly** — int8 inference runs fine without a GPU; CUDA is used automatically when present
- **Lightweight by design** — only the audio track is ever read, downmixed to 16 kHz mono; `--low-memory` transcribes from a tiny temporary opus file so RAM stays flat on long videos
- **Audio extraction** — convert MP4/MKV/TS and friends to small MP3, Opus, M4A, or WAV, with or without transcription
- **Handles odd containers** — audio is decoded through ffmpeg, so `.ts` recordings and friends just work

## Install

You need Python 3.10+ and [ffmpeg](https://ffmpeg.org/download.html) on your PATH.

```bash
git clone https://github.com/fishmenfish/video-subtitle-generator.git
cd video-subtitle-generator
pip install .
```

For translation support:

```bash
pip install ".[translate]"
```

## Usage

```bash
# One video, subtitles written beside it
subtitle-generator "Whale Wars S1-E1.ts"

# A whole season folder, recursively
subtitle-generator "D:/Shows/Whale Wars" --recursive

# Pin the language, use a bigger model, also make Indonesian + Japanese + Spanish subtitles
subtitle-generator episode.mkv --language en --model medium --translate-to id,ja,es

# Hint the names Whisper will hear
subtitle-generator episode.mkv --prompt "Sea Shepherd, Paul Watson, Nisshin Maru, Antarctica"

# All three formats into a specific folder
subtitle-generator movie.mp4 --formats srt,vtt,txt --output-dir subtitles/

# Just convert video to small audio, no transcription
subtitle-generator movie.mkv --audio-only                    # Movie.mp3
subtitle-generator movie.mkv --audio-only --extract-audio opus   # smallest

# Subtitles + keep the extracted audio, low-memory mode for long videos
subtitle-generator "long episode.ts" --extract-audio opus --low-memory
```

Run `subtitle-generator --help` for every option.

![Terminal example](docs/assets/terminal.svg)

## Choosing a model

| Model | Size | Speed on CPU | Quality |
| --- | --- | --- | --- |
| `tiny` | 75 MB | Very fast | Rough draft |
| `base` | 145 MB | Fast | Watchable |
| `small` | 480 MB | Moderate | **Default. Good balance** |
| `medium` | 1.5 GB | Slow | Noticeably better names/accents |
| `large-v3` | 3 GB | Very slow | Best; bring a GPU |

Models download once on first use and are cached afterwards. A 43-minute episode takes roughly 5–10 minutes with `small` on a typical desktop CPU.

## Translation

`--translate-to` takes one language code or a comma-separated list, and writes an extra subtitle file per language (`Movie.id.srt`, `Movie.ja.srt`, ...) using the optional `deep-translator` extra. The original-language subtitles are always kept.

```bash
subtitle-generator movie.mkv --translate-to id          # Indonesian
subtitle-generator movie.mkv --translate-to ja,ko,zh-CN # Japanese, Korean, Chinese
subtitle-generator movie.mkv --translate-to es,pt,fr,de # Spanish, Portuguese, French, German
```

Common codes: `id` Indonesian, `en` English, `ja` Japanese, `ko` Korean, `zh-CN` Chinese (Simplified), `zh-TW` Chinese (Traditional), `es` Spanish, `pt` Portuguese, `fr` French, `de` German, `ar` Arabic, `hi` Hindi, `th` Thai, `vi` Vietnamese, `ms` Malay, `tl` Filipino. Any other code the translation service supports works too.

Note that translation sends subtitle *text* (not your video) to the translation service; skip the flag if you want everything fully offline.

## Lightweight mode

Whisper only listens at 16 kHz mono, so the video track and stereo hi-fi audio are pure waste. A 1.2 GB episode shrinks to about **8 MB of opus** or 10 MB of MP3. Two flags use that:

- `--extract-audio opus|mp3|m4a|wav` saves that small audio file beside the video (add `--audio-only` to skip transcription and use it as a plain converter).
- `--low-memory` transcribes from a temporary opus file that Whisper streams itself, instead of holding the whole decoded audio in RAM. On a 3-hour video that is the difference between roughly 700 MB of RAM and almost none. Recommended for weak PCs and long files.

## How it works

![How it works](docs/assets/workflow.svg)

1. ffmpeg decodes the audio track to 16 kHz mono, whatever the container.
2. faster-whisper transcribes it with voice-activity detection, so music and silence don't become fake dialogue.
3. Cues are cleaned, wrapped to two readable lines, and written as SRT/VTT plus a timestamped transcript.

## FAQ

**Does it work offline?**
Yes, after the one-time model download. The only online feature is optional translation.

**My subtitles drift out of sync.**
That usually means the source audio starts with an offset. Shift the `.srt` with any subtitle editor, or check whether the file has multiple audio tracks — ffmpeg picks the first one.

**Can it subtitle a live stream?**
No, it works on files. Record first, subtitle after.

**Which languages are supported?**
Everything Whisper supports — around 100 languages, including Indonesian, Japanese, and Korean.

## Development

```bash
python -m unittest discover -s tests -v
```

The formatting core has no Whisper dependency, so tests run anywhere in milliseconds.

## License

[MIT](LICENSE)
