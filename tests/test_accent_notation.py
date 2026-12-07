"""Accented vowels are the conventional spelling of sign indices 2 and 3.

Assyriological transliteration writes ša₂ as šá and u₃ as ù (acute = 2,
grave = 3). The TabletCraft model emits this notation: on the saved En->Ak
predictions, 212 of 236 unresolved units are accented readings whose indexed
form is in the table. The converter tries the indexed form after the literal
spellings and records the method as "accent".
"""

import json
import unicodedata

import pytest

from cuneiscribe import CuneiformConverter, CuneiScribe


@pytest.fixture(scope="module")
def conv(reference_table_path):
    return CuneiformConverter(mapping_path=str(reference_table_path))


@pytest.mark.parametrize(("accented", "indexed"), [
    ("šá", "ša₂"), ("šú", "šu₂"), ("ú", "u₂"), ("ù", "u₃"), ("bé", "be₂"),
    ("lì", "li₃"), ("É", "e₂"), ("KÙ", "ku₃"), ("NITÁ", "nita₂"), ("LIMMÚ", "limmu₂"),
])
def test_accent_equals_index(conv, accented, indexed):
    result = conv.convert_detailed(accented)
    assert result.text == conv.to_cuneiform(indexed) != f"[{accented}]"
    assert [u.method for u in result.units] == ["accent"]
    assert result.matched == result.total == 1


def test_word_with_accents(conv):
    result = conv.convert_detailed("šá-a-šú")
    assert [(u.source, u.method) for u in result.units] == [("šá", "accent"), ("a", "exact"), ("šú", "accent")]
    assert result.text == conv.to_cuneiform("ša₂-a-šu₂")


def test_decomposed_input(conv):
    # NFD input (a + U+0301) means the same reading.
    nfd = unicodedata.normalize("NFD", "šá")
    assert nfd != "šá"
    assert conv.convert_detailed(nfd).text == conv.to_cuneiform("ša₂")


@pytest.mark.parametrize("reading", ["šá₂", "šá2", "áá", "qzzá"])
def test_ambiguous_or_unknown_accents_stay_unknown(conv, reading):
    # An explicit index plus an accent, two accents, or no indexed entry: never guess.
    assert conv.convert_detailed(reading).unknown == [reading]


def test_literal_entry_takes_precedence(tmp_path):
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"transliteration_to_unicode": {"šá": "𒀀", "ša₂": "𒁀"}}), encoding="utf-8")
    result = CuneiformConverter(str(path)).convert_detailed("šá")
    assert (result.text, result.units[0].method) == ("𒀀", "exact")


def test_accented_model_output_renders_without_caveat(tmp_path):
    # Before: 3 of 5 units unknown, so the tablet carried a caveat.
    result = CuneiScribe().transliterate_and_render("šá-a-šú u la", output_path=str(tmp_path / "t.svg"))
    assert result.unknown == [] and result.mapping_coverage == 1
    assert result.suggestion == "render"
