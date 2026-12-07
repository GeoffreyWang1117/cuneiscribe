"""Cuneiform sign conversion: transliteration <-> Unicode cuneiform."""

import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


_GAPS = {"<gap>", "<big_gap>", "..."}
_DETERMINATIVE = re.compile(r"\{[^}]+\}")


# Assigned code points of the Cuneiform, Cuneiform Numbers and Punctuation, and
# Early Dynastic Cuneiform blocks (unchanged since Unicode 8.0). Fixed here so the
# glyph check does not depend on the interpreter's unicodedata version.
_CUNEIFORM_BLOCKS = (0x12000, 0x1254F)
_CUNEIFORM_ASSIGNED = ((0x12000, 0x12399), (0x12400, 0x1246E), (0x12470, 0x12474), (0x12480, 0x12543))


def _is_glyph(ch: str) -> bool:
    cp = ord(ch)
    if _CUNEIFORM_BLOCKS[0] <= cp <= _CUNEIFORM_BLOCKS[1]:
        return any(low <= cp <= high for low, high in _CUNEIFORM_ASSIGNED)
    return cp > 0x7F and not ch.isspace() and unicodedata.category(ch) not in ("Co", "Cn", "Cs")


def is_glyph_string(text: str) -> bool:
    """True if text can stand as signs: no ASCII, whitespace, private-use or unassigned code points.

    Tables may register placeholders such as ``x -> "X"``, ``ni-ir -> "𒈿.X"`` or
    an unassigned cuneiform code point. Those are gaps in the table, so they never
    count as a match.
    """
    return bool(text) and all(_is_glyph(ch) for ch in text)


@dataclass
class MappingUnit:
    """A source fragment, the lookup method used, and its contribution to the text."""

    source: str
    method: str
    output: str


@dataclass
class MappingResult:
    text: str
    units: list[MappingUnit]
    matched: int
    total: int
    unknown: list[str]

    @property
    def coverage(self) -> Optional[float]:
        """Fraction of countable units matched, excluding gaps and omitted determinatives."""
        return self.matched / self.total if self.total else None


@dataclass
class ReverseSegment:
    """A sign, boundary, gap or unknown code point. Candidates follow table order.

    ``preferred`` is the reading shown by the plain text projection (see
    ``preferred_reading``); it is None for anything but a sign.
    """

    source: str
    kind: str
    candidates: list[str]
    preferred: Optional[str] = None


_SUBSCRIPT_DIGITS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_ATF_FOLDS = (("sz", "sh"), ("š", "sh"), ("ḫ", "h"), ("ṣ", "s"), ("ṭ", "t"),
              ("s,", "s"), ("t,", "t"), ("ŋ", "g"))
# Unicode transliteration letters with subscript indices; no ASCII-ATF digits,
# apostrophes, slashes, parentheses or @-modifiers.
_CONVENTIONAL = re.compile(r"[a-zāēīūâêîûšṣṭḫŋ₀-₉ₓ]+")


def _fold(reading: str) -> str:
    """Compare a reading with a Unicode sign name: lower case, ASCII digits, sh for š."""
    folded = reading.lower().translate(_SUBSCRIPT_DIGITS)
    for old, new in _ATF_FOLDS:
        folded = folded.replace(old, new)
    return folded


def _conventional(reading: str) -> bool:
    """Conventional spelling in every part: aš-šur and {d}aš-šur, not asz-szur or a-rin4-na."""
    parts = [part for part in re.split(r"[-.{}]+", reading) if part]
    return bool(parts) and "sz" not in reading and all(_CONVENTIONAL.fullmatch(part) for part in parts)


def sign_name(glyphs: str) -> Optional[str]:
    """The single-word Unicode sign name of one glyph, e.g. LUGAL for U+12217."""
    name = unicodedata.name(glyphs, "") if len(glyphs) == 1 else ""
    if not name.startswith("CUNEIFORM SIGN "):
        return None
    name = name[len("CUNEIFORM SIGN "):]
    return None if " " in name else name


