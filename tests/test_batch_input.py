"""read_input tolerates the files people actually hand to `cuneiscribe batch`."""

import pytest

from cuneiscribe.pipeline.batch import read_input


def test_jsonl_blank_lines_are_skipped(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text('{"text": "LUGAL"}\n\n   \n{"input": "a-na"}\n\n', encoding="utf-8")
    assert read_input(str(path)) == ["LUGAL", "a-na"]


def test_jsonl_bad_line_names_its_line(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text('{"text": "LUGAL"}\n{"text": \n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"in\.jsonl:2"):
        read_input(str(path))
    path.write_text('{"text": "LUGAL"}\n["a"]\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"in\.jsonl:2.*object"):
        read_input(str(path))


def test_empty_csv_is_an_empty_batch(tmp_path):
    path = tmp_path / "in.csv"
    path.write_text("", encoding="utf-8")
    assert read_input(str(path)) == []


def test_csv_with_byte_order_mark(tmp_path):
    # Spreadsheet exports often start with a UTF-8 BOM; the header must still be "text".
    path = tmp_path / "in.csv"
    # Without BOM handling the header reads "\ufefftext" and the english column is chosen.
    path.write_text("text,english\nLUGAL,king\na-na,to\n", encoding="utf-8-sig")
    assert read_input(str(path)) == ["LUGAL", "a-na"]


def test_cli_reports_bad_jsonl_without_traceback(tmp_path, monkeypatch, capsys):
    import sys
    from cuneiscribe.interfaces import cli
    path = tmp_path / "in.jsonl"
    path.write_text('{"text": "LUGAL"}\n\n[1, 2]\n', encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "batch", str(path), "-o", str(tmp_path / "out.jsonl")])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    err = capsys.readouterr().err
    assert exc.value.code == 2 and "in.jsonl:3" in err and "Traceback" not in err


def test_batch_summary_counts_skipped_items(caplog, reference_table_path):
    import logging
    from cuneiscribe import CuneiformConverter
    from cuneiscribe.pipeline.batch import process_batch
    conv = CuneiformConverter(mapping_path=str(reference_table_path))
    with caplog.at_level(logging.INFO, logger="cuneiscribe.batch"):
        rows = process_batch(["The king rules", "Hello"], translator=None, converter=conv, direction="en2ak")
    assert [r["status"] for r in rows] == ["skipped_no_model"] * 2
    [summary] = [r.getMessage() for r in caplog.records if "Batch complete" in r.getMessage()]
    assert "2 skipped (no model)" in summary
