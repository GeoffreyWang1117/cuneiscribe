"""Public lookup contracts against a caller-supplied table and both legacy formats."""

import json
import sys
from io import StringIO

import pytest

from cuneiscribe import CuneiformConverter
from cuneiscribe.interfaces import cli
from cuneiscribe.knowledge import cuneiform


@pytest.fixture(scope="module")
def table(reference_table_path):
    return json.loads(reference_table_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def conv(table, reference_table_path):
    converter = CuneiformConverter(mapping_path=str(reference_table_path))
    assert converter.num_signs == len(table["transliteration_to_unicode"]) > 0
    return converter


def custom(tmp_path, forward, reverse=None):
    table = {"transliteration_to_unicode": forward}
    if reverse is not None:
        table["unicode_to_transliteration"] = reverse
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps(table), encoding="utf-8")
    return CuneiformConverter(mapping_path=str(path))


@pytest.mark.parametrize(("reading", "glyphs", "pieces"), [
    ("nūr-ili", "𒍂", ["nūr-ili"]),
    ("a-na", "𒀀𒈾", ["a", "na"]),
    ("mat šammi", "𒌑", ["mat šammi"]),
    ("{kaš}ulušin", "𒁉𒀾𒀀𒀭", ["{kaš}ulušin"]),
])
def test_forward(conv, reading, glyphs, pieces):
    assert conv.to_cuneiform(reading) == glyphs
    result = conv.convert_detailed(reading)
    assert result.text == glyphs
    assert [u.source for u in result.units] == pieces
    assert all(u.method == "exact" for u in result.units)
    assert "".join(u.output for u in result.units) == glyphs
    assert result.matched == result.total == len(pieces)
    assert result.coverage == 1 and result.unknown == []


def test_longest_phrase_and_exact_case(tmp_path):
    # Distinct signs stand in for A-E; placeholder outputs would not count as matches.
    conv = custom(tmp_path, {
        "ab": "𒀀", "ab cd": "𒀁", "ab cd ef": "𒀂", "AB CD EF": "𒀃", "x.y": "𒀄",
    })
    result = conv.convert_detailed("ab AB CD EF Ab Cd Ef x.y")
    assert result.text == "𒀀 𒀃 𒀂 𒀄"
    assert [u.method for u in result.units] == ["exact", "exact", "lowercase", "exact"]
    assert [u.source for u in result.units] == ["ab", "AB CD EF", "Ab Cd Ef", "x.y"]


def test_forward_reporting(conv):
    result = conv.convert_detailed("{d}aš-šur A₉₉₉.qzzzz a999 ...")
    assert result.text == "𒀸𒋩 𒀀[qzzzz] 𒀀 …"
    assert [(u.source, u.method) for u in result.units] == [
        ("{d}", "determinative"), ("aš-šur", "exact"), ("A₉₉₉", "subscript"),
        ("qzzzz", "unknown"), ("a999", "ascii_digits"), ("...", "gap"),
    ]
    assert result.unknown == ["qzzzz"]
    assert (result.matched, result.total, result.coverage) == (3, 4, 0.75)
    assert conv.convert_detailed("qzzzz").coverage == 0


def test_phrase_with_whitespace(conv):
    result = conv.convert_detailed("mat\t šammi MAT  ŠAMMI")
    assert result.text == "𒌑 𒌑"
    assert [(u.source, u.method) for u in result.units] == [
        ("mat\t šammi", "whitespace"), ("MAT  ŠAMMI", "whitespace_lowercase"),
    ]


def test_determinatives_inside_fallback_word(conv):
    result = conv.convert_detailed("a-{d}na{m}")
    assert result.text == "𒀀𒈾"
    assert [u.source for u in result.units] == ["a", "{d}", "na", "{m}"]
    assert result.matched == result.total == 2


@pytest.mark.parametrize("marker", ["...", "<gap>", "<big_gap>"])
def test_gap_between_syllables(conv, marker):
    result = conv.convert_detailed(f"a-{marker}-na")
    assert result.text == "𒀀…𒈾"
    assert [(u.source, u.method) for u in result.units] == [
        ("a", "exact"), (marker, "gap"), ("na", "exact"),
    ]
    assert result.matched == result.total == 2


@pytest.mark.parametrize(("source", "text", "methods"), [
    (" \t", "", []),
    ("{d}", "", ["determinative"]),
    ("<gap> <big_gap> ...", "… … …", ["gap"] * 3),
])
def test_no_countable_readings(conv, source, text, methods):
    result = conv.convert_detailed(source)
    assert result.text == text
    assert [u.method for u in result.units] == methods
    assert result.unknown == []
    assert result.matched == result.total == 0
    assert result.coverage is None


