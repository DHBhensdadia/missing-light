"""Run a bounded joint inference study and export a self-contained report."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, encode, read_input


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("study", type=Path, help="joint/1 study JSON")
    parser.add_argument("output", type=Path, help="new private output directory")
    parser.add_argument("--json", action="store_true", help="print a machine-readable receipt")


def perform(study: Path, output: Path) -> Document:
    import numpy as np

    from .folio_case import destination, packed, write
    from .inspection import render_view
    from .joint_fit import analyze

    raw = read_input(study)
    plan = decode(raw)
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        result = analyze(plan, study)
    record = dict(format="joint-result/1", plan=plan, input_sha256=digest(raw), **result)
    data = packed(record)
    with destination(output) as folder:
        write(folder / "result.json", data)
        write(folder / "report.html", render_view(record, "joint").encode())
    return dict(
        result_sha256=digest(data),
        solutions=len(result["fits"]),
        physical="withheld" if result["physical"] is None else "conditional",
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
            print("Joint fit failed.", message, file=sys.stderr)
        return 2
