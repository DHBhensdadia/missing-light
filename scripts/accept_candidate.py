"""Build a committed candidate and check its installed behaviour outside the checkout."""

import argparse
import base64
import csv
import hashlib
import io
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tomllib
import xml.etree.ElementTree as ET
from collections import Counter
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
LEVELS = {"Standard": 76, "Conditional": 87, "Experimental": 16}
Data = dict[str, Any]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def config(path: Path) -> Data:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def unpack(archive: Path, dest: Path) -> None:
    # Only archives built here from our own trusted commit are accepted.
    dest.mkdir()
    with tarfile.open(archive) as tar:
        seen: set[str] = set()
        for entry in tar:
            path = Path(entry.name)
            require(
                (entry.isreg() or entry.isdir())
                and not path.is_absolute()
                and ".." not in path.parts
                and entry.name not in seen,
                f"Unexpected archive member {entry.name}",
            )
            seen.add(entry.name)
        tar.extractall(dest, filter="data")


def inventory(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha(p) for p in root.rglob("*") if p.is_file()}


def check_wheel(wheel: Path, expected: dict[str, str], version: str) -> bytes:
    prefix = f"missing_light-{version}"
    require(wheel.name == f"{prefix}-py3-none-any.whl", "Unexpected wheel tag or version")
    info = f"{prefix}.dist-info/"
    record = info + "RECORD"
    members = {
        name.removeprefix("src/"): value
        for name, value in expected.items()
        if name.startswith("src/")
    }
    with ZipFile(wheel) as z:
        files = [m.filename for m in z.infolist() if not m.is_dir()]
        wanted = members.keys() | {
            record,
            info + "METADATA",
            info + "WHEEL",
            info + "entry_points.txt",
        }
        require(set(files) == wanted and len(files) == len(wanted), "Unexpected wheel inventory")
        seen: set[str] = set()
        for name, digest, size in csv.reader(io.StringIO(z.read(record).decode())):
            require(name in wanted and name not in seen, "Unexpected or duplicate RECORD row")
            seen.add(name)
            if name == record:
                require(not digest and not size, "RECORD must not hash itself")
                continue
            raw = z.read(name)
            checksum = hashlib.sha256(raw)
            encoded = base64.urlsafe_b64encode(checksum.digest()).decode().rstrip("=")
            require(
                (digest, size) == ("sha256=" + encoded, str(len(raw))),
                f"Invalid RECORD entry for {name}",
            )
            if name in members:
                require(
                    members[name] == checksum.hexdigest(), f"Wheel differs from source at {name}"
                )
        require(seen == wanted, "Incomplete RECORD")
        return z.read(info + "METADATA")


def check_source(export: Path, source: Path, expected: dict[str, str], metadata: bytes) -> None:
    files = inventory(source)
    require(
        files.pop("PKG-INFO", None) == hashlib.sha256(metadata).hexdigest(),
        "Source and wheel metadata disagree",
    )
    # uv_build may normalize the TOML when building the sdist.
    if "pyproject.toml.orig" in files:
        require(
            files.pop("pyproject.toml.orig") == expected["pyproject.toml"],
            "Original build settings changed",
        )
    require(
        config(export / "pyproject.toml") == config(source / "pyproject.toml"),
        "Source build settings changed",
    )
    files["pyproject.toml"] = expected["pyproject.toml"]
    require(
        files == expected, "Source archive does not match the committed package and support files"
    )


def test_counts(report: Path) -> Counter[str]:
    root = ET.parse(report)
    counts: Counter[str] = Counter()
    for case in root.iter("testcase"):
        name = case.attrib["classname"].split(".")[-1] + "." + case.attrib["name"].split("[")[0]
        require(
            not any(case.find(x) is not None for x in ("failure", "error", "skipped")),
            f"Unsuccessful or skipped test {name}",
        )
        counts[name] += 1
    require(bool(counts), "No tests collected")
    return counts


def coverage(groups: list[Data], atlas: Data, counts: Counter[str]) -> Data:
    tools = atlas["tools"]
    result: Data = {}
    require(Counter(t["level"] for t in tools.values()) == LEVELS, "Unexpected atlas levels")
    for group in groups:
        limit = group["limit"].strip()
        require(bool(limit), "Missing claim boundary")
        for key, (level, *checks) in group["tools"].items():
            require(key in tools and key not in result, f"Unknown or duplicate tool {key}")
            tool = tools[key]
            require(
                level == tool["level"] and bool(checks) and all(counts[t] for t in checks),
                f"Missing test or changed level for {key}",
            )
            result[key] = dict(
                name=tool["name"],
                level=level,
                limit=limit,
                help=atlas["commands"][tool["command"]]["command"],
                tests={name: counts[name] for name in checks},
            )
    require(result.keys() == tools.keys(), "Incomplete tool coverage")
    return result


