"""One committed record per scientific task, with data-only return bundles."""

import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import product
from pathlib import Path

from .evidence import (
    MAX_BYTES,
    CaseError,
    Document,
    decode,
    digest,
    encode,
    fields,
    integer,
    number,
    read_input,
    text,
)
from .job_plan import Request, Task, fingerprint, verify_inputs, write_new
from .seasons import rank
from .storage import check_directory, database

APPLICATION = 0x4D4C4A42


@contextmanager
def store(path: Path) -> Iterator[sqlite3.Connection]:
    with database(path, create=True, autocommit=True) as db:
        db.execute("PRAGMA synchronous=FULL")
        with transaction(db):
            if (
                db.execute("PRAGMA application_id").fetchone() == (0,)
                and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
            ):
                db.execute(f"PRAGMA application_id={APPLICATION}")
                db.execute("PRAGMA user_version=1")
                db.execute(
                    "CREATE TABLE results(key TEXT PRIMARY KEY, data BLOB NOT NULL,"
                    " sha TEXT NOT NULL)"
                )
                db.execute("CREATE TABLE failures(key TEXT PRIMARY KEY, reason TEXT NOT NULL)")
            if db.execute("PRAGMA application_id").fetchone() != (APPLICATION,) or db.execute(
                "PRAGMA user_version"
            ).fetchone() != (1,):
                raise CaseError("Choose a local search store or a new SQLite file.")
        yield db


@contextmanager
def transaction(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")


def _validate(task: Task, packet: Document, engine: str) -> None:
    fields(packet, {"key", "result", "engine", "system", "python", "fit_s", "preparation_s"})
    if packet["key"] != task.key or packet["engine"] != engine:
        raise CaseError("Result belongs to a different task.")
    for key in ("fit_s", "preparation_s"):
        if number(packet[key], key) < 0:
            raise CaseError("Negative duration.")
    for key in ("system", "python"):
        text(packet[key], key)
    result = fields(
        packet["result"],
        {
            "identity",
            "inputs",
            "reference_jd",
            "duration_hours",
            "minimum",
            "trials",
            "best_indices",
            "status",
        },
    )
    grid = task.spec["grid"]
    identity = fields(result["identity"], {"target", "flux_column", "flux_unit", "time_scale"})
    if (
        identity["target"] != task.target
        or identity["time_scale"] != "TDB"
        or result["reference_jd"] != grid["reference"]
        or result["minimum"] != grid["minimum"]
        or result["duration_hours"] != grid["duration_hours"]
    ):
        raise CaseError("Returned target or clock settings differ.")
    inputs = result["inputs"]
    if not isinstance(inputs, dict) or not 2 <= len(inputs) <= 32:
        raise CaseError("Missing seasonal inputs.")
    if fingerprint([identity, inputs]) != task.spec["provenance"]:
        raise CaseError("Returned sources, units or seasonal counts differ.")
    trials = result["trials"]
    if not isinstance(trials, list) or len(trials) != task.trials:
        raise CaseError("Incomplete trial grid.")
    for trial, (epoch, period) in zip(
        trials, product(grid["epochs"], grid["periods"]), strict=True
    ):
        fields(trial, {"epoch", "period_days", "seasons", "score"})
        if trial["epoch"] != epoch or trial["period_days"] != period:
            raise CaseError("Returned trial order differs.")
        for name, fit in fields(trial["seasons"], set(inputs)).items():
            if not isinstance(fit, dict) or fit.get("status") not in (
                "fit",
                "insufficient_support",
                "nonpositive_baseline",
                "nonpositive_mean",
            ):
                raise CaseError("Invalid fit status.")
            if (
                integer(fit.get("inside"), "inside") + integer(fit.get("outside"), "outside")
                != inputs[name]["used"]
            ):
                raise CaseError("Inconsistent fitted sample counts.")
            if not isinstance(fit.get("cycles"), list):
                raise CaseError("Missing fitted cycles.")
            if fit["status"] == "fit":
                for key in (
                    "baseline",
                    "core",
                    "loss_ppm",
                    "noise_rms",
                    "noise_floor",
                    "flat_rms",
                    "improvement",
                ):
                    number(fit.get(key), key)
        fits = list(trial["seasons"].values())
        if all(fit["status"] == "fit" for fit in fits):
            actual = number(trial["score"], "score")
            # Serializing a mapping sorts keys and can change summation order.
            improvements = [fit["improvement"] for fit in fits]
            if abs(actual - math.fsum(improvements)) > 1e-12 * max(
                1, math.fsum(map(abs, improvements))
            ):
                raise CaseError("Inconsistent trial score.")
        elif trial["score"] is not None:
            raise CaseError("Unexpected score without full support.")
    if (result["status"], result["best_indices"]) != rank(trials):
        raise CaseError("Inconsistent trial ranking.")


def read_result(db: sqlite3.Connection, request: Request, task: Task) -> Document | None:
    row = db.execute("SELECT data,sha FROM results WHERE key=?", (task.key,)).fetchone()
    if row is None:
        return None
    raw, sha = row
    if not isinstance(raw, bytes) or digest(raw) != sha:
        raise CaseError("Damaged checkpoint. Restore the store or use a fresh one.")
    data: Document = decode(raw)
    _validate(task, data, request.processor)
    return data


def save(db: sqlite3.Connection, request: Request, task: Task, packet: Document) -> bool:
    """Caller holds a write transaction. A matching replay preserves the first timing."""
    _validate(task, packet, request.processor)
    previous = read_result(db, request, task)
    if previous is not None:
        if fingerprint(previous["result"]) != fingerprint(packet["result"]):
            raise CaseError("Conflicting result for a completed target. Return rolled back.")
        return False
    raw = encode(packet).encode()
    if len(raw) > MAX_BYTES:
        raise CaseError("Target result exceeds 8 MiB. Narrow the trial grid.")
    db.execute("INSERT INTO results VALUES(?,?,?)", (task.key, raw, digest(raw)))
    db.execute("DELETE FROM failures WHERE key=?", (task.key,))
    return True


def export_results(db: sqlite3.Connection, request: Request, directory: Path) -> int:
    directory.mkdir(mode=0o700)
    files = {}
    for task in request.tasks:
        verify_inputs(request, task)
        packet = read_result(db, request, task)
        if packet is None:
            raise CaseError("Finish every target before exporting to a new directory.")
        raw = encode(packet).encode()
        files[task.key] = digest(raw)
        write_new(directory / f"{task.key}.json", raw)
    body = dict(request=request.id, files=files)
    write_new(directory / "receipt.json", encode(dict(body=body, id=fingerprint(body))).encode())
    return len(files)


def accept(db: sqlite3.Connection, request: Request, directory: Path) -> int:
    check_directory(directory)
    receipt = fields(decode(read_input(directory / "receipt.json")), {"id", "body"})
    body = fields(receipt["body"], {"request", "files"})
    if body["request"] != request.id or fingerprint(body) != receipt["id"]:
        raise CaseError("Wrong request or damaged receipt. Select the original job.")
    files = fields(body["files"], {t.key for t in request.tasks})
    added = 0
    with transaction(db):
        for task in request.tasks:
            verify_inputs(request, task)
            path = directory / f"{task.key}.json"
            if path.is_symlink():
                raise CaseError("Return must contain regular files.")
            raw = read_input(path)
            if digest(raw) != files[task.key]:
                raise CaseError("Damaged return. Copy the complete directory again.")
            added += save(db, request, task, decode(raw))
    return added
