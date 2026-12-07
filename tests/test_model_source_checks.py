"""Every entry point that takes --model reports a bad source before doing work."""

import sys
from unittest.mock import Mock

import pytest
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

from cuneiscribe.interfaces import cli, demo
from cuneiscribe.models.translator import AkkadianTranslator, ModelSourceError


@pytest.fixture
def loaders(monkeypatch):
    mocks = []
    for factory in (AutoTokenizer, AutoModelForSeq2SeqLM):
        loader = Mock(side_effect=AssertionError("must not load"))
        monkeypatch.setattr(factory, "from_pretrained", loader)
        mocks.append(loader)
    return mocks


def test_check_source_validates_without_loading(tmp_path, loaders):
    AkkadianTranslator(tmp_path, device="cpu").check_source()
    AkkadianTranslator("hf://owner/repo@" + "a" * 40, device="cpu").check_source()
    with pytest.raises(ModelSourceError, match="local checkpoint directory"):
        AkkadianTranslator(tmp_path / "absent", device="cpu").check_source()
    for loader in loaders:
        loader.assert_not_called()


def test_batch_reports_bad_model_before_processing(tmp_path, monkeypatch, capsys, loaders):
    source = tmp_path / "in.txt"
    source.write_text("LUGAL\n", encoding="utf-8")
    out = tmp_path / "out.jsonl"
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "batch", str(source), "--model", str(tmp_path / "absent"),
                                      "--direction", "ak2en", "-o", str(out)])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    captured = capsys.readouterr()
    assert exc.value.code == 2
    assert "absent" in captured.err and "Traceback" not in captured.err
    assert "Done:" not in captured.out and not out.exists()


def test_demo_launch_reports_bad_model_before_building(tmp_path, monkeypatch, loaders):
    create = Mock()
    monkeypatch.setattr(demo, "create_demo", create)
    with pytest.raises(SystemExit, match="absent"):
        demo.launch(str(tmp_path / "absent"))
    create.assert_not_called()


def test_spaces_entry_reports_bad_model_before_building(tmp_path, monkeypatch, loaders):
    import runpy
    from pathlib import Path
    create = Mock()
    monkeypatch.setattr(demo, "create_demo", create)
    monkeypatch.setenv("CUNEISCRIBE_MODEL", str(tmp_path / "absent"))
    with pytest.raises(SystemExit, match="absent"):
        runpy.run_path(str(Path(__file__).resolve().parents[1] / "app.py"))
    create.assert_not_called()
