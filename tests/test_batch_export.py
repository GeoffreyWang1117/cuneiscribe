"""Round trips and failure recovery for the three batch export formats."""

import csv
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from cuneiscribe.pipeline.batch import process_batch, read_input, write_output


CSV_FIELDS = [
    "index", "input", "direction", "input_type", "mode", "classify_confidence",
    "classify_warnings", "english", "status", "akkadian", "valid", "validate_score",
    "validate_issues", "cuneiform", "suggestion", "warnings", "validation_score",
    "mapping_coverage", "unknown",
]


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        if path.suffix == ".csv":
            return list(csv.DictReader(stream))
        if path.suffix == ".jsonl":
            return [json.loads(line) for line in stream]
        return json.load(stream)


@pytest.fixture
def mixed_rows():
    outputs = {'The "king",\r\nreturns': "LUGAL", "The city": "LUGAL qzzzz", "The seal": "qzzzz"}
    translator = SimpleNamespace(to_akkadian=outputs.__getitem__, to_english=lambda text: "king")
    rows = process_batch(["<tag>", *outputs], translator=translator)
    rows += process_batch(["The tablet"])
    rows += process_batch(["LUGAL"], translator=translator, direction="ak2en")
    rows += process_batch(["nūr-ili"], direction="ak2en")
    rows[2]["z_notes"] = ['𒀀, "a"', "line\nbreak"]
    rows[-1]["a_source"] = {"readings": ["nūr-ili"]}
    assert [row["status"] for row in rows] == [
        "rejected", "render", "render_with_caveat", "fallback", "skipped_no_model",
        "translated", "skipped_no_model",
    ]
    return rows


@pytest.mark.parametrize("suffix", [".csv", ".jsonl", ".json"])
@pytest.mark.parametrize("first", ["rejected", "render"])
def test_mixed_round_trip(tmp_path, mixed_rows, first, suffix):
    rows = mixed_rows
    if first == "render":
        rows[0], rows[1] = rows[1], rows[0]
    path = tmp_path / ("batch" + suffix)
    path.write_bytes(b"previous export")
    write_output(rows, path)

    decoded = read_rows(path)
    if suffix == ".csv":
        fields = CSV_FIELDS + ["a_source", "z_notes"]
        assert list(decoded[0]) == fields
        assert len(decoded) == len(rows)
        for record, original in zip(decoded, rows):
            for key in fields:
                value = original.get(key)
                if isinstance(value, (list, dict)):
                    assert json.loads(record[key]) == value
                else:
                    assert record[key] == ("" if value is None else str(value))
    else:
        assert decoded == rows
    assert [row["direction"] for row in decoded] == ["en2ak"] * 5 + ["ak2en"] * 2
    if suffix in (".csv", ".jsonl"):
        assert read_input(path) == [row["input"] for row in rows]


@pytest.mark.parametrize("suffix", [".csv", ".jsonl", ".json"])
def test_empty_batch(tmp_path, suffix):
    path = tmp_path / ("batch" + suffix)
    path.write_bytes(b"previous export")
    write_output([], path)
    if suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as stream:
            assert list(csv.reader(stream)) == [CSV_FIELDS]
    elif suffix == ".jsonl":
        assert path.read_bytes() == b""
    else:
        assert read_rows(path) == []


def test_export_file_permissions(tmp_path):
    path = tmp_path / "batch.csv"
    reference = tmp_path / "ordinary-file"
    reference.touch()
    write_output([], path)
    assert path.stat().st_mode == reference.stat().st_mode

    path.chmod(0o640)
    mode = path.stat().st_mode
    write_output([{"input": "first"}], path)
    assert path.stat().st_mode == mode


@pytest.mark.parametrize("suffix", [".csv", ".jsonl", ".json"])
@pytest.mark.parametrize("failure", ["serialization", "replace"])
def test_failure_preserves_export_and_retry(tmp_path, monkeypatch, suffix, failure):
    path = tmp_path / ("batch" + suffix)
    rows = [{"input": "first"}, {"input": "𒀀"}]
    write_output([{"input": "previous"}], path)
    old_digest = hashlib.sha256(path.read_bytes()).digest()

    if failure == "serialization":
        # The first row is valid. Encoding a list on the second row fails for every format.
        bad_rows = [rows[0], {"input": [object()]}]
        with pytest.raises(TypeError):
            write_output(bad_rows, path)
    else:
        def fail_replace(source, destination):
            assert Path(source).parent == tmp_path
            assert Path(source) != path and Path(destination) == path
            assert Path(source).stat().st_size > 0
            raise OSError("injected replacement failure")

        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", fail_replace)
            with pytest.raises(OSError, match="injected replacement failure"):
                write_output(rows, path)

    assert hashlib.sha256(path.read_bytes()).digest() == old_digest
    assert list(tmp_path.iterdir()) == [path]
    for _ in range(2):
        write_output(rows, path)
        assert [row["input"] for row in read_rows(path)] == ["first", "𒀀"]
        assert list(tmp_path.iterdir()) == [path]
