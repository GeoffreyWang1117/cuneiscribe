"""Build and accept a local-only candidate, or verify published files, offline.

candidate: build the sdist, build the wheel from the unpacked sdist, check both
archives and run the installed-wheel smoke test. Run with Python 3.11+ from a
git checkout. An accepted pair is reused on a repeat check.

verify: after publication, compare downloaded public files with the accepted
candidate's SHA256SUMS, check that the wheel matches the sdist and holds no
data files, and rerun the installed-wheel smoke test on the public wheel.

Both also run the unpacked sdist's own test suite in the runtime environment.
Both use a prepared CPU wheelhouse (default build/wheelhouse) with binary wheels
for the runtime, build, twine and pytest dependencies, and never touch the network.
"""

import argparse
import configparser
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
LICENSES = ("LICENSE", "THIRD_PARTY_NOTICES.md")
ENTRY = "cuneiscribe.interfaces.cli:main"
# The long description becomes the public PyPI page. Home-directory paths never
# belong there. Workspace-specific markers (planning file names, local mounts)
# are listed one per line in tools/private_markers.local, a file that stays out
# of the public repository, so this script does not publish them itself.
HOME_PATH = re.compile(r"/home/[^/\s]+/|/Users/[^/\s]+/|~/[\w.\-]")
LOCAL_MARKERS = ROOT / "tools/private_markers.local"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT).decode()


def snapshot(source):
    # Do not copy the developer checkout, its ignored state or its build caches.
    # Include the packaging inputs being introduced on a pre-commit runner.
    tracked = set(git("ls-files", "-z").split("\0")) - {""}
    inputs = tracked | {"MANIFEST.in", "tools/check_release.py", "tools/smoke_installed.py"}
    hashes = {}
    for name in sorted(inputs):
        path = ROOT / name
        require(path.is_file() and path.resolve() == path, f"Expected regular source file: {name}")
        dest = source / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        hashes[name] = sha(dest.read_bytes())
    changed = set(git("diff", "--name-only", "-z", "HEAD").split("\0")) - {""}
    return hashes, {"base_commit": git("rev-parse", "HEAD").strip(),
                    "changed_inputs": sorted(changed | (inputs - tracked)),
                    "snapshot_sha256": sha(json.dumps(hashes, sort_keys=True).encode())}


def private_markers(path=LOCAL_MARKERS):
    if not path.is_file():
        return ()
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return tuple(line for line in lines if line and not line.startswith("#"))


def check_public_text(name, data, markers=None):
    text = data.decode("utf-8", errors="replace")
    markers = private_markers() if markers is None else markers
    found = [marker for marker in markers if marker in text] + HOME_PATH.findall(text)
    require(not found, f"{name} contains private planning text or a local path: {found}")


def check_metadata(data, version):
    check_public_text("Distribution metadata", data)
    meta = BytesParser().parsebytes(data)
    require((meta["Name"], meta["Version"]) == ("cuneiscribe", version), "Wrong distribution identity")
    require(meta["License-Expression"] == "Apache-2.0" and set(meta.get_all("License-File", [])) == set(LICENSES),
            "Invalid license metadata")
    return sorted(meta.get_all("Requires-Dist", []))


def check_contents(members, required, generated):
    for name, digest in required.items():
        require(name in members, f"Missing archive member: {name}")
        require(sha(members[name]) == digest, f"Archive content differs from source: {name}")
    unexpected = members.keys() - required.keys() - generated
    require(not unexpected, f"Unexpected archive members: {sorted(unexpected)}")


def check_entry(data):
    config = configparser.ConfigParser()
    config.read_string(data.decode())
    require(dict(config["console_scripts"]) == {"cuneiscribe": ENTRY}, "Wrong console entry point")


