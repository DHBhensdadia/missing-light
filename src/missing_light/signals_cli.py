"""Explore a field's shared exposure warnings and possible ephemeris copies."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode, integer
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("study", type=Path, help="field study JSON with clocks and observations")
    parser.add_argument("--trials", type=int, default=199, help="replays per comparison")
    parser.add_argument("--seed", type=int, default=9049)
    parser.add_argument("--html", type=Path)
    parser.add_argument("--json", action="store_true")


def analyze(path: Path, trials: int = 199, seed: int = 9049) -> Document:
    from .signal_detector import survey, trace
    from .signal_inputs import load
    from .signal_links import compare
    from .signal_visits import visits

    integer(trials, "trials", 39, 999)
    integer(seed, "seed")
    settings, series, sky, clocks = load(path)
    candidates = [r for r in clocks if not r["known"]]
    traces = [trace(s, settings["bin_minutes"] / 1440) for s in series]
    detectors = survey(traces, candidates, sky, settings, trials, seed)
    windows = visits(traces, candidates, detectors, settings["radius_arcsec"])
    links = compare(clocks, series, sky, windows, settings, trials, seed + 1)
    return dict(
        version="signals/1",
        settings=settings,
        trials=trials,
        seed=seed,
        sky=sky,
        series=[s.info for s in series],
        clocks=clocks,
        detectors=detectors,
        visits=windows,
        links=links,
        status="field comparison" if series else "clocks only",
    )


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        d = analyze(args.study, args.trials, args.seed)
        if args.html:
            page = render_view(d, "signals")
            with args.html.open("x", encoding="utf-8", newline="\n") as output:
                output.write(page)
        if args.json:
            print(encode(d))
        else:
            print("Shared signals ·", d["status"])
            for det in d["detectors"]:
                print(
                    det["detector"], "· peak", det["maximum"], "of", len(det["cells"]), "sky groups"
                )
            for v in d["visits"]:
                print(v["id"], v["cycle"], "·", v["state"])
            for p in d["links"]["pairs"]:
                if p["state"] == "compatible":
                    print(
                        p["fast"],
                        p["slow"],
                        "·",
                        p["multiple"],
                        "to 1 ·",
                        round(p["arcsec"], 2),
                        "arcsec",
                    )
            print("Possible families", len(d["links"]["groups"]))
            print("No source assigned or signals removed. Keep the report private.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (OSError, ImportError, ValueError, ArithmeticError, TypeError) as exc:
        reason = f"Check inputs and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="signals/1", status="failed", reason=reason)))
    else:
        print("Field comparison failed.", reason, file=sys.stderr)
    return 2
