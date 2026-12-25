"""Compare representations and pretraining in a frozen, offline experiment."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, encode
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    modes = parser.add_subparsers(dest="action", required=True)
    fit = modes.add_parser("fit", help="train on development observations only")
    fit.add_argument("input", type=Path)
    fit.add_argument("--save", type=Path, required=True)
    fit.add_argument("--cache", type=Path, help="reuse complete fits on identical inputs")
    fit.add_argument("--json", action="store_true")
    test = modes.add_parser("score", help="compare frozen fits on unseen systems")
    test.add_argument("model", type=Path)
    test.add_argument("input", type=Path)
    test.add_argument("--html", type=Path)
    test.add_argument("--json", action="store_true")


def run(args: argparse.Namespace) -> int:
    try:
        from .job_plan import write_new
        from .orbital_data import load
        from .orbital_fit import fit
        from .orbital_score import score

        build = args.action == "fit"
        output = args.save if build else args.html
        suffix = ".json" if build else ".html"
        if output and (output.exists() or output.suffix.lower() != suffix):
            raise CaseError(f"Choose a new {suffix} file.")
        study = load(args.input, training=build)
        if build:
            wrapper, reused = fit(study, args.cache)
            write_new(output, (encode(wrapper) + "\n").encode())
            model = wrapper["model"]
            if args.json:
                print(
                    encode(
                        dict(
                            checksum=wrapper["checksum"],
                            counts=model["counts"],
                            models=list(model["models"]),
                            unavailable=model["unavailable"],
                            reused=reused,
                        )
                    )
                )
            else:
                print(
                    len(model["models"]),
                    "fitted comparisons ·",
                    len(reused),
                    "cached stages reused",
                )
                for name, reason in model["unavailable"].items():
                    print(name, reason)
        else:
            result = score(study, args.model)
            if output:
                with output.open("x", encoding="utf-8", newline="\n") as file:
                    file.write(render_view(result, "orbital"))
            if args.json:
                print(encode(result))
            else:
                summary = result["conditions"]["nominal"]["overall"]
                print(
                    summary["supported"],
                    "of",
                    summary["total"],
                    "TESS groups supported ·",
                    summary["labelled"],
                    "labelled",
                )
                for name, method in summary["methods"].items():
                    ap = method["ap"]
                    print(name, "AP unavailable" if ap is None else f"AP {ap:.3f}")
                print("Experimental rankings. Use --html or --json for stress tests and probes.")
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
        reason = f"Check the orbital inputs ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="orbital-comparison/1", status="failed", reason=reason)))
    else:
        print("Orbital comparison failed.", reason, file=sys.stderr)
    return 2