def test_reverse_longest_with_word_boundaries(conv, table):
    single = table["unicode_to_transliteration"]["𒀀"]
    double = table["unicode_to_transliteration"]["𒀀𒀀"]
    assert "a" in single and "ai" in double
    # Sorted lists project their sign-name reading (A -> a), see test_reverse_display.py.
    assert conv.from_cuneiform("𒀀𒀀 𒀀 𒀀") == "ai a a"
    segments = conv.reverse_candidates("𒀀𒀀\t𒀀 𒀀")
    assert [(s.source, s.kind, s.candidates) for s in segments] == [
        ("𒀀𒀀", "sign", double), ("\t", "boundary", []), ("𒀀", "sign", single),
        (" ", "boundary", []), ("𒀀", "sign", single),
    ]


def test_reverse_gaps_and_unknowns(conv):
    assert conv.from_cuneiform("𒀀…𒐾?  𒀀") == "a-...-[U+1243E]-? a"
    segments = conv.reverse_candidates("…𒐾?")
    assert [(s.source, s.kind, s.candidates) for s in segments] == [
        ("…", "gap", []), ("𒐾", "unknown", []), ("?", "unknown", []),
    ]
    assert conv.reverse_candidates("") == []
    assert conv.from_cuneiform(" \t") == ""


def test_legacy_reverse_strings(tmp_path):
    conv = custom(tmp_path, {"a": "𒀀"}, {"𒀀": "a", "𒀀𒀀": "aya"})
    assert conv.from_cuneiform("𒀀𒀀") == "aya"
    assert conv.reverse_candidates("𒀀𒀀")[0].candidates == ["aya"]


def test_forward_only_aliases(tmp_path):
    conv = custom(tmp_path, {"aya": "𒀀𒀀", "ai": "𒀀𒀀", "a": "𒀀"})
    assert conv.from_cuneiform("𒀀𒀀") == "aya"
    assert conv.reverse_candidates("𒀀𒀀")[0].candidates == ["aya", "ai"]


def test_missing_table_requires_explicit_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("CUNEISCRIBE_MAPPING_PATH", raising=False)
    monkeypatch.setattr(cuneiform, "__file__", str(tmp_path / "package" / "cuneiform.py"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    for fallback in (tmp_path / ".cuneiscribe", tmp_path / "knowledge" / "sign_tables"):
        fallback.mkdir(parents=True)
        (fallback / "transliteration_mapping.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="mapping_path.*CUNEISCRIBE_MAPPING_PATH"):
        CuneiformConverter()


def test_worktree_copy_still_works_without_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("CUNEISCRIBE_MAPPING_PATH", raising=False)
    monkeypatch.setattr(cuneiform, "__file__", str(tmp_path / "cuneiform.py"))
    (tmp_path / "transliteration_mapping.json").write_text(
        '{"transliteration_to_unicode": {"local": "\U00012000"}}', encoding="utf-8")
    assert CuneiformConverter().to_cuneiform("local") == "𒀀"


def test_explicit_table_takes_precedence(tmp_path, monkeypatch):
    path = tmp_path / "absent.json"
    monkeypatch.setenv("CUNEISCRIBE_MAPPING_PATH", str(path))
    with pytest.raises(FileNotFoundError, match=r"absent\.json.*CUNEISCRIBE_MAPPING_PATH"):
        CuneiformConverter()
    assert custom(tmp_path, {"test": "𒀀"}).to_cuneiform("test") == "𒀀"


def test_bad_custom_path(tmp_path):
    path = tmp_path / "bad-mapping.json"
    with pytest.raises(FileNotFoundError, match=path.name):
        CuneiformConverter(str(path))
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match=path.name):
        CuneiformConverter(str(path))


@pytest.mark.parametrize("data", [
    {},
    {"transliteration_to_unicode": {"bad": 123}},
    {"unicode_to_transliteration": {"𒀀": [None]}},
])
def test_malformed_table(tmp_path, data):
    path = tmp_path / "malformed.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=path.name):
        CuneiformConverter(str(path))


def test_reverse_cli(table, monkeypatch, capsys):
    glyph = "𒀀𒀀"
    expected = table["unicode_to_transliteration"][glyph]
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "cuneiform", "--reverse", glyph])
    cli.main()
    plain = capsys.readouterr()
    assert plain.out == expected[0] + "\n"
    assert "--json" in plain.err
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "cuneiform", "--reverse", "--json", glyph])
    cli.main()
    detailed = capsys.readouterr()
    assert json.loads(detailed.out) == [
        {"source": glyph, "kind": "sign", "candidates": expected, "preferred": expected[0]},
    ]
    assert detailed.err == ""

    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "cuneiform", "--reverse", "𒀀𒀀𒀀"])
    cli.main()
    single = capsys.readouterr()
    assert single.out == "ayayaₓ\n" and single.err == ""


def test_reverse_json_from_stdin(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "cuneiform", "--reverse", "--json"])
    monkeypatch.setattr(sys, "stdin", StringIO("𒀀\t…?\n"))
    cli.main()
    segments = json.loads(capsys.readouterr().out)
    assert [(s["source"], s["kind"]) for s in segments] == [
        ("𒀀", "sign"), ("\t", "boundary"), ("…", "gap"), ("?", "unknown"), ("\n", "boundary"),
    ]
