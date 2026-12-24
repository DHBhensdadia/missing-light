"""Local evidence for isolated dips, integer aliases and irregular transit times."""

import argparse
import sys
from dataclasses import asdict
from pathlib import Path

from .evidence import CaseError, Document, encode
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("spec", type=Path, help="prepared visits and search limits")
    parser.add_argument(
        "--pair",
        type=int,
        nargs=2,
        metavar=("FIRST", "LAST"),
        help="test two event numbers from an earlier run",
    )
    parser.add_argument(
        "--timing",
        nargs=4,
        metavar=("JD_TDB", "DAYS", "HOURS", "MINUTES"),
        help="test epoch, period, duration and maximum timing shift",
    )
    parser.add_argument("--controls", type=int, default=128, help="draws per timing control family")
    parser.add_argument("--seed", type=int, default=168, help="timing control seed")
    parser.add_argument("--html", type=Path, help="new private offline report")
    parser.add_argument("--json", action="store_true", help="print all results")


def analyze(
    path: Path,
    pair: list[int] | None = None,
    clock: list[str] | None = None,
    count: int = 128,
    seed: int = 168,
) -> Document:
    from .periodic_inputs import load
    from .sparse_aliases import connect
    from .sparse_events import detect, segments
    from .sparse_timing import timing

    data = load(path)
    runs = segments(data)
    found = detect(data, runs)
    family = connect(data, runs, found["events"], pair)
    offsets = timing(data, runs, clock, count, seed) if clock else None
    status = "no threshold crossing"
    if not found["events"]:
        if not found["valid_trials"]:
            status = "insufficient coverage"
    elif any(e["status"] == "isolated candidate" for e in found["events"]):
        status = "event candidates"
    else:
        status = "incomplete or competing evidence"
    return dict(
        version="sparse/1",
        target=data.target,
        origin=data.origin,
        span=data.span,
        specification=data.spec,
        rows=data.rows,
        sectors=data.sectors,
        limits=asdict(data.limits),
        segments=runs,
        aliases=family,
        timing=offsets,
        status=status,
        **found,
    )


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.suffix.lower() != ".html" or args.html.exists()):
            raise CaseError("Choose a new .html file.")
        d = analyze(args.spec, args.pair, args.timing, args.controls, args.seed)
        if args.html:
            report = render_view(d, "sparse")
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(report)
        if args.json:
            print(encode(d))
        else:
            print("Local search", d["status"])
            for row in d["events"]:
                print(
                    row["id"],
                    row["status"],
                    f"{float(row['jd']):.8f}" if row["jd"] else "unknown midpoint",
                    "score",
                    round(row["score"], 2),
                    "alternative",
                    row["alternative"]["kind"],
                )
            print("Period evidence", d["aliases"]["status"])
            for mode in d["aliases"]["modes"]:
                print(
                    mode["cycles"], "cycles", round(mode["period_days"], 9), "days", mode["status"]
                )
            if d["timing"]:
                print("Timing", d["timing"]["status"], d["timing"]["used"], "cycles tested")
            print("Conditional tests only. Keep reports with the private observation.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (OSError, ImportError, ValueError, ArithmeticError, TypeError) as exc:
        reason = f"Check inputs and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="sparse/1", status="failed", reason=reason)))
    else:
        print("Sparse search failed.", reason, file=sys.stderr)
    return 2
