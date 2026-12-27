"""Private outputs in investigator-controlled directories on a local filesystem."""

import os
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .evidence import CaseError


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def _unused(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise FileExistsError("Choose a new output path.")


@contextmanager
def staged_directory(path: Path) -> Iterator[Path]:
    """Build a bundle away from its final name in a trusted, single-writer directory."""
    _unused(path)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".ml-stage-") as work:
        staged = Path(work) / "bundle"
        yield staged
        _unused(path)
        staged.rename(path)


@contextmanager
def staged_file(path: Path) -> Iterator[Path]:
    """Publish closed files without an interval where only a prefix is visible."""
    _unused(path)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".ml-stage-") as work:
        staged = Path(work) / "data"
        yield staged
        if os.name == "nt":
            # Windows rename refuses an occupied destination.
            staged.rename(path)
        else:
            # POSIX rename could overwrite a file created during the write.
            os.link(staged, path)


def write_private(path: Path, data: bytes | str) -> None:
    """Sync a new private file before publishing its name."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    with staged_file(path) as staged, open(staged, "xb", opener=_private) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def check_directory(path: Path) -> None:
    if path.is_symlink() or path.is_junction() or not path.is_dir():
        raise CaseError("Choose a local directory without redirection.")


@contextmanager
def database(
    path: Path, *, create: bool = False, readonly: bool = False, autocommit: bool = False
) -> Iterator[sqlite3.Connection]:
    """Reserve new persistent stores privately, then open without implicit creation."""
    if create and not path.exists():
        write_private(path, b"")
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise CaseError("Choose a local database without symbolic or hard links.")
    mode = "ro" if readonly else "rw"
    uri = f"{path.resolve().as_uri()}?mode={mode}"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if autocommit:
            db.autocommit = True
        db.execute("PRAGMA trusted_schema=OFF")
        yield db