def controls(command: Path, folder: Path) -> Data:
    """Black-box measurements with known levels, using no library routines under test."""
    folder.mkdir()
    template: Data = dict(
        target="Synthetic source",
        observation="Boundary series",
        product="control",
        release="1",
        release_notes="Synthetic levels in arbitrary detector units.",
        source_sha256=None,
        time_scale="TDB",
        reference_jd="2457000",
        flux_column="flux",
        flux_unit="electron / s",
    )
    # At 2.4 hours the outer edges are +/-0.2 days, inner edges +/-0.03.
    times = [
        "0.8",
        "0.85",
        "0.9",
        "0.97",
        "1",
        "1.03",
        "1.1",
        "1.15",
        "1.2",
        "1.001",
        "1.002",
        "1.030000000000000001",
    ]
    results: Data = {}
    for label, level, minimum, ppm in [
        ("dip", 197, 3, 15000),
        ("flat", 200, 3, 0),
        ("bright", 202, 3, -10000),
        ("sparse", 197, 4, None),
    ]:
        flux = [198] * 3 + [level] * 3 + [202] * 3 + [1, None, 1]
        rows = [
            dict(row=i, cadence=i + 1, time=t, flux=flux[i], quality=8 if i == 9 else 0)
            for i, t in enumerate(times)
        ]
        table = folder / "input.json"
        table.write_text(json.dumps(dict(template, samples=rows)), encoding="utf-8")

        def run(*args: str, label: str = label) -> Data:
            raw = subprocess.check_output(
                [command, "case", f"{label}.sqlite", *args, "--by", "tester", "--json"], cwd=folder
            )
            data: Data = json.loads(raw)["data"]
            return data

        run("init", "--question", "Do the selected levels agree?")
        run("revise", "--input", table.name, "--reason", "Known levels")
        run(
            "plan",
            "--revision",
            "2",
            "--center",
            "1",
            "--duration-hours",
            "2.4",
            "--minimum",
            str(minimum),
            "--seed",
            "47",
        )
        table.unlink()  # Execution must read the revision frozen inside the case.
        out = run("execute", "3")["output"]
        require(
            out["members"] == dict(pre=[1, 2, 3], center=[4, 5, 6], post=[7, 8, 9]),
            "A boundary or exclusion changed the sample",
        )
        if ppm is None:
            require(
                out["status"] == "insufficient_samples" and "loss_ppm" not in out,
                "Sparse window received an estimate",
            )
        else:
            require(
                out["status"] == "measured"
                and math.isclose(out["loss_ppm"], ppm, rel_tol=0, abs_tol=1e-6),
                f"Incorrect {label} measurement",
            )
        results[label] = {"status": out["status"], "ppm": out.get("loss_ppm")}
    return results


