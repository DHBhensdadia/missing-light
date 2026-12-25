"""A local, ordered prefix of fitted boosting trees. Never transfer the live database."""

import shutil
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from time import perf_counter

from .classify_cli import fit_bytes
from .evidence import CaseError, Document, decode, encode, fields, integer, number
from .job_plan import fingerprint
from .job_store import transaction
from .training_plan import Request, Step, runtime

APPLICATION = 0x4D4C5452


class Pause(Exception):
    """An admission limit was reached before starting the next tree."""


def peak_bytes() -> int | None:
    peak = None
    if sys.platform in ("linux", "darwin"):
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "linux":
            peak *= 1024
    return peak


def memory_group(membership: Path, root: Path) -> tuple[int | None, int | None]:
    """Tightest visible cgroup v2 ceiling and current usage of that group."""
    try:
        group = next(
            line[3:] for line in membership.read_text().splitlines() if line.startswith("0::")
        )
    except (OSError, ValueError, StopIteration):
        return None, None
    if not group.startswith("/") or ".." in Path(group).parts:
        return None, None
    limit = usage = None
    folder = root / group.lstrip("/")
    while True:
        try:
            ceiling = int((folder / "memory.max").read_text())
            current = int((folder / "memory.current").read_text())
            if ceiling >= 0 and current >= 0 and (limit is None or ceiling < limit):
                limit, usage = ceiling, current
        except (OSError, ValueError):
            pass
        if folder == root:
            return limit, usage
        folder = folder.parent


def resources(folder: Path) -> Document:
    available = None
    limit = usage = None
    if sys.platform == "linux":
        limit, usage = memory_group(Path("/proc/self/cgroup"), Path("/sys/fs/cgroup"))
        try:
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                if line.startswith("MemAvailable:"):
                    available = int(line.split()[1]) * 1024
                    break
        except (ValueError, IndexError, OSError):
            pass
    return dict(
        free_bytes=shutil.disk_usage(folder).free,
        peak_rss_bytes=peak_bytes(),
        host_available_bytes=available,
        group_limit_bytes=limit,
        group_usage_bytes=usage,
    )


@contextmanager
def open_store(path: Path, request: Request, *, create: bool) -> Iterator[sqlite3.Connection]:
    if not create and not path.is_file():
        raise CaseError("No training store here. Check the path or run a pilot.")
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        with transaction(db):
            if (
                create
                and db.execute("PRAGMA application_id").fetchone() == (0,)
                and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
            ):
                db.execute(f"PRAGMA application_id={APPLICATION}")
                db.execute("PRAGMA user_version=1")
                db.execute(
                    "CREATE TABLE run(id INTEGER PRIMARY KEY, request TEXT, "
                    "environment TEXT, count INTEGER, tip TEXT)"
                )
                db.execute("CREATE TABLE steps(position INTEGER PRIMARY KEY, payload BLOB)")
                db.execute(
                    "INSERT INTO run VALUES (1,?,?,0,?)",
                    (request.key, encode(runtime()), request.key),
                )
            if db.execute("PRAGMA application_id").fetchone() != (APPLICATION,) or db.execute(
                "PRAGMA user_version"
            ).fetchone() != (1,):
                raise CaseError("Use a local training store or a fresh path.")
        yield db


def history(db: sqlite3.Connection, request: Request) -> tuple[list[Document], str]:
    with transaction(db):
        key, environment, count, tip = db.execute(
            "SELECT request,environment,count,tip FROM run WHERE id=1"
        ).fetchone()
        if key != request.key or environment != encode(runtime()):
            raise CaseError("Different request or worker environment. Keep the original store.")
        integer(count, "checkpoint count", 0, len(request.steps))
        chain = request.key
        items: list[Document] = []
        for index, raw in db.execute("SELECT position,payload FROM steps ORDER BY position"):
            if index != len(items) or index >= count:
                raise CaseError("Discontinuous checkpoint history.")
            item = fields(decode(raw), {"step", "tree", "seconds", "peak_rss_bytes"})
            if item["step"] != list(request.steps[index]) or number(item["seconds"], "time") < 0:
                raise CaseError("Unexpected checkpoint order or timing.")
            chain = fingerprint([chain, item])
            items.append(item)
        if len(items) != count or chain != tip:
            raise CaseError("Missing or damaged training checkpoint.")
        return items, chain


