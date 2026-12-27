"""Stage and switch trusted Missing Light builds in a private local installation."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

Data = dict[str, Any]
APPLICATION = 0x4D4C4450
REGISTRY = "deployments.sqlite"
DIGEST = re.compile("[a-f0-9]{64}")


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def regular(path: Path) -> bool:
    return not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1


def sha(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def seal(folder: Path) -> str:
    """Detect later file changes, including new files and changed interpreter links."""
    require(
        folder.is_dir() and not folder.is_symlink() and not folder.is_junction(),
        "Installation unavailable. Check the original directory.",
    )
    rows = []
    for parent, dirs, files in folder.walk(on_error=raise_error):
        for item in dirs:
            child = parent / item
            require(not child.is_junction(), "Unexpected redirected directory.")
        for item in files:
            # Opening the atlas directory in Finder or Explorer may leave thumbnail metadata.
            if item in {".DS_Store", "Thumbs.db"}:
                continue
            path = parent / item
            relative = path.relative_to(folder).as_posix()
            link = os.readlink(path) if path.is_symlink() else ""
            # Path.walk lists directory links as files. Linux venvs alias lib64 to lib.
            if link and path.is_dir():
                require(
                    relative == "runtime/lib64" and link == "lib",
                    "Unexpected redirected directory.",
                )
                rows.append((relative, link, "directory"))
                continue
            require(path.is_file(), "Missing file or interpreter. Check the selected installation.")
            rows.append((relative, link, sha(path)))
    return hashlib.sha256(json.dumps(sorted(rows)).encode()).hexdigest()


def raise_error(exc: OSError) -> None:
    raise exc


@contextmanager
def registry(root: Path, *, create: bool = False) -> Iterator[sqlite3.Connection]:
    """One committed selection per generation. Unfinished staging stays invisible."""
    path = root / REGISTRY
    require(
        not root.is_symlink() and not root.is_junction(), "Choose a local installation directory."
    )
    fresh = create and not root.exists()
    if fresh:
        root.mkdir(mode=0o700)
        path.touch(mode=0o600, exist_ok=False)
    require(
        root.is_dir() and regular(path),
        "Use a new directory for staging or an existing installation.",
    )
    if sys.platform != "win32":
        require(
            root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o077,
            "The installation directory must be private to your account.",
        )
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10, autocommit=True)
    ) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        if fresh:
            db.executescript(f"""
            BEGIN IMMEDIATE;
            PRAGMA application_id={APPLICATION};
            PRAGMA user_version=1;
            CREATE TABLE builds (
                receipt TEXT PRIMARY KEY, version TEXT NOT NULL, revision TEXT NOT NULL,
                directory TEXT NOT NULL UNIQUE, digest TEXT NOT NULL
            );
            CREATE TABLE selections (
                generation INTEGER PRIMARY KEY, selected TEXT NOT NULL REFERENCES builds,
                previous TEXT REFERENCES builds, action TEXT NOT NULL,
                changed TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            COMMIT;
            """)
        require(
            db.execute("PRAGMA application_id").fetchone()[0] == APPLICATION
            and db.execute("PRAGMA user_version").fetchone()[0] == 1,
            "Unknown installation registry. Check the path and management script.",
        )
        yield db


def current(db: sqlite3.Connection) -> Data:
    row = db.execute("SELECT * FROM selections ORDER BY generation DESC LIMIT 1").fetchone()
    if row is None:
        return dict(generation=0, selected=None, previous=None)
    return dict(row)


def lookup(db: sqlite3.Connection, key: str | None) -> Data:
    require(bool(key), "No selected build. Stage and activate a checked installation first.")
    row = db.execute("SELECT * FROM builds WHERE receipt=?", (key,)).fetchone()
    require(row is not None, "Unknown build. Check its acceptance receipt.")
    return dict(row)


def location(root: Path, build: Data) -> Path:
    name = build["directory"]
    require(bool(re.fullmatch("build-[a-z0-9_]+", name)), "Invalid installation directory.")
    return root / str(name)


def interpreter(folder: Path) -> Path:
    return folder / "runtime" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def command(folder: Path, *args: str) -> list[str]:
    return [str(interpreter(folder)), "-I", "-B", "-m", "missing_light", *args]


def probe(folder: Path, version: str) -> Data:
    p = subprocess.run(
        command(folder, "doctor", "--json"), cwd=folder, capture_output=True, timeout=30
    )
    require(p.returncode == 0, "Runtime checks failed. Inspect the installation before switching.")
    report: Data = json.loads(p.stdout)
    require(
        report["version"] == version
        and report["schema_version"] == 1
        and report["passed"] is True
        and [c["name"] for c in report["checks"] if c["passed"] is True]
        == ["NumPy", "Astropy", "SQLite"],
        "Unexpected runtime identity or failed scientific checks.",
    )
    return report


def verified(root: Path, build: Data) -> Path:
    folder = location(root, build)
    require(
        seal(folder) == build["digest"],
        "Installation contents changed. Select a healthy build or roll back.",
    )
    return folder


def switch(root: Path, db: sqlite3.Connection, generation: int, target: str | None) -> Data:
    # Re-read operator intent in the same transaction that records the selection.
    db.execute("BEGIN IMMEDIATE")
    try:
        before = current(db)
        require(before["generation"] == generation, "Selection changed. Check status and retry.")
        action = "activate" if target is not None else "rollback"
        if target is None:
            target = before["previous"]
            require(bool(target), "No previous selection to restore.")
        require(target != before["selected"], "Build already active.")
        build = lookup(db, target)
        probe(verified(root, build), build["version"])
        # A repeated rollback must not re-enable the version just withdrawn.
        previous = before["selected"] if action == "activate" else None
        db.execute(
            "INSERT INTO selections(generation,selected,previous,action) VALUES (?,?,?,?)",
            (generation + 1, target, previous, action),
        )
        result = current(db)
        db.execute("COMMIT")
        return dict(result, version=build["version"])
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def status(root: Path, db: sqlite3.Connection) -> Data:
    state = current(db)
    builds = [
        dict(r) for r in db.execute("SELECT receipt,version,revision FROM builds ORDER BY rowid")
    ]
    state.update(builds=builds, healthy=False)
    if state["selected"] is None:
        return dict(state, reason="No build selected.")
    build = lookup(db, state["selected"])
    state.update(version=build["version"], revision=build["revision"])
    try:
        folder = verified(root, build)
        report = probe(folder, build["version"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        return dict(state, reason=str(exc))
    return dict(state, healthy=True, doctor=report, atlas=str(folder / "atlas.html"))


def materials(bundle: Path, expected: str, work: Path) -> tuple[Data, Path]:
    require(
        DIGEST.fullmatch(expected) is not None, "Supply the full SHA-256 of the trusted receipt."
    )
    require(
        bundle.is_dir() and not bundle.is_symlink() and not bundle.is_junction(),
        "Choose a local directory with the accepted files.",
    )
    receipt = bundle / "acceptance.json"
    require(regular(receipt), "Choose a regular, local acceptance receipt.")
    raw = receipt.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "Receipt differs from the trusted digest.")
    record: Data = json.loads(raw)
    version = record["version"]
    require(
        bool(re.fullmatch(r"\d+\.\d+\.\d+(?:rc\d+)?", version))
        and bool(re.fullmatch("[a-f0-9]{40}", record["commit"]))
        and record["tests"] > 0
        and len(record["tools"]) == 179,
        "Expected a complete accepted build.",
    )
    prefix = f"missing_light-{version}"
    wheel = work / f"{prefix}-py3-none-any.whl"
    archive = work / f"{prefix}.tar.gz"
    for path in (wheel, archive):
        source = bundle / path.name
        require(regular(source), "Expected the two original distribution files.")
        shutil.copyfile(source, path)
        require(sha(path) == record["files"][path.name], "Distribution differs from its receipt.")
    # Only the two project inputs needed for locked dependency resolution travel here.
    with tarfile.open(archive, "r:gz") as tar:
        for filename in ("pyproject.toml", "uv.lock"):
            entries = [m for m in tar if m.name == f"{prefix}/{filename}"]
            require(
                len(entries) == 1 and entries[0].isreg() and entries[0].size <= 8 * 1024 * 1024,
                "Missing or invalid archived project metadata.",
            )
            reader = tar.extractfile(entries[0])
            if reader is None:
                raise ValueError("Unreadable project metadata.")
            with reader:
                (work / filename).write_bytes(reader.read())
    project = tomllib.loads((work / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    require(
        project["name"] == "missing-light"
        and project["version"] == version
        and sha(work / "uv.lock") == record["lock_sha256"],
        "Unexpected project version or lockfile.",
    )
    return record, wheel


def install(work: Path, folder: Path, wheel: Path, online: bool) -> None:
    env = {
        key: value
        for key, value in os.environ.items()
        if key == "UV_CACHE_DIR" or (not key.startswith(("UV_", "PYTHON")) and key != "VIRTUAL_ENV")
    }
    env.update(UV_PROJECT_ENVIRONMENT=str(folder / "runtime"), UV_PYTHON=sys.executable)
    if not online:
        env["UV_OFFLINE"] = "1"
    python = str(interpreter(folder))
    for args in [
        [
            "sync",
            "--locked",
            "--no-dev",
            "--no-install-project",
            "--no-build",
            "--no-sources",
            "--link-mode",
            "copy",
        ],
        [
            "pip",
            "install",
            "--python",
            python,
            "--no-index",
            "--no-deps",
            "--link-mode",
            "copy",
            str(wheel),
        ],
        ["pip", "check", "--python", python],
    ]:
        subprocess.run(
            ["uv", "--no-config", *args],
            cwd=work,
            env=env,
            check=True,
            stdout=sys.stderr,
            timeout=300,
        )


def stage(root: Path, db: sqlite3.Connection, bundle: Path, expected: str, online: bool) -> Data:
    require(
        db.execute("SELECT 1 FROM builds WHERE receipt=?", (expected,)).fetchone() is None,
        "Receipt already staged. Check status.",
    )
    with tempfile.TemporaryDirectory(dir=root, prefix="inputs-") as temp:
        work = Path(temp)
        record, wheel = materials(bundle, expected, work)
        # Launchers embed absolute paths. Register this directory only after validation.
        folder = Path(tempfile.mkdtemp(dir=root, prefix="build-"))
        install(work, folder, wheel, online)
        probe(folder, record["version"])
        atlas = folder / "atlas.html"
        subprocess.run(
            command(folder, "atlas", str(atlas)),
            cwd=folder,
            stdout=sys.stderr,
            timeout=60,
            check=True,
        )
        require(
            sha(atlas) == record["files"]["atlas.html"],
            "Atlas differs from the accepted build. Check the runtime and receipt.",
        )
        digest = seal(folder)
    db.execute(
        "INSERT INTO builds VALUES (?,?,?,?,?)",
        (expected, record["version"], record["commit"], folder.name, digest),
    )
    return dict(
        receipt=expected,
        version=record["version"],
        revision=record["commit"],
        atlas=str(atlas),
        staged=True,
    )


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("root", type=Path, help="private installation directory")
    actions = p.add_subparsers(dest="action", required=True)
    s = actions.add_parser("stage", help="prepare a candidate without changing the selection")
    s.add_argument("bundle", type=Path, help="directory with acceptance.json and both archives")
    s.add_argument("--expect", required=True, help="separately retained SHA-256 of acceptance.json")
    s.add_argument("--online", action="store_true", help="allow uv to download locked dependencies")
    actions.add_parser("status", help="check active build, selection and recovery target")
    actions.add_parser("history", help="show all committed changes in order")
    a = actions.add_parser("activate", help="select a staged build for future commands")
    a.add_argument("receipt")
    r = actions.add_parser("rollback", help="select the previous healthy build")
    for sub in (a, r):
        sub.add_argument(
            "--generation", type=int, required=True, help="current generation from status"
        )
    job = actions.add_parser(
        "run", help="run an installed command, preserving the working directory"
    )
    job.add_argument("--receipt", help="pin a specific staged build for this invocation")
    job.add_argument(
        "args", nargs=argparse.REMAINDER, help="-- followed by missing-light arguments"
    )
    return p


def main() -> int:
    args = parser().parse_args()
    root = args.root.absolute()
    try:
        require(
            not root.resolve().is_relative_to(Path(__file__).resolve().parents[1]),
            "Use a private installation path outside the project.",
        )
        with registry(root, create=args.action == "stage") as db:
            if args.action == "stage":
                result = stage(root, db, args.bundle, args.expect, args.online)
            elif args.action == "history":
                result = dict(
                    history=[
                        dict(r) for r in db.execute("SELECT * FROM selections ORDER BY generation")
                    ]
                )
            elif args.action == "status":
                result = status(root, db)
            elif args.action == "run":
                key = args.receipt if args.receipt is not None else current(db)["selected"]
                folder = verified(root, lookup(db, key))
            else:
                result = switch(root, db, args.generation, getattr(args, "receipt", None))
        if args.action == "run":
            tail = args.args[1:] if args.args[:1] == ["--"] else args.args
            return subprocess.run(command(folder, *tail)).returncode
        print(json.dumps(result))
        return 0 if result.get("healthy", True) else 1
    except KeyboardInterrupt:
        print("Interrupted. Check status before retrying.", file=sys.stderr)
        return 130
    except (
        OSError,
        sqlite3.Error,
        ValueError,
        subprocess.SubprocessError,
        tarfile.TarError,
        TypeError,
        KeyError,
        AttributeError,
    ) as exc:
        print(f"Deployment failed. {exc} Check status before retrying.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