def inspect_sdist(archive, extracted, version, hashes):
    prefix = f"cuneiscribe-{version}/"
    egg = "cuneiscribe.egg-info/"
    generated = {"PKG-INFO", "setup.cfg"} | {
        egg + name for name in ("PKG-INFO", "SOURCES.txt", "dependency_links.txt",
                                "entry_points.txt", "requires.txt", "top_level.txt")}
    files = {k: v for k, v in hashes.items() if k.startswith(("cuneiscribe/", "tests/")) and k.endswith(".py")}
    for name in (*LICENSES, "README.md", "pyproject.toml", "MANIFEST.in", "app.py", "docs/index.html"):
        files[name] = hashes[name]
    data = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.isdir():
                continue
            name = member.name.removeprefix(prefix)
            require(member.name.startswith(prefix) and member.isfile() and name not in data and
                    (name in files or name in generated), f"Unexpected sdist member: {member.name}")
            data[name] = tar.extractfile(member).read()
    check_contents(data, files, generated)
    dependencies = check_metadata(data["PKG-INFO"], version)
    check_entry(data[egg + "entry_points.txt"])
    for name, content in data.items():
        target = extracted / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return sorted(data), dependencies


def inspect_wheel(archive, version, hashes, dependencies):
    info = f"cuneiscribe-{version}.dist-info/"
    files = {k: v for k, v in hashes.items() if k.startswith("cuneiscribe/") and k.endswith(".py")}
    files.update({info + "licenses/" + name: hashes[name] for name in LICENSES})
    generated = {info + k for k in ("METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt")}
    with zipfile.ZipFile(archive) as wheel:
        names = wheel.namelist()
        require(len(names) == len(set(names)), "Duplicate wheel member")
        unexpected = set(names) - files.keys() - generated
        require(not unexpected, f"Unexpected wheel members: {sorted(unexpected)}")
        data = {name: wheel.read(name) for name in names}
    check_contents(data, files, generated)
    require(check_metadata(data[info + "METADATA"], version) == dependencies, "Requires-Dist differs from sdist")
    check_entry(data[info + "entry_points.txt"])
    for name in ("WHEEL", "RECORD"):
        require(info + name in data, f"Missing wheel {name}")
    return sorted(data)


def run(args, cwd, env, *, capture=False):
    print("+", *args, flush=True)
    return subprocess.run(args, cwd=cwd, env=env, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def negative(args, reason, cwd, env):
    result = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True)
    require(result.returncode == 1 and not result.stdout and reason in result.stderr,
            f"Expected exit 1 with {reason!r}, got {result.returncode}: {result.stdout!r} {result.stderr!r}")
    print(f"Expected failure (exit 1): {result.stderr.strip()}", flush=True)


