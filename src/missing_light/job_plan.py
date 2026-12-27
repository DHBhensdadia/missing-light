"""Snapshot a local seasonal search into a portable, data-only request."""

import platform
import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from .evidence import (
    MAX_BYTES,
    CaseError,
    Document,
    Observation,
    decode,
    digest,
    encode,
    fields,
    integer,
    read_input,
    text,
)
from .seasons import Season, fit_grid, input_summary, join_seasons, validate_grid
from .storage import check_directory, write_private

FORMAT = "season-search/1"
MAX_TARGETS = 20_000
GRID = {"reference", "epochs", "periods", "duration_hours", "minimum"}


def fingerprint(value: object) -> str:
    return digest(encode(value).encode())


def engine() -> str:
    # Normalize checkout line endings for wheel and cross-platform transfers.
    root = Path(__file__).parent
    return fingerprint(
        [
            FORMAT,
            version("missing-light"),
            *(
                (root / f"{name}.py").read_text(encoding="utf-8")
                for name in ("evidence", "seasons", "job_plan")
            ),
        ]
    )


def write_new(path: Path, raw: bytes) -> None:
    if len(raw) > MAX_BYTES:
        raise CaseError("Document exceeds 8 MiB. Split the job or narrow the grid.")
    write_private(path, raw)


def _list(value: object, limit: int, minimum: int = 1) -> list[object]:
    if not isinstance(value, list) or not minimum <= len(value) <= limit:
        raise CaseError(f"Supply a list of {minimum} to {limit} items.")
    return value


def _settings(item: Document) -> set[tuple[str, int]]:
    grid = fields(item["grid"], GRID)
    for field in ("epochs", "periods"):
        _list(grid[field], 256)
    validate_grid(**grid)
    mask = set()
    for pair in _list(item["exclude"], 200_000, 0):
        name, cadence = _list(pair, 2, 2)
        key = (text(name, "observation"), integer(cadence, "cadence"))
        if key in mask:
            raise CaseError("Repeated exclusion.")
        mask.add(key)
    return mask


@dataclass(frozen=True)
class Task:
    key: str
    spec: Document

    @property
    def target(self) -> str:
        return str(self.spec["target"])

    @property
    def trials(self) -> int:
        return len(self.spec["grid"]["epochs"]) * len(self.spec["grid"]["periods"])

    @property
    def work(self) -> int:
        return int(self.spec["usable"]) * self.trials


@dataclass(frozen=True)
class Request:
    directory: Path
    id: str
    tasks: list[Task]
    processor: str


def _dimensions(seasons: dict[str, Season], identity: Document) -> Document:
    usable = sum(len(s.flux) for s in seasons.values())
    return dict(
        target=identity["target"],
        provenance=fingerprint([identity, input_summary(seasons)]),
        usable=usable,
        cadences=usable + sum(s.excluded for s in seasons.values()),
    )


def _assemble(directory: Path, body: object) -> Request:
    data = fields(body, {"format", "engine", "targets"})
    processor = engine()
    if data["format"] != FORMAT or data["engine"] != processor:
        raise CaseError("Different search implementation. Use the same build or prepare again.")
    tasks = []
    seen = set()
    for item in _list(data["targets"], MAX_TARGETS):
        spec = fields(
            item, {"tables", "exclude", "grid", "target", "cadences", "usable", "provenance"}
        )
        for sha in [spec["provenance"], *_list(spec["tables"], 32, 2)]:
            if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha):
                raise CaseError("Invalid table fingerprint.")
        _settings(spec)
        name = text(spec["target"], "target")
        if name in seen:
            raise CaseError("Provide each target once.")
        seen.add(name)
        integer(spec["usable"], "usable", 0, integer(spec["cadences"], "cadences", 1, 200_000))
        task = Task(fingerprint([processor, spec]), spec)
        if task.work > 5_000_000:
            raise CaseError("Narrow the trial grid to five million sample evaluations.")
        tasks.append(task)
    return Request(directory, fingerprint(data), tasks, processor)


