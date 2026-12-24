"""Observation and control views of stellar and instrumental variability."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, Observation, decode, encode, read_input
from .inspection import render_view
from .linked import Clock
from .trial_design import settings


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    for name, desc in (
        ("inspect", "compare activity and reductions on a prepared observation"),
        ("audit", "repeat joint and sequential searches on a paired study"),
    ):
        p = actions.add_parser(name, help=desc, description=desc, allow_abbrev=False)
        p.add_argument("source", type=Path, metavar="TABLE" if name == "inspect" else "STUDY")
        p.add_argument("--gap-hours", required=True, type=float)
        p.add_argument(
            "--rotation-days", nargs=2, type=float, metavar=("MIN", "MAX"), default=(0.3, 30)
        )
        p.add_argument("--json", action="store_true", help="print complete measurements")
        if name == "inspect":
            p.add_argument("grid", type=Path, help="trial specification or search settings JSON")
            p.add_argument("--exposure-s", required=True, type=float)
            p.add_argument(
                "--mask",
                nargs=2,
                metavar=("EPOCH", "PERIOD"),
                help="exclude a known clock in table days from activity and GP fits",
            )
            p.add_argument(
                "--comparison", type=Path, action="append", help="aligned reference table"
            )
            p.add_argument("--holdout", type=Path, action="append", help="reserved reference table")
            p.add_argument("--html", type=Path, help="new private offline report")


def _inspect(args: argparse.Namespace) -> Document:
    from .variability import inspect

    value = decode(read_input(args.grid))
    grid = settings(value.get("search", value) if isinstance(value, dict) else value)
    if len(args.comparison or []) + len(args.holdout or []) > 16:
        raise CaseError("Use at most 16 reference tables.")
    if args.html and args.html.suffix.lower() != ".html":
        raise CaseError("Use a new .html file.")
    clock = Clock(args.mask[0], args.mask[1], str(grid["hours"])) if args.mask else None

    def read(path: Path) -> Observation:
        return Observation.parse(read_input(path))

    data = inspect(
        read(args.source),
        grid,
        args.gap_hours,
        tuple(args.rotation_days),
        args.exposure_s,
        clock,
        [read(p) for p in args.comparison or []],
        [read(p) for p in args.holdout or []],
    )
    if args.html:
        html = render_view(data, "variability")
        with args.html.open("x", encoding="utf-8", newline="\n") as out:
            out.write(html)
    return data


def run(args: argparse.Namespace) -> int:
    try:
        from .variability import audit

        data = (
            _inspect(args)
            if args.action == "inspect"
            else audit(args.source, args.gap_hours, tuple(args.rotation_days))
        )
        if args.json:
            print(encode(data))
        elif args.action == "inspect":
            print("Rotation candidate (days)", data["rotation"]["period"])
            print("Flare candidates", len(data["flares"]["events"]))
            for name, row in data["reductions"].items():
                print(
                    name,
                    row["reason"]
                    if "reason" in row
                    else f"period {row['period']} d score {row['score']:.2f} alert {row['alert']}",
                )
            print("Use --html to review the fits. Keep observations and reports private.")
        else:
            summary = data["summary"]
            print("Development study", data["study"])
            for name, row in summary["methods"].items():
                print(
                    f"{name:<12} exact {row['recovered']}/{row['eligible']}  "
                    f"control alerts {row['alerts']}/{row['controls']}  "
                    f"median time (s) {row['median_seconds']}"
                )
            print(
                "Any reduction triggered on",
                summary["family_alerts"],
                "of",
                summary["controls"],
                "controls. Use --json for bias and missing branches.",
            )
        return 0
    except FileExistsError:
        print("Output exists. Choose a new .html file.", file=sys.stderr)
    except CaseError as exc:
        print(f"Variability error: {exc}", file=sys.stderr)
    except (
        ImportError,
        OSError,
        ArithmeticError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
    ) as exc:
        print(
            f"Variability failed ({type(exc).__name__}). Check inputs and run doctor.",
            file=sys.stderr,
        )
    return 2