def environment(work, house):
    home = work / "home"
    home.mkdir()
    return {"PATH": os.defpath, "HOME": str(home), "LANG": "C.UTF-8", "PYTHONUTF8": "1",
            "PYTHONNOUSERSITE": "1", "HF_HOME": str(home / "hf"), "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1", "CUDA_VISIBLE_DEVICES": "", "PIP_CONFIG_FILE": os.devnull,
            "PIP_NO_INDEX": "1", "PIP_NO_CACHE_DIR": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_FIND_LINKS": house.as_uri(), "PIP_ONLY_BINARY": ":all:"}


def make_venv(directory, env):
    run([sys.executable, "-I", "-m", "venv", directory], directory.parent, env)
    return directory / "bin/python"


def install_and_smoke(work, env, wheel, version, hashes, source):
    """Install wheel offline; source holds README.md and tools/smoke_installed.py."""
    python = make_venv(work / "runtime", env)
    cwd = work / "reader"
    cwd.mkdir()
    pip = [python, "-I", "-m", "pip"]
    run([*pip, "install", wheel], cwd, env)
    run([*pip, "check"], cwd, env)
    installed = json.loads(run([*pip, "list", "--format=json"], cwd, env, capture=True))
    cli = python.parent / "cuneiscribe"
    negative([cli, "cuneiform", "nūr-ili"], "set CUNEISCRIBE_MAPPING_PATH", cwd, env)

    # Execute the standalone reader example with the installed interpreter.
    readme = (source / "README.md").read_text(encoding="utf-8")
    example = readme.split("### Supply a sign table\n", 1)[1].split("```python\n", 1)[1].split("\n```", 1)[0]
    run([python, "-I", "-c", example], cwd, env)
    print("Installed README example passed", flush=True)

    # This small reader-owned fixture is created after installation, outside site-packages.
    table = cwd / "my-signs.json"
    table.write_text(json.dumps({"transliteration_to_unicode": {
        "nūr-ili": "𒍂", "a": "𒀀", "alternate": "𒀀",
    }}), encoding="utf-8")
    configured = {**env, "CUNEISCRIBE_MAPPING_PATH": str(table)}
    license_hashes = {name: hashes[name] for name in LICENSES}
    smoke = [python, "-I", source / "tools/smoke_installed.py", version, json.dumps(license_hashes)]
    result = json.loads(run(smoke, cwd, configured, capture=True))
    print("Installed CLI/API passed:", json.dumps(result), flush=True)

    # Mutations affect this disposable installation only, after its positive run.
    for name in LICENSES:
        path = Path(result["licenses"][name])
        saved = path.read_bytes()
        path.unlink()
        negative(smoke, f"Missing installed license file: {name}", cwd, configured)
        path.write_bytes(saved)
    table.unlink()
    negative([cli, "cuneiform", "nūr-ili"], f"No sign table file at {table}", cwd, configured)
    return installed, python


def test_unpacked_sdist(python, extracted, env):
    """Run the sdist's own tests with the runtime environment, from the unpacked tree."""
    reference = ROOT / "knowledge/sign_tables/transliteration_mapping.json"
    require(reference.is_file(), f"Missing source-tree reference table for the sdist tests: {reference}")
    run([python, "-I", "-m", "pip", "install", "pytest"], extracted, env)
    # Not -I: the unpacked tree must be importable from the working directory.
    run([python, "-m", "pytest", "-q", "-p", "no:cacheprovider"], extracted,
        {**env, "CUNEISCRIBE_MAPPING_PATH": str(reference), "PYTHONDONTWRITEBYTECODE": "1"})
    print("Unpacked sdist tests passed", flush=True)


def checksums(digests):
    return "".join(f"{value}  {name}\n" for name, value in sorted(digests.items()))


def require_wheels(house, *names):
    """The offline steps install these from the wheelhouse; say so before building anything."""
    present = {path.name.split("-", 1)[0].lower().replace("_", "-") for path in house.glob("*.whl")}
    missing = [name for name in names if name not in present]
    require(not missing, f"The wheelhouse {house} has no wheel for {', '.join(missing)}; "
                         "the release check installs it offline")


def candidate(version, out, house):
    require(house.is_dir(), f"Missing CPU wheelhouse: {house}")
    require_wheels(house, "build", "twine", "pytest")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cuneiscribe-") as tmp:
        work = Path(tmp).resolve()
        require(not work.is_relative_to(ROOT), "Set TMPDIR to a directory outside the checkout")
        env = environment(work, house)
        source = work / "source"
        hashes, origin = snapshot(source)
        import tomllib  # Python 3.11+; imported here so verify helpers load on older interpreters

        config = tomllib.loads((source / "pyproject.toml").read_text())
        require(config["project"]["version"] == version, "Requested version differs from pyproject.toml")
        builder = make_venv(work / "builder", env)
        run([builder, "-I", "-m", "pip", "install", "build", "twine", *config["build-system"]["requires"]], work, env)
        build = [builder, "-I", "-m", "build", "--no-isolation"]
        reuse = out.exists() and any(out.iterdir())
        products = out if reuse else work / "artifacts"
        sdist = products / f"cuneiscribe-{version}.tar.gz"
        wheel = products / f"cuneiscribe-{version}-py3-none-any.whl"
        if reuse:
            # Refuse to overwrite previous bytes, including a partially copied candidate.
            previous = json.loads((out / "candidate.json").read_text())
            require(previous["source"]["snapshot_sha256"] == origin["snapshot_sha256"],
                    "Existing candidate has different inputs. Select a fresh output directory.")
            digests = {p.name: sha(p.read_bytes()) for p in (sdist, wheel)}
            require(previous["sha256"] == digests and (out / "SHA256SUMS").read_text() == checksums(digests),
                    "Existing candidate digest mismatch")
        else:
            run([*build, "--sdist", "--outdir", products, source], work, env)
        extracted = work / "unpacked"
        sdist_names, dependencies = inspect_sdist(sdist, extracted, version, hashes)
        if not reuse:
            run([*build, "--wheel", "--outdir", products, extracted], work, env)
        wheel_names = inspect_wheel(wheel, version, hashes, dependencies)
        run([builder, "-I", "-m", "twine", "check", "--strict", sdist, wheel], work, env)
        runtime, python = install_and_smoke(work, env, wheel, version, hashes, source)
        test_unpacked_sdist(python, extracted, env)
        if not reuse:
            digests = {p.name: sha(p.read_bytes()) for p in (sdist, wheel)}
            build_packages = run([builder, "-I", "-m", "pip", "list", "--format=json"], work, env, capture=True)
            report = {"version": version, "scope": "code only; sign table and translation weights supplied by caller",
                      "source": origin, "python": sys.version, "interpreter": sys.executable,
                      "build_packages": json.loads(build_packages), "installed_packages": runtime,
                      "requires_dist": dependencies, "sha256": digests,
                      "members": {sdist.name: sdist_names, wheel.name: wheel_names}}
            (products / "candidate.json").write_text(json.dumps(report, indent=2) + "\n")
            (products / "SHA256SUMS").write_text(checksums(digests))
            # Rename on the output filesystem only after both negative controls pass.
            with tempfile.TemporaryDirectory(dir=out.parent) as stage:
                ready = Path(stage) / "ready"
                shutil.copytree(products, ready)
                ready.rename(out)
        print(checksums(digests), end="")


def read_manifest(path):
    """Parse sha256sum output: '<64 hex>  <file name>' (text) or '<64 hex> *<file name>' (binary)."""
    require(path.is_file(), f"Missing manifest: {path}")
    entries = {}
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9a-f]{64}) [ *]([^/]+)", line)
        require(match, f"{path}:{lineno}: expected '<sha256>  <file name>'")
        digest, name = match.groups()
        require(name not in entries, f"{path}:{lineno}: duplicate entry for {name}")
        entries[name] = digest
    return entries