def exercise(source: Path, wheel: Path, work: Path, out: Path, env: dict[str, str]) -> Data:
    """Keep the runtime-only smoke check separate from tests that require pytest."""
    subprocess.run(
        [sys.executable, "-I", "scripts/verify_wheel.py", "--wheel", wheel],
        cwd=source,
        env=env,
        check=True,
    )
    runtime = work / "installed"
    env = dict(env, UV_PROJECT_ENVIRONMENT=str(runtime))
    scripts = runtime / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = scripts / f"python{suffix}"
    command = scripts / f"missing-light{suffix}"
    for args in [
        ["uv", "sync", "--locked", "--no-install-project"],
        ["uv", "pip", "install", "--python", str(python), "--no-deps", "--no-index", str(wheel)],
        ["uv", "pip", "check", "--python", str(python)],
    ]:
        subprocess.run(args, cwd=source, env=env, check=True)
    # Remove the importable source tree before running any test driver.
    (source / "src").rename(work / "uninstalled")
    check = """
import importlib.metadata as m, json, missing_light, sys
from pathlib import Path
if not Path(missing_light.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
    raise SystemExit('Expected a non-editable installation inside the fresh environment')
print(json.dumps([(d.name,d.version) for d in m.distributions()]))
"""
    installed = json.loads(subprocess.check_output([python, "-I", "-c", check], cwd=work, env=env))
    lock = {p["name"]: p["version"] for p in config(source / "uv.lock")["package"]}
    packages = {key.lower().replace("_", "-"): v for key, v in installed}
    require(
        len(packages) == len(installed) and all(lock.get(k) == v for k, v in packages.items()),
        "Unexpected installed distribution or version",
    )
    require(
        packages["missing-light"] == config(source / "pyproject.toml")["project"]["version"],
        "Installed project version differs from candidate",
    )
    atlas = out / "atlas.html"
    subprocess.run([command, "atlas", atlas], cwd=work, env=env, check=True)
    data = atlas.read_text(encoding="utf-8").split('id="catalog" type="application/json">')[1]
    book = json.loads(data.split("</script>")[0])
    sample = controls(command, work / "controls")
    report = out / "tests.xml"
    subprocess.run(
        [python, "-I", "-m", "pytest", "-q", f"--junitxml={report}"],
        cwd=source,
        env=env,
        check=True,
    )
    counts = test_counts(report)
    groups = json.loads((source / "scripts/acceptance.json").read_bytes())
    return dict(
        installed=packages,
        locked=lock,
        measurements=sample,
        tests=counts.total(),
        tools=coverage(groups, book, counts),
    )


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def build(work: Path, out: Path) -> Data:
    revision = git("rev-parse", "HEAD")
    require(not git("status", "--porcelain"), "Commit or set aside pending work before acceptance")
    commit = work / "commit.tar"
    git("archive", "--format=tar", f"--output={commit}", revision)
    export = work / "export"
    unpack(commit, export)
    project = config(export / "pyproject.toml")
    version = project["project"]["version"]
    expected = {
        k: v
        for k, v in inventory(export).items()
        if k not in {".gitattributes", ".gitignore", ".github/workflows/verify.yml"}
    }
    env = os.environ.copy()
    for key in (
        "VIRTUAL_ENV",
        "PYTHONPATH",
        "PYTHONHOME",
        "UV_PROJECT_ENVIRONMENT",
        "PYTEST_ADDOPTS",
    ):
        env.pop(key, None)
    env["UV_PYTHON"] = sys.executable
    dist = work / "dist"
    subprocess.run(
        ["uv", "build", "--no-sources", "--out-dir", dist], cwd=export, env=env, check=True
    )
    (wheel,) = dist.glob("*.whl")
    (archive,) = dist.glob("*.tar.gz")
    prefix = f"missing_light-{version}"
    require(archive.name == prefix + ".tar.gz", "Unexpected source filename")
    unpack(archive, work / "unpacked")
    (source,) = (work / "unpacked").iterdir()
    require(source.name == prefix, "Unexpected source directory")
    metadata = check_wheel(wheel, expected, version)
    fields = BytesParser().parsebytes(metadata, headersonly=True)
    require(
        fields["Name"] == "missing-light" and fields["Version"] == version,
        "Unexpected distribution metadata",
    )
    check_source(export, source, expected, metadata)
    out.mkdir(mode=0o700)
    for artifact in (archive, wheel):
        shutil.copyfile(artifact, out / artifact.name)
    receipt = dict(
        version=version,
        commit=revision,
        tree=git("rev-parse", revision + "^{tree}"),
        python=platform.python_version(),
        system=platform.system(),
        machine=platform.machine(),
        uv=subprocess.check_output(["uv", "--version"], text=True).strip(),
        build=project["build-system"]["requires"],
        lock_sha256=expected["uv.lock"],
    )
    receipt.update(exercise(source, wheel, work, out, env))
    receipt["files"] = inventory(out)
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new private directory outside the checkout")
    requested = parser.parse_args().output
    require(not requested.is_symlink(), "Choose a new destination without redirection")
    dest = requested.resolve()
    require(not dest.is_relative_to(ROOT), "Choose a destination outside the project")
    require(not dest.exists(), "Choose a new destination")
    with TemporaryDirectory(prefix="candidate ", dir=dest.parent) as name:
        work = Path(name)
        out = work / "result"
        receipt = build(work, out)
        (out / "acceptance.json").write_text(
            json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
        require(not dest.exists(), "Destination now occupied")
        out.rename(dest)
    print(
        f"Verified {receipt['version']} at {receipt['commit']} with {receipt['tests']} tests, "
        f"{len(receipt['tools'])} tools and four measurement controls."
    )


if __name__ == "__main__":
    main()
