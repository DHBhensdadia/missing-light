"""Prepare or verify a release directory against an independently retained receipt."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = "acceptance.json"
REPORT = "tests.xml"
SUMS = "SHA256SUMS"
FIELDS = {
    "version",
    "commit",
    "tree",
    "lock_sha256",
    "files",
    "measurements",
    "tools",
    "tests",
    "installed",
    "locked",
    "python",
    "system",
    "machine",
    "uv",
    "build",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_directory(folder: Path, names: set[str]) -> None:
    require(
        folder.is_dir() and not folder.is_symlink() and not folder.is_junction(),
        "Use a local directory without redirection.",
    )
    require(
        {p.name for p in folder.iterdir()} == names,
        "Missing or unexpected files. Use a dedicated directory.",
    )
    for name in names:
        path = folder / name
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
            f"Expected an independent regular file for {name}.",
        )


def payload(version: str) -> set[str]:
    require(bool(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)), "Expected a final version.")
    prefix = f"missing_light-{version}"
    return {prefix + ".tar.gz", prefix + "-py3-none-any.whl", "atlas.html"}


def inspect(
    folder: Path, expected: str, commit: str, version: str, *, private: bool = False
) -> dict[str, Any]:
    """Derive filenames from the trusted project, never from a downloaded manifest."""
    names = payload(version)
    check_directory(folder, names | {RECEIPT, REPORT if private else SUMS})
    raw = (folder / RECEIPT).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "Receipt digest mismatch.")
    record: dict[str, Any] = json.loads(raw)
    require(isinstance(record, dict) and set(record) == FIELDS, "Unexpected receipt fields.")
    require(
        bool(re.fullmatch("[a-f0-9]{40}", commit))
        and record["commit"] == commit
        and record["version"] == version
        and record["lock_sha256"] == sha(ROOT / "uv.lock")
        and record["locked"]["missing-light"] == version
        and record["installed"]["missing-light"] == version
        and record["tests"] > 0
        and len(record["tools"]) == 179,
        "Receipt does not match the specified commit, project or acceptance checks.",
    )
    files = record["files"]
    require(set(files) == names | {REPORT}, "Unexpected acceptance inventory.")
    for name in sorted(names | ({REPORT} if private else set())):
        require(sha(folder / name) == files[name], f"Digest mismatch for {name}.")
    if not private:
        require(
            (folder / SUMS).read_bytes() == manifest(record, expected), "Checksum list changed."
        )
    return record


def manifest(record: dict[str, Any], expected: str) -> bytes:
    checks = {name: record["files"][name] for name in payload(record["version"])}
    checks[RECEIPT] = expected
    return "".join(f"{checks[name]}  {name}\n" for name in sorted(checks)).encode("ascii")


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def prepare(folder: Path, out: Path, expected: str, commit: str, version: str) -> None:
    require(
        not out.is_symlink() and not out.exists() and not out.resolve().is_relative_to(ROOT),
        "Choose a new release directory outside the checkout.",
    )
    record = inspect(folder, expected, commit, version, private=True)
    require(
        not git("status", "--porcelain")
        and git("rev-parse", "HEAD") == commit
        and git("rev-parse", "HEAD^{tree}") == record["tree"],
        "Use the clean, committed tree that passed acceptance.",
    )
    # Keep the original receipt. The test report itself can identify the build machine.
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".release-") as temp:
        staged = Path(temp) / "files"
        staged.mkdir(mode=0o700)
        for name in payload(version) | {RECEIPT}:
            shutil.copyfile(folder / name, staged / name)
        (staged / SUMS).write_bytes(manifest(record, expected))
        inspect(staged, expected, commit, version)
        require(not out.exists() and not out.is_symlink(), "Release destination now occupied.")
        staged.rename(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_subparsers(dest="action", required=True)
    for action in ("prepare", "verify"):
        mode = modes.add_parser(action, allow_abbrev=False)
        mode.add_argument("folder", type=Path)
        if action == "prepare":
            mode.add_argument("output", type=Path)
        mode.add_argument("--expect", required=True, help="trusted SHA-256 of acceptance.json")
        mode.add_argument("--commit", required=True, help="trusted full Git commit ID")
    args = parser.parse_args()
    try:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        version = project["project"]["version"]
        if args.action == "prepare":
            prepare(args.folder, args.output, args.expect, args.commit, version)
        else:
            inspect(args.folder, args.expect, args.commit, version)
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Release check failed. {exc}", file=sys.stderr)
        return 2
    print(f"Verified Missing Light {version} at {args.commit}. Receipt SHA-256 {args.expect}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