def compare_digests(version, artifacts, entries):
    """Return the public digests after checking them against the candidate manifest."""
    expected = {f"cuneiscribe-{version}.tar.gz", f"cuneiscribe-{version}-py3-none-any.whl"}
    require(set(entries) == expected,
            f"Manifest must list exactly {sorted(expected)}; it lists {sorted(entries)}")
    present = {p.name for p in artifacts.iterdir() if p.is_file()}
    missing = sorted(expected - present)
    require(not missing, f"Missing public files: {missing}")
    digests = {name: sha((artifacts / name).read_bytes()) for name in sorted(expected)}
    mismatched = {name: {"public": digests[name], "candidate": entries[name]}
                  for name in digests if digests[name] != entries[name]}
    require(not mismatched, f"Public files differ from the accepted candidate: {json.dumps(mismatched)}")
    return digests


def sdist_hashes(archive, version):
    """Digests of the reader-facing sdist members, used as the reference for the wheel."""
    prefix = f"cuneiscribe-{version}/"
    named = (*LICENSES, "README.md", "pyproject.toml", "MANIFEST.in", "app.py", "docs/index.html")
    hashes = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            name = member.name.removeprefix(prefix)
            if member.isfile() and (name in named or (name.startswith(("cuneiscribe/", "tests/"))
                                                      and name.endswith(".py"))):
                hashes[name] = sha(tar.extractfile(member).read())
    missing = [name for name in named if name not in hashes]
    require(not missing, f"Missing sdist members: {missing}")
    return hashes


