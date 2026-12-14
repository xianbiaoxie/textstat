#!/usr/bin/env python3
"""textstat — text statistics for mixed Chinese/English scripts.

Counts characters, words, sentences and paragraphs, estimates reading
(narration) time at an adjustable speed, and flags over-long sentences.
Standard library only.

Counting model
--------------
A *reading unit* is one CJK character (Han, kana or Hangul), one
Latin-script word, or one number. ``word_count`` is the number of reading
units, which is the figure that drives the reading-time estimate:
``seconds = word_count / speed * 60`` where ``speed`` is units per minute
(default 240, a typical Chinese narration pace; try ~150 for English).

Usage
-----
    python3 textstat.py script.txt
    python3 textstat.py script.txt --speed 180 --json
    cat intro.md | python3 textstat.py --json

Or from Python::

    from textstat import analyze_text
    report = analyze_text("你好，world。", speed=240)
    print(report["word_count"], report["reading_time"])
"""

from __future__ import annotations

import argparse
import json
import re
import sys

__version__ = "1.0.0"
__all__ = ["analyze_text", "split_sentences", "count_units", "format_duration", "main"]

DEFAULT_SPEED = 240.0  # reading units per minute
DEFAULT_MAX_SENTENCE = 80  # reading units; longer sentences get a warning

# Han (incl. Extension A/B), compatibility ideographs, hiragana, katakana,
# Hangul syllables. Each such character is one reading unit.
_CJK_RE = re.compile(
    "["
    "\u3400-\u4dbf"  # CJK Extension A
    "\u4e00-\u9fff"  # CJK Unified Ideographs
    "\uf900-\ufaff"  # CJK Compatibility Ideographs
    "\u3040-\u309f"  # Hiragana
    "\u30a0-\u30ff"  # Katakana
    "\uac00-\ud7a3"  # Hangul Syllables
    "\U00020000-\U0002a6df"  # CJK Extension B
    "]"
)
# A Latin-script word: letters (accents included), with internal apostrophes
# or hyphens joining parts ("don't", "well-known" each count once).
_WORD_RE = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", re.UNICODE)
# A number, keeping decimals / thousands separators together ("3.14", "1,000").
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")

_TERMINATORS = set("。！？!?…")
_CLOSERS = set("”’\"')）】》」』")
# Tokens after which a "." is an abbreviation, not a sentence end.
_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc",
    "approx", "fig", "no", "vol", "pp", "e.g", "i.e", "u.s", "u.k",
}


def count_units(text: str) -> dict:
    """Return the raw unit counts for *text*.

    Keys: ``cjk_characters``, ``latin_words``, ``numbers`` and
    ``word_count`` (their sum — the reading-unit total).
    """
    cjk = len(_CJK_RE.findall(text))
    # Blank out CJK so the word regex does not swallow runs of Han characters.
    rest = _CJK_RE.sub(" ", text)
    latin = len(_WORD_RE.findall(rest))
    numbers = len(_NUMBER_RE.findall(rest))
    return {
        "cjk_characters": cjk,
        "latin_words": latin,
        "numbers": numbers,
        "word_count": cjk + latin + numbers,
    }


def _is_sentence_dot(text: str, i: int) -> bool:
    """True if the '.' at index *i* ends a sentence."""
    prev = text[i - 1] if i > 0 else ""
    nxt = text[i + 1] if i + 1 < len(text) else ""
    if prev.isdigit() and nxt.isdigit():
        return False  # decimal point, e.g. 3.14
    if nxt and (nxt.isalpha() or nxt.isdigit()):
        return False  # inside a token: example.com, e.g, 1.5x
    # Word immediately before the dot.
    j = i - 1
    while j >= 0 and (text[j].isalpha() or text[j] == "."):
        j -= 1
    token = text[j + 1:i].lower()
    if token in _ABBREVIATIONS:
        return False
    if len(token) == 1 and token.isalpha():
        return False  # initial, e.g. "A. Smith"
    return True


def split_sentences(text: str) -> list[str]:
    """Split *text* into sentences.

    A sentence ends at terminal punctuation (。！？!?… or a sentence-final
    '.') or at a paragraph break. A trailing fragment with no terminator
    still counts as a sentence if it contains a letter, digit or CJK
    character. Single line breaks do not end a sentence, so wrapped lines
    stay together.
    """
    sentences: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        sentence = "".join(buf).strip()
        buf.clear()
        if sentence and count_units(sentence)["word_count"] > 0:
            sentences.append(re.sub(r"\s+", " ", sentence))

    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        # Paragraph break ends any unterminated sentence.
        if ch == "\n":
            j = i
            blank_lines = 0
            while j < n and text[j] in " \t\r\n":
                if text[j] == "\n":
                    blank_lines += 1
                j += 1
            if blank_lines >= 2:
                flush()
                i = j
                continue
            buf.append(" ")
            i += 1
            continue
        buf.append(ch)
        is_end = ch in _TERMINATORS or (ch == "." and _is_sentence_dot(text, i))
        if is_end:
            # Absorb runs of terminators ("？！", "...") and closing quotes.
            j = i + 1
            while j < n and (text[j] in _TERMINATORS or text[j] == "."
                             or text[j] in _CLOSERS):
                buf.append(text[j])
                j += 1
            flush()
            i = j
            continue
        i += 1
    flush()
    return sentences


