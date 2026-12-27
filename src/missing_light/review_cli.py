"""Independent judgements on frozen survey profiles."""

import argparse
import sqlite3
import sys
from pathlib import Path

from .evidence import MAX_BYTES, CaseError, Document, decode, encode, read_input
from .inspection import render_view
from .storage import write_private


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)

    def cmd(name: str, description: str) -> argparse.ArgumentParser:
        sub = actions.add_parser(name, help=description, allow_abbrev=False)
        if name != "refit":
            sub.add_argument("database", type=Path, help="private coordinator SQLite file")
        sub.add_argument("--json", action="store_true", help="print machine-readable output")
        return sub

    new = cmd("plan", "freeze a paired allocation from a survey release")
    new.add_argument("release", type=Path)
    new.add_argument("settings", type=Path)
    assign = cmd("packet", "write a separate blind reviewer form")
    assign.add_argument("reviewer")
    assign.add_argument("--html", type=Path, required=True)
    assign.add_argument("--save", type=Path, help="also save the blind packet as JSON")
    send = cmd("receive", "record one or more completed judgements atomically")
    send.add_argument("answers", type=Path)
    review = cmd("report", "inspect allocations, locked pairs and selection bias")
    review.add_argument("--html", type=Path)
    resolve = cmd("adjudicate", "append a third judgement to a completed pair")
    resolve.add_argument("signal")
    resolve.add_argument("decision", type=Path)
    resolve.add_argument("--author", required=True)
    share = cmd("export", "make a local, audience-limited copy after both answers")
    share.add_argument("signal")
    share.add_argument("--audience", required=True, choices=["team", "public"])
    destination = share.add_mutually_exclusive_group(required=True)
    destination.add_argument(
        "--preview",
        action="store_true",
        help="--json shows the full snapshot. No copy is issued",
    )
    destination.add_argument("--save", type=Path, help="issue a local copy at a new path")
    share.add_argument(
        "--expect", metavar="CHECKSUM", help="save only if the preview still matches"
    )
    refit = cmd("refit", "independently analyse an exported case on another machine")
    refit.add_argument("case", type=Path)
    refit.add_argument("--author", required=True)
    refit.add_argument("--method", choices=["central", "flexible"], required=True)
    refit.add_argument("--mask", type=int, action="append", default=[])
    refit.add_argument("--bin", type=int, required=True)
    refit.add_argument("--reason", required=True)
    refit.add_argument("--access", choices=["private", "team", "public"], default="private")
    refit.add_argument("--save", type=Path, required=True)
    check = cmd("verify", "check an exchange file against the coordinator's issuance record")
    check.add_argument("case", type=Path)
    merge = cmd("attach", "recompute and append an independent analysis")
    merge.add_argument("analysis", type=Path)


def read(path: Path) -> Document:
    value = decode(read_input(path))
    if not isinstance(value, dict):
        raise CaseError("Expected a JSON object.")
    return value


def html(path: Path, data: Document) -> None:
    if path.suffix.lower() != ".html":
        raise CaseError("Choose a new .html file.")
    content = render_view(data, "review")
    write_private(path, content.encode())


def _document(data: Document) -> bytes:
    raw = (encode(data) + "\n").encode()
    if len(raw) > MAX_BYTES:
        raise CaseError("Review document exceeds 8 MiB.")
    return raw


def perform(args: argparse.Namespace) -> Document:
    from .review_plan import packet, prepare
    from .review_report import report
    from .review_store import initialize, open_ledger, refit

    def save(data: Document) -> None:
        write_private(args.save, _document(data))

    if args.action == "plan":
        data = prepare(args.release, args.settings)
        initialize(args.database, data)
        return dict(
            cases=len(data["allocation"]["order"]),
            minutes=data["allocation"]["minutes"],
            eligible=data["allocation"]["eligible"],
        )
    if args.action == "refit":
        result = refit(
            read(args.case), args.author, args.method, args.mask, args.reason, args.bin, args.access
        )
        save(result)
        return dict(author=args.author, fit=result["fit"], access=args.access)
    if args.action == "verify":
        with open_ledger(args.database, readonly=True) as ledger:
            return ledger.verify_copy(read(args.case))
    if args.action == "export" and args.preview:
        if args.expect is not None:
            raise CaseError("Use --expect with --save after reviewing the preview.")
        with open_ledger(args.database, readonly=True) as ledger:
            case = ledger.preview(args.signal, args.audience)
            _document(case)
            return case
    with open_ledger(args.database) as ledger:
        if args.action == "packet":
            form = packet(ledger.data, args.reviewer)
            html(args.html, form)
            if args.save:
                save(form)
            return dict(reviewer=args.reviewer, cases=len(form["cards"]))
        if args.action == "receive":
            return ledger.accept(read(args.answers))
        if args.action == "adjudicate":
            return ledger.resolve(args.signal, args.author, read(args.decision))
        if args.action == "export":
            case = ledger.share(args.signal, args.audience, expect=args.expect)
            save(case)
            return dict(
                checksum=case["checksum"],
                audience=args.audience,
                publication=case["snapshot"]["publication"],
            )
        if args.action == "attach":
            return ledger.merge(read(args.analysis))
        summary = report(ledger)
        if args.html:
            html(args.html, summary)
        return summary


def run(args: argparse.Namespace) -> int:
    try:
        result = perform(args)
        if args.json:
            print(encode(result))
        elif args.action == "export" and args.preview:
            snapshot = result["snapshot"]
            notes = snapshot["annotations"]
            print(f"Preview for {snapshot['audience']} · no copy issued")
            print("Profile   Binned losses, noise, period, duration and cadence")
            print(f"Notes     {len(notes)} included with authors and recording times")
            for note in notes:
                print(f"          {note['author']} · {note['kind']}")
            print("Inspect the full content privately with --preview --json.")
            print("To save this snapshot, use --save FILE with")
            print("--expect", result["checksum"])
        elif args.action == "report":
            print(
                "Allocated",
                len(result["allocation"]["order"]),
                "· paired",
                result["agreement"]["n"],
            )
            for name, s in result["arms"].items():
                print(
                    name,
                    s["paired"],
                    "of",
                    s["invited"],
                    "paired ·",
                    s["agreement"]["same"],
                    "agreements ·",
                    s["uncertain"],
                    "with uncertainty",
                )
            print("Excluded", result["excluded"])
        else:
            print(" · ".join(f"{k} {v}" for k, v in result.items()))
        return 0
    except (CaseError, OSError, ValueError, sqlite3.Error, ArithmeticError) as exc:
        if args.json:
            print(encode(dict(error=str(exc))))
        else:
            print("Review failed.", exc, file=sys.stderr)
        return 2
