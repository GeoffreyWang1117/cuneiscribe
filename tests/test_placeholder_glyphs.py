"""Table entries whose output is not a glyph string must not count as matches.

The reference table maps some readings to placeholders rather than signs, e.g.
``x -> "X"``, ``n -> "X"``, ``ni-ir -> "𒈿.X"`` and ``:: -> U+E100``. A placeholder
is a gap in the table, so coverage and the display decision must treat it as
unresolved (plan §4: gap markers are listed separately and never pass as hits).
"""

import json

import pytest

from cuneiscribe import CuneiformConverter, CuneiScribe


def custom(tmp_path, forward, reverse=None):
    table = {"transliteration_to_unicode": forward}
    if reverse is not None:
        table["unicode_to_transliteration"] = reverse
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps(table), encoding="utf-8")
    return CuneiformConverter(mapping_path=str(path))


@pytest.fixture(scope="module")
def conv(reference_table_path):
    return CuneiformConverter(mapping_path=str(reference_table_path))


def test_reference_placeholders_exist(reference_table_path):
    # Guard the premise: if the table is cleaned up, these cases lose their meaning.
    forward = json.loads(reference_table_path.read_text(encoding="utf-8"))["transliteration_to_unicode"]
    assert forward["x"] == "X" and forward["ni-ir"].endswith(".X") and forward["::"] == ""


def test_placeholder_is_unresolved(conv):
    result = conv.convert_detailed("x")
    assert [(u.source, u.method, u.output) for u in result.units] == [("x", "placeholder", "[x]")]
    assert (result.matched, result.total, result.unknown) == (0, 1, ["x"])
    assert result.text == "[x]"


def test_placeholder_whole_key_falls_back_to_syllables(conv):
    # "ni-ir" is registered only as "𒈿.X"; both syllables are real signs.
    expected = conv.to_cuneiform("ni") + conv.to_cuneiform("ir")
    result = conv.convert_detailed("ni-ir")
    assert result.text == expected
    assert [(u.source, u.method) for u in result.units] == [("ni", "exact"), ("ir", "exact")]
    assert result.matched == result.total == 2


def test_partial_coverage_with_placeholder(conv):
    result = conv.convert_detailed("LUGAL x")
    assert (result.matched, result.total, result.unknown) == (1, 2, ["x"])
    assert result.text == "𒈗 [x]"


def test_custom_table_ascii_and_private_use_outputs(tmp_path):
    conv = custom(tmp_path, {"ok": "𒀀", "pua": "", "dot": "𒀀.X", "spaced": "𒀀 𒀀"})
    result = conv.convert_detailed("ok pua dot spaced")
    assert [u.method for u in result.units] == ["exact", "placeholder", "placeholder", "placeholder"]
    assert (result.matched, result.total) == (1, 4)
    assert result.unknown == ["pua", "dot", "spaced"]


def test_reverse_ignores_placeholder_keys(tmp_path):
    conv = custom(tmp_path, {"a": "𒀀", "x": "X"}, {"𒀀": ["a"], "X": ["x", "n"]})
    assert conv.from_cuneiform("X") == "X"
    assert [s.kind for s in conv.reverse_candidates("X𒀀")] == ["unknown", "sign"]


def test_sign_info_skips_placeholders(conv):
    assert conv.get_sign_info("x") is None
    assert conv.get_sign_info("LUGAL")["cuneiform"] == "𒈗"


@pytest.mark.parametrize(("text", "suggestion", "rendered"), [
    ("x x", "fallback", False),
    ("LUGAL x", "render_with_caveat", True),
])
def test_display_decision(tmp_path, text, suggestion, rendered):
    out = tmp_path / "tablet.svg"
    result = CuneiScribe().transliterate_and_render(text, output_path=str(out))
    assert result.suggestion == suggestion
    assert out.exists() is rendered
    assert "x" in result.unknown


def test_cuneiform_glyph_check_does_not_follow_the_interpreter(monkeypatch):
    # Python's unicodedata changes with the interpreter. Within the cuneiform blocks
    # the assigned ranges are fixed in code, so coverage and gating do not.
    from cuneiscribe.knowledge import cuneiform
    monkeypatch.setattr(cuneiform.unicodedata, "category", lambda ch: "Lo")
    assert cuneiform.is_glyph_string("\U00012543")          # last assigned Early Dynastic sign
    assert not cuneiform.is_glyph_string("\U00012546")      # unassigned, used by the reference table
    assert not cuneiform.is_glyph_string("\U0001246F")      # gap between numbers and punctuation
    assert cuneiform.is_glyph_string("𒈗𒀀")
