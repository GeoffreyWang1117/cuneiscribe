"""Check the reader-facing examples and metric attributions using public inputs only."""

import json
import re
import shlex
import sys
from html import unescape
from pathlib import Path

import pytest

from cuneiscribe.interfaces import cli
from cuneiscribe.models import translator

ROOT = Path(__file__).resolve().parents[1]


def document(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    if path.endswith(".html"):
        text = unescape(re.sub(r"<[^>]+>", " ", text))
    return " ".join(text.split())


@pytest.mark.parametrize("path", ["README.md", "docs/index.html"])
def test_metric_attribution(path):
    text = document(path).lower()
    for direction, score in (("akkadian → english", "49.1"), ("english → akkadian", "48.5")):
        assert re.search(re.escape(direction) + r"[ |a-z]*" + re.escape(score) + r" bleu", text)
    assert re.search(r"2,812.{0,40}akkademia validation", text) and "single reference" in text
    assert re.search(r"95\.3% token coverage.{0,90}1,000.{0,85}test", text)
    assert re.search(r"manuscript reports.{0,40}<10\s*ms per tablet", text)
    assert "rule score" in text and "per transliteration" in text
    assert "supply your own" in text and "verified download" in text
    assert "not been independently remeasured" in text and "unverified" in text


def test_citation_identifies_manuscript():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    citation = re.search(r"```bibtex\n(.*?)\n```", readme, re.DOTALL)[1]
    assert citation.startswith("@unpublished{") and "TabletCraft" in citation
    assert not re.search(r"^\s*(doi|eprint|booktitle|url)\s*=", citation, re.MULTILINE)


@pytest.mark.parametrize("path", ["README.md", "docs/index.html"])
def test_documented_weight_free_lookup(monkeypatch, capsys, path):
    match = re.search(r'(cuneiscribe cuneiform "nūr-ili")\s*(?:#\s*→\s*)?(𒍂)', document(path))
    assert match, "expected a lookup command followed by its output"
    monkeypatch.setattr(sys, "argv", shlex.split(match[1]))
    cli.main()
    assert capsys.readouterr().out.strip() == match[2]


def test_readme_translation_commands(monkeypatch, capsys, tmp_path):
    class FixedTranslator:
        def __init__(self, model_path):
            assert Path(model_path).is_dir()

        def to_english(self, text):
            assert text == "LUGAL"
            return "the king"

        def to_akkadian(self, text):
            assert text == "The king"
            return "qzzzz"

    monkeypatch.setattr(translator, "AkkadianTranslator", FixedTranslator)
    monkeypatch.setattr("cuneiscribe.core.AkkadianTranslator", FixedTranslator)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "my-checkpoint").mkdir()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    commands = re.findall(r"^cuneiscribe (?:translate|craft) .+$", readme, re.MULTILINE)
    outputs = {}
    for command in commands:
        args = shlex.split(command, comments=True)
        assert "--model" in args
        monkeypatch.setattr(sys, "argv", args)
        cli.main()
        output = capsys.readouterr().out.strip()
        if args[1] == "craft":
            assert json.loads(output)["akkadian"] == "qzzzz"
            outputs["craft"] = True
        else:
            outputs[args[args.index("--to") + 1]] = output
    assert outputs == {"ak": "qzzzz", "en": "the king", "craft": True}
