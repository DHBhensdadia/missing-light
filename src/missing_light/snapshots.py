"""Private, single-database recovery copies for trusted local stores."""

import hashlib
import os
import shutil
import sqlite3
from pathlib import Path
from time import monotonic

from .evidence import CaseError, Document, decode, digest, integer
from .job_plan import fingerprint
from .journal import APPLICATION as CASE
from .journal import SCHEMA, Journal
from .storage import database, staged_file, write_private

MIB = 1024**2
# Reject layouts we cannot read, including a newer table layout under an older version tag.
COLUMNS = {
    "history": "id body checksum",
    "inputs": "fingerprint content",
    "state": "head",
    "results": "key data sha",
    "failures": "key reason",
    "run": "id request environment count tip",
    "steps": "position payload",
    "campaign": "body checksum",
    "entries": "seq signal kind author body recorded",
    "issued": "checksum signal audience through",
    "watch_stream": "identity high",
    "watch_batches": "seq payload",
    "records": "step body",
}


def _identity(db: sqlite3.Connection) -> str:
    from .job_store import APPLICATION as JOBS
    from .training_store import APPLICATION as TRAINING

    signatures = {
        (CASE, SCHEMA, ("history", "inputs", "state")): "investigation",
        (JOBS, 1, ("failures", "results")): "search",
        (TRAINING, 1, ("run", "steps")): "training",
        (0, 0, ("campaign", "entries", "issued")): "review",
        (0, 0, ("watch_batches", "watch_stream")): "watch",
        (0, 0, ("records",)): "practice",
    }
    app = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    tables = tuple(
        name
        for (name,) in db.execute(
            "SELECT name FROM sqlite_schema WHERE type IN ('table','view','trigger') ORDER BY name"
        )
    )
    kind = signatures.get((app, version, tables))
    if not kind:
        raise CaseError("Unknown store or schema version. Use the original installation.")
    for table in tables:
        columns = db.execute("SELECT name FROM pragma_table_xinfo(?) ORDER BY cid", (table,))
        if [r[0] for r in columns] != COLUMNS[table].split():
            raise CaseError("Unexpected store layout. Use the original installation.")
    return kind


def _one(db: sqlite3.Connection, query: str) -> tuple[object, ...]:
    rows = db.execute(query).fetchmany(2)
    if len(rows) != 1:
        raise CaseError("Expected one store header.")
    return tuple(rows[0])


def _records(db: sqlite3.Connection, kind: str) -> int:
    if kind == "investigation":
        journal = Journal(db)
        journal.get(1, "case")
        for key in {e.data["input"] for e in journal.entries if e.kind == "revision"}:
            journal.load(key)
        return len(journal.entries)
    if kind == "search":
        results = 0
        for raw, checksum in db.execute("SELECT data,sha FROM results"):
            if not isinstance(raw, bytes) or digest(raw) != checksum:
                raise CaseError("Damaged search checkpoint.")
            results += 1
        return results
    if kind == "training":
        key, count, tip = _one(db, "SELECT request,count,tip FROM run")
        chain = key
        steps = 0
        for pos, data in db.execute("SELECT position,payload FROM steps ORDER BY position"):
            if pos != steps:
                raise CaseError("Missing training step.")
            chain = fingerprint([chain, decode(data)])
            steps += 1
        if steps != count or chain != tip:
            raise CaseError("Damaged training checkpoint.")
        return steps
    if kind == "review":
        from .review_store import Ledger

        ledger = Ledger(db)
        return sum(len(group) for group in ledger.events.values())
    if kind == "watch":
        header, high = _one(db, "SELECT identity,high FROM watch_stream")
        if not isinstance(header, str) or decode(header)["version"] != 1:
            raise CaseError("Unknown watch version.")
        limit = integer(high, "watch sequence")
        batches = 0
        for seq, payload in db.execute("SELECT seq,payload FROM watch_batches"):
            if not 1 <= seq <= limit or seq != decode(payload)["seq"]:
                raise CaseError("Invalid watch batch.")
            batches += 1
        return batches

    from .folio_practice import grade, packet

    rows = {step: decode(raw) for step, raw in db.execute("SELECT step,body FROM records")}
    lesson = rows.pop(-1)
    if not lesson["cards"] or not lesson["lesson"] or sorted(rows) not in ([], [0], [0, 1]):
        raise CaseError("Invalid practice history.")
    packet(lesson, 0)
    for step, answer in rows.items():
        grade(lesson, step, answer)
    return len(rows)


