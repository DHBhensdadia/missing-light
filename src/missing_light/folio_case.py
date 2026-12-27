"""Private, relocatable measurement records with replayable revision history."""

import math
import platform
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from .contact_cli import analyze
from .evidence import (
    MAX_BYTES,
    CaseError,
    Document,
    Observation,
    decode,
    digest,
    encode,
    fields,
    read_input,
    read_regular,
    text,
)
from .folio_tables import events, samples
from .inspection import render_view
from .job_plan import fingerprint
from .reference import identifier, rows
from .storage import write_private

REQUEST = {"signal", "kind", "clock", "origin", "state", "host", "author", "reason"}
FILES = {"spec.json", "fit.json", "exposures.xml", "events.xml", "report.html"}
MAX_REVISIONS = 12
MAX_RESULT = 64 * 1024 * 1024


def packed(value: object) -> bytes:
    return (encode(value) + "\n").encode()


def write(path: Path, raw: bytes) -> None:
    if len(raw) > MAX_RESULT:
        raise CaseError("Reduce the observing series before export.")
    write_private(path, raw)


@contextmanager
def destination(output: Path) -> Iterator[Path]:
    if output.exists() or output.is_symlink():
        raise CaseError("Choose a new output directory.")
    with TemporaryDirectory(dir=output.parent) as work:
        folder = Path(work) / "case"
        folder.mkdir(mode=0o700)
        yield folder
        if output.exists() or output.is_symlink():
            raise CaseError("Output directory is in use.")
        folder.rename(output)


def read_file(path: Path, limit: int = MAX_BYTES) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise CaseError("Missing, redirected or oversized record file.")
    return read_regular(path, limit)


def directory(path: Path, names: set[str]) -> None:
    if path.is_symlink() or not path.is_dir() or {p.name for p in path.iterdir()} != names:
        raise CaseError("Unexpected case contents. Keep the original directory intact.")


def settings(value: object) -> Document:
    d = fields(value, REQUEST)
    identifier(d["signal"])
    text(d["author"], "author", 96)
    text(d["reason"], "revision reason", 500)
    if d["kind"] not in ("simulation", "observation"):
        raise CaseError("Declare observation or simulation.")
    clock = rows(d["clock"], "trial clock")
    if len(clock) != 3 or not all(isinstance(x, str) and len(x) <= 40 for x in clock):
        raise CaseError("Supply the trial epoch, period and duration.")
    if d["host"] is not None:
        host = rows(d["host"], "host")
        if len(host) != 2 or any(type(x) not in (int, float) for x in host):
            raise CaseError("Check host fraction and uncertainty.")
    return d


def measure(folder: Path, d: Document) -> Document:
    return analyze(folder / "spec.json", d["clock"], d["origin"], d["state"], d["host"])


def sources(spec: object) -> list[Document]:
    if not isinstance(spec, dict) or not isinstance(spec.get("sources"), list):
        raise CaseError("Expected a prepared observing specification.")
    result = []
    for entry in spec["sources"]:
        item = fields(entry, {"table", "exposure_s", "uncertainty_ppm", "mask"})
        text(item["table"], "input path", 2048)
        result.append(item)
    if not 1 <= len(result) <= 16:
        raise CaseError("Select one to sixteen visits.")
    return result


def products(
    meta: Document, fit: Document, spec: Document, inputs: list[bytes]
) -> dict[str, bytes]:
    key = meta["request"]["signal"]
    if meta["request"]["kind"] == "observation" and any(
        Observation.parse(raw).metadata["product"].lower() in ("synthetic", "simulation")
        for raw in inputs
    ):
        raise CaseError("A synthetic input must remain a simulation.")
    return {
        "exposures.xml": samples(key, fit, spec, inputs),
        "events.xml": events(key, fit),
        "report.html": render_view(dict(mode="case", meta=meta, fit=fit), "folio").encode(),
    }


