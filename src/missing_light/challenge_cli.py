"""Freeze physical host forecasts before opening an independent observation."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, encode, read_input
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "study", type=Path, help="training measurement, host priors and future masks"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--moments", metavar="ID", help="extract joint training JSON from a pixel study"
    )
    parser.add_argument(
        "--pixels", metavar="ID", help="measure the reveal visit from a pixel study"
    )
    mode.add_argument("--save", type=Path, help="write a new frozen forecast JSON")
    mode.add_argument(
        "--reveal",
        type=Path,
        nargs=2,
        metavar=("FORECAST", "VISIT"),
        help="replay a forecast before opening one independent visit",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--html", type=Path)


def analyze(path: Path, later: list[Path] | None = None, pixels: str | None = None) -> Document:
    from .challenge_forecast import freeze, matches_previous, score
    from .challenge_inputs import prepare, reveal

    raw = read_input(path)
    study = prepare(decode(raw))
    forecast = freeze(study, digest(raw))
    result = None
    prior = False
    if later:
        saved, visit = later
        submitted = read_input(saved).strip()
        if submitted != encode(forecast).encode():
            if not matches_previous(study, forecast, submitted):
                raise CaseError("Frozen forecast differs from training replay.")
            prior = True
        if pixels is not None:
            from .challenge_pixels import moments, pixel_visit

            measured = moments(visit, pixels)
            record = pixel_visit(study, measured)
            result = score(study, *reveal(study, record), measured["source"])
            result["measurement"] = measured
        else:
            extra = read_input(visit)
            result = score(study, *reveal(study, decode(extra)), digest(extra))
    return dict(version="challenge/2", forecast=forecast, result=result, legacy_replay=prior)


def run(args: argparse.Namespace) -> int:
    try:
        for path, suffix in ((args.save, ".json"), (args.html, ".html")):
            if path and (path.exists() or path.suffix.lower() != suffix):
                raise CaseError(f"Choose a new {suffix} file.")
        if args.pixels is not None and not args.reveal:
            raise CaseError("Use --pixels only with --reveal.")
        if args.moments is not None:
            from .challenge_pixels import moments

            if args.html:
                raise CaseError("The moments export produces JSON only.")
            print(encode(moments(args.study, args.moments)))
            return 0
        data = analyze(args.study, args.reveal, args.pixels)
        f = data["forecast"]
        page = render_view(data, "challenge") if args.html else ""
        if args.save:
            with args.save.open("x", encoding="utf-8", newline="\n") as out:
                out.write(encode(f) + "\n")
        if args.html:
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(page)
        if args.json:
            print(encode(data))
        else:
            print(len(f["designs"]), "frozen designs ·", f["ranking"]["status"])
            if data["result"]:
                print(data["result"]["visit"], "·", data["result"]["status"])
            print("Conditional comparison only. Keep the report private.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (
        OSError,
        ImportError,
        ValueError,
        ArithmeticError,
        TypeError,
        RuntimeError,
        Warning,
    ) as exc:
        reason = f"Check the host study and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="challenge/2", status="failed", reason=reason)))
    else:
        print("Host comparison failed.", reason, file=sys.stderr)
    return 2
