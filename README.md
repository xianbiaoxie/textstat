# textstat

Text statistics for mixed Chinese/English scripts — character and word
counts, sentences, paragraphs, estimated reading (narration) time, and a
warning when a sentence runs too long to read aloud comfortably.

Built for script and intro-copy authors who need to know "how long will
this take to say?" before recording. Pure Python standard library, no
dependencies, one file.

## Usage

```bash
# Analyze a file
python3 textstat.py script.txt

# Slower narration pace, machine-readable output
python3 textstat.py script.txt --speed 180 --json

# Several files at once (JSON becomes a list; text mode adds a total)
python3 textstat.py intro.txt outro.txt

# Pipe text in
cat intro.md | python3 textstat.py --json
```

Example output:

```text
Characters (no spaces) : 1284
  CJK characters       : 1102
  Latin words          : 41
  Numbers              : 6
Word count (units)     : 1149
Sentences              : 58  (average 19.81 units)
Paragraphs             : 12
Lines                  : 64
Reading time           : 4:47  (287.25s at 240 units/min)
Longest sentence       : #23, 96 units
  …the sentence itself…
Warning: Longest sentence is 96 units (sentence #23), over the 80-unit
limit — consider splitting it for narration.
```

Or from Python:

```python
from textstat import analyze_text

report = analyze_text("你好，world。这是一个测试。", speed=240)
print(report["word_count"], report["reading_time"])  # 9 0:02
print(report["longest_sentence"]["text"])
```

## How counting works

A **reading unit** is one CJK character (Han, kana, Hangul), one
Latin-script word, or one number. `word_count` is the total number of
units — the figure that makes Chinese and English text comparable, and
the one that drives the reading-time estimate:

```text
reading_time = word_count / speed        (speed = units per minute)
```

- `--speed` defaults to **240 units/min**, a typical Chinese narration
  pace. For English narration try `--speed 150`; for a calm bedtime-story
  delivery, 180–200. Time your own reading of one page and set `--speed`
  to match — the estimate is only as good as this number.
- Latin words keep internal apostrophes and hyphens together: `don't`
  and `well-known` each count once. Numbers keep decimals and thousands
  separators together: `3.14` and `1,000` each count once.
- A sentence ends at terminal punctuation (`。！？!?…` or a sentence-final
  `.`); decimals (`3.14`), abbreviations (`Dr.`) and initials (`A. Smith`)
  do not split sentences. A paragraph break also ends an unterminated
  sentence, and a final fragment without punctuation still counts.
  Single line breaks do not end a sentence, so wrapped lines stay together.
- `--max-sentence` (default 80 units) sets the longest-sentence warning
  threshold. The report always names the longest sentence, its position
  and its length, warning or not.
- `--json` prints an object for a single input and a list for several,
  including per-category counts, `reading_time_seconds`, the full
  longest-sentence text, and any `warnings`. Suitable for piping into
  `jq` or a build script.
- Input is read as UTF-8 (a BOM is stripped); use `--encoding` for other
  encodings. Empty input is valid and reports zeros.

## Notes

- Reading time is an estimate for planning, not a promise: pauses,
  emphasis and dialogue all move the real number.
- Markdown markup is counted as ordinary characters; strip it first if
  you need exact spoken length.

## Development

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