def format_duration(seconds: float) -> str:
    """Format *seconds* as ``M:SS`` (or ``H:MM:SS`` past an hour)."""
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def analyze_text(
    text: str,
    speed: float = DEFAULT_SPEED,
    max_sentence: int = DEFAULT_MAX_SENTENCE,
    source: str | None = None,
) -> dict:
    """Analyze *text* and return a JSON-serializable report dict.

    ``speed`` is reading units per minute (see module docstring);
    ``max_sentence`` is the longest-sentence warning threshold in units.
    """
    if speed <= 0:
        raise ValueError("speed must be positive (reading units per minute)")
    if max_sentence <= 0:
        raise ValueError("max_sentence must be positive")

    units = count_units(text)
    sentences = split_sentences(text)
    sentence_lengths = [count_units(s)["word_count"] for s in sentences]
    paragraphs = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()] \
        if text.strip() else []

    longest = None
    if sentences:
        idx = max(range(len(sentences)), key=lambda k: sentence_lengths[k])
        longest = {
            "index": idx + 1,  # 1-based position in the text
            "text": sentences[idx],
            "length": sentence_lengths[idx],  # reading units
            "characters": len(re.sub(r"\s", "", sentences[idx])),
        }

    long_count = sum(1 for length in sentence_lengths if length > max_sentence)
    warnings = []
    if longest and longest["length"] > max_sentence:
        warnings.append(
            f"Longest sentence is {longest['length']} units "
            f"(sentence #{longest['index']}), over the {max_sentence}-unit "
            f"limit — consider splitting it for narration."
        )

    seconds = units["word_count"] / speed * 60
    report = {
        "source": source,
        "characters": len(re.sub(r"\s", "", text)),  # excluding whitespace
        "characters_including_whitespace": len(text),
        "cjk_characters": units["cjk_characters"],
        "latin_words": units["latin_words"],
        "numbers": units["numbers"],
        "word_count": units["word_count"],
        "sentences": len(sentences),
        "paragraphs": len(paragraphs),
        "lines": len(text.splitlines()) if text else 0,
        "average_sentence_length": (
            round(sum(sentence_lengths) / len(sentence_lengths), 2)
            if sentence_lengths else 0
        ),
        "longest_sentence": longest,
        "long_sentence_count": long_count,
        "max_sentence": max_sentence,
        "speed": speed,
        "reading_time_seconds": round(seconds, 2),
        "reading_time": format_duration(seconds),
        "warnings": warnings,
    }
    return report


def _print_report(report: dict) -> None:
    longest = report["longest_sentence"]
    print(f"Characters (no spaces) : {report['characters']}")
    print(f"  CJK characters       : {report['cjk_characters']}")
    print(f"  Latin words          : {report['latin_words']}")
    print(f"  Numbers              : {report['numbers']}")
    print(f"Word count (units)     : {report['word_count']}")
    print(f"Sentences              : {report['sentences']}"
          f"  (average {report['average_sentence_length']} units)")
    print(f"Paragraphs             : {report['paragraphs']}")
    print(f"Lines                  : {report['lines']}")
    print(f"Reading time           : {report['reading_time']}"
          f"  ({report['reading_time_seconds']}s at "
          f"{report['speed']:g} units/min)")
    if longest:
        preview = longest["text"]
        if len(preview) > 120:
            preview = preview[:117] + "..."
        print(f"Longest sentence       : #{longest['index']}, "
              f"{longest['length']} units")
        print(f"  {preview}")
    else:
        print("Longest sentence       : (none)")
    for warning in report["warnings"]:
        print(f"Warning: {warning}")


def _positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def _positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="textstat",
        description="Text statistics for mixed Chinese/English scripts: "
                    "character/word counts, sentences, paragraphs, "
                    "estimated reading time, longest-sentence warning.",
    )
    parser.add_argument(
        "files", nargs="*", metavar="FILE",
        help="text file(s) to analyze; '-' or no file reads stdin",
    )
    parser.add_argument(
        "--speed", type=_positive_float, default=DEFAULT_SPEED,
        metavar="UNITS_PER_MIN",
        help=f"reading speed in units/minute (1 unit = 1 CJK character, "
             f"1 Latin word or 1 number; default {DEFAULT_SPEED:g}, "
             f"try ~150 for English narration)",
    )
    parser.add_argument(
        "--max-sentence", type=_positive_int, default=DEFAULT_MAX_SENTENCE,
        metavar="UNITS",
        help=f"warn when a sentence exceeds this many units "
             f"(default {DEFAULT_MAX_SENTENCE})",
    )
    parser.add_argument(
        "--encoding", default="utf-8-sig",
        help="input encoding (default utf-8-sig, which also strips a BOM)",
    )
    parser.add_argument("--json", action="store_true",
                        help="output JSON (object for one input, list for several)")
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    files = args.files or ["-"]
    if files == ["-"] and sys.stdin.isatty():
        parser.error("no input file given and stdin is a terminal; "
                     "pass a FILE or pipe text in")

    reports = []
    for path in files:
        try:
            if path == "-":
                text = sys.stdin.read()
                source = "<stdin>"
            else:
                with open(path, encoding=args.encoding) as fh:
                    text = fh.read()
                source = path
        except OSError as exc:
            print(f"textstat: cannot read {path}: {exc.strerror or exc}",
                  file=sys.stderr)
            return 2
        except UnicodeDecodeError as exc:
            print(f"textstat: {path} is not valid {args.encoding}: {exc}",
                  file=sys.stderr)
            return 2
        reports.append(analyze_text(text, speed=args.speed,
                                    max_sentence=args.max_sentence,
                                    source=source))

    if args.json:
        payload = reports[0] if len(reports) == 1 else reports
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    for i, report in enumerate(reports):
        if len(reports) > 1:
            if i:
                print()
            print(f"=== {report['source']} ===")
        _print_report(report)

    if len(reports) > 1:
        total_units = sum(r["word_count"] for r in reports)
        total_seconds = total_units / args.speed * 60
        print()
        print(f"Total: {total_units} units, "
              f"{sum(r['sentences'] for r in reports)} sentences, "
              f"reading time {format_duration(total_seconds)} "
              f"at {args.speed:g} units/min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
