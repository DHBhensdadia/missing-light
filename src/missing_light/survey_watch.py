"""Reconcile local, numbered survey notices and later backfills in one transaction."""

import sqlite3
from contextlib import closing
from pathlib import Path

from .evidence import CaseError, Document, decode, encode, fields, integer, read_input, text
from .reference import identifier, rows, star

LIMIT = 10000


def sequence(value: object) -> int:
    return integer(value, "batch sequence", 1, LIMIT)


def identities(value: object) -> list[str]:
    ids = [star(t) for t in rows(value, "targets")]
    if len(set(ids)) != len(ids):
        raise CaseError("Duplicate target or TIC alias in a notice.")
    return sorted(ids)


def values(source: object) -> dict[str, str]:
    if not isinstance(source, dict):
        raise CaseError("Supply a mapping keyed by canonical targets.")
    result = {star(k): text(v, "release or disposition", 96) for k, v in source.items()}
    if len(result) != len(source):
        raise CaseError("Ambiguous aliases in a notice.")
    return result


def notice(item: object, folder: Path, targets: set[str]) -> Document:
    if isinstance(item, dict) and "inventory" in item:
        r = fields(item, {"seq", "inventory"})
        filename = identifier(r["inventory"])
        path = folder / filename
        if ":" in filename or path.is_symlink():
            raise CaseError("Supply a local inventory filename.")
        data = decode(read_input(path))
        if not isinstance(data, dict) or not isinstance(data.get("archive"), dict):
            raise CaseError("Expected a survey inventory.")

        def tics(items: object) -> set[str]:
            return {f"TIC:{integer(x, 'TIC', 1)}" for x in rows(items, "TIC IDs")} & targets

        archive = data["archive"]
        available = tics(archive.get("selected_ids"))
        processing = identifier(archive.get("processing"))
        sector = integer(data.get("sector"), "sector", 1)
        cadence = integer(data.get("cadence_s"), "cadence", 1)
        item = dict(
            seq=r["seq"],
            sector=str(sector),
            product=f"SPOC-{cadence}",
            expected=sorted(tics(data.get("expected_ids"))),
            available=dict.fromkeys(available, processing),
            dispositions={},
        )
    r = fields(item, {"seq", "sector", "product", "expected", "available", "dispositions"})
    sequence(r["seq"])
    text(r["sector"], "sector", 64)
    text(r["product"], "product", 64)
    r["expected"] = identities(r["expected"])
    for key in ("available", "dispositions"):
        r[key] = values(r[key])
    if (set(r["expected"]) | set(r["available"]) | set(r["dispositions"])) - targets:
        raise CaseError("Notice includes an unwatched target.")
    return r


def history(log: list[Document]) -> Document:
    editions: dict[tuple[str, str, str], str] = {}
    sectors: set[tuple[str, str]] = set()
    labels: dict[str, str] = {}
    coverage: dict[tuple[str, str], Document] = {}
    events = []
    repeats = 0
    for entry in log:
        sector, product = entry["sector"], entry["product"]
        at = dict(seq=entry["seq"], sector=sector, product=product)
        missing = sorted(set(entry["expected"]) - entry["available"].keys())
        coverage[sector, product] = dict(**at, missing=missing)
        for target, version in sorted(entry["available"].items()):
            key = (target, sector, product)
            previous = editions.get(key)
            if previous == version:
                repeats += 1
                continue
            kind = "new sector" if (target, sector) not in sectors else "additional product"
            sectors.add((target, sector))
            editions[key] = version
            events.append(
                dict(
                    **at,
                    target=target,
                    old=previous,
                    new=version,
                    kind=kind if previous is None else "reprocessed",
                )
            )
        for target, value in sorted(entry["dispositions"].items()):
            old = labels.get(target)
            if old == value:
                repeats += 1
                continue
            labels[target] = value
            events.append(
                dict(
                    **at,
                    target=target,
                    old=old,
                    new=value,
                    kind="first disposition" if old is None else "revised disposition",
                )
            )
    return dict(events=events, coverage=list(coverage.values()), repeats=repeats)


def watch(feed: Path, state: Path) -> Document:
    d = fields(decode(read_input(feed)), {"stream", "targets", "through", "notices"})
    stream = identifier(d["stream"])
    targets = identities(d["targets"])
    if not 1 <= len(targets) <= 1000:
        raise CaseError("Watch one to 1000 targets.")
    through = sequence(d["through"])
    items = [notice(item, feed.parent, set(targets)) for item in rows(d["notices"], "notices")]
    if len(items) > LIMIT or any(item["seq"] > through for item in items):
        raise CaseError("Notice exceeds the declared sequence range.")
    if state.is_symlink() or state.resolve() == feed.resolve():
        raise CaseError("Choose a separate local watch database.")
    identity = encode(dict(version=1, stream=stream, targets=targets))
    with closing(sqlite3.connect(state)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables:
            db.execute("CREATE TABLE watch_stream(identity TEXT, high INTEGER)")
            db.execute("CREATE TABLE watch_batches(seq INTEGER PRIMARY KEY, payload TEXT)")
            db.execute("INSERT INTO watch_stream VALUES (?,0)", (identity,))
        elif tables != {"watch_stream", "watch_batches"}:
            raise CaseError("Choose a dedicated survey watch file.")
        saved = db.execute("SELECT identity,high FROM watch_stream").fetchall()
        if len(saved) != 1 or saved[0][0] != identity:
            raise CaseError("Stream or watched targets differ from the saved state.")
        high = max(through, saved[0][1])
        existing = dict(db.execute("SELECT seq,payload FROM watch_batches"))
        before = history([decode(existing[i]) for i in sorted(existing)])
        inserted = []
        for item in items:
            seq = item["seq"]
            body = encode(item)
            if seq in existing:
                if existing[seq] != body:
                    raise CaseError("A batch changed in place. Assign a new sequence.")
                continue
            db.execute("INSERT INTO watch_batches VALUES (?,?)", (seq, body))
            existing[seq] = body
            inserted.append(seq)
        if sum(map(len, existing.values())) > 32 * 1024 * 1024:
            raise CaseError("Start a new bounded watch archive after exporting this stream.")
        db.execute("UPDATE watch_stream SET high=?", (high,))
        after = history([decode(existing[i]) for i in sorted(existing)])
        gaps = sorted(set(range(1, high + 1)) - existing.keys())
        old = {encode(e) for e in before["events"]}
        new = {encode(e) for e in after["events"]}
        return dict(
            stream=stream,
            through=high,
            cursor=gaps[0] - 1 if gaps else high,
            gaps=gaps,
            added_batches=sorted(inserted),
            duplicates=len(items) - len(inserted),
            additions=[e for e in after["events"] if encode(e) not in old],
            superseded=[e for e in before["events"] if encode(e) not in new],
            **after,
        )
