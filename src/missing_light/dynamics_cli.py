"""Run a transit variation study and export a self-contained report."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, encode, read_input, text


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("study", type=Path, help="variations/1 or binary/1 study JSON")
    parser.add_argument("output", type=Path, help="new private output directory")
    parser.add_argument("--json", action="store_true", help="print a machine-readable receipt")


def perform(study: Path, output: Path) -> Document:
    import numpy as np

    from . import dynamics_binary, dynamics_events
    from .folio_case import destination, packed, write
    from .inspection import render_view

    raw = read_input(study)
    plan = decode(raw)
    if not isinstance(plan, dict) or plan.get("clock") != "BJD_TDB":
        raise CaseError("Confirm barycentric midpoints in BJD_TDB.")
    text(plan.get("target"), "target", 120)
    if plan.get("kind") not in ("simulation", "observation"):
        raise CaseError("Specify simulation or observation.")
    if plan.get("format") == "variations/1":
        analyze = dynamics_events.analyze
    elif plan.get("format") == "binary/1":
        analyze = dynamics_binary.analyze
    else:
        raise CaseError("Specify variations/1 or binary/1.")
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        result = analyze(plan, study)
    record = dict(format="dynamics-result/1", plan=plan, input_sha256=digest(raw), **result)
    data = packed(record)
    with destination(output) as folder:
        write(folder / "result.json", data)
        write(folder / "report.html", render_view(record, "dynamics").encode())
    return dict(
        result_sha256=digest(data),
        study=plan["format"],
        signals=len(result.get("planets", [])),
        moving_matches=result["tests"]["Moving"]["matches"] if "tests" in result else None,
        view="report.html",
    )


def run(args: argparse.Namespace) -> int:
    try:
        result = perform(args.study, args.output)
        print(encode(result) if args.json else " · ".join(f"{k} {v}" for k, v in result.items()))
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        message = (
            str(exc) if isinstance(exc, CaseError) else "Check input records and orbital model."
        )
        if args.json:
            print(encode(dict(error=message)))
        else:
            print("Transit study failed.", message, file=sys.stderr)
        return 2
