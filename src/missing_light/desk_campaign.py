"""Frozen paired allocations, private coordinator replies and release history."""

from pathlib import Path
from tempfile import TemporaryDirectory

from . import (
    demo_review,
    review_plan,
    review_report,
    review_store,
    survey_budget,
    survey_changes,
    survey_signals,
    survey_watch,
)
from .desk_archive import binary
from .desk_review import attachments, download, put, read, upload
from .evidence import CaseError, Document, decode, encode, integer, number, text
from .inspection import render_view
from .job_plan import fingerprint
from .storage import database


def _assess(path: Path, data: Document, budget: int) -> Document:
    source = survey_signals.release(path)
    return survey_budget.evaluate(
        source,
        gate=number(data.get("gate", 7), "gate"),
        audit=integer(data.get("audit", 80), "audit", 0, 2500),
        budget=budget,
        seed=2901,
        benchmark=True,
    )


def _allocate(folder: Path, example: bool, data: Document) -> None:
    src = folder / "field"
    path = src / "current.json"
    plan = folder / "plan.json"
    if example:
        demo_review.release(src)
        demo_review.plan(path, plan)
        settings = read(plan)
        for key in ("limit", "random", "minutes"):
            if key in data:
                settings[key] = data[key]
        plan = folder / "selected.json"
        put(plan, settings)
    else:
        src.mkdir()
        upload(src, "current.json", data["release"])
        upload(folder, "plan.json", data["plan"])
    campaign = review_plan.prepare(path, plan)
    # The assignment is independent of the optional compute comparison.
    review_store.initialize(folder / "campaign.db", campaign)
    comparison = _assess(path, data, campaign["plan"]["limit"])
    result = {k: comparison[k] for k in ("workload", "uniform", "screening", "novelty")}
    put(folder / "capacity.json", result)
    with database(folder / "campaign.db") as db, db:
        db.execute("CREATE TABLE desk_notes(id TEXT PRIMARY KEY, body TEXT, revision INTEGER)")
        db.execute("CREATE TABLE desk_pending(source TEXT PRIMARY KEY, changes TEXT)")
        db.execute("CREATE TABLE desk_freeze(checksum TEXT PRIMARY KEY)")


def _coordinator(ledger: review_store.Ledger, data: Document, example: bool) -> Document | None:
    action = data["op"]
    if action == "packet":
        index = integer(data["slot"], "packet", 0, 1)
        name = ledger.plan["reviewers"][index]
        payload = review_plan.packet(ledger.data, name)
        return download(f"packet-{index + 1}.html", render_view(payload, "review").encode())
    if action == "response":
        return dict(received=ledger.accept(decode(binary(data["file"]))))
    if action == "sample":
        if not example:
            raise CaseError("Simulation responses require a demonstration.")
        index = integer(data["slot"], "return", 0, 1)
        reviewer = ledger.plan["reviewers"][index]
        tickets = ledger.data["packets"][reviewer]["tickets"]
        ticket = next(k for k, rid in tickets.items() if rid == data["case"])
        form = review_plan.packet(ledger.data, reviewer)
        profile = ledger.records[data["case"]]["flux"]
        anchor = min(
            (i for i, x in enumerate(profile["loss_ppm"]) if x is not None),
            key=lambda i: abs(i - 15),
        )
        answer = dict(
            ticket=ticket,
            verdict=["candidate", "uncertain"][index],
            bin=anchor,
            confidence="medium",
            reason=["Central loss", "Request a second aperture"][index],
            access="team",
        )
        reply = dict(
            mode="return",
            reviewer=reviewer,
            batch=form["batch"],
            check=form["check"],
            answers=[answer],
        )
        return dict(received=ledger.accept(reply))
    if action == "resolve":
        return dict(resolved=ledger.resolve(data["case"], data["author"], data["decision"]))
    if action == "preview":
        return dict(preview=ledger.preview(data["case"], data["audience"]))
    if action == "issue":
        checksum = text(data["expect"], "preview checksum", 64)
        copy = ledger.share(data["case"], data["audience"], expect=checksum)
        return download("case.json", encode(copy).encode())
    if action == "check-copy":
        return dict(checked=ledger.verify_copy(decode(binary(data["file"]))))
    if action == "attach":
        reply = decode(binary(data["file"]))
        if review_store.exchange(reply["parent"])["case"] != fingerprint(
            [ledger.check, data["case"]]
        ):
            raise CaseError("This refit belongs to another case. Check the selected profile.")
        return dict(attached=ledger.merge(reply))
    raise CaseError("Choose a coordinator action.")


