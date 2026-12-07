"""Bare numerals stay unknown, and the warning says how to write them.

Most of what remains unresolved in the saved En->Ak predictions is bare
numerals (5, 30, 60). A number has no single sign: 30 is 3(u), 60 may be
1(diš) or 1(geš₂) depending on the system, so guessing would draw the wrong
tablet. The display decision keeps them unknown and names the ATF count
notation the table does contain.
"""

from cuneiscribe import CuneiformConverter
from cuneiscribe.pipeline.gating import assess_transliteration


def test_count_notation_is_in_reference_table(reference_table_path):
    conv = CuneiformConverter(mapping_path=str(reference_table_path))
    assert conv.to_cuneiform("5(diš)") == "𒐊" and conv.to_cuneiform("3(u)") == "𒌍"


def test_bare_numeral_warning(reference_table_path):
    conv = CuneiformConverter(mapping_path=str(reference_table_path))
    decision = assess_transliteration("LUGAL 5 ANŠE 30", conv)
    assert decision.mapping.unknown == ["5", "30"]
    assert decision.suggestion == "render_with_caveat"
    [hint] = [w for w in decision.warnings if "numeral" in w]
    assert "5, 30" in hint and "5(diš)" in hint


def test_no_hint_without_bare_numerals(reference_table_path):
    conv = CuneiformConverter(mapping_path=str(reference_table_path))
    decision = assess_transliteration("LUGAL 5(diš) qzzzz", conv)
    assert decision.mapping.unknown == ["qzzzz"]
    assert not any("numeral" in w for w in decision.warnings)