def _standalone(path: Path) -> None:
    suffixes = ("-wal", "-shm", "-journal")
    if path.name.lower().endswith(suffixes):
        raise CaseError("Choose a database name distinct from SQLite companion files.")
    for suffix in suffixes:
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            raise CaseError(
                "Database companion files present. Keep them together and use a fresh path."
            )


def _receipt(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise CaseError("Choose a regular, standalone recovery file.")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _check(path: Path, expected: str | None) -> Document:
    _standalone(path)
    checksum = _receipt(path)
    if expected is not None and checksum != expected:
        raise CaseError("Snapshot differs from the saved checksum.")
    with database(path, readonly=True) as db:
        if (
            db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise CaseError("SQLite consistency check failed.")
        kind = _identity(db)
        try:
            records = _records(db, kind)
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise CaseError("Incomplete store contents.") from exc
    return dict(store=kind, records=records, bytes=path.stat().st_size, sha256=checksum)


def verify(path: Path, expected: str) -> Document:
    return _check(path, expected)


def _space(path: Path, size: int, reserve_mib: int) -> None:
    reserve = integer(reserve_mib, "disk reserve") * MIB
    if shutil.disk_usage(path.parent).free < size + reserve:
        raise CaseError("Insufficient disk space for the copy and requested reserve.")


def create(source: Path, output: Path, reserve_mib: int = 64) -> Document:
    """Back up committed pages, including WAL content. Never copy a live file directly."""
    _standalone(output)
    with staged_file(output) as staged:
        with database(source, readonly=True) as db:
            _identity(db)
            page = db.execute("PRAGMA page_size").fetchone()[0]
            _space(output, page * db.execute("PRAGMA page_count").fetchone()[0], reserve_mib)
            # A pinned read transaction keeps continuous commits from restarting the copy.
            db.execute("BEGIN")
            db.execute("SELECT count(*) FROM sqlite_schema").fetchone()
            deadline = monotonic() + 60

            def progress(status: int, remaining: int, total: int) -> None:
                if (
                    status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
                    and monotonic() > deadline
                ):
                    raise CaseError("Store busy. Pause writers and try again.")
                if remaining:
                    _space(output, remaining * page, reserve_mib)

            with database(staged, create=True, autocommit=True) as target:
                db.backup(target, pages=256, progress=progress, sleep=0.1)
                if target.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise CaseError("Could not close the recovery copy as one file.")
        _space(output, 0, reserve_mib)
        result = _check(staged, None)
        _standalone(output)
        return result


def restore(source: Path, output: Path, expected: str, reserve_mib: int = 64) -> Document:
    """Verify the actual bytes that will become a new working database."""
    _standalone(source)
    _standalone(output)
    if source.is_symlink() or not source.is_file() or source.stat().st_nlink != 1:
        raise CaseError("Choose a regular, standalone recovery file.")
    with staged_file(output) as staged:
        _space(output, source.stat().st_size, reserve_mib)
        write_private(staged, b"")
        with source.open("rb") as src, staged.open("wb") as dst:
            shutil.copyfileobj(src, dst, MIB)
            dst.flush()
            os.fsync(dst.fileno())
        _space(output, 0, reserve_mib)
        result = _check(staged, expected)
        _standalone(source)
        _standalone(output)
        return result
