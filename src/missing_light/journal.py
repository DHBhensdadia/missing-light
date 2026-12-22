"""One local question, an ordered journal and content-addressed input snapshots."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .evidence import CaseError, Document, Observation, decode, digest, encode, integer, text

APPLICATION = 0x4D4C4954
SCHEMA = 1


@dataclass(frozen=True)
class Entry:
    id: int
    kind: str
    utc: str
    by: str
    data: Document


def _chain(previous: str, body: str) -> str:
    return digest((previous + body).encode())


class Journal:
    """A consistent view for the lifetime of one transaction."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db
        self.entries: list[Entry] = []
        self.head = ""
        for key, body, checksum in db.execute("SELECT id, body, checksum FROM history ORDER BY id"):
            if not isinstance(body, str) or _chain(self.head, body) != checksum:
                raise CaseError("History checksum mismatch.")
            entry = Entry(**decode(body))
            if entry.id != key or key != len(self.entries) + 1:
                raise CaseError("Broken entry sequence.")
            self.entries.append(entry)
            self.head = checksum
        if db.execute("SELECT head FROM state").fetchall() != [(self.head,)]:
            raise CaseError("History is incomplete.")

    def get(self, key: int, kind: str | None = None) -> Entry:
        integer(key, "entry", 1)
        if key > len(self.entries):
            raise CaseError(f"Unknown entry #{key}.")
        entry = self.entries[key - 1]
        if kind and kind != entry.kind:
            raise CaseError(f"Expected a {kind} at #{key}.")
        return entry

    def append(self, kind: str, by: str, data: Document) -> Entry:
        entry = Entry(
            len(self.entries) + 1, kind, datetime.now(UTC).isoformat(), text(by, "author"), data
        )
        body = encode(asdict(entry))
        checksum = _chain(self.head, body)
        self.db.execute("INSERT INTO history VALUES(?, ?, ?)", (entry.id, body, checksum))
        self.db.execute("UPDATE state SET head=?", (checksum,))
        self.head = checksum
        self.entries.append(entry)
        return entry

    def store(self, raw: bytes) -> Observation:
        obs = Observation.parse(raw)
        saved = self.db.execute("INSERT OR IGNORE INTO inputs VALUES(?, ?)", (obs.fingerprint, raw))
        return obs if saved.rowcount else self.load(obs.fingerprint)

    def load(self, fingerprint: str) -> Observation:
        row = self.db.execute(
            "SELECT content FROM inputs WHERE fingerprint=?", (fingerprint,)
        ).fetchone()
        if row is None or not isinstance(row[0], bytes) or digest(row[0]) != fingerprint:
            raise CaseError("Missing or damaged input snapshot.")
        return Observation.parse(row[0])


def _initialize(db: sqlite3.Connection) -> None:
    db.execute(f"PRAGMA application_id={APPLICATION}")
    db.execute(f"PRAGMA user_version={SCHEMA}")
    db.execute(
        "CREATE TABLE history(id INTEGER PRIMARY KEY, body TEXT NOT NULL, checksum TEXT NOT NULL)"
    )
    db.execute("CREATE TABLE inputs(fingerprint TEXT PRIMARY KEY, content BLOB NOT NULL)")
    db.execute("CREATE TABLE state(head TEXT NOT NULL)")
    db.execute("INSERT INTO state VALUES('')")


@contextmanager
def transaction(path: Path, *, write: bool = False, create: bool = False) -> Iterator[Journal]:
    mode = "rw" if write or create else "ro"
    uri = f"{path.resolve().as_uri()}?mode={mode}"
    try:
        # Closing an uncommitted connection rolls back the whole operation.
        with closing(sqlite3.connect(uri, uri=True, autocommit=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE" if mode == "rw" else "BEGIN")
            if create:
                _initialize(db)
            if db.execute("PRAGMA application_id").fetchone() != (APPLICATION,):
                raise CaseError("This file is not a Missing Light investigation.")
            if db.execute("PRAGMA user_version").fetchone() != (SCHEMA,):
                raise CaseError("Unsupported case schema. Open with a compatible version.")
            tx = Journal(db)
            if not create:
                tx.get(1, "case")
            yield tx
            db.execute("COMMIT")
    except sqlite3.Error as error:
        raise CaseError(f"Cannot access case. {error}") from error


def initialize(path: Path, question: str, by: str) -> Entry:
    data = {"case_id": str(uuid4()), "question": text(question, "question", 2048)}
    text(by, "author")
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError as error:
        raise CaseError("Choose a new path. This file already exists.") from error
    with transaction(path, create=True) as tx:
        return tx.append("case", by, data)
