"""A private coordinator ledger. Exchange files carry only the allowed subset."""

import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .evidence import CaseError, Document, decode, encode, fields, integer, text
from .job_plan import fingerprint
from .pixel_inputs import bounded
from .reference import identifier, rows
from .review_plan import AUDIENCES, PROFILE, packet, scope
from .storage import database, write_private
from .survey_signals import METHODS, fit, screen

LABELS = ("candidate", "reject", "uncertain")
ANSWERS = {"ticket", "verdict", "bin", "reason", "confidence", "access"}
ROLE = "adjudication"


def initialize(path: Path, data: Document) -> None:
    write_private(path, b"")
    with database(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE campaign (body TEXT NOT NULL, checksum TEXT NOT NULL)")
        db.execute("""CREATE TABLE entries(
        seq INTEGER PRIMARY KEY, signal TEXT, kind TEXT, author TEXT, body TEXT, recorded TEXT,
        UNIQUE(signal,kind,author))""")
        db.execute(
            "CREATE TABLE issued(checksum TEXT PRIMARY KEY,"
            " signal TEXT, audience TEXT, through INTEGER)"
        )
        db.execute("INSERT INTO campaign VALUES (?,?)", (encode(data), fingerprint(data)))


class Ledger:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        frozen = db.execute("SELECT body,checksum FROM campaign").fetchall()
        if len(frozen) != 1:
            raise CaseError("Invalid campaign.")
        raw, self.check = frozen[0]
        self.data: Document = decode(raw)
        if fingerprint(self.data) != self.check or self.data.get("version") != "review/1":
            raise CaseError("Campaign changed. Recover the original study.")
        self.plan = self.data["plan"]
        self.records: dict[str, Document] = {r["id"]: r for r in self.data["study"]["records"]}
        self.events: dict[str, list[Document]] = {}
        for seq, rid, kind, author, body, at in db.execute("SELECT * FROM entries ORDER BY seq"):
            self.events.setdefault(rid, []).append(
                dict(seq=seq, kind=kind, author=author, body=decode(body), recorded=at)
            )

    def add(self, rid: str, kind: str, author: str, body: Document) -> int:
        log = self.events.setdefault(rid, [])
        for item in log:
            if item["kind"] == kind and item["author"].lower() == author.lower():
                if item["author"] != author or item["body"] != body:
                    raise CaseError("A recorded contribution cannot be overwritten.")
                return 0
        now = datetime.now(UTC).isoformat()
        seq = self.db.execute(
            "INSERT INTO entries(signal,kind,author,body,recorded) VALUES(?,?,?,?,?)",
            (rid, kind, author, encode(body), now),
        ).lastrowid
        log.append(dict(seq=seq, kind=kind, author=author, body=body, recorded=now))
        return 1

    def pair(self, rid: str) -> list[Document]:
        answers = {a["author"]: a for a in self.events.get(rid, []) if a["kind"] == "answer"}
        return [answers[k] for k in self.plan["reviewers"] if k in answers]

    def locked(self, rid: str) -> Document:
        if len(self.pair(rid)) != 2:
            raise CaseError("Both independent answers must be recorded first.")
        return self.records[rid]

    def accept(self, value: object) -> Document:
        result = fields(value, {"mode", "reviewer", "batch", "check", "answers"})
        author = identifier(result["reviewer"])
        source = packet(self.data, author)
        if result["mode"] != "return" or any(result[k] != source[k] for k in ("batch", "check")):
            raise CaseError("Expected a final return for this assignment.")
        tickets = self.data["packets"][author]["tickets"]
        entries = rows(result["answers"], "final answers")
        if not 1 <= len(entries) <= len(tickets):
            raise CaseError("Supply a nonempty subset of the assigned cases.")
        new = 0
        seen = set()
        for entry in entries:
            a = fields(entry, ANSWERS)
            ticket = identifier(a["ticket"])
            if ticket in seen or ticket not in tickets:
                raise CaseError("Unknown or repeated ticket.")
            seen.add(ticket)
            rid = tickets[ticket]
            body = validate(self.records[rid], {k: v for k, v in a.items() if k != "ticket"})
            new += self.add(rid, "answer", author, body)
        return dict(added=new, duplicates=len(entries) - new)

    def resolve(self, rid: str, author: str, decision: Document) -> Document:
        row = self.locked(rid)
        if author != self.plan["adjudicator"]:
            raise CaseError("Use the designated independent adjudicator.")
        body = validate(row, decision)
        return dict(added=self.add(rid, ROLE, author, body))

    def preview(self, rid: str, audience: str) -> Document:
        """Compute the exchange without recording an issued parent."""
        row = self.locked(rid)
        if scope(audience) == "private":
            raise CaseError("Choose team or public for a local exchange copy.")
        permissions = AUDIENCES.index(audience)
        if AUDIENCES.index(row["request"]["access"]) < permissions:
            raise CaseError("The original evidence disallows that audience.")
        profile = {k: row["flux"][k] for k in PROFILE}
        contributions = []
        for event in self.events[rid]:
            body = event["body"]
            if AUDIENCES.index(scope(body["access"])) < permissions:
                continue
            # Preserve attribution without exposing gaps in the private ledger.
            keys: tuple[str, ...]
            if event["kind"] == "reanalysis":
                keys = ("method", "mask", "reason", "bin", "access", "fit", "parent")
            else:
                keys = ("verdict", "confidence", "reason", "bin", "access")
            contributions.append(
                dict(
                    kind=event["kind"],
                    author=event["author"],
                    recorded=event["recorded"],
                    body={key: body[key] for key in keys},
                )
            )
        snapshot = dict(
            version="review-case/1",
            audience=audience,
            case=fingerprint([self.check, rid]),
            profile=profile,
            annotations=contributions,
            publication="local export only",
        )
        return dict(snapshot=snapshot, checksum=fingerprint(snapshot))

    def share(self, rid: str, audience: str, *, expect: str | None = None) -> Document:
        case = self.preview(rid, audience)
        checksum = case["checksum"]
        if expect is not None and expect != checksum:
            raise CaseError(
                "Snapshot differs from the preview. Check the audience and preview again."
            )
        self.db.execute(
            "INSERT OR IGNORE INTO issued VALUES(?,?,?,?)",
            (checksum, rid, audience, self.events[rid][-1]["seq"]),
        )
        return case

    def verify_copy(self, value: object) -> Document:
        """Check the receipt of this exact snapshot, including historical exports."""
        snapshot = exchange(value)
        checksum = fingerprint(snapshot)
        row = self.db.execute(
            "SELECT signal,audience FROM issued WHERE checksum=?", (checksum,)
        ).fetchone()
        if (
            not row
            or row[1] != snapshot["audience"]
            or fingerprint([self.check, row[0]]) != snapshot["case"]
        ):
            raise CaseError("No matching issuance. Keep the file private and export again.")
        return dict(issued=True, audience=row[1], checksum=checksum)

    def merge(self, value: object) -> Document:
        reply = fields(
            value, {"parent", "author", "method", "mask", "reason", "bin", "access", "fit"}
        )
        parent = exchange(reply["parent"])
        matches = [
            rid
            for rid in self.data["allocation"]["order"]
            if fingerprint([self.check, rid]) == parent["case"]
        ]
        if not matches:
            raise CaseError("This analysis belongs to a different case or campaign.")
        rid = matches[0]
        self.locked(rid)
        issued = self.db.execute(
            "SELECT through FROM issued WHERE checksum=? AND signal=? AND audience=?",
            (reply["parent"]["checksum"], rid, parent["audience"]),
        ).fetchone()
        if not issued:
            raise CaseError("Unknown snapshot. Use an issued copy of this case.")
        author = identifier(reply["author"])
        if author.lower() in {
            k.lower() for k in [*self.plan["reviewers"], self.plan["adjudicator"]]
        }:
            raise CaseError("Independent reanalysis requires a new contributor.")
        rebuilt = refit(
            reply["parent"],
            author,
            reply["method"],
            reply["mask"],
            reply["reason"],
            reply["bin"],
            reply["access"],
        )
        # Permit roundoff between numerical libraries. Keep only the local fit.
        local = rebuilt["fit"]
        submitted = fields(reply["fit"], set(local))
        if any(
            not (
                type(submitted[k]) is type(v)
                and (
                    math.isclose(submitted[k], v, rel_tol=1e-10, abs_tol=1e-9)
                    if type(v) is float
                    else submitted[k] == v
                )
            )
            for k, v in local.items()
        ):
            raise CaseError("Analysis does not reproduce on the supplied measurements.")
        body = {k: v for k, v in rebuilt.items() if k not in ("author", "parent")}
        body["parent"] = reply["parent"]["checksum"]
        body["through"] = issued[0]
        return dict(added=self.add(rid, "reanalysis", author, body))


@contextmanager
def open_ledger(path: Path, *, readonly: bool = False) -> Iterator[Ledger]:
    if not path.is_file() or path.is_symlink():
        raise CaseError("Select the private review database.")
    with database(path, readonly=readonly) as db, db:
        db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
        yield Ledger(db)


def anchor(f: Document, index: object) -> int:
    i = integer(index, "evidence bin", 0, 30)
    if f["loss_ppm"][i] is None:
        raise CaseError("Choose a measured bin for the annotation.")
    return i


def validate(row: Document, body: Document) -> Document:
    fields(body, ANSWERS - {"ticket"})
    if body["verdict"] not in LABELS or body["confidence"] not in ("low", "medium", "high"):
        raise CaseError("Specify a verdict and confidence.")
    text(body["reason"], "evidence note", 600)
    anchor(row["flux"], body["bin"])
    scope(body["access"])
    return body


def exchange(value: object) -> Document:
    wrapper = fields(value, {"snapshot", "checksum"})
    p = fields(
        wrapper["snapshot"],
        {"version", "case", "profile", "annotations", "audience", "publication"},
    )
    if p["version"] != "review-case/1" or fingerprint(p) != wrapper["checksum"]:
        raise CaseError("Changed or unknown case snapshot.")
    if scope(p["audience"]) == "private":
        raise CaseError("Invalid audience.")
    rows(p["annotations"], "annotations")
    return p


def refit(
    parent: Document, author: str, method: str, mask: object, reason: str, index: int, access: str
) -> Document:
    snapshot = exchange(parent)
    if not isinstance(method, str) or method not in METHODS:
        raise CaseError("Unknown disk template search.")
    if AUDIENCES.index(scope(access)) > AUDIENCES.index(snapshot["audience"]):
        raise CaseError("A derived analysis cannot widen its input permission.")
    f = fields(snapshot["profile"], set(PROFILE)).copy()
    loss = rows(f["loss_ppm"], "measured losses")
    if len(loss) != 31:
        raise CaseError("Expected 31 profile bins.")
    f["loss_ppm"] = [None if v is None else bounded(v, "loss", -1e6, 1e6) for v in loss]
    bounded(f["cadence"], "cadence", 1, 86400)
    bounded(f["noise_ppm"], "noise", 0.001, 1e6)
    bounded(f["hours"], "duration", 0.005, 240)
    bounded(f["period_days"], "period", 0.005, 1e5)
    excluded = sorted(anchor(f, k) for k in rows(mask, "masked bins"))
    if len(excluded) != len(set(excluded)):
        raise CaseError("Duplicate masked bin.")
    for i in excluded:
        f["loss_ppm"][i] = None
    anchor(f, index)
    if screen(f) is None:
        raise CaseError("Insufficient unmasked profile for an independent fit.")
    return dict(
        parent=parent,
        author=identifier(author),
        method=method,
        mask=excluded,
        reason=text(reason, "analysis note", 600),
        bin=index,
        access=access,
        fit=fit(f, method),
    )
