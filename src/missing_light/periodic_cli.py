"""Local weighted periodic search and linked event review."""

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from .evidence import CaseError, Document, decimal_days, encode
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("spec", type=Path, help="sector list, uncertainties and search domain")
    parser.add_argument(
        "--clock",
        nargs=3,
        metavar=("JD_TDB", "PERIOD_DAYS", "HOURS"),
        help="add an independent proposed orbit for visibility review",
    )
    parser.add_argument("--html", type=Path, help="new offline report containing private data")
    parser.add_argument("--json", action="store_true", help="return the full search record")


def analyze(path: Path, clock: list[str] | None) -> Document:
    from .periodic_events import detail
    from .periodic_inputs import load
    from .periodic_search import proposed, search

    data = load(path)
    result = search(data)
    fits = result.pop("alternatives")
    primary = fits[0] if fits else None
    if clock:
        epoch = Decimal(decimal_days(clock[0], "absolute JD TDB")) - Decimal(data.origin)
        fits.append(proposed(data, float(clock[1]), float(epoch), float(clock[2])))
    return dict(
        version="periodic/1",
        specification=data.spec,
        target=data.target,
        origin=data.origin,
        span=data.span,
        rows=data.rows,
        sectors=data.sectors,
        alternatives=[detail(data, fit, primary) for fit in fits],
        **result,
    )


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and args.html.suffix.lower() != ".html":
            raise CaseError("Choose a new .html file.")
        data = analyze(args.spec, args.clock)
        if args.html:
            report = render_view(data, "periodic")
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(report)
        if args.json:
            print(encode(data))
        else:
            print("Search outcome", data["status"])
            print("Threshold crossed", data["threshold_crossed"], "Lag check", data["noise"])
            print("Periods (d)", data["limits"]["periods"], "Widths (h)", data["limits"]["hours"])
            print(
                "Depth range (ppm)", data["limits"]["depth"], "Phase trials", data["phase_trials"]
            )
            print("Lowest sensitive phase fraction", round(data["min_sensitive"], 4))
            for row in data["alternatives"]:
                print(row["kind"], "period", row["period"], "days, score", row["score"])
            if data["family"]:
                print("Harmonic review", data["family"]["status"])
            print("Conditional search only. Keep reports with the private observation.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except FileExistsError:
        reason = "Output exists. Choose another file."
    except (ImportError, OSError, ValueError, ArithmeticError, TypeError) as exc:
        reason = f"Check the specification, files and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="periodic/1", status="failed", reason=reason)))
    else:
        print("Search failed.", reason, file=sys.stderr)
    return 2
