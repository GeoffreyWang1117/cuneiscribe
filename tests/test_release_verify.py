"""Deterministic parts of `tools/check_release.py verify` (no venv, no network).

The full verify run installs the public wheel offline; these tests pin the checks
that decide whether downloaded files are the accepted candidate.
"""

import hashlib
import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "tools/check_release.py").is_file():
    # Release tooling is not distributed in the sdist; these tests belong to a git checkout.
    pytest.skip("tools/check_release.py is not part of the sdist", allow_module_level=True)
spec = importlib.util.spec_from_file_location("check_release", ROOT / "tools/check_release.py")
check_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_release)

VERSION = "9.9.9"
SDIST = f"cuneiscribe-{VERSION}.tar.gz"
WHEEL = f"cuneiscribe-{VERSION}-py3-none-any.whl"


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def public(tmp_path):
    artifacts = tmp_path / "public-dist"
    artifacts.mkdir()
    (artifacts / SDIST).write_bytes(b"sdist bytes")
    (artifacts / WHEEL).write_bytes(b"wheel bytes")
    manifest = tmp_path / "SHA256SUMS"
    manifest.write_text(f"{digest(b'sdist bytes')}  {SDIST}\n{digest(b'wheel bytes')}  {WHEEL}\n",
                        encoding="utf-8")
    return artifacts, manifest


def test_matching_files(public):
    artifacts, manifest = public
    digests = check_release.compare_digests(VERSION, artifacts, check_release.read_manifest(manifest))
    assert digests == {SDIST: digest(b"sdist bytes"), WHEEL: digest(b"wheel bytes")}


def test_changed_public_file(public):
    artifacts, manifest = public
    (artifacts / WHEEL).write_bytes(b"rebuilt wheel bytes")
    with pytest.raises(ValueError, match="differ from the accepted candidate.*" + WHEEL.replace(".", r"\.")):
        check_release.compare_digests(VERSION, artifacts, check_release.read_manifest(manifest))


def test_missing_public_file(public):
    artifacts, manifest = public
    (artifacts / SDIST).rename(artifacts / "renamed.tar.gz")
    with pytest.raises(ValueError, match="Missing public files"):
        check_release.compare_digests(VERSION, artifacts, check_release.read_manifest(manifest))


@pytest.mark.parametrize("text", [
    "deadbeef  x.whl\n",                                  # short digest
    f"{'a' * 64} {SDIST}\n",                              # one space
    f"{'a' * 64}  dist/{SDIST}\n",                        # path, not a file name
    f"{'a' * 64}  {SDIST}\n{'b' * 64}  {SDIST}\n",        # duplicate
])
def test_malformed_manifest(tmp_path, text):
    manifest = tmp_path / "SHA256SUMS"
    manifest.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="SHA256SUMS:"):
        check_release.read_manifest(manifest)


def test_manifest_must_name_both_files(tmp_path, public):
    artifacts, _ = public
    manifest = tmp_path / "partial"
    manifest.write_text(f"{digest(b'wheel bytes')}  {WHEEL}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must list exactly"):
        check_release.compare_digests(VERSION, artifacts, check_release.read_manifest(manifest))


@pytest.mark.parametrize("path", ["/home/someone/x", "/Users/someone/x", "~/notes/plan.md"])
def test_home_paths_are_rejected(path):
    with pytest.raises(ValueError, match="private planning text or a local path"):
        check_release.check_public_text("Distribution metadata", f"Description: see {path}\n".encode(), markers=())


def test_local_markers_are_rejected(tmp_path):
    local = tmp_path / "private_markers.local"
    local.write_text("# one per line\n\nPLANNING_HEADER\n/mnt/workspace\n", encoding="utf-8")
    markers = check_release.private_markers(local)
    assert markers == ("PLANNING_HEADER", "/mnt/workspace")
    for text in ("see PLANNING_HEADER", "built in /mnt/workspace/x"):
        with pytest.raises(ValueError, match="private planning text or a local path"):
            check_release.check_public_text("Distribution metadata", text.encode(), markers=markers)
    # Without the local file (as in the public repository) only home paths are checked.
    assert check_release.private_markers(tmp_path / "absent") == ()
    check_release.check_public_text("Distribution metadata", b"see PLANNING_HEADER", markers=())


def test_release_tool_names_no_workspace_markers():
    # The markers live in the local file so that the public tool does not name them.
    source = (ROOT / "tools/check_release.py").read_text(encoding="utf-8")
    assert not any(marker in source for marker in check_release.private_markers())


def test_current_readme_is_public_text():
    # The README becomes the PyPI long description.
    check_release.check_public_text("README.md", (ROOT / "README.md").read_bytes())


def sdist(path, members):
    with tarfile.open(path, "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(f"cuneiscribe-{VERSION}/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_sdist_hashes_cover_reader_files(tmp_path):
    named = {name: name.encode() for name in (*check_release.LICENSES, "README.md", "pyproject.toml",
                                              "MANIFEST.in", "app.py", "docs/index.html")}
    members = {**named, "cuneiscribe/core.py": b"core", "tests/test_x.py": b"t", "PKG-INFO": b"meta",
               "knowledge/table.json": b"{}"}
    sdist(tmp_path / "a.tar.gz", members)
    hashes = check_release.sdist_hashes(tmp_path / "a.tar.gz", VERSION)
    # Data files never become reference members, so inspect_sdist rejects them as unexpected.
    assert set(hashes) == {*named, "cuneiscribe/core.py", "tests/test_x.py"}
    del members["LICENSE"]
    sdist(tmp_path / "b.tar.gz", members)
    with pytest.raises(ValueError, match="Missing sdist members.*LICENSE"):
        check_release.sdist_hashes(tmp_path / "b.tar.gz", VERSION)


def test_binary_mode_manifest(tmp_path, public):
    artifacts, _ = public
    manifest = tmp_path / "SHA256SUMS"
    # sha256sum -b writes '<hash> *<name>'.
    manifest.write_text(f"{digest(b'sdist bytes')} *{SDIST}\n{digest(b'wheel bytes')} *{WHEEL}\n",
                        encoding="utf-8")
    assert check_release.read_manifest(manifest) == {SDIST: digest(b"sdist bytes"),
                                                     WHEEL: digest(b"wheel bytes")}


def test_wheelhouse_must_hold_test_and_upload_tools(tmp_path):
    house = tmp_path / "wheelhouse"
    house.mkdir()
    (house / "twine-6.0.0-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(ValueError, match="pytest"):
        check_release.require_wheels(house, "pytest", "twine")
    (house / "pytest-9.2.0-py3-none-any.whl").write_bytes(b"")
    check_release.require_wheels(house, "pytest", "twine")


def test_missing_manifest_fails_cleanly(tmp_path):
    import subprocess
    import sys
    (tmp_path / "wheelhouse").mkdir()
    (tmp_path / "public").mkdir()
    proc = subprocess.run([sys.executable, str(ROOT / "tools/check_release.py"), "verify", "--version", VERSION,
                           "--artifacts", str(tmp_path / "public"), "--manifest", str(tmp_path / "absent"),
                           "--wheelhouse", str(tmp_path / "wheelhouse")],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 1
    assert "check_release verify: FAILED" in proc.stderr and "Traceback" not in proc.stderr
