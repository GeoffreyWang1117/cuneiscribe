"""scripts/coverage_report.py: coverage of an eval JSON without loading a model."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/coverage_report.py"
if not SCRIPT.is_file():
    pytest.skip("scripts/ is not part of the sdist", allow_module_level=True)
spec = importlib.util.spec_from_file_location("coverage_report", SCRIPT)
coverage_report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coverage_report)


def test_report(tmp_path, reference_table_path, capsys):
    path = tmp_path / "eval.json"
    path.write_text(json.dumps({
        "n": 5,
        "predictions": ["LUGAL dan-nu", "šá-a-šú", "LUGAL 5 qzzzz"],
        "references": ["LUGAL dan-nu", "ša-a-šu", "x x"],
    }, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "report.json"
    result = coverage_report.main([str(path), "--mapping", str(reference_table_path), "--json", str(out)])
    pred = result["fields"]["predictions"]
    assert (pred["n"], pred["fully_mapped"]) == (3, 2)
    assert pred["methods"]["accent"] == 2
    assert dict(pred["top_unknown"]) == {"5": 1, "qzzzz": 1}
    assert pred["decisions"] == {"render": 2, "render_with_caveat": 1}
    assert result["fields"]["references"]["decisions"]["fallback"] == 1
    assert json.loads(out.read_text(encoding="utf-8")) == json.loads(json.dumps(result))
    assert "--save_all" in capsys.readouterr().err  # 3 of 5 texts saved


def test_missing_field(tmp_path, reference_table_path):
    path = tmp_path / "eval.json"
    path.write_text(json.dumps({"predictions": ["LUGAL"]}), encoding="utf-8")
    with pytest.raises(SystemExit):
        coverage_report.main([str(path), "--mapping", str(reference_table_path)])