def preferred_reading(glyphs: str, candidates: list[str]) -> str:
    """Pick the reading the plain text projection shows for a sign.

    A list in any order other than sorted is the table author's preference, so
    its first reading is used. A sorted list carries no preference: use the
    reading that matches the sign's Unicode name (A -> a, LUGAL -> lugal,
    SHA -> ša), otherwise the first conventionally spelled reading. Either way,
    no frequency is implied, and ``candidates`` keeps table order.
    """
    if candidates != sorted(candidates):
        return candidates[0]
    name = sign_name(glyphs)
    if name is not None:
        target = _fold(name)
        matches = [reading for reading in candidates if _fold(reading) == target]
        if matches:
            return next((reading for reading in matches if _conventional(reading)), matches[0])
    return next((reading for reading in candidates if _conventional(reading)), candidates[0])


def format_readings(segments: list[ReverseSegment]) -> str:
    """Project first candidates to text, joining within words and preserving word breaks."""
    words = []
    readings = []
    for segment in segments:
        if segment.kind == "boundary":
            if readings:
                words.append("-".join(readings))
                readings = []
        elif segment.kind == "sign":
            readings.append(segment.preferred or segment.candidates[0])
        elif segment.kind == "gap":
            readings.append("...")
        elif 0x12000 <= ord(segment.source) <= 0x1254F:
            readings.append(f"[U+{ord(segment.source):05X}]")
        else:
            readings.append(segment.source)
    if readings:
        words.append("-".join(readings))
    return " ".join(words)


# Dropping a sign index is a guess: du₃ and du are different signs. These units
# keep their glyphs for inspection, and the display decision adds a caveat.
APPROXIMATE_METHODS = ("subscript", "ascii_digits")
_TO_SUBSCRIPT = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_TO_ASCII = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def index_spellings(reading: str) -> list[str]:
    """The same reading with its index in the other notation: du3 <-> du₃."""
    spellings = [re.sub(r"\d+$", lambda m: m[0].translate(_TO_SUBSCRIPT), reading),
                 reading.translate(_TO_ASCII)]
    return [s for s in dict.fromkeys(spellings) if s != reading]


# Acute and grave accents are the conventional spelling of sign indices 2 and 3.
_ACCENT_INDEX = {"\u0301": "₂", "\u0300": "₃"}


def accent_to_index(reading: str) -> Optional[str]:
    """šá -> ša₂, ù -> u₃, KÙ -> KU₃; None unless exactly one accented vowel and no index."""
    if re.search(r"[0-9₀-₉ₓ]", reading):
        return None
    decomposed = unicodedata.normalize("NFD", reading)
    marks = [i for i, ch in enumerate(decomposed) if ch in _ACCENT_INDEX]
    if len(marks) != 1 or marks[0] == 0 or decomposed[marks[0] - 1] not in "aeiuAEIU":
        return None
    index = _ACCENT_INDEX[decomposed[marks[0]]]
    return unicodedata.normalize("NFC", decomposed[:marks[0]] + decomposed[marks[0] + 1:]) + index


class MissingSignTableError(FileNotFoundError):
    """The caller has not supplied a readable sign table path."""


