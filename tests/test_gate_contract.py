"""Public-entry contracts for display decisions and writes made by this request."""

import io
import json
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from cuneiscribe import CraftResult, CuneiScribe, CuneiformConverter, TabletRenderer, validate
from cuneiscribe.interfaces import cli
from cuneiscribe.models.translator import AkkadianTranslator
from cuneiscribe.pipeline.batch import process_batch


SOURCE = "The king"
CASES = [
    # output, matched, total, unknown, rule score, display decision
    ("LUGAL", 1, 1, [], 1.0, "render"),
    ("LUGAL qzzzz", 1, 2, ["qzzzz"], 1.0, "render_with_caveat"),
    ("qzzzz", 0, 1, ["qzzzz"], 1.0, "fallback"),
    ("<gap>", 0, 0, [], 1.0, "fallback"),
    ("@!@", 0, 1, ["@!@"], 0.8, "fallback"),
    ("LUGAL @!@", 1, 2, ["@!@"], 0.8, "render_with_caveat"),
]


class Translator:
    def __init__(self, output):
        self.output = output

    def to_akkadian(self, text):
        assert text == SOURCE
        return self.output

    def to_english(self, text):
        return "the king of the land"


def forbid(*args, **kwargs):
    pytest.fail("This path must stop before calling the dependency")