def prepare(specification: Path, directory: Path) -> Request:
    """Only the local preparation step accepts investigator-supplied paths."""
    source = fields(decode(read_input(specification)), {"targets"})
    targets = _list(source["targets"], MAX_TARGETS)
    directory.mkdir(mode=0o700)
    saved: set[str] = set()
    snapshots = []
    for item in targets:
        entry = fields(item, {"tables", "exclude", "grid"})
        mask = _settings(entry)
        paths = [
            specification.parent / text(p, "table path", 4096)
            for p in _list(entry["tables"], 32, 2)
        ]
        hashes: list[str] = []
        with localcontext(Context(prec=60)):
            observations = _copy_tables(paths, directory, saved, hashes)
            seasons, identity = join_seasons(
                observations, Decimal(entry["grid"]["reference"]), mask
            )
        snapshots.append(dict(entry, tables=hashes, **_dimensions(seasons, identity)))
    body = dict(format=FORMAT, engine=engine(), targets=snapshots)
    request = _assemble(directory, body)
    write_new(directory / "request.json", encode(dict(id=request.id, body=body)).encode())
    return request


def _copy_tables(
    paths: list[Path], directory: Path, saved: set[str], hashes: list[str]
) -> Iterator[Observation]:
    for path in paths:
        raw = read_input(path)
        obs = Observation.parse(raw)
        key = obs.fingerprint
        if key not in saved:
            write_new(directory / f"{key}.json", raw)
            saved.add(key)
        hashes.append(key)
        yield obs


def load(directory: Path) -> Request:
    check_directory(directory)
    data = fields(decode(read_input(directory / "request.json")), {"id", "body"})
    request = _assemble(directory, data["body"])
    if request.id != data["id"]:
        raise CaseError("Request checksum mismatch.")
    return request


def tables(request: Request, task: Task) -> Iterator[bytes]:
    for key in task.spec["tables"]:
        path = request.directory / f"{key}.json"
        if path.is_symlink():
            raise CaseError("Restore the original table file in the request.")
        raw = read_input(path)
        if digest(raw) != key:
            raise CaseError("Damaged table. Restore the original request.")
        yield raw


def verify_inputs(request: Request, task: Task) -> None:
    for _ in tables(request, task):
        pass


def compute(request: Request, task: Task, *, pilot: bool = False) -> Document:
    start = perf_counter()
    grid = task.spec["grid"].copy()
    with localcontext(Context(prec=60)):
        seasons, identity = join_seasons(
            (Observation.parse(raw) for raw in tables(request, task)),
            Decimal(grid["reference"]),
            _settings(task.spec),
        )
    if any(task.spec[k] != v for k, v in _dimensions(seasons, identity).items()):
        raise CaseError("Table and request dimensions differ.")
    if pilot:
        for field in ("epochs", "periods"):
            grid[field] = grid[field][:1]
    joined = perf_counter()
    result = fit_grid(seasons, identity, **grid)
    finished = perf_counter()
    return dict(
        key=task.key,
        result=result,
        preparation_s=joined - start,
        fit_s=finished - joined,
        python=platform.python_version(),
        system=platform.system(),
        engine=request.processor,
    )


def estimate(request: Request) -> Document:
    rows = []
    for task in request.tasks:
        sample = compute(request, task, pilot=True)
        one = sample["result"]["trials"][0]
        size = len(encode(sample)) + (task.trials - 1) * (len(encode(one)) + 1)
        rows.append(
            dict(
                target=task.target,
                cadences=task.spec["cadences"],
                usable=task.spec["usable"],
                trials=task.trials,
                evaluations=task.work,
                preparation_s=sample["preparation_s"],
                sample_s=sample["fit_s"],
                projected_s=sample["preparation_s"] + sample["fit_s"] * task.trials,
                projected_bytes=size,
            )
        )
    files = {key for task in request.tasks for key in task.spec["tables"]}
    size = sum((request.directory / f"{key}.json").stat().st_size for key in files | {"request"})
    return dict(
        request=request.id,
        targets=len(rows),
        pixel_targets=0,
        request_bytes=size,
        items=rows,
        **{
            k: sum(row[k] for row in rows)
            for k in (
                "cadences",
                "usable",
                "trials",
                "evaluations",
                "projected_s",
                "projected_bytes",
            )
        },
    )