def agrees(a: object, b: object) -> bool:
    """Only tolerate floating point roundoff. Preserve exact IDs, masks and TDB text."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(agrees(v, b[k]) for k, v in a.items())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(agrees(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-10)
    return type(a) is type(b) and a == b


def validate_identity(history: list[Document], meta: Document) -> None:
    if history:
        before = history[-1]["meta"]
        if before["target"] != meta["target"] or any(
            before["request"][k] != meta["request"][k] for k in ("kind", "signal")
        ):
            raise CaseError("Revisions must preserve target, signal and data origin.")


def verify(root: Path, expected: str | None = None, *, copy_to: Path | None = None) -> Document:
    if root.is_symlink() or root.is_junction():
        raise CaseError("Select the original case directory.")
    raw = read_file(root / "manifest.json")
    if expected is not None and digest(raw) != expected:
        raise CaseError("Manifest differs from the expected digest.")
    book = fields(decode(raw), {"format", "history"})
    versions = rows(book["history"], "history")
    if book["format"] != "folio/1" or not 1 <= len(versions) <= MAX_REVISIONS:
        raise CaseError("Unknown case version or invalid history.")
    directory(root, {"manifest.json", *(f"v{n + 1:02}" for n in range(len(versions)))})
    history: list[Document] = []
    previous = None
    for n, item in enumerate(versions, 1):
        record = fields(item, {"meta", "files"})
        meta = fields(
            record["meta"],
            {
                "request",
                "target",
                "revision",
                "parent",
                "software",
                "original_spec_sha256",
                "fit_sha256",
            },
        )
        if meta["parent"] != previous or type(meta["revision"]) is not int or meta["revision"] != n:
            raise CaseError("Broken revision chain.")
        request = settings(meta["request"])
        validate_identity(history, meta)
        folder = root / f"v{n:02}"
        if folder.is_symlink() or folder.is_junction():
            raise CaseError("Redirected revision.")
        spec_raw = read_file(folder / "spec.json")
        spec = decode(spec_raw)
        entries = sources(spec)
        names = [f"input-{i:02}.json" for i in range(len(entries))]
        if [s["table"] for s in entries] != names:
            raise CaseError("Use only the bundled input names.")
        files = FILES.union(names)
        directory(folder, files)
        hashes = fields(record["files"], files)
        if copy_to:
            (copy_to / folder.name).mkdir(mode=0o700)
        for name in sorted(files):
            content = read_file(folder / name, MAX_RESULT if name in FILES else MAX_BYTES)
            if digest(content) != hashes[name]:
                raise CaseError(f"Changed file in {folder.name}: {name}")
            if copy_to:
                write(copy_to / folder.name / name, content)
        fit = decode(read_file(folder / "fit.json", MAX_RESULT))
        computed = decode(packed(measure(folder, request)))
        if (
            meta["fit_sha256"] != hashes["fit.json"]
            or meta["target"] != computed["target"]
            or not agrees(fit, computed)
        ):
            raise CaseError("The original measurement did not reproduce.")
        inputs = [read_file(folder / name) for name in names]
        for name, content in products(meta, fit, spec, inputs).items():
            if digest(content) != hashes[name]:
                raise CaseError(f"Derived output differs: {name}. Check software versions.")
        history.append(record)
        previous = fingerprint(record)
    return dict(history=history, sha256=digest(raw), latest=previous)


def build(spec_path: Path, output: Path, request: Document, parent: Path | None = None) -> Document:
    settings(request)
    spec_raw = read_input(spec_path)
    spec = decode(spec_raw)
    inputs = []
    for i, entry in enumerate(sources(spec)):
        inputs.append(read_input(spec_path.parent / entry["table"]))
        entry["table"] = f"input-{i:02}.json"
    if parent and parent.resolve() in output.resolve().parents:
        raise CaseError("Place the new revision outside the parent case.")
    with destination(output) as root:
        history: list[Document] = []
        previous = None
        if parent:
            verified = verify(parent, copy_to=root)
            history, previous = verified["history"], verified["latest"]
        n = len(history) + 1
        if n > MAX_REVISIONS or len(packed(spec)) > MAX_BYTES:
            raise CaseError("Too many revisions or specification too large.")
        folder = root / f"v{n:02}"
        folder.mkdir(mode=0o700)
        payload = {
            "spec.json": packed(spec),
            **{f"input-{i:02}.json": v for i, v in enumerate(inputs)},
        }
        for name, content in payload.items():
            write(folder / name, content)
        fit = measure(folder, request)
        raw = packed(fit)
        meta = dict(
            request=request,
            target=fit["target"],
            revision=n,
            parent=previous,
            software=dict(
                python=platform.python_version(),
                numpy=version("numpy"),
                missing_light=version("missing-light"),
            ),
            original_spec_sha256=digest(spec_raw),
            fit_sha256=digest(raw),
        )
        validate_identity(history, meta)
        extra = {"fit.json": raw, **products(meta, fit, spec, inputs)}
        for name, content in extra.items():
            write(folder / name, content)
        history.append(dict(meta=meta, files={k: digest(v) for k, v in (payload | extra).items()}))
        manifest = packed(dict(format="folio/1", history=history))
        write(root / "manifest.json", manifest)
    return dict(report=f"{folder.name}/report.html", sha256=digest(manifest), revisions=n)
