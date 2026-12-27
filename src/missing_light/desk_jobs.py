"""Bounded data-only transport for the existing seasonal worker."""

import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from . import job_plan, job_store, jobs
from .desk_archive import binary, observation, pack, source
from .evidence import CaseError, Document, Observation, decode, encode, fields, read_input
from .storage import check_directory, write_private

TRANSFER = "missing-light-season/1"
KEY = re.compile("[a-f0-9]{64}")
LIMIT = 24 * 1024**2


def load(root: Path, key: str) -> job_plan.Request:
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise CaseError("Select a saved request.")
    request = job_plan.load(root / key)
    if request.id != key:
        raise CaseError("Request identity changed. Keep this directory separate.")
    return request


def listing(root: Path) -> list[Document]:
    return [
        dict(id=p.name, modified=p.stat().st_mtime)
        for p in sorted(root.iterdir())
        if KEY.fullmatch(p.name) and not p.is_symlink() and p.is_dir()
    ]


def verify(request: job_plan.Request) -> None:
    for task in request.tasks:
        job_plan.verify_inputs(request, task)


def publish(root: Path, candidate: Path) -> job_plan.Request:
    request = job_plan.load(candidate)
    verify(request)
    dest = root / request.id
    if dest.exists() or dest.is_symlink():
        previous = load(root, request.id)
        verify(previous)
        return previous
    candidate.rename(dest)
    return load(root, request.id)


def prepare(root: Path, db: sqlite3.Connection, data: Document) -> job_plan.Request:
    with TemporaryDirectory(dir=root) as folder:
        work = Path(folder)
        groups: dict[str, list[str]] = defaultdict(list)

        # Paths for the CLI specification are generated here, never supplied by a browser.
        def add(raw: bytes) -> None:
            obs = Observation.parse(raw)
            name = obs.fingerprint + ".json"
            if (work / name).exists():
                raise CaseError("Choose each observation once.")
            write_private(work / name, raw)
            groups[obs.metadata["target"]].append(name)

        for parent in data["sources"]:
            observation(db, parent)
            add(source(db, parent)["prepared"])
        for file in data["files"]:
            add(binary(file))
        payload = dict(
            targets=[dict(tables=files, exclude=[], grid=data["grid"]) for files in groups.values()]
        )
        spec = work / "plan.json"
        write_private(spec, encode(payload))
        job_plan.prepare(spec, work / "job")
        return publish(root, work / "job")


def bundle(request: job_plan.Request, folder: Path, kind: str) -> Document:
    names = (
        {"request", *(h for t in request.tasks for h in t.spec["tables"])}
        if kind == "request"
        else {"receipt", *(t.key for t in request.tasks)}
    )
    files = {}
    total = 0
    for item in sorted(names):
        raw = read_input(folder / (item + ".json"))
        total += len(raw)
        if total > LIMIT:
            raise CaseError("Export exceeds 24 MiB. Use a smaller request or the directory CLI.")
        files[item] = pack(raw)
    return dict(format=TRANSFER, kind=kind, request=request.id, files=files)


def receive(root: Path, data: Document, *, returning: bool) -> Document:
    content = fields(
        decode(binary(data["packet"], 34 * 1024**2)), {"format", "kind", "request", "files"}
    )
    kind = "result" if returning else "request"
    if content["format"] != TRANSFER or content["kind"] != kind:
        raise CaseError("This transfer has a different format or direction.")
    files = content["files"]
    main = "receipt" if returning else "request"
    if not isinstance(files, dict) or main not in files or len(files) > 2048:
        raise CaseError("Expected a bounded transfer with its manifest.")
    with TemporaryDirectory(dir=root) as temp:
        folder = Path(temp) / "incoming"
        folder.mkdir(mode=0o700)
        total = 0
        for name, encoded in files.items():
            if name != main and not KEY.fullmatch(name):
                raise CaseError("Unexpected transfer member.")
            raw = binary(encoded)
            total += len(raw)
            if total > LIMIT:
                raise CaseError("Transfer exceeds 24 MiB.")
            write_private(folder / (name + ".json"), raw)
        request = load(root, data["request"]) if returning else job_plan.load(folder)
        if request.id != content["request"]:
            raise CaseError("This belongs to a different request.")
        expected = (
            {t.key for t in request.tasks}
            if returning
            else {h for t in request.tasks for h in t.spec["tables"]}
        )
        if set(files) != {main, *expected}:
            raise CaseError("Incomplete or unexpected transfer members.")
        if not returning:
            return dict(request=publish(root, folder).id)
        with job_store.store(root / "worker.sqlite") as db:
            added = job_store.accept(db, request, folder)
            return dict(request=request.id, added=added)


def action(root: Path, db: sqlite3.Connection, name: str, data: Document) -> Document:
    check_directory(root)
    if name == "prepare":
        return dict(request=prepare(root, db, data).id)
    if name in ("receive", "accept"):
        return receive(root, data, returning=name == "accept")
    request = load(root, data["request"])
    if name == "pilot":
        return job_plan.estimate(request)
    if name == "outbound":
        verify(request)
        return bundle(request, request.directory, "request")
    with job_store.store(root / "worker.sqlite") as store:
        if name == "status":
            return jobs.inspect_job(store, request, data.get("target"))
        if name == "step":
            return jobs.run(store, request, jobs.Budget(targets=1))
        if name == "return":
            with TemporaryDirectory(dir=root) as temp:
                directory = Path(temp) / "results"
                job_store.export_results(store, request, directory)
                return bundle(request, directory, "result")
    raise CaseError("Unknown operation.")