def _queue(folder: Path, example: bool, data: Document) -> Document:
    op = data["op"]
    if op == "start":
        _allocate(folder, example, data)
    with review_store.open_ledger(folder / "campaign.db") as ledger:
        db = ledger.db
        order = ledger.data["allocation"]["order"]
        frozen = db.execute("SELECT checksum FROM desk_freeze").fetchone()
        if frozen and frozen[0] != ledger.check:
            raise CaseError("Campaign changed after allocation.")
        if op == "freeze":
            if data["expect"] != ledger.check:
                raise CaseError("The allocation differs from the preview.")
            db.execute("INSERT OR IGNORE INTO desk_freeze VALUES(?)", (ledger.check,))
            frozen = (ledger.check,)
        extra: Document = {}
        if op not in ("start", "load", "freeze"):
            if not frozen:
                raise CaseError("Freeze the reviewed allocation first.")
            if "case" in data and data["case"] not in order:
                raise CaseError("Select a case in this queue.")
            if op == "draft":
                key = data["case"]
                row = db.execute("SELECT revision FROM desk_notes WHERE id=?", (key,)).fetchone()
                revision = row[0] if row else 0
                if integer(data["revision"], "revision", 0) != revision:
                    raise CaseError("A newer draft exists. Reopen the campaign first.")
                db.execute(
                    "INSERT OR REPLACE INTO desk_notes VALUES (?,?,?)",
                    (key, text(data["note"], "private note", 2000), revision + 1),
                )
            elif op == "pending":
                with TemporaryDirectory() as tmp:
                    path = (
                        folder / "field/mixture.json"
                        if example
                        else upload(Path(tmp), "next.json", data["file"])
                    )
                    incoming = survey_signals.release(path)
                    original = survey_signals.release(folder / "field/current.json")
                    # Preserve the original review sample even for a revised release.
                    old = {r["id"]: r for r in original["records"]}
                    ids = [r["id"] for r in incoming["records"] if old.get(r["id"]) != r]
                    if not ids and original["sha256"] == incoming["sha256"]:
                        raise CaseError("This release already supplies the queue.")
                    db.execute(
                        "INSERT OR IGNORE INTO desk_pending VALUES(?,?)",
                        (
                            incoming["sha256"],
                            encode(
                                dict(
                                    name=incoming["name"],
                                    ids=ids,
                                    removed=sorted(
                                        old.keys() - {r["id"] for r in incoming["records"]}
                                    ),
                                    source=incoming["sha256"],
                                )
                            ),
                        ),
                    )
            else:
                extra = _coordinator(ledger, data, example) or {}
                if "file" in extra or "preview" in extra or "checked" in extra:
                    return extra
        report = review_report.report(ledger)
        # Slot labels are sufficient for distribution. Identity and annotations
        # enter the comparison only when both answers have arrived.
        report["plan"].pop("reviewers")
        report["plan"].pop("adjudicator")
        notes = {k: dict(note=n, revision=v) for k, n, v in db.execute("SELECT * FROM desk_notes")}
        pending = [decode(v) for (v,) in db.execute("SELECT changes FROM desk_pending")]
        reasons = {}
        for rid in order:
            r = ledger.records[rid]
            s = r["signals"]
            reasons[rid] = dict(
                profile={k: r["flux"][k] for k in review_plan.PROFILE},
                ambiguity=s["ambiguity"],
                scarcity=s["scarcity"],
                urgency=s["urgency"],
                conflict=s["conflict"],
            )
        return dict(
            report=report,
            notes=notes,
            pending=pending,
            frozen=bool(frozen),
            reasons=reasons,
            capacity=read(folder / "capacity.json"),
            **extra,
        )


def _arrivals(folder: Path, example: bool, data: Document) -> Document:
    path = folder / "watch.db"
    op = data["op"]
    if op == "load":
        with database(path, readonly=True) as db:
            identity, through = db.execute("SELECT identity,high FROM watch_stream").fetchone()
            rows = dict(db.execute("SELECT seq,payload FROM watch_batches ORDER BY seq"))
            gaps = sorted(set(range(1, through + 1)) - rows.keys())
            return dict(
                stream=decode(identity)["stream"],
                through=through,
                cursor=gaps[0] - 1 if gaps else through,
                gaps=gaps,
                restored=True,
                **survey_watch.history([decode(x) for x in rows.values()]),
            )
    if op not in ("start", "ingest"):
        raise CaseError("Choose an arrival feed.")
    if example:
        if op == "start":
            demo_review.release(folder / "sample")
        return survey_watch.watch(
            folder / "sample" / ("gap.json" if op == "start" else "backfill.json"), path
        )
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        feed = upload(root, "feed.json", data["file"])
        names = {i["inventory"] for i in read(feed)["notices"] if "inventory" in i}
        if names or data.get("files"):
            attachments(root, data["files"], names)
        return survey_watch.watch(feed, path)


def _monitor(folder: Path, meta: Document, data: Document) -> Document:
    example = meta["example"]
    if data["op"] == "start":
        meta["watch"] = data.get("watch") is True
    if meta["watch"]:
        return dict(watch=_arrivals(folder, example, data))
    if data["op"] == "start":
        if example:
            demo_review.release(folder)
        else:
            for key in ("previous", "current"):
                upload(folder, key + ".json", data[key])
        path = folder / ("mixture.json" if example and data.get("mixture") else "current.json")
        previous = folder / "previous.json"
        current = _assess(path, data, 80)
        before = _assess(previous, data, 80)
        current["comparison"] = survey_changes.compare(before["release"], current["release"])
        put(folder / "assessment.json", current)
    elif data["op"] != "load":
        raise CaseError("Select a release comparison.")
    return dict(assessment=read(folder / "assessment.json"))


def run(folder: Path, meta: Document, data: Document) -> Document:
    if meta["page"] == "queue":
        return _queue(folder, meta["example"], data)
    return _monitor(folder, meta, data)
