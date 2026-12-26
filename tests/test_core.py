import unittest
from pathlib import Path

from subtitle_generator.cli import parse_languages
from subtitle_generator.core import (
    Segment,
    clean_segments,
    collect_inputs,
    format_timestamp,
    output_paths,
    render_srt,
    render_transcript,
    render_vtt,
    wrap_text,
)


class TimestampTests(unittest.TestCase):
    def test_srt_format(self):
        self.assertEqual(format_timestamp(0), "00:00:00,000")
        self.assertEqual(format_timestamp(3661.5), "01:01:01,500")

    def test_vtt_separator(self):
        self.assertEqual(format_timestamp(61.25, "."), "00:01:01.250")

    def test_rounding_carry(self):
        self.assertEqual(format_timestamp(59.9999), "00:01:00,000")


class WrapTests(unittest.TestCase):
    def test_short_text_untouched(self):
        self.assertEqual(wrap_text("Hello there."), "Hello there.")

    def test_long_text_wraps_to_two_lines(self):
        wrapped = wrap_text("word " * 30)
        self.assertLessEqual(len(wrapped.splitlines()), 2)
        self.assertIn("word", wrapped)


class RenderTests(unittest.TestCase):
    segments = [Segment(1.0, 2.5, "Hello world."), Segment(3.0, 4.0, "  "), Segment(5.0, 4.0, "Backwards.")]

    def test_clean_drops_empty_and_fixes_range(self):
        cleaned = clean_segments(self.segments)
        self.assertEqual(len(cleaned), 2)
        self.assertGreater(cleaned[1].end, cleaned[1].start)

    def test_srt(self):
        srt = render_srt(self.segments)
        self.assertIn("1\n00:00:01,000 --> 00:00:02,500\nHello world.", srt)
        self.assertNotIn("  \n", srt)

    def test_vtt_header(self):
        self.assertTrue(render_vtt(self.segments).startswith("WEBVTT"))

    def test_transcript(self):
        self.assertIn("[00:00:01,000] Hello world.", render_transcript(self.segments))


class PathTests(unittest.TestCase):
    def test_output_beside_video_with_language(self):
        paths = output_paths(Path("/videos/Movie.mkv"), None, "en", ["srt", "txt"])
        self.assertEqual(paths["srt"], Path("/videos/Movie.en.srt"))
        self.assertEqual(paths["txt"], Path("/videos/Movie.en.txt"))

    def test_collect_inputs_missing(self):
        with self.assertRaises(FileNotFoundError):
            collect_inputs(["/definitely/not/here.mp4"])


if __name__ == "__main__":
    unittest.main()


class LanguageTests(unittest.TestCase):
    def test_parse_multiple_languages(self):
        self.assertEqual(parse_languages("id, ja,es, zh-CN"), ["id", "ja", "es", "zh-CN"])

    def test_parse_dedupes_and_empty(self):
        self.assertEqual(parse_languages("id,id"), ["id"])
        self.assertEqual(parse_languages(None), [])
