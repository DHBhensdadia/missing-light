"""Measurement delivery, independent receipt and quarantined teaching rounds."""

import io
import re
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from . import demo_review, folio_case, folio_practice, folio_tables, linked, review_store
from .desk_archive import binary
from .desk_review import LIMIT, attachments, bundle, download, put, read, upload
from .evidence import CaseError, Document, decode, encode, text
from .storage import database, write_private


def _example(key: str) -> Document:
    return dict(
        signal="demo.1" if key == "train" else "demo.2",
        kind="simulation",
        origin="fixed",
        state="auto",
        clock=["2457001", "2.004", "2.633" if key == "train" else "3"],
        host=None,
        author="Observer",
        reason="Simulated exposure comparison",
    )


def _build(folder: Path, example: bool, data: Document) -> None:
    src = folder / "input"
    if example:
        demo_review.visits(src)
        spec = src / "train.json"
        request = _example("train")
    else:
        src.mkdir()
        spec = upload(src, "study.json", data["manifest"])
        names = {r["table"] for r in folio_case.sources(read(spec))}
        attachments(src, data["files"], names)
        request = data["request"]
    info = folio_case.build(spec, folder / "case", request)
    put(folder / "receipt.json", info)


def _delivery(folder: Path, example: bool, data: Document) -> Document:
    if data["op"] == "start":
        _build(folder, example, data)
    root = folder / "case"
    info = read(folder / "receipt.json")
    receipt = folio_case.verify(root, info["sha256"])
    history = receipt["history"]
    last = history[-1]
    revision = f"v{len(history):02}"
    files = list(last["files"])
    if data["op"] == "send":
        if data["expect"] != receipt["sha256"]:
            raise CaseError("Reopen the current preview before downloading.")
        kind = data["kind"]
        if kind == "case":
            names = ["manifest.json", *(revision + "/" + name for name in sorted(files))]
            if sum((root / name).stat().st_size for name in names) > LIMIT:
                raise CaseError("Use the terminal for a larger case.")
            return bundle("measurement.zip", root, names)
        if kind not in ("report.html", "events.xml", "exposures.xml"):
            raise CaseError("Choose a case, report or table.")
        return download(kind, (root / revision / kind).read_bytes())
    if data["op"] not in ("load", "start"):
        raise CaseError("Choose a delivery action.")
    return dict(
        sha256=receipt["sha256"],
        meta=last["meta"],
        files=[
            dict(
                name=name, bytes=(root / revision / name).stat().st_size, sha256=last["files"][name]
            )
            for name in sorted(files)
        ],
        fit=read(root / revision / "fit.json"),
    )


def verify_copy(folder: Path, raw: bytes, expected: str) -> Document:
    # No general archive extraction. Only known files in flat revision folders.
    total = 0
    pattern = (
        r"manifest\.json|v[0-9]{2}/(?:spec\.json|fit\.json|input-[0-9]{2}\.json"
        r"|report\.html|events\.xml|exposures\.xml)"
    )
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            seen = set()
            if len(archive.infolist()) > 512:
                raise CaseError("Too many case entries.")
            for entry in archive.infolist():
                name = entry.orig_filename
                total += entry.file_size
                if (
                    not re.fullmatch(pattern, name)
                    or name in seen
                    or total > LIMIT
                    or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or entry.flag_bits & 1
                ):
                    raise CaseError("Unexpected or oversized measurement archive.")
                seen.add(name)
                path = folder / name
                path.parent.mkdir(exist_ok=True)
                with archive.open(entry) as member:
                    content = member.read(entry.file_size + 1)
                if len(content) != entry.file_size:
                    raise CaseError("Truncated measurement file.")
                write_private(path, content)
    except (BadZipFile, EOFError, zlib.error, NotImplementedError) as exc:
        raise CaseError("Unreadable measurement archive.") from exc
    receipt = folio_case.verify(folder, expected)
    return dict(
        verified=True,
        sha256=receipt["sha256"],
        revisions=len(receipt["history"]),
        latest=receipt["latest"],
    )


def receive(data: Document) -> Document:
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        if data["op"] == "recipient":
            return verify_copy(
                root,
                binary(data["file"], LIMIT),
                text(data["expect"], "expected manifest digest", 64),
            )
        if data["op"] == "refit":
            analysis = review_store.refit(
                decode(binary(data["file"])),
                data["author"],
                data["method"],
                data["mask"],
                data["reason"],
                data["bin"],
                data["access"],
            )
            return download("analysis.json", encode(analysis).encode())
        path = upload(root, "survey.json", data["file"])
        return download("survey.xml", folio_tables.survey(path))


def _teach(folder: Path) -> None:
    visits = folder / "visits"
    src = folder / "input"
    demo_review.visits(visits)
    demo_review.lesson(visits, src)
    paths = []
    for key in ("train", "triangle"):
        case = folder / key
        folio_case.build(src / (key + ".json"), case, _example(key))
        paths.append(case)
    folio_practice.teach(src / "reference.json", src / "tables", paths, folder / "course")


def _practice(folder: Path, example: bool, data: Document) -> Document:
    action = data["op"]
    if not example:
        raise CaseError("Practice uses separate simulated cases only.")
    if action == "start":
        _teach(folder)
    elif action not in ("load", "answer", "round"):
        raise CaseError("Choose a practice round.")
    course = folder / "course"
    if action == "answer":
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            put(path / "answer.json", data["answer"])
            folio_practice.advance(course, path / "answer.json", path / "next.html")
    with database(course / "instructor.db", readonly=True) as db:
        rows = {k: decode(v) for k, v in db.execute("SELECT step,body FROM records")}
    lesson = rows[-1]
    step = len(rows) - 1
    result: Document = dict(step=step, profiles=linked._profiles())
    if step < 2:
        result["packet"] = folio_practice.packet(lesson, step)
    else:
        result["feedback"] = [folio_practice.grade(lesson, i, rows[i]) for i in (0, 1)]
        result["rounds"] = [folio_practice.packet(lesson, i) for i in (0, 1)]
    return result


def run(folder: Path, meta: Document, data: Document) -> Document:
    if meta["page"] == "practice":
        return _practice(folder, meta["example"], data)
    return _delivery(folder, meta["example"], data)
