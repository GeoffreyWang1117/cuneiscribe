"""cuneiscribe check-table: problems in a caller-supplied sign table, found before lookup.

0.2.1 ships no table (D-91), so every user brings one. The converter resolves
each reading on its own and cannot notice that two spellings of one reading
disagree, that a key is unreachable from normalized input, or that JSON
silently kept the last of two duplicate keys. check_table reports these as
problems (exit 1) and the rest as notes.
"""

import json
import sys

import pytest

from cuneiscribe.interfaces import cli
from cuneiscribe.knowledge.table_check import check_table


def write(tmp_path, text):
    path = tmp_path / "signs.json"
    path.write_text(text, encoding="utf-8")
    return path


def test_reference_table_is_clean(reference_table_path):
    report = check_table(str(reference_table_path))
    assert report["problems"] == {}
    assert report["forward_entries"] == 14240
    notes = report["notes"]
    assert notes["placeholders"]["count"] == 28
    # 14 reverse keys are placeholders such as "X"; the converter ignores them.
    assert notes["reverse"] == {"entries": 1779, "sorted": 1779, "non_glyph_keys": 14, "derived": False}


def test_problems_are_found(tmp_path):
    path = write(tmp_path, json.dumps({"transliteration_to_unicode": {
        "du3": "𒆕", "du₃": "𒁺",                # same reading, two signs
        "šá": "𒊭", "ša₂": "𒀀",                  # accent spelling disagrees with index
        "lú": "𒇽",                        # decomposed accent: NFC input never matches
        "a": "𒀀", "x": "X",
    }}, ensure_ascii=False)[:-2] + ', "a": "𒀉"}}')    # duplicate key: JSON keeps the last
    report = check_table(str(path))
    problems = report["problems"]
    assert problems["index_notation_conflicts"] == [{"readings": ["du3", "du₃"], "outputs": ["𒆕", "𒁺"]}]
    assert problems["accent_conflicts"] == [{"readings": ["šá", "ša₂"], "outputs": ["𒊭", "𒀀"]}]
    assert problems["non_nfc_keys"] == ["lú"]
    assert problems["duplicate_keys"] == ["a"]
    assert report["notes"]["placeholders"] == {"count": 1, "examples": [["x", "X"]]}
    assert report["notes"]["reverse"]["derived"] is True


def test_cli_exit_codes(tmp_path, reference_table_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "check-table", str(reference_table_path)])
    cli.main()  # no problems: returns normally
    out = capsys.readouterr().out
    assert "14240 readings" in out and "No problems found" in out
    bad = write(tmp_path, json.dumps({"transliteration_to_unicode": {"du3": "𒆕", "du₃": "𒁺"}}, ensure_ascii=False))
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "check-table", str(bad), "--json"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert json.loads(capsys.readouterr().out)["problems"]["index_notation_conflicts"]


def test_cli_uses_configured_table_and_reports_bad_files(tmp_path, reference_table_path, monkeypatch, capsys):
    monkeypatch.setenv("CUNEISCRIBE_MAPPING_PATH", str(reference_table_path))
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "check-table"])
    cli.main()
    assert str(reference_table_path) in capsys.readouterr().out
    broken = write(tmp_path, "{not json")
    monkeypatch.setattr(sys, "argv", ["cuneiscribe", "check-table", str(broken)])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2 and "Invalid sign table" in capsys.readouterr().err
