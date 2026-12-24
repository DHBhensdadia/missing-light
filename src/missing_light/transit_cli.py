"""Run a local shape search, freeze its clocks or check them against a later visit."""

import argparse
import sys
from dataclasses import asdict
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, encode, fields, read_input
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("spec", type=Path, help="training visits and search limits")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--save", type=Path, help="write a new frozen prediction file")
    group.add_argument(
        "--reveal",
        type=Path,
        nargs=2,
        metavar=("PREDICTION", "LATER"),
        help="verify a prediction before loading one later visit",
    )
    parser.add_argument("--json", action="store_true", help="write full results to stdout")
    parser.add_argument(
        "--html", type=Path, help="save a new private report for offline inspection"
    )


def analyze(path: Path, reveal_paths: list[Path] | None = None) -> Document:
    from .periodic_inputs import prepare
    from .transit_fit import investigate
    from .transit_forecast import freeze, reveal
    from .transit_kernel import Series

    raw = read_input(path)
    spec = decode(raw)
    if not isinstance(spec, dict):
        raise CaseError("Supply a training specification.")
    fallback = spec.get("density_g_cm3") is None
    if fallback:
        spec["density_g_cm3"] = [0.1, 5.0]
    data = prepare(path, spec, digest(raw))
    s = Series.prepare(data)
    result = investigate(s)
    prediction = freeze(s, result)
    later = None
    if reveal_paths:
        saved, visit = reveal_paths
        if prediction is None or read_input(saved).strip() != encode(prediction).encode():
            raise CaseError("Frozen prediction differs from training replay.")
        # Deliberately open the new visit only after checking the prior calculation.
        extra = read_input(visit)
        source = fields(decode(extra), {"sources"})
        follow = prepare(visit, {**spec, **source}, digest(extra))
        later = reveal(s, Series.prepare(follow), prediction)
    return dict(
        version="templates/1",
        target=data.target,
        origin=data.origin,
        limits=asdict(data.limits),
        density_fallback=fallback,
        rows=data.rows,
        sectors=data.sectors,
        specification=data.spec,
        span=data.span,
        prediction=prediction,
        later=later,
        **result,
    )


def run(args: argparse.Namespace) -> int:
    try:
        for path, suffix in ((args.html, ".html"), (args.save, ".json")):
            if path and (path.suffix.lower() != suffix or path.exists()):
                raise CaseError(f"Choose a new {suffix} file.")
        d = analyze(args.spec, args.reveal)
        if args.save:
            if d["prediction"] is None:
                raise CaseError("A prediction needs a primary score of 3 and three cycles.")
            with args.save.open("x", encoding="utf-8", newline="\n") as out:
                out.write(encode(d["prediction"]) + "\n")
        if args.html:
            page = render_view(d, "transit")
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(page)
        if args.json:
            print(encode(d))
        else:
            print("Template search", d["status"])
            if d["density_fallback"]:
                print("Missing density. Using broad grid guidance.")
            for i, r in enumerate(d["signals"], 1):
                print(
                    "Signal",
                    i,
                    r["period"],
                    "days",
                    r["hours"],
                    "hours",
                    r["shape"],
                    "depth (ppm)",
                    r["depth_ppm"],
                    "score",
                    r["score"],
                )
            if d["search"] and d["search"]["boxes"]:
                best = d["search"]["boxes"][0]
                print("Box comparison", best["period"], "days, score", best["score"])
            if d["second"] and d["second"]["tests"]:
                print(
                    "Residual search",
                    "independent support"
                    if d["second"]["accepted"]
                    else d["second"]["tests"][0]["verdict"],
                )
            if d["later"]:
                print("Later visit", d["later"]["status"])
                for result in d["later"]["signals"]:
                    print(result["status"], "fixed improvement", result["delta_chi2"])
            print("Conditional scores only. Keep reports with the private observation.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (ImportError, OSError, ValueError, ArithmeticError, TypeError) as exc:
        reason = f"Check the specification, files and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="templates/1", status="failed", reason=reason)))
    else:
        print("Template search failed.", reason, file=sys.stderr)
    return 2