class Journal:
    def __init__(
        self,
        db: sqlite3.Connection,
        request: Request,
        path: Path,
        limit: int,
        seconds: float | None,
        reserve: int,
    ):
        self.db, self.request, self.path = db, request, path
        self.start = perf_counter()
        self.limit, self.seconds, self.reserve = limit, seconds, reserve
        self.items, self.tip = history(db, request)
        self.resumed = len(self.items)
        self.position = 0

    def __call__(self, task: str, arm: str, index: int, grow: Callable[[], Document]) -> Document:
        step: Step = task, arm, index
        pos = self.position
        if pos >= len(self.request.steps) or self.request.steps[pos] != step:
            raise CaseError("Unexpected training sequence.")
        self.position += 1
        if pos < self.resumed:
            tree: Document = self.items[pos]["tree"]
            return tree
        if pos - self.resumed >= self.limit:
            raise Pause("step budget")
        if self.seconds is not None and perf_counter() - self.start >= self.seconds:
            raise Pause("time budget")
        if shutil.disk_usage(self.path.parent).free < self.reserve:
            raise Pause("disk reserve")
        started = perf_counter()
        tree = grow()
        item = dict(
            step=list(step),
            tree=tree,
            seconds=perf_counter() - started,
            peak_rss_bytes=peak_bytes(),
        )
        tip = fingerprint([self.tip, item])
        with transaction(self.db):
            changed = self.db.execute(
                "UPDATE run SET count=?, tip=? WHERE id=1 AND count=? AND tip=?",
                (pos + 1, tip, pos, self.tip),
            )
            if changed.rowcount != 1:
                raise CaseError("Another worker advanced this store. Check status before resuming.")
            self.db.execute("INSERT INTO steps VALUES (?,?)", (pos, encode(item).encode()))
        self.items.append(item)
        self.tip = tip
        return tree

    def summary(self, stopped: str | None = None) -> Document:
        done, total = len(self.items), len(self.request.steps)
        times = [item["seconds"] for item in self.items]
        remaining = total - done
        return dict(
            **self.request.summary(),
            runtime=runtime(),
            completed=done,
            remaining=remaining,
            stopped=stopped,
            next=self.request.steps[done] if remaining else None,
            reused=self.resumed,
            added=done - self.resumed,
            store_bytes=self.path.stat().st_size,
            tree_seconds=sum(times),
            remaining_payload_bytes=round(
                remaining * sum(len(encode(item)) for item in self.items) / done
            )
            if done
            else None,
            remaining_tree_seconds=(
                [remaining * min(times), remaining * max(times)] if times else None
            ),
            elapsed_seconds=perf_counter() - self.start,
            resources=resources(self.path.parent),
            tip=self.tip,
        )


def run(
    request: Request,
    path: Path,
    *,
    limit: int | None = None,
    seconds: float | None = None,
    reserve_mib: int = 0,
    status: bool = False,
) -> Document:
    if limit is not None:
        integer(limit, "steps", 1)
    if seconds is not None and number(seconds, "seconds") <= 0:
        raise CaseError("Seconds must be positive.")
    reserve = integer(reserve_mib, "disk reserve", 0) * 2**20
    with open_store(path, request, create=not status) as db:
        journal = Journal(db, request, path, limit or len(request.steps), seconds, reserve)
        if not status and journal.resumed < len(request.steps):
            try:
                fit_bytes(request.raw, journal)
            except Pause as pause:
                return journal.summary(str(pause))
            if journal.position != len(request.steps):
                raise CaseError("Training ended before the last scheduled tree.")
        return journal.summary()


def restore(request: Request, path: Path) -> tuple[Document, Document]:
    with open_store(path, request, create=False) as db:
        journal = Journal(db, request, path, 0, None, 0)
        if journal.resumed != len(request.steps):
            raise CaseError("Training is incomplete. Resume before exporting.")
        model = fit_bytes(request.raw, journal)
        log = dict(
            runtime=runtime(),
            steps=[{k: v for k, v in r.items() if k != "tree"} for r in journal.items],
            tip=journal.tip,
        )
        return model, log
