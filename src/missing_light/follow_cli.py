"""Local, receipt-bound follow-up studies."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, fields, read_input, text


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    for name, label in [
        ("freeze", "freeze a forecast before opening results"),
        ("record", "replay a forecast and add one independent result"),
        ("archive", "look for historical dips on supplied timestamps"),
        ("timing", "audit observers and revise a shared clock"),
        ("replay", "compare diagnostic policies on held-out systems"),
    ]:
        p = actions.add_parser(name, help=label, description=label, allow_abbrev=False)
        if name in ("record", "replay"):
            p.add_argument("forecast", type=Path, help="previous forecast directory")
            p.add_argument("--expect", required=True, help="trusted forecast SHA-256")
        p.add_argument("input", type=Path, help="private study or return JSON")
        p.add_argument("output", type=Path, help="new directory")
        p.add_argument("--json", action="store_true", help="write a receipt to standard output")


def validate(plan: Document, kind: str) -> None:
    if (
        not isinstance(plan, dict)
        or plan.get("format") != kind + "/1"
        or plan.get("kind") not in ("simulation", "observation")
        or plan.get("clock") != "BJD_TDB"
    ):
        raise CaseError(f"Expected {kind}/1 with declared origin and confirmed BJD_TDB.")
    text(plan["target"], "target", 120)


def perform(args: argparse.Namespace) -> Document:
    from .folio_case import MAX_RESULT, destination, packed, read_file, write
    from .follow_campaign import campaign, observation
    from .follow_decision import labels, replay
    from .follow_photometry import archive
    from .follow_timing import timing
    from .inspection import render_view

    mode = args.action
    path = args.input
    raw = read_input(path)
    ledger = None
    if mode in ("record", "replay"):
        folder = args.forecast
        if folder.is_symlink() or folder.resolve() in args.output.resolve().parents:
            raise CaseError("Use an original forecast and a separate destination.")
        frozen = read_file(folder / "forecast.json", MAX_RESULT)
        if digest(frozen) != args.expect:
            raise CaseError("Forecast differs from the trusted receipt.")
        ledger = fields(decode(frozen), {"plan", "input_sha256", "events"})
        plan = ledger["plan"]
        validate(plan, "follow")
        previous = campaign(ledger)
        if mode == "replay":
            if ledger["events"]:
                raise CaseError("Benchmark the original forecast before any returns.")
            batch = fields(decode(raw), {"forecast", "cases"})
            if batch["forecast"] != args.expect:
                raise CaseError("Replay belongs to another forecast.")
            results = replay(dict(plan, names=labels(plan)), previous["actions"], batch["cases"])
            ledger = None
        else:
            ledger["events"].append(observation(path, plan, args.expect))
            results = campaign(ledger)
    else:
        plan = decode(raw)
        validate(plan, "follow" if mode == "freeze" else mode)
        if mode == "freeze":
            ledger = dict(plan=plan, input_sha256=digest(raw), events=[])
            results = campaign(ledger)
        elif mode == "archive":
            fields(plan, {"format", "target", "kind", "clock", "scenarios", "searches"})
            results = dict(searches=archive(dict(plan, names=labels(plan)), path))
        else:
            results = timing(plan)
    with destination(args.output) as out:
        signature = None
        if ledger:
            payload = packed(ledger)
            signature = digest(payload)
            write(out / "forecast.json", payload)
        report = dict(
            format="follow-result/1",
            mode=mode,
            plan=plan,
            forecast=signature,
            input_sha256=digest(raw),
            parent=getattr(args, "expect", None),
            **results,
        )
        payload = packed(report)
        write(out / "result.json", payload)
        write(out / "report.html", render_view(report, "follow").encode())
    return dict(mode=mode, forecast=signature, result_sha256=digest(payload), view="report.html")


def run(args: argparse.Namespace) -> int:
    from .evidence import encode

    try:
        result = perform(args)
        print(
            encode(result)
            if args.json
            else " · ".join(f"{k} {v}" for k, v in result.items() if v is not None)
        )
        return 0
    except (
        ValueError,
        OSError,
        ArithmeticError,
        KeyError,
        TypeError,
        RecursionError,
        IndexError,
    ) as exc:
        message = (
            str(exc) if isinstance(exc, CaseError) else "Check input files and the study format."
        )
        if args.json:
            print(encode(dict(error=message)))
        else:
            print("Follow-up failed.", message, file=sys.stderr)
        return 2
