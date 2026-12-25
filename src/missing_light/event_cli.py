"""Direct event search and independent timing checks."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, encode, integer
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    modes = parser.add_subparsers(dest="action", required=True)
    fit = modes.add_parser("fit", help="train on independent simulated populations")
    fit.add_argument("--save", type=Path, required=True)
    fit.add_argument("--seed", type=int, default=2701)
    find = modes.add_parser("find", help="propose intervals on an unfolded observation")
    find.add_argument("model", type=Path)
    find.add_argument("input", type=Path)
    find.add_argument("--save", type=Path, required=True)
    find.add_argument("--html", type=Path)
    find.add_argument(
        "--refit", action="store_true", help="also check supported dips with disk models"
    )
    audit = modes.add_parser("audit", help="score saved proposals against a separate reference")
    audit.add_argument("predictions", type=Path)
    audit.add_argument("reference", type=Path)
    for mode in (fit, find, audit):
        mode.add_argument("--json", action="store_true")


def run(args: argparse.Namespace) -> int:
    try:
        from .event_learning import fit
        from .event_search import audit, find
        from .job_plan import write_new

        for key, suffix in (("save", ".json"), ("html", ".html")):
            path = getattr(args, key, None)
            if path and (path.exists() or path.suffix.lower() != suffix):
                raise CaseError(f"Choose a new {suffix} output file.")
        if args.action == "fit":
            wrapper = fit(integer(args.seed, "seed", 0, 2**32 - 1))
            write_new(args.save, (encode(wrapper) + "\n").encode())
            m = wrapper["model"]
            receipt = dict(
                checksum=wrapper["checksum"],
                thresholds=m["thresholds"],
                training=m["training"],
                factor=m["factor"],
            )
            if args.json:
                print(encode(receipt))
            else:
                print(
                    m["training"]["windows"],
                    "training windows ·",
                    m["training"]["calibration"],
                    "calibration events",
                )
        elif args.action == "find":
            wrapper = find(args.input, args.model, refit=args.refit)
            result = wrapper["result"]
            write_new(args.save, (encode(wrapper) + "\n").encode())
            if args.html:
                with args.html.open("x", encoding="utf-8", newline="\n") as file:
                    file.write(render_view(result, "events"))
            if args.json:
                print(encode(wrapper))
            else:
                for name, arm in result["methods"].items():
                    print(
                        name,
                        len(arm["events"]),
                        "proposals",
                        "(limit reached)" if arm["truncated"] else "",
                    )
                print(
                    "Experimental rankings. The default disk trial missed the 90% coverage target."
                )
        else:
            result = audit(args.predictions, args.reference)
            if args.json:
                print(encode(result))
            else:
                for name, report in result["methods"].items():
                    print(
                        name,
                        len(report["matches"]),
                        "matched ·",
                        len(report["missed"]),
                        "missed ·",
                        len(report["extra"]),
                        "unmatched · median absolute minutes",
                        report["median_absolute_minutes"],
                    )
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (
        OSError,
        ImportError,
        ValueError,
        TypeError,
        ArithmeticError,
        Warning,
        LookupError,
        AttributeError,
        RuntimeError,
    ) as exc:
        reason = f"Check event inputs and outputs ({type(exc).__name__})."
    if args.json:
        print(encode(dict(status="failed", reason=reason)))
    else:
        print("Event study failed.", reason, file=sys.stderr)
    return 2
