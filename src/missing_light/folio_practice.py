"""Two rounds of offline practice on reference-quarantined observations only."""

import sqlite3
from contextlib import closing
from pathlib import Path
from secrets import SystemRandom, token_hex

from .evidence import CaseError, Document, decode, encode, fields, read_input, text
from .folio_case import MAX_RESULT, destination, read_file, verify, write
from .inspection import render_view
from .job_plan import fingerprint
from .partitions import partition, verify_tables
from .reference import Collection, rows, star

OPTIONS = [
    {
        "both": "Both flanks and the interior meet the sampling rule.",
        "flanks": "At least one flank has too few complete exposures.",
        "interior": "The flanks pass but the interior has too few complete exposures.",
    },
    {
        "repeat": "The assigned cycles pass both residual checks with positive degrees of freedom.",
        "tension": "The timing residuals exceed at least one limit.",
        "pair": "Two times define a line but leave no residual degrees of freedom.",
        "single": "Fewer than two measured times cannot determine a period.",
    },
]


def exercise(fit: Document, meta: Document, receipt: str) -> Document:
    if not fit["events"]:
        raise CaseError("Practice requires at least one predicted crossing.")
    event = fit["events"][0]
    width = fit["trial"]["hours"]
    points = []
    left = inside = right = 0
    for row in fit["rows"]:
        delta = (row["day"] - event["day"]) * 24
        if abs(delta) > 2 * width:
            continue
        half = fit["sectors"][row["sector"]]["exposure_s"] / 7200
        left += int(delta + half <= -width / 2)
        right += int(delta - half >= width / 2)
        inside += int(abs(delta) + half <= width / 2)
        points.append(dict(x=delta, y=row["ppm"], error=row["sigma"], half=half))
    if len(points) > 5000:
        raise CaseError("Use a smaller first window for the practice exercise.")
    centres = [e for e in fit["events"] if e["usable"]]
    count = len(centres)
    times = [
        dict(
            cycle=e["cycle"] - centres[0]["cycle"],
            elapsed=e["timing"]["day"] - centres[0]["timing"]["day"],
            error=e["timing"]["sigma_days"],
        )
        for e in centres
    ]
    primary = fit["clock"]["primary"]
    diagnostics = None
    timing_key = "single" if count < 2 else "pair"
    if count >= 3:
        diagnostics = dict(
            chi2=primary["chi2"], peak=max(abs(r["z"]) for r in primary["residuals"])
        )
        timing_key = "tension" if primary["status"] == "timing tension" else "repeat"
    request = meta["request"]
    return dict(
        ticket=token_hex(16),
        views=[
            dict(points=points, width=width, counts=[left, inside, right]),
            dict(times=times, crossings=len(fit["events"]), diagnostics=diagnostics),
        ],
        keys=[
            "flanks" if min(left, right) < 5 else "interior" if inside < 3 else "both",
            timing_key,
        ],
        source=dict(
            signal=request["signal"],
            target=fit["target"],
            kind=request["kind"],
            manifest=receipt,
            status=fit["clock"]["status"],
        ),
    )


def packet(lesson: Document, step: int) -> Document:
    cards = [dict(ticket=item["ticket"], **item["views"][step]) for item in lesson["cards"]]
    payload = dict(
        mode="practice", lesson=lesson["lesson"], step=step, cards=cards, options=OPTIONS[step]
    )
    return dict(payload, check=fingerprint(payload))


