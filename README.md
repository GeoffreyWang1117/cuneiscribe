# CuneiScribe

**Bridge a 4,000-year cultural gap — read and write in cuneiform.**

[![PyPI](https://img.shields.io/pypi/v/cuneiscribe.svg)](https://pypi.org/project/cuneiscribe/)
[![Paper](https://img.shields.io/badge/paper-C3NLP%202026-blue.svg)](#citation)
[![Code license: Apache-2.0](https://img.shields.io/badge/code_license-Apache--2.0-green.svg)](LICENSE)

CuneiScribe converts Akkadian transliteration to cuneiform using a sign table you supply and renders clay tablet images without model weights. With a compatible translation checkpoint, it also translates between English and Akkadian transliteration. Rules flag issues for review before rendering.

> Accepted to the 4th Workshop on Cross-Cultural Considerations in NLP (C3NLP 2026, co-located with ACL).

```
$ export CUNEISCRIBE_MAPPING_PATH=/path/to/your/signs.json
$ cuneiscribe cuneiform "LUGAL dan-nu LUGAL KUR aš-šur"
𒈗 𒆗𒉡 𒈗 𒆳 𒀸𒋩

$ cuneiscribe classify "The computer sends an email"
Type:       modern
Confidence: 0.70
Warnings:
  - Contains 2 modern concept(s) with no direct Akkadian equivalent
```

> All outputs are machine-generated approximations. Consult Assyriological expertise for research or public-facing use.

## Showcase

These illustrations show the two translation directions. Outputs from a checkpoint you supply may differ.

### Reading the past: Epic of Gilgamesh → English

```
Input (Akkadian):  ša naq-ba i-mu-ru i-šid ma-a-ti ša kul-la-ta i-du-u₂
Cuneiform:         𒊭 𒅘𒁀 𒄿𒈬𒊒 𒄿𒋃 𒈠𒀀𒋾 𒊭 𒆰𒆷𒋫 𒄿𒁺𒌑
English:           "What Naqba saw, the fortress of all the lands, which knows all of them."
```

<p align="center">
  <img src="assets/showcase_gilgamesh.svg" width="500" alt="Gilgamesh tablet"/>
</p>

### Writing the past: Shakespeare → Cuneiform

```
Input (English):   "To be, or not to be, that is the question"
Akkadian:          šá-a-šú u la šá-a-šú šá-a-lu
```

```
Input (English):   "The king sent a letter to his brother"
Akkadian:          LUGAL a-na ŠEŠ-šu i-sap-ra
Cuneiform:         𒈗 𒀀𒈾 𒋀𒋗 𒄿𒉺𒅁𒊏
```

<p align="center">
  <img src="assets/showcase_royal.svg" width="500" alt="Royal inscription tablet"/>
</p>

### Confidence gating in action

```
$ cuneiscribe classify "The king rules the land"
Type:       short
Confidence: 0.85
Mode:       experience          ← Input classification

$ cuneiscribe classify "Send me an email about the algorithm"
Type:       modern
Confidence: 0.70
Mode:       educational
Warnings:
  - Contains 2 modern concept(s) with no direct Akkadian equivalent
                                ← Warning: these concepts have no Akkadian equivalent

$ cuneiscribe classify "<script>alert(1)</script>"
Type:       anomalous
Confidence: 0.90
Warnings:
  - Input rejected              ← Blocked: anomalous input
```

## Install

```bash
pip install cuneiscribe
```

### Supply a sign table

**0.2.1 ships without a sign table.** The wheel and source distribution omit
the local 14,240-reading compilation. CDLI declares no data license for the
reviewed repository, Akkademia's LICENSE and README give conflicting terms,
and the compilation lacks per-reading source records. [Third-party notices](THIRD_PARTY_NOTICES.md)

Use a UTF-8 JSON file with a `transliteration_to_unicode` object mapping reading
strings to Unicode glyph strings. An optional `unicode_to_transliteration`
object maps glyph strings to ordered lists of readings. With just the forward
map, reverse lookup returns matching readings in insertion order.

This example creates its own one-entry table with a made-up reading and works
immediately after installation.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cuneiscribe import CuneiScribe

with TemporaryDirectory() as directory:
    path = Path(directory) / "my-signs.json"
    path.write_text(json.dumps({"transliteration_to_unicode": {"demo": "𒀀"}}), encoding="utf-8")
    scribe = CuneiScribe(mapping_path=str(path))
    assert scribe.converter.to_cuneiform("demo") == "𒀀"
    assert scribe.converter.from_cuneiform("𒀀") == "demo"
```

For the CLI, Web demo or Python defaults, set `CUNEISCRIBE_MAPPING_PATH` to
your own table file. An explicit `mapping_path` takes precedence. In a source
checkout, the converter can still use the local table beside `cuneiform.py`
when both settings are omitted. The examples below assume your table contains
the illustrated readings.

Check a table before you rely on it:

```bash
cuneiscribe check-table my-signs.json        # exit 1 if it finds problems
cuneiscribe check-table my-signs.json --json # full report
```

It reports as problems what lookup cannot see on its own: two spellings of one
reading that point to different signs (`du3` / `du₃`, `šá` / `ša₂`), keys that
are not NFC and so never match normalized input, and keys the JSON file repeats
(the parser keeps only the last). As notes it lists placeholder outputs, which
lookup treats as unresolved, and whether reverse lists are in sorted order.

## Quick Start

### CLI

```bash
# Point this at your own UTF-8 JSON table
export CUNEISCRIBE_MAPPING_PATH=/path/to/your/signs.json

# Convert transliteration to cuneiform
cuneiscribe cuneiform "nūr-ili"             # → 𒍂

# Show every registered reading of a compound sign, in table order
cuneiscribe cuneiform --reverse --json "𒀀𒀀"

# Classify input before processing
cuneiscribe classify "The king rules"       # → short, 0.85, experience mode

# Render as clay tablet
cuneiscribe render "šar kiš-ša-ti" -o tablet.svg

# Look up a sign
cuneiscribe info LUGAL                      # → 𒈗, U+12217

# Check the table itself
cuneiscribe check-table "$CUNEISCRIBE_MAPPING_PATH"
```

### Translation weights

Supply your own compatible, fine-tuned checkpoint for translation. The package contains no translation weights. A verified download, fixed revision and redistribution terms for the TabletCraft paper checkpoint are unavailable here. The translator no longer selects a default model.

`--model` and the Python `model_path` argument accept a local directory containing the weights, tokenizer and configuration. Replace `./my-checkpoint` below with your directory. Unprefixed paths, including `owner/repo`, are always local. To select a trusted Hugging Face Hub repository explicitly, use `hf://owner/repo`. Pin a commit with `hf://owner/repo@COMMIT_SHA` to reproduce your selection.

```bash
cuneiscribe translate "The king" --to ak --model ./my-checkpoint
cuneiscribe translate "LUGAL" --to en --model ./my-checkpoint
cuneiscribe craft "The king" --model ./my-checkpoint --json
```

Without `--model`, `translate` exits with usage guidance. With a sign table configured, `craft --json` returns a `fallback` with a warning and leaves the output path untouched.

### Python API

```python
from cuneiscribe import CuneiScribe, classify

# Check input first
result = classify("I love pizza")
print(result.input_type)   # "short"
print(result.warnings)     # []

# Uses the sign table selected by CUNEISCRIBE_MAPPING_PATH
result = CuneiScribe().transliterate_and_render("LUGAL dan-nu", output_path="tablet.svg")
print(result.saved_path)   # Path written by this call, or None

# Full pipeline with your translation weights
tc = CuneiScribe(model_path="./my-checkpoint")
result = tc.craft("The mighty king")

print(result.akkadian)     # Transliteration
print(result.cuneiform)    # Unicode cuneiform
print(result.validation_score)  # Transliteration rule score
print(result.mapping_coverage)  # Fraction of countable units matched
print(result.suggestion)   # "render" / "render_with_caveat" / "fallback"
print(result.warnings)     # List of caveats
```

For lookup details, call `CuneiformConverter().convert_detailed(text)`. Its
`units` record each source fragment, lookup method and output. Coverage counts a
registered reading such as `nūr-ili` as one unit and counts fallback syllables
individually. Gaps and omitted determinatives are excluded. Coverage is `None`
when there are no countable units. A table entry whose output is not a glyph
string, such as a placeholder `x → X`, a private-use code point or an
unassigned cuneiform code point, counts as unresolved: it is listed in
`unknown`, shown as `[x]`, and a registered multi-syllable placeholder falls
back to its syllables.

Accented vowels follow the usual convention for sign indices: acute is 2 and
grave is 3, so `šá` is looked up as `ša₂`, `ù` as `u₃` and `KÙ` as `KU₃` when
the table has no literal accented entry (method `accent`). A reading with both
an accent and an explicit index, or with two accents, stays unknown.
ASCII and subscript indices are interchangeable (`du3` finds `du₃` and vice
versa, method `index_notation`). If only the bare reading is in the table, the
converter still shows its glyph but marks the unit as approximate (methods
`subscript` / `ascii_digits`) and the display decision adds a caveat, since
`du₃` and `du` are different signs; `cuneiscribe info` prints the same caveat.
A reading the table registers as a placeholder (for example `za₇`) is never
replaced by its bare reading's sign.

Direct rendering now warns on partial coverage. For example, `LUGAL qzzzz`
renders with a caveat and lists `qzzzz` in `result.unknown`. With `qzzzz` alone
or only a gap, rendering falls back and leaves the output path untouched.
You can inspect the lookup text with `cuneiscribe cuneiform` in every case.
The CLI `render` command still accepts raw cuneiform Unicode directly.

The compatibility field `confidence` gives the rule score for translated
output and the mapping coverage for supplied transliteration (0.0 for an empty
denominator). For research, `craft(..., force_render=True)` or `craft --force`
can render a quality fallback. The original `suggestion` is retained and
`forced` records the override. For PNG, `image` contains bytes in memory or
`None` after a file write. Use `saved_path` to identify a successful save.

`reverse_candidates(text)` returns ordered segments with `source`, `kind`,
`candidates` (table order) and `preferred`, the reading the plain reverse
command prints. If a sign's list is in any order other than sorted, that order
is treated as the table author's choice and its first reading is preferred. A
sorted list carries no preference, so the reading that matches the sign's
Unicode name is preferred (`𒀀 → a`, `𒈗 → lugal`, `𒊭 → ša`), otherwise the
first reading spelled conventionally in every part (`𒀸𒋩 → aš-šur`, not
`asz-szur`). Neither rule estimates frequency; use `--json` to see every
candidate. To state a preference in your own table, give the list in an order
other than sorted.

### Web Demo

```bash
pip install cuneiscribe[serve]
python -m cuneiscribe.interfaces.demo
```

The local demo starts in transliteration mode. Add `--model ./my-checkpoint` for the translation tabs. The Spaces entry point accepts the same model source through `CUNEISCRIBE_MODEL`.

## How It Works

```
User Input
    │
    ▼
Input Classifier ──→ anomalous? → REJECT
    │
    ▼
ByT5 Translation (En→Ak)
    │
    ▼
Output Validator (transliteration rule score)
    │
    ▼
Cuneiform Converter (user-supplied sign table)
    │
    ▼
Display decision (rules + coverage) ──→ FALLBACK (transliteration only)
    │
    ▼
Tablet Renderer (SVG/PNG)
    │
    ▼
Result + Confidence + Warnings
```

Full mapping coverage keeps the rule suggestion. Partial coverage requires at
least a caveat. Zero matches, including a transliteration with no countable
units, produce a fallback.

## Features

| Feature | Description |
|---------|-------------|
| Confidence Gating | Input classification + output validation before rendering |
| Cuneiform Converter | Forward and reverse lookup with a user-supplied sign table |
| Clay Tablet Renderer | SVG/PNG clay tablets |
| Bidirectional NMT | English ↔ Akkadian transliteration with a caller-supplied checkpoint |
| CLI | `cuneiform`, `render`, `translate`, `craft`, `classify`, `info` commands |
| Web Demo | Gradio interface with 4-panel display |

### What the manuscript measured

TabletCraft reports corpus BLEU for its fine-tuned ByT5-base on the same 2,812 held-out Akkademia validation pairs in each direction.

| Translation direction | Corpus score |
|---|---|
| Akkadian → English | 49.1 BLEU |
| English → Akkadian | 48.5 BLEU |

English → Akkadian uses a single reference transliteration per input. Valid alternative spellings can score lower. The saved English → Akkadian evaluation summary rounds to 48.5 and has an empty BLEU signature.

TabletCraft reports **95.3% token coverage** on 1,000 transliterations sampled from the Akkademia test set. For rendering alone, the manuscript reports **<10 ms per tablet** without a GPU. The translation scores, coverage and timing have not been independently remeasured here.

At runtime, `validation_score` is a heuristic rule score computed per transliteration from checks such as length and repetition. It has no probability calibration. `mapping_coverage` measures the fraction of lookup units matched in that input.

## Architecture

```
cuneiscribe/
├── pipeline/      ← Confidence gating (classifier + validator)
├── models/        ← ByT5 bidirectional translator
├── knowledge/     ← Sign table loader + cuneiform converter
└── interfaces/    ← CLI, web demo, SVG renderer
```

Four decoupled layers. Swap the model, update sign tables, or add a dialect without breaking interfaces.

## Limitations

- English→Akkadian produces **approximate modern transliterations**, not authentic ancient text
- Trained on Neo-Assyrian/Old Babylonian data; other Akkadian dialects (e.g., Old Assyrian commercial texts) may have substantially lower quality
- The research system used 14,240 sign mappings and a 17K-lemma dictionary. Lookup coverage in this release depends on the table you supply.
- Currently English-only

See [ROADMAP.md](ROADMAP.md) for the engineering roadmap.

## Project Status

This package accompanies the TabletCraft manuscript. The codebase and PyPI package are maintained as a reference implementation. Issues and pull requests on GitHub are welcome.

## Paper

The manuscript records acceptance at C3NLP 2026. The final proceedings record, DOI and arXiv identifier remain unverified.

## Citation

The following entry identifies the manuscript.

```bibtex
@unpublished{wang2026tabletcraft,
  title={{TabletCraft}: Bridging a 4,000-Year Cultural Gap with Bidirectional {A}kkadian {NMT} and Cuneiform Rendering},
  author={Wang, Zhaohui},
  note={Manuscript accepted at C3NLP 2026},
  year={2026}
}
```

## License

CuneiScribe code is licensed under [Apache-2.0](LICENSE). The compiled sign
table has separate [third-party notices](THIRD_PARTY_NOTICES.md). For translation,
supply your own compatible checkpoint as described under [Translation weights](#translation-weights).