class CuneiformConverter:
    """Load the caller's JSON sign table from mapping_path or CUNEISCRIBE_MAPPING_PATH."""

    def __init__(self, mapping_path: Optional[str] = None):
        if mapping_path is None:
            mapping_path = os.environ.get("CUNEISCRIBE_MAPPING_PATH") or None
        guidance = ("Supply your own JSON sign table with mapping_path or set "
                    "CUNEISCRIBE_MAPPING_PATH to its file path.")
        # Preserve the author's adjacent worktree copy. Distributions omit it.
        path = Path(__file__).with_name("transliteration_mapping.json") if mapping_path is None else Path(mapping_path)
        try:
            with path.open(encoding="utf-8") as stream:
                data = json.load(stream)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError) as exc:
            reason = "No sign table configured" if mapping_path is None else f"No sign table file at {path}"
            raise MissingSignTableError(f"{reason}. {guidance}") from exc
        except ValueError as exc:
            raise ValueError(f"Invalid sign table {path}: {exc}") from exc

        sections = {"transliteration_to_unicode", "unicode_to_transliteration"}
        if not isinstance(data, dict) or sections.isdisjoint(data):
            raise ValueError(f"Missing mapping sections in {path}")
        self._t2u = data.get("transliteration_to_unicode", {})
        if not isinstance(self._t2u, dict) or not all(
            key and isinstance(value, str) and value for key, value in self._t2u.items()
        ):
            raise ValueError(f"Invalid transliteration_to_unicode entries in {path}")

        reverse = data.get("unicode_to_transliteration", {})
        if not isinstance(reverse, dict):
            raise ValueError(f"Invalid unicode_to_transliteration section in {path}")
        self._u2t: dict[str, list[str]] = {}
        for glyphs, readings in reverse.items():
            if isinstance(readings, str):
                readings = [readings]
            if not glyphs or not isinstance(readings, list) or not readings or not all(
                isinstance(r, str) and r for r in readings
            ):
                raise ValueError(f"Invalid readings for {glyphs!r} in {path}")
            if is_glyph_string(glyphs):
                self._u2t[glyphs] = readings
        if not reverse:
            for reading, glyphs in self._t2u.items():
                if is_glyph_string(glyphs):
                    self._u2t.setdefault(glyphs, []).append(reading)

        word_counts = {len(key.split()) for key in self._t2u}
        self._phrase_lengths = sorted((n for n in word_counts if n > 1), reverse=True)
        self._glyph_lengths = sorted({len(key) for key in self._u2t}, reverse=True)

    @property
    def num_signs(self) -> int:
        """Number of forward reading keys in the loaded table."""
        return len(self._t2u)

    def _lookup(
        self, reading: str, *, subscripts: bool = False, placeholders: bool = False,
    ) -> Optional[MappingUnit]:
        """Find a glyph string for reading. A placeholder entry is a miss unless requested.

        Order: literal, NFC-normalized, lower case; with ``subscripts`` (syllable
        level) then the other index notation (du3 <-> du₃), the accent convention
        (šá -> ša₂), and last the approximate index-stripping fallbacks
        (``APPROXIMATE_METHODS``). The first glyph string found wins.
        """
        normalized = unicodedata.normalize("NFC", reading)
        lower = normalized.lower()
        keys = [(reading, "exact"), (normalized, "nfc"), (lower, "lowercase")]
        if subscripts:
            keys += [(spelling, "index_notation") for spelling in index_spellings(lower)]
            indexed = accent_to_index(normalized)
            if indexed is not None:
                keys += [(indexed, "accent"), (indexed.lower(), "accent")]
            keys += [(re.sub(pattern, "", lower), method)
                     for pattern, method in ((r"[₀-₉]", "subscript"), (r"\d+$", "ascii_digits"))]
        placeholder = None
        for key, method in keys:
            if placeholder is not None and method in APPROXIMATE_METHODS:
                # The table knows this reading as a gap; a stripped index names another sign.
                break
            output = self._t2u.get(key)
            if output is None:
                continue
            if is_glyph_string(output):
                return MappingUnit(reading, method, output)
            placeholder = placeholder or MappingUnit(reading, "placeholder", f"[{reading}]")
        return placeholder if placeholders else None

    def _longest_reading(self, text: str, words: list[re.Match], index: int) -> tuple[int, Optional[MappingUnit]]:
        for size in self._phrase_lengths:
            if index + size > len(words):
                continue
            span = words[index:index + size]
            if any(word[0] in _GAPS for word in span):
                continue
            source = text[span[0].start():span[-1].end()]
            key = " ".join(word[0] for word in span)
            # Try both literal spellings before a case fallback at the same span.
            if key != source and source not in self._t2u and is_glyph_string(self._t2u.get(key, "")):
                return size, MappingUnit(source, "whitespace", self._t2u[key])
            unit = self._lookup(source)
            if unit is not None:
                return size, unit
            if key != source and is_glyph_string(self._t2u.get(key.lower(), "")):
                return size, MappingUnit(source, "whitespace_lowercase", self._t2u[key.lower()])
        return 1, self._lookup(words[index][0])

    def _syllables(self, word: str):
        for syllable in re.finditer(r"\.\.\.|[^.-]+", word):
            reading = syllable[0]
            if reading in _GAPS:
                yield syllable.start(), MappingUnit(reading, "gap", "…")
                continue
            unit = self._lookup(reading, subscripts=True, placeholders=True)
            if unit is None:
                unit = MappingUnit(reading, "unknown", f"[{reading}]")
            yield syllable.start(), unit

    def _word_units(self, word: str) -> list[MappingUnit]:
        """Strip unregistered determinatives, retry the whole word, then try syllables."""
        marks = list(_DETERMINATIVE.finditer(word))
        if not marks:
            return [unit for _, unit in self._syllables(word)]
        # Keep original offsets so even medial or trailing determinatives retain their position.
        located = []
        offsets = []
        start = 0
        for mark in marks:
            offsets.extend(range(start, mark.start()))
            located.append((mark.start(), MappingUnit(mark[0], "determinative", "")))
            start = mark.end()
        offsets.extend(range(start, len(word)))
        cleaned = "".join(word[i] for i in offsets)
        whole = MappingUnit(cleaned, "gap", "…") if cleaned in _GAPS else self._lookup(cleaned)
        pieces = [(0, whole)] if whole is not None else self._syllables(cleaned)
        for left, unit in pieces:
            first = offsets[left]
            last = offsets[left + len(unit.source) - 1]
            source = word[first:last + 1]
            located.append((first, MappingUnit(source, unit.method, unit.output)))
        located.sort(key=lambda item: item[0])
        return [unit for _, unit in located]

    def convert_detailed(self, text: str) -> MappingResult:
        """Match the longest registered readings and report each hit, fallback and omission."""
        words = list(re.finditer(r"\S+", text or ""))
        output = []
        units = []
        index = 0
        while index < len(words):
            word = words[index][0]
            size = 1
            if word in _GAPS:
                current = [MappingUnit(word, "gap", "…")]
            else:
                size, whole = self._longest_reading(text, words, index)
                current = [whole] if whole is not None else self._word_units(word)
            units.extend(current)
            glyphs = "".join(unit.output for unit in current)
            if glyphs:
                output.append(glyphs)
            index += size

        unknown = [unit.source for unit in units if unit.method in ("unknown", "placeholder")]
        total = sum(unit.method not in ("determinative", "gap") for unit in units)
        return MappingResult(" ".join(output), units, total - len(unknown), total, unknown)

    def to_cuneiform(self, transliteration: str) -> str:
        """Convert Akkadian transliteration to cuneiform, bracketing unknown readings."""
        return self.convert_detailed(transliteration).text

    def _reverse_sign(self, word: str, index: int) -> ReverseSegment:
        for size in self._glyph_lengths:
            if index + size > len(word):
                continue
            glyphs = word[index:index + size]
            if glyphs in self._u2t:
                candidates = self._u2t[glyphs]
                return ReverseSegment(glyphs, "sign", candidates.copy(), preferred_reading(glyphs, candidates))
        return ReverseSegment(word[index], "unknown", [])

    def reverse_candidates(self, text: str) -> list[ReverseSegment]:
        """Read the longest glyph string within each word and keep every candidate in table order."""
        segments = []
        for run in re.finditer(r"\s+|…|[^\s…]+", text):
            word = run[0]
            if word.isspace():
                segments.append(ReverseSegment(word, "boundary", []))
            elif word == "…":
                segments.append(ReverseSegment(word, "gap", []))
            else:
                index = 0
                while index < len(word):
                    segment = self._reverse_sign(word, index)
                    segments.append(segment)
                    index += len(segment.source)
        return segments

    def from_cuneiform(self, cuneiform: str) -> str:
        """Return the preferred reading (see ``preferred_reading``) of each matched glyph string."""
        return format_readings(self.reverse_candidates(cuneiform))

    def get_sign_info(self, syllable: str) -> Optional[dict]:
        """Get information about a cuneiform sign."""
        unit = self._lookup(syllable, subscripts=True)
        if unit is None:
            return None
        sign = unit.output
        names = [unicodedata.name(ch, "") for ch in sign]
        return {
            "transliteration": syllable,
            "method": unit.method,
            "cuneiform": sign,
            "unicode": f"U+{ord(sign[0]):05X}" if sign else None,
            # The Unicode character names, not a name derived from the reading.
            "name": " + ".join(names) if all(names) else None,
        }
