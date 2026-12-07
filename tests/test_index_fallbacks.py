"""Index notation: exact equivalents count as matches, stripping an index is a guess.

ASCII ATF writes ``du3`` for ``du₃``; both spell the same sign. Dropping the
index is different: in the reference table, 3,883 of the 3,923 indexed readings
whose bare form also exists map to a different glyph (du₃ = 𒆕, du = 𒁺). With
the caller-supplied tables 0.2.1 relies on, a missing ``du₃`` entry used to
yield 𒁺 as a full match and a tablet without a caveat.
"""

import json

import pytest

from cuneiscribe import CuneiformConverter
from cuneiscribe.pipeline.gating import assess_transliteration


def custom(tmp_path, forward):
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps({"transliteration_to_unicode": forward}), encoding="utf-8")
    return CuneiformConverter(mapping_path=str(path))


def test_reference_premise(reference_table_path):
    forward = json.loads(reference_table_path.read_text(encoding="utf-8"))["transliteration_to_unicode"]
    assert forward["du₃"] != forward["du"]


@pytest.mark.parametrize(("table", "reading"), [
    ({"du₃": "𒆕"}, "du3"),    # ASCII index, table uses subscripts
    ({"du3": "𒆕"}, "du₃"),    # subscript index, table uses ASCII digits
    ({"du₃": "𒆕"}, "DU3"),
])
def test_index_notation_is_exact(tmp_path, table, reading):
    conv = custom(tmp_path, table)
    result = conv.convert_detailed(reading)
    assert (result.text, result.units[0].method) == ("𒆕", "index_notation")
    decision = assess_transliteration(reading, conv)
    assert decision.suggestion == "render"


def test_stripped_index_is_flagged(tmp_path):
    conv = custom(tmp_path, {"du": "𒁺", "a": "𒀀"})
    result = conv.convert_detailed("a du₃")
    # The glyph is still shown for inspection, and coverage still counts it as matched.
    assert [u.method for u in result.units] == ["exact", "subscript"]
    assert result.matched == result.total == 2
    decision = assess_transliteration("a du₃", conv)
    assert decision.suggestion == "render_with_caveat"
    assert any("du₃" in w and "index" in w for w in decision.warnings)


def test_ascii_stripped_index_is_flagged(tmp_path):
    conv = custom(tmp_path, {"du": "𒁺"})
    decision = assess_transliteration("du3", conv)
    assert decision.mapping.units[0].method == "ascii_digits"
    assert decision.suggestion == "render_with_caveat"


def test_rule_fallback_is_not_upgraded(tmp_path, monkeypatch):
    from cuneiscribe.pipeline import gating
    from cuneiscribe.pipeline.validator import ValidationResult
    monkeypatch.setattr(gating, "validate", lambda text, source="": ValidationResult(False, 0.1, [], "fallback"))
    conv = custom(tmp_path, {"du": "𒁺"})
    assert assess_transliteration("du₃", conv).suggestion == "fallback"


@pytest.mark.parametrize(("reading", "entry"), [
    ("za7", "\U00012546"),    # unassigned code point in the reference table
    ("za₇", "\U00012546"),
    ("enegi3", "𒂗𒁶.X"),      # placeholder suffix
])
def test_placeholder_entry_is_not_replaced_by_another_sign(reference_table_path, reading, entry):
    # The table knows this reading and marks it as a gap. Dropping the index would
    # draw a different sign (za -> 𒍝), so the reading stays unresolved.
    forward = json.loads(reference_table_path.read_text(encoding="utf-8"))["transliteration_to_unicode"]
    assert forward[reading.replace("₇", "7")] == entry
    conv = CuneiformConverter(mapping_path=str(reference_table_path))
    result = conv.convert_detailed(reading)
    assert [(u.method, u.output) for u in result.units] == [("placeholder", f"[{reading}]")]
    assert result.unknown == [reading]
    assert conv.get_sign_info(reading) is None


def test_equivalent_notation_still_beats_a_placeholder(tmp_path):
    conv = custom(tmp_path, {"du3": "X", "du₃": "𒆕", "du": "𒁺"})
    assert [(u.method, u.output) for u in conv.convert_detailed("du3").units] == [("index_notation", "𒆕")]
    conv = custom(tmp_path, {"du₃": "X", "du": "𒁺"})
    assert conv.convert_detailed("du₃").unknown == ["du₃"]


def test_sign_info_reports_approximate_lookup(tmp_path, monkeypatch, capsys):
    import sys
    from cuneiscribe.interfaces import cli
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps({"transliteration_to_unicode": {"du": "𒁺"}}), encoding="utf-8")
    conv = CuneiformConverter(mapping_path=str(path))
    assert conv.get_sign_info("du")["method"] == "exact"
    assert conv.get_sign_info("du₃")["method"] == "subscript"
    monkeypatch.setenv("CUNEISCRIBE_MAPPING_PATH", str(path))
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "info", "du₃"])
    cli.main()
    out = capsys.readouterr().out
    assert "𒁺" in out and "approximate" in out.lower() and "du₃" in out
