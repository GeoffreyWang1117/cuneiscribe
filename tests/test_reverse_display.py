"""The plain reverse projection must not present an alphabetical accident as the reading.

Every reverse list in the reference table is sorted by code point, so its first
entry is arbitrary: 𒀀 starts with 'u4 and 𒈗 with biszeba. When a list is sorted,
its order carries no preference and the projection uses the sign's Unicode name
(A -> a, LUGAL -> lugal, SHA -> ša), else the first conventional spelling. A list
in any other order is the table author's choice and is kept. --json always keeps
table order.
"""

import json
import sys
import unicodedata

import pytest

from cuneiscribe import CuneiformConverter
from cuneiscribe.interfaces import cli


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


@pytest.fixture(scope="module")
def reverse_table(reference_table_path):
    return json.loads(reference_table_path.read_text(encoding="utf-8"))["unicode_to_transliteration"]


def test_reference_lists_are_sorted(reverse_table):
    # Premise of the rule: the reference table carries no preference order.
    assert all(readings == sorted(readings) for readings in reverse_table.values())
    assert reverse_table["𒀀"][0] == "'u4" and reverse_table["𒈗"][0] == "biszeba"


@pytest.mark.parametrize(("glyphs", "reading"), [
    ("𒀀", "a"),        # CUNEIFORM SIGN A; table starts with 'u4
    ("𒈗", "lugal"),    # LUGAL; table starts with biszeba
    ("𒀭", "an"),       # AN; table starts with /dimer/
    ("𒊭", "ša"),       # SHA; prefers ša over sza
    ("𒈾", "na"),       # NA; table starts with aniku
    ("𒁹", "diš"),      # DISH; table starts with 1(barig)
    ("𒀉", "a₂"),       # A2; prefers subscript over ASCII a2
    ("𒋀", "šeš"),      # SHESH; prefers šeš over szesz
])
def test_sign_name_reading(conv, glyphs, reading):
    assert conv.from_cuneiform(glyphs) == reading


def test_conventional_spelling_without_name_match(conv, reverse_table):
    # LAGAB TIMES A has no single-word name; skip a'a3 (apostrophe) and a9 (ASCII digit).
    assert reverse_table["𒆹"][:3] == ["a'a3", "a9", "abbar"]
    assert conv.from_cuneiform("𒆹") == "abbar"


def test_words_and_compounds(conv, reverse_table):
    assert conv.from_cuneiform("𒀀𒈾 𒈗") == "a-na lugal"
    # A compound key has no Unicode name of its own; it takes its first conventional spelling.
    assert conv.from_cuneiform("𒀀𒀀") == reverse_table["𒀀𒀀"][0] == "ai"


def test_author_order_is_kept(tmp_path):
    # Not sorted, so this order is the author's preference, even against the sign name.
    conv = custom(tmp_path, {"d": "𒀭"}, {"𒀭": ["d", "an", "il"]})
    assert conv.from_cuneiform("𒀭") == "d"
    # Forward-only tables keep insertion order as before.
    conv = custom(tmp_path, {"il": "𒀭", "an": "𒀭"})
    assert conv.from_cuneiform("𒀭") == "il"


def test_sorted_custom_list_uses_sign_name(tmp_path):
    conv = custom(tmp_path, {"an": "𒀭"}, {"𒀭": ["an", "d", "il"]})
    assert conv.from_cuneiform("𒀭") == "an"
    conv = custom(tmp_path, {"an": "𒀭"}, {"𒀭": ["d", "dingir", "il"]})
    # No name match among sorted candidates: first conventional spelling, i.e. table order here.
    assert conv.from_cuneiform("𒀭") == "d"


def test_candidates_keep_table_order(conv, reverse_table):
    segment = conv.reverse_candidates("𒈗")[0]
    assert segment.candidates == reverse_table["𒈗"]
    assert segment.preferred == "lugal"


def test_cli_plain_and_json(monkeypatch, capsys, reverse_table):
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "cuneiform", "--reverse", "𒈗 𒀀𒈾"])
    cli.main()
    plain = capsys.readouterr()
    assert plain.out == "lugal a-na\n"
    assert "--json" in plain.err
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "cuneiform", "--reverse", "--json", "𒈗"])
    cli.main()
    [segment] = json.loads(capsys.readouterr().out)
    assert segment["candidates"] == reverse_table["𒈗"]
    assert segment["preferred"] == "lugal"


def test_sign_info_uses_unicode_name(conv):
    info = conv.get_sign_info("šar")
    assert info["cuneiform"] == "𒊬"
    # The Unicode name, not a name made up from the reading.
    assert info["name"] == "CUNEIFORM SIGN SAR"
    compound = conv.get_sign_info("{kaš}ulušin")
    assert compound["cuneiform"] == "𒁉𒀾𒀀𒀭"
    assert compound["name"] == " + ".join(unicodedata.name(ch) for ch in "𒁉𒀾𒀀𒀭")
    assert compound["name"].count("CUNEIFORM SIGN ") == 4


def test_cli_info_prints_unicode_name(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "info", "LUGAL"])
    cli.main()
    out = capsys.readouterr().out
    assert "U+12217" in out and "Name:      CUNEIFORM SIGN LUGAL" in out


@pytest.mark.parametrize(("glyphs", "reading"), [
    ("𒀸𒋩", "aš-šur"),          # candidates: asz-szur, aš-šur
    ("𒀀𒈕𒈾", "a-rin₄-na"),     # ASCII index and sz spellings come first
])
def test_compound_prefers_conventional_parts(conv, reverse_table, glyphs, reading):
    assert reverse_table[glyphs][0] != reading and reading in reverse_table[glyphs]
    assert conv.from_cuneiform(glyphs) == reading


def test_conventional_spelling_rule_per_part():
    from cuneiscribe.knowledge.cuneiform import _conventional
    assert _conventional("aš-šur") and _conventional("{d}aš-šur") and _conventional("a-rin₄-na")
    assert not _conventional("asz-szur") and not _conventional("a-rin4-na") and not _conventional("-")
