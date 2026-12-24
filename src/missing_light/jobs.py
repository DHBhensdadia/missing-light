"""Run bounded chunks and distinguish scientific outcomes from operational failures."""

import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from .evidence import CaseError, Document, encode, integer, number
from .job_plan import Request, compute, verify_inputs
from .job_store import read_result, save, transaction


@dataclass(frozen=True)
class Budget:
    targets: int | None = None
    evaluations: int | None = None
    seconds: float | None = None
    reserve_mib: int = 64

    def __post_init__(self) -> None:
        for key, value in (("targets", self.targets), ("evaluations", self.evaluations)):
            if value is not None:
                integer(value, key, 1)
        if self.seconds is not None and number(self.seconds, "seconds") <= 0:
            raise CaseError("Supply a positive time budget.")
        integer(self.reserve_mib, "disk reserve")

    def stop(self, root: Path, elapsed: float, attempts: int, work: int) -> str | None:
        if self.targets is not None and attempts >= self.targets:
            return "target limit"
        if self.evaluations is not None and work > self.evaluations:
            return "evaluation limit"
        if self.seconds is not None and elapsed >= self.seconds:
            return "time limit"
        if shutil.disk_usage(root).free < (self.reserve_mib + 16) * 1024**2:
            return "disk reserve"
        return None


def inspect_job(db: sqlite3.Connection, request: Request, focus: str | None = None) -> Document:
    rows = []
    detail = None
    complete = failed = remaining = 0
    for task in request.tasks:
        if focus is not None and task.target != focus:
            continue
        row: Document = dict(
            target=task.target, key=task.key, evaluations=task.work, state="pending"
        )
        try:
            verify_inputs(request, task)
            record = read_result(db, request, task)
            if record is not None:
                row.update(
                    state="verified",
                    outcome=record["result"]["status"],
                    elapsed_s=record["preparation_s"] + record["fit_s"],
                    result_bytes=len(encode(record)),
                )
                if focus is not None:
                    detail = dict(task=task.spec, record=record)
                complete += 1
            else:
                previous = db.execute(
                    "SELECT reason FROM failures WHERE key=?", (task.key,)
                ).fetchone()
                if previous:
                    row.update(state="failed", reason=previous[0])
        except (CaseError, OSError) as error:
            row.update(state="failed", reason=_reason(error))
        if row["state"] != "verified":
            remaining += task.work
        if row["state"] == "failed":
            failed += 1
        rows.append(row)
    if not rows:
        raise CaseError("Unknown target. Inspect the full request first.")
    return dict(
        request=request.id,
        targets=len(rows),
        verified=complete,
        failed=failed,
        remaining_evaluations=remaining,
        items=rows,
        detail=detail,
    )


def _reason(error: Exception) -> str:
    return (
        str(error)
        if isinstance(error, CaseError)
        else f"Processing error ({type(error).__name__})."
    )


def run(db: sqlite3.Connection, request: Request, budget: Budget) -> Document:
    root = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    start = perf_counter()
    done = attempts = work = 0
    stop = None
    for task in request.tasks:
        if read_result(db, request, task) is not None:
            continue
        stop = budget.stop(root, perf_counter() - start, attempts, work + task.work)
        if stop:
            break
        attempts += 1
        work += task.work
        try:
            packet = compute(request, task)
            with transaction(db):
                done += save(db, request, task, packet)
        except (CaseError, OSError, ArithmeticError) as error:
            with transaction(db):
                if read_result(db, request, task) is not None:
                    raise
                db.execute(
                    "INSERT OR REPLACE INTO failures VALUES(?,?)", (task.key, _reason(error))
                )
    report = inspect_job(db, request)
    report.update(
        attempted=attempts,
        added=done,
        charged_evaluations=work,
        stopped=stop,
        elapsed_s=perf_counter() - start,
    )
    return report