def checkout_differences(hashes):
    """Files whose content differs between the public sdist and this checkout (informational)."""
    differs = []
    for name, digest in sorted(hashes.items()):
        path = ROOT / name
        if not path.is_file() or sha(path.read_bytes()) != digest:
            differs.append(name)
    return differs


def verify(version, artifacts, manifest, house, smoke=None):
    """Check public files against the manifest; smoke defaults to this checkout's script."""
    require(house.is_dir(), f"Missing CPU wheelhouse: {house}")
    require_wheels(house, "twine", "pytest")
    require(artifacts.is_dir(), f"Missing public artifact directory: {artifacts}")
    digests = compare_digests(version, artifacts, read_manifest(manifest))
    print(checksums(digests), end="", flush=True)
    sdist = artifacts / f"cuneiscribe-{version}.tar.gz"
    wheel = artifacts / f"cuneiscribe-{version}-py3-none-any.whl"
    hashes = sdist_hashes(sdist, version)
    with tempfile.TemporaryDirectory(prefix="cuneiscribe-verify-") as tmp:
        work = Path(tmp).resolve()
        require(not work.is_relative_to(ROOT), "Set TMPDIR to a directory outside the checkout")
        env = environment(work, house)
        # The sdist is its own reference: unexpected members (tables, weights) still fail.
        sdist_names, dependencies = inspect_sdist(sdist, work / "unpacked", version, hashes)
        wheel_names = inspect_wheel(wheel, version, hashes, dependencies)
        builder = make_venv(work / "builder", env)
        run([builder, "-I", "-m", "pip", "install", "twine"], work, env)
        run([builder, "-I", "-m", "twine", "check", "--strict", sdist, wheel], work, env)
        source = work / "smoke-source"
        (source / "tools").mkdir(parents=True)
        shutil.copyfile(work / "unpacked/README.md", source / "README.md")
        smoke = smoke or ROOT / "tools/smoke_installed.py"
        require(smoke.is_file(), f"Missing smoke script: {smoke}")
        shutil.copyfile(smoke, source / "tools/smoke_installed.py")
        runtime, python = install_and_smoke(work, env, wheel, version, hashes, source)
        test_unpacked_sdist(python, work / "unpacked", env)
    differs = checkout_differences(hashes)
    report = {"version": version, "sha256": digests, "manifest": str(manifest),
              "members": {sdist.name: sdist_names, wheel.name: wheel_names},
              "installed_packages": runtime, "python": sys.version,
              "checkout": {"commit": git("rev-parse", "HEAD").strip(), "differs_from_sdist": differs}}
    if differs:
        print(f"Note: this checkout differs from the public sdist in {differs}", flush=True)
    print("Public files match the accepted candidate and pass the installed-wheel smoke test.")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("candidate", help="Build and accept a local candidate")
    cmd.add_argument("--version", required=True)
    cmd.add_argument("--out", type=Path, required=True)
    cmd.add_argument("--wheelhouse", type=Path, default=ROOT / "build/wheelhouse")
    check = commands.add_parser("verify", help="Verify downloaded public files against the candidate")
    check.add_argument("--version", required=True)
    check.add_argument("--artifacts", type=Path, required=True, help="Directory with the downloaded sdist and wheel")
    check.add_argument("--manifest", type=Path, required=True, help="The accepted candidate's SHA256SUMS")
    check.add_argument("--wheelhouse", type=Path, default=ROOT / "build/wheelhouse")
    check.add_argument("--report", type=Path, help="Write the verification record as JSON")
    check.add_argument("--smoke", type=Path,
                       help="smoke_installed.py of the published commit, if this checkout is a different one")
    args = parser.parse_args()
    try:
        if args.command == "candidate":
            candidate(args.version, args.out.resolve(), args.wheelhouse.resolve())
        else:
            result = verify(args.version, args.artifacts.resolve(), args.manifest.resolve(),
                            args.wheelhouse.resolve(), args.smoke and args.smoke.resolve())
            if args.report:
                args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except (ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"check_release {args.command}: FAILED: {exc}")
