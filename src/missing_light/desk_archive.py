"""Private, immutable observation snapshots and revision-bound research notes."""

import base64
import binascii
import csv
import io
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .evidence import MAX_BYTES, CaseError, Document, Observation, decode, digest, encode, text
from .ingestion import ingest
from .job_plan import fingerprint
from .storage import check_directory, database

APP = 0x4D4C4453


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def binary(value: object, limit: int = MAX_BYTES) -> bytes:
    if not isinstance(value, str) or len(value) > 4 * ((limit + 2) // 3):
        raise CaseError("Select a file within the workspace limit.")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise CaseError("Unreadable file content.") from exc
    if not raw or len(raw) > limit:
        raise CaseError("Empty or oversized file.")
    return raw


def pack(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


@contextmanager
def journal(folder: Path) -> Iterator[sqlite3.Connection]:
    check_directory(folder)
    with database(folder / "observations.sqlite", create=True) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        app = db.execute("PRAGMA application_id").fetchone()[0]
        if not app and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
            db.execute(f"PRAGMA application_id={APP}")
            db.execute("PRAGMA user_version=1")
            db.execute(
                "CREATE TABLE sources(id TEXT PRIMARY KEY, stamp TEXT, target TEXT, "
                "label TEXT, ready INTEGER, original BLOB, audit TEXT, prepared BLOB)"
            )
            db.execute(
                "CREATE TABLE notes(id INTEGER PRIMARY KEY, parent TEXT, stamp TEXT, "
                "author TEXT, body TEXT, state TEXT)"
            )
            db.execute(
                "CREATE TABLE runs(id TEXT PRIMARY KEY, parent TEXT, stamp TEXT, "
                "kind TEXT, params TEXT, engine TEXT, result TEXT)"
            )
        elif app != APP or db.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise CaseError("Choose a compatible study workspace.")
        yield db


def columns(raw: bytes) -> Document:
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        if not 2 <= len(header) <= 256 or len(set(header)) != len(header):
            raise CaseError("Use 2 to 256 distinct named columns.")
        for label in header:
            text(label, "heading")
        return dict(header=header, preview=[next(reader, []) for _ in range(3)])
    except (UnicodeError, csv.Error) as exc:
        raise CaseError("Use UTF-8 CSV or choose a FITS import.") from exc


def import_data(db: sqlite3.Connection, data: Document) -> Document:
    raw = binary(data["file"], 32 * 1024**2)
    mapping = data.get("mapping")
    if mapping is None and not raw.startswith(b"SIMPLE  "):
        raise CaseError("Select a native TESS product or map the personal file.")
    exclude = {}
    for pair in data.get("exclude", []):
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or type(pair[0]) is not int
            or pair[0] in exclude
        ):
            raise CaseError("Use one exclusion reason per original row.")
        exclude[pair[0]] = text(pair[1], "reason")
    result = ingest(
        raw,
        mapping=mapping,
        flux=data.get("flux", "PDCSAP_FLUX"),
        reorder=data.get("sort") is True,
        exclude=exclude,
        events=data.get("events"),
    )
    report = result.report
    key = fingerprint(report)
    saved = False
    if data.get("save") is True:
        if data.get("preview") != key:
            raise CaseError("The input or settings changed. Preview this revision again.")
        m = report["mapping"]
        cur = db.execute(
            "INSERT OR IGNORE INTO sources VALUES (?,?,?,?,?,?,?,?)",
            (
                key,
                now(),
                m["target"],
                m["observation"],
                int(result.prepared is not None),
                raw,
                encode(report),
                result.prepared,
            ),
        )
        saved = cur.rowcount == 1
        source(db, key)
    return dict(id=key, report=report, saved=saved)


def source(db: sqlite3.Connection, key: str) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute("SELECT * FROM sources WHERE id=?", (key,)).fetchone()
    if row is None:
        raise CaseError("Missing source revision. Locate the original workspace.")
    audit = decode(row["audit"])
    if (
        fingerprint(audit) != key
        or digest(row["original"]) != audit["source_sha256"]
        or (digest(row["prepared"]) if row["prepared"] is not None else None)
        != audit["prepared_sha256"]
    ):
        raise CaseError("Source evidence changed. Restore a verified copy before reuse.")
    return row


def observation(db: sqlite3.Connection, key: str) -> Observation:
    raw = source(db, key)["prepared"]
    if raw is None:
        raise CaseError("This audit has unresolved blockers. No timed analysis is available.")
    return Observation.parse(raw)


def head(db: sqlite3.Connection) -> str | None:
    row = db.execute("SELECT id FROM sources ORDER BY rowid DESC LIMIT 1").fetchone()
    return row[0] if row else None


def register(db: sqlite3.Connection) -> Document:
    sources = db.execute("SELECT id,stamp,target,label,ready FROM sources ORDER BY rowid DESC")
    runs = db.execute("SELECT id,parent,stamp,kind FROM runs ORDER BY rowid DESC")
    notes = db.execute("SELECT * FROM notes ORDER BY id DESC")
    return dict(
        head=head(db),
        sources=list(map(dict, sources)),
        runs=list(map(dict, runs)),
        notes=list(map(dict, notes)),
    )


def note(db: sqlite3.Connection, body: Document, *, attach: bool) -> Document:
    parent = body["parent"]
    source(db, parent)
    author = text(body["author"], "author", 128)
    message = body["body"]
    if not isinstance(message, str):
        raise CaseError("Write a note first.")
    text(message.replace("\n", " "), "note", 8000)
    if attach:
        if body["head"] != head(db) or body["selection"] != parent:
            raise CaseError(
                "Selection or history changed. Reopen the original draft and review its parent."
            )
        previous = db.execute("SELECT * FROM notes WHERE id=?", (body["draft"],)).fetchone()
        if (
            not previous
            or previous["state"] != "draft"
            or (previous["parent"], previous["author"], previous["body"])
            != (parent, author, message)
        ):
            raise CaseError("Save this exact draft before attaching.")
        state = "attached"
        db.execute("UPDATE notes SET state='used' WHERE id=?", (previous["id"],))
    else:
        state = "draft"
    cur = db.execute(
        "INSERT INTO notes(parent,stamp,author,body,state) VALUES (?,?,?,?,?)",
        (parent, now(), author, message, state),
    )
    return dict(id=cur.lastrowid, state=state, parent=parent, head=head(db))
