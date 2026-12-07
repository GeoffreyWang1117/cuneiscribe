"""Source-tree release declarations. Archive contents are checked separately."""

import hashlib
import re
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.9 and 3.10
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[1]
NOTICES = "THIRD_PARTY_NOTICES.md"
REPO = "https://github.com/GeoffreyWang1117/cuneiscribe/blob/master/"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_full_apache_license():
    # Whole Apache-2.0 text including the appendix, ignoring whitespace only.
    words = (ROOT / "LICENSE").read_bytes().split()
    assert hashlib.sha256(b" ".join(words)).hexdigest() == (
        "0ffddef9e48f8a09aed5caf2d44f7ba1c1be2d9b8e0a6f693b1635b2d5566645"
    )


def test_package_license_metadata():
    project = tomllib.loads(read("pyproject.toml"))["project"]
    assert project["license"] == "Apache-2.0"
    assert {"LICENSE", NOTICES} <= set(project["license-files"])
    assert (ROOT / NOTICES).is_file()


def test_package_data_is_opt_in():
    setuptools = tomllib.loads(read("pyproject.toml"))["tool"]["setuptools"]
    assert setuptools["include-package-data"] is False
    assert not setuptools.get("package-data")


def test_readme_license_links():
    readme = read("README.md")
    assert re.search(r"\[!\[Code license: Apache-2\.0\]\([^)]+\)\]\(LICENSE\)", readme)
    assert "[Apache-2.0](LICENSE)" in readme
    assert re.search(r"\[[^\]]+\]\(THIRD_PARTY_NOTICES\.md\)", readme)


def test_pages_license_links():
    # Pages serves docs/ alone, so links to root files must work from there.
    pages = read("docs/index.html")
    assert f'<a href="{REPO}LICENSE">Apache-2.0</a>' in pages
    assert f'href="{REPO}{NOTICES}"' in pages


@pytest.mark.parametrize("path", ["README.md", "docs/index.html"])
def test_reader_asset_status(path):
    text = " ".join(re.sub(r"<[^>]+>", " ", read(path)).lower().split())
    assert "0.2.1 ships without a sign table" in text
    assert "cuneiscribe_mapping_path" in text and "mapping_path=" in text
    assert re.search(r"supply your own[^.]*checkpoint", text)
    assert re.search(r"verified download[^.]*paper checkpoint (is|are) unavailable", text)


@pytest.mark.parametrize(("heading", "required"), [
    ("ORACC project content", ["reusingoracc/", "CC BY-SA 3.0", "credit that project"]),
    ("ORACC Sign List", ["osl/aboutosl/index.html", "CC0", "CC BY-SA The OSL Project"]),
    ("CDLI", ["https://cdli.earth/terms-of-use", "academic practice", "remains unclear"]),
    ("Akkademia repository", ["/master/LICENSE", "/master/README.md", "MIT",
                             "Ariel Elazary, Gai Gutherz", "CC BY-SA 3.0"]),
    ("Akkademia paper", ["PMC10153418", "CC BY 4.0"]),
    ("Unicode code-point data", ["https://www.unicode.org/license.txt", "Unicode License V3"]),
])
def test_source_notices(heading, required):
    sections = re.split(r"^## ", read(NOTICES), flags=re.MULTILINE)
    section = next((" ".join(s.split()) for s in sections if s.startswith(heading + "\n")), "")
    for item in required:
        assert item in section, f"{heading} is missing {item!r}"


def test_excluded_reference_table(reference_table_path):
    notices = read(NOTICES)
    assert hashlib.sha256(reference_table_path.read_bytes()).hexdigest() in notices
    assert "0.2.1 ships without a sign table" in notices
    assert "row-level provenance" in notices