def teach(reference: Path, tables: Path, cases: list[Path], output: Path) -> Document:
    if not 1 <= len(cases) <= 16:
        raise CaseError("Select one to sixteen verified cases.")
    book = Collection.parse(read_input(reference))
    verify_tables(book, tables)
    roles = partition(book)["assignments"]
    allowed = {
        (r.sha256, r.target)
        for r in book.records.values()
        if r.known and roles[r.id] == "quarantine"
    }
    cards = []
    seen = set()
    for folder in cases:
        record = verify(folder)
        for n in range(1, len(record["history"]) + 1):
            fit = decode(read_file(folder / f"v{n:02}" / "fit.json", MAX_RESULT))
            target = star(fit["target"])
            if any((s["source"], target) not in allowed for s in fit["sectors"]):
                raise CaseError("Use only known, quarantined inputs from the audited reference.")
        if target in seen:
            raise CaseError("Use one case per practice target.")
        seen.add(target)
        cards.append(exercise(fit, record["history"][-1]["meta"], record["sha256"]))
    SystemRandom().shuffle(cards)
    lesson = dict(lesson=token_hex(16), cards=cards, snapshot=book.fingerprint)
    with destination(output) as folder:
        path = folder / "instructor.db"
        write(path, b"")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE records(step INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("INSERT INTO records VALUES(-1,?)", (encode(lesson),))
        write(folder / "window.html", render_view(packet(lesson, 0), "folio").encode())
    return dict(practice=True, cases=len(cards), share="window.html", reference=book.fingerprint)


def grade(lesson: Document, step: int, response: object) -> list[Document]:
    data = fields(response, {"lesson", "step", "check", "answers", "mode"})
    if (
        data["mode"] != "practice-return"
        or data["lesson"] != lesson["lesson"]
        or type(data["step"]) is not int
        or data["step"] != step
        or data["check"] != packet(lesson, step)["check"]
    ):
        raise CaseError("Use the matching lesson and evidence round.")
    answers = rows(data["answers"], "answers")
    if len(answers) != len(lesson["cards"]):
        raise CaseError("Answer each practice case in the order presented.")
    graded = []
    for card, value in zip(lesson["cards"], answers, strict=True):
        a = fields(value, {"ticket", "decision", "reason", "note"})
        if (
            a["ticket"] != card["ticket"]
            or a["decision"] not in ("proceed", "defer")
            or not isinstance(a["reason"], str)
            or a["reason"] not in OPTIONS[step]
        ):
            raise CaseError("Choose an action and reason for this ticket.")
        text(a["note"], "practice note", 400)
        key = card["keys"][step]
        expected = "proceed" if key in ("both", "repeat") else "defer"
        graded.append(
            dict(
                decision=a["decision"],
                note=a["note"],
                reason=OPTIONS[step][a["reason"]],
                expected=expected,
                explanation=OPTIONS[step][key],
                credit=int(a["decision"] == expected and a["reason"] == key),
            )
        )
    return graded


def advance(folder: Path, answers: Path, output: Path) -> Document:
    if output.exists() or output.is_symlink() or output.suffix.lower() != ".html":
        raise CaseError("Choose a new HTML output.")
    path = folder / "instructor.db"
    if path.is_symlink() or not path.is_file():
        raise CaseError("Select the private instructor directory.")
    incoming = decode(read_input(answers))
    if (
        not isinstance(incoming, dict)
        or type(incoming.get("step")) is not int
        or incoming["step"] not in (0, 1)
    ):
        raise CaseError("Expected a practice answer file.")
    step = incoming["step"]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        saved = {k: decode(v) for k, v in db.execute("SELECT step,body FROM records")}
        lesson = saved[-1]
        if step == 1 and 0 not in saved:
            raise CaseError("Submit the window round first.")
        if step in saved and encode(saved[step]) != encode(incoming):
            raise CaseError("This practice round is already sealed.")
        grade(lesson, step, incoming)
        saved[step] = incoming
        if step == 0:
            page = packet(lesson, 1)
        else:
            scores = [grade(lesson, i, saved[i]) for i in (0, 1)]
            cards = [
                dict(
                    source=v["source"],
                    results=[s[i] for s in scores],
                    counts=v["views"][0]["counts"],
                    measured=len(v["views"][1]["times"]),
                )
                for i, v in enumerate(lesson["cards"])
            ]
            page = dict(
                mode="feedback",
                cards=cards,
                reference=lesson["snapshot"],
                earned=sum(a["credit"] for s in scores for a in s),
                possible=2 * len(cards),
            )
        markup = render_view(page, "folio").encode()
        db.execute("INSERT OR IGNORE INTO records VALUES(?,?)", (step, encode(incoming)))
    # Commit before disclosure. An identical submission can recover a lost output.
    write(output, markup)
    return dict(practice=True, mode=page["mode"], output=output.name)
