"""Separate periodic false alarms, conditional fit checks and recovery scoring."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    modes = parser.add_subparsers(dest="mode", required=True)
    search = modes.add_parser(
        "search", help="replay periodic searches under noise", allow_abbrev=False
    )
    fit = modes.add_parser(
        "fit", help="compare covariance and host assumptions", allow_abbrev=False
    )
    score = modes.add_parser(
        "score", help="compare frozen predictions with reference clocks", allow_abbrev=False
    )
    for p in (search, fit):
        p.add_argument("spec", type=Path, help="prepared periodic series")
        p.add_argument("--blocks", nargs="+", type=int, default=[4, 12], metavar="SAMPLES")
        p.add_argument("--seed", type=int, default=8914)
    search.add_argument(
        "--branches", nargs="+", choices=("raw", "linear", "cap-bright"), default=["raw"]
    )
    search.add_argument("--trials", type=int, default=39)
    fit.add_argument("--clock", nargs=3, required=True, metavar=("JD_TDB", "DAYS", "HOURS"))
    fit.add_argument("--origin", choices=("fixed", "searched", "unknown"), default="unknown")
    fit.add_argument("--tau-min", required=True, type=float, help="exponential noise timescale")
    fit.add_argument("--assumptions", type=Path, help="paired host rows and optional prior odds")
    score.add_argument("predictions", type=Path)
    score.add_argument("answers", type=Path)
    for p in (search, fit, score):
        p.add_argument("--html", type=Path)
        p.add_argument("--json", action="store_true")


def compute(args: argparse.Namespace) -> Document:
    if args.mode == "search":
        from .reliability_search import calibrate

        return calibrate(args.spec, args.branches, args.trials, args.blocks, args.seed)
    if args.mode == "fit":
        from .reliability_fit import audit

        return audit(
            args.spec,
            args.clock,
            args.tau_min,
            args.blocks,
            args.seed,
            args.assumptions,
            args.origin,
        )
    from .reliability_score import score

    return score(args.predictions, args.answers)


def summary(result: Document) -> None:
    print("Reliability ·", result["status"])
    if result["mode"] == "search":
        print("Maximum score", result["observed"]["maximum"])
        for null in result["nulls"]:
            t = null["tail"]
            print(
                null["label"],
                (
                    f"{t['exceedances']}/{t['trials']} at or above · "
                    f"rank {t['rank']:.5g} · resolution {t['resolution']:.5g}"
                )
                if t
                else null["status"],
            )
        print("Conditional on the declared branches and noise laws.")
    elif result["mode"] == "fit":
        for v in result["fits"]:
            print("Correlation (min)", v["tau_min"], "· flux fraction", v["fraction"], v["status"])
            if "intervals" in v:
                print("k (2.5, 50, 97.5%)", *v["intervals"]["marginal"]["k"])
                for message in v["warnings"]:
                    print(message)
        print("Conditional on clock, alignment and noise assumptions.")
    else:
        print("Signals", result["overall"]["counts"])
        print("Alerts", result["alerts"])
        for g in result["strata"]:
            print(g["noise"], g["geometry"], g["counts"])
    print("Use --json for the full record. Keep observation reports private.")


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        d = dict(version="reliability/1", mode=args.mode, **compute(args))
        if args.html:
            page = render_view(d, "reliability")
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(page)
        if args.json:
            print(encode(d))
        else:
            summary(d)
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (ValueError, ArithmeticError, TypeError, OSError, ImportError) as exc:
        reason = f"Check inputs and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="reliability/1", status="failed", reason=reason)))
    else:
        print("Reliability check failed.", reason, file=sys.stderr)
    return 2