def run_cli(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", *map(str, args)])
    cli.main()
    return capsys.readouterr()


def check_warnings(warnings, unknown):
    for reading in unknown:
        assert any(reading in w for w in warnings)
    if "@!@" in unknown:
        assert any("unexpected characters" in w for w in warnings)


@pytest.mark.parametrize("output,matched,total,unknown,score,decision", CASES)
@pytest.mark.parametrize("direct", [False, True], ids=["craft", "direct"])
def test_api_display(monkeypatch, tmp_path, direct, output, matched, total, unknown, score, decision):
    scribe = CuneiScribe()
    scribe.translator = Translator(output)
    mapping = scribe.converter.convert_detailed(output)
    assert (mapping.matched, mapping.total) == (matched, total)
    dest = tmp_path / "tablet.png"
    if decision == "fallback":
        monkeypatch.setattr(scribe.renderer, "render_png", forbid)
    if direct:
        result = scribe.transliterate_and_render(output, format="png", output_path=dest)
    else:
        result = scribe.craft(SOURCE, format="png", output_path=dest)

    assert result.suggestion == decision
    assert result.akkadian == output
    assert result.mapping_coverage == (matched / total if total else None)
    assert result.confidence == ((result.mapping_coverage or 0.0) if direct else score)
    if not direct:
        assert result.validation_score == score
    assert result.unknown == unknown
    check_warnings(result.warnings, unknown)
    if decision == "fallback":
        assert result.warnings and result.cuneiform == ""
        assert result.saved_path is None and not dest.exists()
    else:
        assert result.cuneiform == mapping.text
        assert result.saved_path == str(dest) and dest.is_file()
    assert result.image is None


@pytest.mark.parametrize("output,matched,total,unknown,score,decision", CASES)
def test_batch_display(monkeypatch, output, matched, total, unknown, score, decision):
    monkeypatch.setattr(TabletRenderer, "render_svg", forbid)
    monkeypatch.setattr(TabletRenderer, "render_png", forbid)
    row, = process_batch([SOURCE], translator=Translator(output))
    assert row["status"] == row["suggestion"] == decision
    assert row["akkadian"] == output
    assert row["validate_score"] == row["validation_score"] == score
    assert row["valid"] and isinstance(row["validate_issues"], list)
    assert row["mapping_coverage"] == (matched / total if total else None)
    assert row["unknown"] == unknown
    check_warnings(row["warnings"], unknown)
    assert bool(row["cuneiform"]) == (decision != "fallback")


@pytest.mark.parametrize("output,matched,total,unknown,score,decision", CASES)
def test_cli_json(monkeypatch, capsys, tmp_path, output, matched, total, unknown, score, decision):
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", Translator(output).to_akkadian)
    dest = tmp_path / "craft.png"
    stdio = run_cli(monkeypatch, capsys, "craft", SOURCE, "--model", "stub", "--json", "-o", dest)
    row = json.loads(stdio.out)
    assert row["suggestion"] == decision
    assert (row["input"], row["type"], row["mode"]) == (SOURCE, "short", "experience")
    assert row["akkadian"] == output and bool(row["cuneiform"]) == (decision != "fallback")
    assert row["confidence"] == row["validation_score"] == score
    assert row["mapping_coverage"] == (matched / total if total else None)
    assert row["unknown"] == unknown
    check_warnings(row["warnings"], unknown)
    assert row["saved_path"] == (str(dest) if decision != "fallback" else None)
    assert dest.exists() == (decision != "fallback")


@pytest.mark.parametrize("output,matched,total,unknown,score,decision", CASES)
def test_web_buttons(monkeypatch, registered_callbacks, output, matched, total, unknown, score, decision):
    convert, direct_panels = registered_callbacks["Convert"]
    craft, craft_panels = registered_callbacks["Craft Tablet"]
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", Translator(output).to_akkadian)
    render = forbid if decision == "fallback" else lambda self, text, title: f"tablet with {text}"
    monkeypatch.setattr(TabletRenderer, "render_svg", render)

    direct_result = convert(output)
    craft_result = craft(SOURCE)
    assert len(direct_result) == direct_panels == 4
    assert len(craft_result) == craft_panels == 5
    assert craft_result[0] == output
    glyphs, image, direct_status, direct_warnings = direct_result
    assert (glyphs, image) == craft_result[1:3]
    assert bool(image) == (decision != "fallback")
    for status, warnings in [(direct_status, direct_warnings), (craft_result[4], craft_result[3])]:
        assert decision in status.lower()
        assert "coverage" in status.lower()
        assert (f"{matched / total:.2f}" if total else "n/a") in status.lower()
        for reading in unknown:
            assert reading in warnings
    assert "validation" in craft_result[4].lower() and f"{score:.2f}" in craft_result[4]


def test_reverse_translation_preserves_english(monkeypatch, registered_callbacks):
    translator = Translator("")
    monkeypatch.setattr(AkkadianTranslator, "to_english", translator.to_english)
    translate, panels = registered_callbacks["Translate"]
    assert panels == 1 and translate("qzzzz") == "the king of the land"
    row, = process_batch(["qzzzz"], translator=translator, direction="ak2en")
    assert (row["english"], row["status"], row["cuneiform"]) == (
        "the king of the land", "translated", "[qzzzz]"
    )
    assert row["mapping_coverage"] == 0 and row["unknown"] == ["qzzzz"]


@pytest.mark.parametrize("count,expected", [(6, "render_with_caveat"), (12, "fallback")])
def test_rules_can_downgrade_complete_mapping(monkeypatch, count, expected):
    scribe = CuneiScribe()
    scribe.translator = Translator(" ".join(["LUGAL"] * count))
    if expected == "fallback":
        monkeypatch.setattr(scribe.renderer, "render_png", forbid)
    result = scribe.craft(SOURCE, format="png")
    assert result.suggestion == expected and result.mapping_coverage == 1
    assert bool(result.image) == (expected != "fallback")
    assert any("repetition" in warning for warning in result.warnings)


def test_partial_mapping_preserves_rule_fallback(monkeypatch):
    scribe = CuneiScribe()
    scribe.translator = Translator("LUGAL " * 12 + "qzzzz")
    monkeypatch.setattr(scribe.renderer, "render_svg", forbid)
    result = scribe.craft(SOURCE)
    assert result.suggestion == "fallback" and result.mapping_coverage == 12 / 13
    assert result.unknown == ["qzzzz"] and result.validation_score < 0.4


def test_forced_quality_fallback(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", Translator("qzzzz").to_akkadian)
    dest = tmp_path / "forced.png"
    stdio = run_cli(monkeypatch, capsys, "craft", SOURCE, "--model", "stub", "--force",
                    "--json", "-o", dest)
    row = json.loads(stdio.out)
    assert row["suggestion"] == "fallback" and row["forced"]
    assert row["mapping_coverage"] == 0 and row["validation_score"] == 1
    assert row["unknown"] == ["qzzzz"] and row["cuneiform"] == "[qzzzz]"
    assert "forc" in " ".join(row["warnings"]).lower()
    assert row["saved_path"] == str(dest)
    with Image.open(dest) as png:
        assert png.format == "PNG"


@pytest.mark.parametrize("text,reason", [("", "empty"), ("x " * 1100, "length"), ("<tag>", "unsupported")],
                         ids=["empty", "too-long", "unsupported"])
def test_rejection_precedes_force_and_model(monkeypatch, tmp_path, text, reason):
    scribe = CuneiScribe()
    scribe.translator = SimpleNamespace(to_akkadian=forbid)
    monkeypatch.setattr(scribe.converter, "convert_detailed", forbid)
    monkeypatch.setattr(scribe.renderer, "render_png", forbid)
    dest = tmp_path / "old.png"
    dest.write_bytes(b"old tablet")
    result = scribe.craft(text, format="png", force_render=True, output_path=dest)
    assert result.input_text == text and result.input_type == "anomalous"
    assert result.suggestion == "fallback" and not result.forced
    assert reason in " ".join(result.warnings).lower()
    assert result.saved_path is result.image is result.mapping_coverage is result.validation_score is None
    assert dest.read_bytes() == b"old tablet"


def test_no_model_and_old_result_constructor(monkeypatch):
    old = CraftResult("in", "short", "LUGAL", "𒈗", None, 1, [], "experience", "render")
    assert old.saved_path is old.mapping_coverage is old.validation_score is None
    scribe = CuneiScribe()
    monkeypatch.setattr(scribe.renderer, "render_svg", forbid)
    result = scribe.craft(SOURCE, force_render=True)
    assert result.input_text == SOURCE and result.suggestion == "fallback"
    assert any("model" in w.lower() for w in result.warnings)
    assert result.image is result.saved_path is None and not result.forced


def test_cli_render_and_pure_lookup(monkeypatch, capsys, tmp_path):
    dest = tmp_path / "display.png"
    normal = run_cli(monkeypatch, capsys, "render", "LUGAL", "-o", dest)
    assert "Saved to" in normal.out and dest.is_file()
    with Image.open(dest) as png:
        assert png.size == (600, 170)  # CLI omits the default API caption.
    partial = run_cli(monkeypatch, capsys, "render", "LUGAL qzzzz", "-o", dest)
    assert "Saved to" in partial.out and "qzzzz" in partial.err
    before = dest.read_bytes()
    monkeypatch.setattr(TabletRenderer, "render_png", forbid)
    fallback = run_cli(monkeypatch, capsys, "render", "qzzzz", "-o", dest)
    assert "Saved to" not in fallback.out and "qzzzz" in fallback.err
    assert dest.read_bytes() == before
    plain = run_cli(monkeypatch, capsys, "cuneiform", "qzzzz")
    assert plain.out == "[qzzzz]\n"


def test_cli_raw_unicode_keeps_render_options(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(CuneiformConverter, "convert_detailed", forbid)
    seen = []

    def record(self, text, title):
        seen.append((text, title, self.width, self.font_size))
        return "<svg/>"

    monkeypatch.setattr(TabletRenderer, "render_svg", record)
    dest = tmp_path / "raw.svg"
    stdio = run_cli(monkeypatch, capsys, "render", "𒀀 𒈗", "--width", 420, "--font-size", 24,
                    "--title", "Raw signs", "-o", dest)
    assert "Saved to" in stdio.out and dest.read_text() == "<svg/>"
    assert seen == [("𒀀 𒈗", "Raw signs", 420, 24)]


def test_png_bytes_and_cli_save_message(monkeypatch, capsys, tmp_path):
    scribe = CuneiScribe()
    result = scribe.transliterate_and_render("LUGAL", format="png", title="")
    assert isinstance(result.image, bytes)
    with Image.open(io.BytesIO(result.image)) as png:
        assert png.format == "PNG" and png.size == (600, 210)
        png.load()
    dest = tmp_path / "tablet.png"
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", Translator("LUGAL").to_akkadian)
    stdio = run_cli(monkeypatch, capsys, "craft", SOURCE, "--model", "stub", "-o", dest)
    with Image.open(dest) as png:
        assert png.format == "PNG" and png.size == (600, 210)
        png.load()
    assert f"Saved to {dest}" in stdio.out
    assert "No tablet" not in stdio.out
    assert result.saved_path is None
    before = dest.read_bytes()
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", Translator("qzzzz").to_akkadian)
    fallback = run_cli(monkeypatch, capsys, "craft", SOURCE, "--model", "stub", "-o", dest)
    assert "Saved to" not in fallback.out and "fallback" in fallback.out
    assert dest.read_bytes() == before


def test_failed_save_does_not_announce_success(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", Translator("LUGAL").to_akkadian)
    dest = tmp_path / "missing" / "tablet.png"
    with pytest.raises(FileNotFoundError):
        run_cli(monkeypatch, capsys, "craft", SOURCE, "--model", "stub", "-o", dest)
    assert "Saved to" not in capsys.readouterr().out and not dest.exists()


def test_unexpected_characters_are_reported_stably():
    result = validate("@!@", SOURCE)
    assert result.score == 0.8 and result.suggestion == "render"
    assert any("3 unexpected characters" in issue and "@!" in issue for issue in result.issues)
