"""Local observation inspection and paired cleaning comparisons."""

import argparse
import sys
from pathlib import Path

from .baseline import METHODS, Settings
from .baseline_audit import audit
from .baseline_inspect import inspect
from .evidence import CaseError, Document, Observation, encode, read_input
from .inspection import render_view
from .linked import Clock


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("inspect", "see what was removed from a prepared table"),
        ("audit", "measure signal losses in a paired trial study"),
    ):
        p = actions.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        single = name == "inspect"
        p.add_argument("source", type=Path, metavar="TABLE" if single else "STUDY")
        p.add_argument("--gap-hours", required=True, type=float, help="split on larger time gaps")
        mode = "store" if single else "append"
        p.add_argument(
            "--window-hours",
            required=True,
            type=float,
            action=mode,
            help="full width in hours" if single else "repeat to compare window widths",
        )
        p.add_argument(
            "--method",
            choices=METHODS,
            action=mode,
            help="default biweight" if single else "repeat to compare methods (default all)",
        )
        p.add_argument("--json", action="store_true", help="print the complete report")
        if single:
            p.add_argument(
                "--break-before",
                type=int,
                metavar="CADENCE",
                action="append",
                help="repeat to mark instrument changes",
            )
            p.add_argument("--epoch", help="TDB day offset on the table clock")
            p.add_argument("--duration-hours")
            p.add_argument("--period-days")
            p.add_argument("--html", type=Path, help="new private offline report")
        else:
            p.add_argument(
                "--change-percent",
                type=float,
                default=5,
                help="mark changes to depth, width or timing (default 5)",
            )


def _single(args: argparse.Namespace) -> Document:
    params = (args.epoch, args.period_days, args.duration_hours)
    if any(p is None for p in params) and any(p is not None for p in params):
        raise CaseError("Supply epoch, period and duration together.")
    clock = Clock(*params) if args.epoch is not None else None
    config = Settings(args.method or "biweight", args.window_hours, args.gap_hours)
    data = inspect(
        Observation.parse(read_input(args.source)), config, args.break_before or [], clock
    )
    if args.html:
        if args.html.suffix.lower() != ".html":
            raise CaseError("Choose a new .html file.")
        html = render_view(data, "baseline")
        with args.html.open("x", encoding="utf-8", newline="\n") as out:
            out.write(html)
    return data


def _summary(data: Document) -> None:
    if "rows" in data:
        print(data["usable"], "usable samples in", data["segments"], "segments")
        print(data["positive"], "positive points omitted from the fit only")
        for stage in data["stages"]:
            print(
                stage,
                data["unsupported"][stage],
                "unsupported samples",
                "common event loss (ppm)",
                data["loss_ppm"][stage],
            )
        print("Keep this observation and any exported report private.")
        return
    print("Development study", data["study"])
    for row in data["targets"]:
        print(row["target"], row["status"])
    for i, cfg in enumerate(data["settings"]):
        print(cfg["method"], cfg["window_hours"], "hours")
        for step, results in data["comparison"].items():
            r = results[i]
            print(
                f"  {step:<12} exact {r['recovered']}/{r['eligible']}  "
                f"controls {sum(r['alerted'].values())}/{r['controls']}  "
                f"above all controls {r['above_max_null']['recovered']}"
            )
    print("Use --json for stage losses, ranks, delayed injections and matched thresholds.")


def run(args: argparse.Namespace) -> int:
    try:
        if args.action == "inspect":
            data = _single(args)
        else:
            if len(args.method or METHODS) * len(args.window_hours) > 24:
                raise CaseError("Compare up to 24 combinations.")
            configs = [
                Settings(m, w, args.gap_hours)
                for m in (args.method or METHODS)
                for w in args.window_hours
            ]
            data = audit(args.source, configs, args.change_percent)
        encoded = encode(data)
        if args.json:
            print(encoded)
        else:
            _summary(data)
        return 0
    except FileExistsError:
        print("Output exists. Choose a new .html file.", file=sys.stderr)
    except CaseError as error:
        print(f"Baseline error: {error}", file=sys.stderr)
    except (
        ImportError,
        OSError,
        ArithmeticError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
    ) as error:
        print(
            f"Baseline failed ({type(error).__name__}). Check inputs and run doctor.",
            file=sys.stderr,
        )
    return 2
