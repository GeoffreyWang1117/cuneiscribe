"""Code that ships or is published in the repository names no author machine paths.

scripts/train_optimized.py and scripts/inference_mbr.py hard-coded
/home/<user>/kaggle/... from the initial commit until 2026-12-06; the data root
now comes from --project_root or CUNEISCRIBE_TRAIN_ROOT.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MACHINE_PATH = re.compile(r"/home/[A-Za-z0-9_.\-]+/|/Users/[A-Za-z0-9_.\-]+/|~/")


def sources():
    files = sorted((ROOT / "cuneiscribe").rglob("*.py")) + [ROOT / "app.py"]
    # scripts/ is in the git repository, not in the sdist.
    files += sorted((ROOT / "scripts").glob("*.py")) if (ROOT / "scripts").is_dir() else []
    return files


@pytest.mark.parametrize("path", sources(), ids=lambda p: str(p.relative_to(ROOT)))
def test_no_machine_path(path):
    hits = [f"{lineno}: {line.strip()}" for lineno, line in
            enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if MACHINE_PATH.search(line)]
    assert not hits, hits
