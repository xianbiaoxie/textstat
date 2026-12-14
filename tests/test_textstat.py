"""Tests for textstat. Run from the project root:

    python3 -m unittest discover -s tests -v
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from textstat import analyze_text, format_duration, main, split_sentences

PROJECT_ROOT = os.path.join(os.path.dirname(__file__), "..")


class TestMixedCounting(unittest.TestCase):
    def test_chinese_and_english(self):
        report = analyze_text("你好 world。Hello 世界！")
        self.assertEqual(report["cjk_characters"], 4)   # 你好世界
        self.assertEqual(report["latin_words"], 2)      # world, Hello
        self.assertEqual(report["numbers"], 0)
        self.assertEqual(report["word_count"], 6)
        self.assertEqual(report["sentences"], 2)
        self.assertEqual(report["paragraphs"], 1)

    def test_apostrophes_hyphens_and_numbers(self):
        report = analyze_text("Don't use well-known tools in 2026.")
        self.assertEqual(report["latin_words"], 5)  # Don't/use/well-known/tools/in
        self.assertEqual(report["numbers"], 1)
        self.assertEqual(report["word_count"], 6)
        self.assertEqual(report["sentences"], 1)

    def test_decimal_point_is_not_a_sentence_end(self):
        report = analyze_text("价格是3.14元。真的吗？是的！")
        self.assertEqual(report["sentences"], 3)
        self.assertEqual(report["numbers"], 1)  # 3.14 counts once

    def test_abbreviation_is_not_a_sentence_end(self):
        self.assertEqual(
            split_sentences("Dr. Smith arrived. He stayed."),
            ["Dr. Smith arrived.", "He stayed."],
        )

    def test_paragraphs_and_lines(self):
        report = analyze_text("第一段。\n还是第一段。\n\n第二段。\n")
        self.assertEqual(report["paragraphs"], 2)
        self.assertEqual(report["lines"], 4)
        self.assertEqual(report["sentences"], 3)

    def test_unterminated_fragment_counts_as_sentence(self):
        report = analyze_text("没有句号的一句话")
        self.assertEqual(report["sentences"], 1)
        self.assertEqual(report["word_count"], 8)


class TestReadingTime(unittest.TestCase):
    def test_default_speed(self):
        report = analyze_text("字" * 240)  # 240 units at 240/min
        self.assertEqual(report["reading_time_seconds"], 60.0)
        self.assertEqual(report["reading_time"], "1:00")

    def test_custom_speed(self):
        report = analyze_text("字" * 240, speed=120)
        self.assertEqual(report["reading_time_seconds"], 120.0)
        self.assertEqual(report["reading_time"], "2:00")

    def test_format_duration(self):
        self.assertEqual(format_duration(0), "0:00")
        self.assertEqual(format_duration(65), "1:05")
        self.assertEqual(format_duration(3661), "1:01:01")

    def test_invalid_speed_rejected(self):
        with self.assertRaises(ValueError):
            analyze_text("你好", speed=0)


class TestLongestSentence(unittest.TestCase):
    def test_longest_sentence_identified(self):
        report = analyze_text("短句。这是一个明显更长的句子，用来测试最长句提示。")
        longest = report["longest_sentence"]
        self.assertEqual(longest["index"], 2)
        self.assertTrue(longest["text"].startswith("这是一个明显更长的句子"))
        self.assertGreater(longest["length"], 10)
        self.assertEqual(report["warnings"], [])  # under the default limit

    def test_long_sentence_warning(self):
        report = analyze_text("字" * 30 + "。", max_sentence=10)
        self.assertEqual(report["long_sentence_count"], 1)
        self.assertEqual(len(report["warnings"]), 1)
        self.assertIn("30 units", report["warnings"][0])


class TestEmptyInput(unittest.TestCase):
    def test_empty_text(self):
        report = analyze_text("")
        self.assertEqual(report["word_count"], 0)
        self.assertEqual(report["sentences"], 0)
        self.assertEqual(report["paragraphs"], 0)
        self.assertEqual(report["reading_time_seconds"], 0)
        self.assertIsNone(report["longest_sentence"])
        self.assertEqual(report["warnings"], [])

    def test_whitespace_only(self):
        report = analyze_text("  \n\n \t ")
        self.assertEqual(report["word_count"], 0)
        self.assertEqual(report["sentences"], 0)


class TestCli(unittest.TestCase):
    def _run_main(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_json_output_for_file(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".txt", encoding="utf-8", delete=False
        ) as fh:
            fh.write("你好 world。这是一个测试。")
            path = fh.name
        try:
            code, out = self._run_main([path, "--json"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["source"], path)
        self.assertEqual(data["cjk_characters"], 8)  # 你好这是一个测试
        self.assertEqual(data["latin_words"], 1)
        self.assertEqual(data["sentences"], 2)
        self.assertIn("reading_time", data)

    def test_json_output_for_empty_file(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".txt", encoding="utf-8", delete=False
        ) as fh:
            path = fh.name
        try:
            code, out = self._run_main([path, "--json"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["word_count"], 0)
        self.assertIsNone(data["longest_sentence"])

    def test_human_output_and_speed_flag(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".txt", encoding="utf-8", delete=False
        ) as fh:
            fh.write("字" * 120 + "。")
            path = fh.name
        try:
            code, out = self._run_main([path, "--speed", "120"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        self.assertIn("Reading time", out)
        self.assertIn("1:00", out)  # 120 units at 120/min

    def test_stdin_via_subprocess(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, "textstat.py"), "--json"],
            input="Hello 世界。", capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["source"], "<stdin>")
        self.assertEqual(data["word_count"], 3)  # Hello + 世界

    def test_missing_file_returns_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = main(["/nonexistent/definitely-not-here.txt"])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err.getvalue())


if __name__ == "__main__":
    unittest.main()
