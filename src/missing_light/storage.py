"""Private outputs in investigator-controlled directories on a local filesystem."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .evidence import CaseError


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def write_private(path: Path, data: bytes | str) -> None:
    """Create exclusively. Apply the mode before any bytes are visible."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    with open(path, "xb", opener=_private) as stream:
        stream.write(raw)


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
