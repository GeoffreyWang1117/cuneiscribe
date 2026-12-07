"""Model selection through the public API and CLI, without fetching weights."""

import json
from pathlib import Path
import runpy
import sys
from unittest.mock import Mock

import pytest
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

from cuneiscribe import AkkadianTranslator, CuneiScribe
from cuneiscribe.interfaces import cli


@pytest.fixture
def no_load(monkeypatch):
    loaders = []
    for factory in (AutoTokenizer, AutoModelForSeq2SeqLM):
        loader = Mock(side_effect=AssertionError("unexpected from_pretrained call"))
        monkeypatch.setattr(factory, "from_pretrained", loader)
        loaders.append(loader)
    yield
    for loader in loaders:
        loader.assert_not_called()


def test_no_implicit_api_model(no_load):
    with pytest.raises(ValueError, match="model_path"):
        AkkadianTranslator().to_english("LUGAL")


def test_translate_requires_model(no_load, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "translate", "The king"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    output = capsys.readouterr()
    assert exc.value.code != 0 and not output.out
    assert "--model" in output.err and "cuneiscribe cuneiform" in output.err


def test_craft_without_model(no_load, monkeypatch, capsys, tmp_path):
    result = CuneiScribe().craft("The king")
    assert result.suggestion == "fallback" and result.image is None
    assert result.validation_score is None
    dest = tmp_path / "tablet.svg"
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "craft", "The king", "--json", "-o", str(dest)])
    cli.main()
    row = json.loads(capsys.readouterr().out)
    assert row["suggestion"] == "fallback" and row["saved_path"] is None
    assert any("model" in w.lower() for w in row["warnings"])
    assert not dest.exists()


@pytest.mark.parametrize("source", ["missing", "checkpoints/typo", "./missing", "config.json"])
def test_invalid_local_source_stops_before_load(no_load, monkeypatch, tmp_path, capsys, source):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.json").touch()
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "translate", "LUGAL", "--to", "en", "--model", source])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    error = capsys.readouterr().err
    assert exc.value.code != 0 and source in error and "directory" in error.lower()


@pytest.mark.parametrize("source", ["hf://", "hf://owner/repo@", "hf://owner/repo/extra"])
def test_invalid_hub_source_stops_before_load(no_load, source):
    with pytest.raises(ValueError):
        AkkadianTranslator(source).to_akkadian("The king")


def test_local_directory_cannot_impersonate_hub_revision(no_load, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "fixture" / "translator").mkdir(parents=True)
    with pytest.raises(ValueError, match="shadows Hub repository"):
        AkkadianTranslator("hf://fixture/translator@v1").to_english("LUGAL")


def test_incomplete_checkpoint_has_no_remote_retry(monkeypatch, tmp_path, capsys):
    tokenizer = Mock()
    model = Mock(side_effect=OSError("missing weights"))
    monkeypatch.setattr(AutoTokenizer, "from_pretrained", tokenizer)
    monkeypatch.setattr(AutoModelForSeq2SeqLM, "from_pretrained", model)
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "craft", "The king", "--model", str(tmp_path)])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code != 0 and "missing weights" in capsys.readouterr().err
    for loader in (tokenizer, model):
        loader.assert_called_once_with(str(tmp_path), local_files_only=True)


@pytest.mark.parametrize("configured", [False, True])
def test_spaces_model_setting(no_load, monkeypatch, configured):
    source = "hf://fixture/translator@v1" if configured else None
    if configured:
        monkeypatch.setenv("CUNEISCRIBE_MODEL", source)
    else:
        monkeypatch.delenv("CUNEISCRIBE_MODEL", raising=False)
    demo = Mock()
    monkeypatch.setattr("cuneiscribe.interfaces.demo.create_demo", demo)
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "app.py"))
    demo.assert_called_once_with(model_path=source)


@pytest.mark.parametrize("kind", ["local", "hub", "pinned"])
def test_selected_source_reaches_both_loaders(monkeypatch, tmp_path, kind):
    if kind == "local":
        source = tmp_path
        expected_source = str(tmp_path)
    else:
        source = "hf://fixture/translator"
        expected_source = "fixture/translator"
    revision = "b" * 40 if kind == "pinned" else None
    if revision:
        source += "@" + revision

    loaders = []
    for factory in (AutoTokenizer, AutoModelForSeq2SeqLM):
        loader = Mock()
        monkeypatch.setattr(factory, "from_pretrained", loader)
        loaders.append(loader)
    translator = AkkadianTranslator(source, device="cpu")
    for loader in loaders:
        loader.assert_not_called()
    generate = Mock(side_effect=["the king", "LUGAL"])
    monkeypatch.setattr(translator, "_generate", generate)
    assert translator.to_english("LUGAL") == "the king"
    assert translator.to_akkadian("The king") == "LUGAL"
    assert [call.args[0] for call in generate.call_args_list] == [
        "translate Akkadian to English: LUGAL", "translate English to Akkadian: The king",
    ]
    for loader in loaders:
        loader.assert_called_once()
        args, kwargs = loader.call_args
        assert args == (expected_source,)
        assert kwargs.get("local_files_only", False) == (kind == "local")
        assert kwargs.get("revision") == revision
