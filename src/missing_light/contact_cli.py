"""Measure local transit contacts, depth and a conditional linear clock."""

import argparse
import sys
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from .evidence import CaseError, Document, decimal_days, encode
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("spec", type=Path, help="prepared visits and period bounds")
    parser.add_argument(
        "--clock",
        required=True,
        nargs=3,
        metavar=("JD_TDB", "DAYS", "HOURS"),
        help="trial epoch, period and total duration",
    )
    parser.add_argument(
        "--origin",
        choices=("fixed", "searched", "unknown"),
        default="unknown",
        help="how the trial clock was chosen",
    )
    parser.add_argument(
        "--flux-state",
        choices=("auto", "unknown", "aperture", "corrected"),
        default="auto",
        help="crowding correction history",
    )
    parser.add_argument(
        "--host-fraction",
        type=float,
        nargs=2,
        metavar=("FRACTION", "ERROR"),
        help="constant host share of aperture flux and its standard error",
    )
    parser.add_argument("--html", type=Path, help="new offline report")
    parser.add_argument("--json", action="store_true", help="include all measurements and fits")


def analyze(
    path: Path,
    clock: list[str],
    origin: str = "unknown",
    state: str = "auto",
    host: list[float] | None = None,
) -> Document:
    from .contact_clock import clocks, pool
    from .contact_events import Flux, series
    from .periodic_inputs import load

    data = load(path)
    epoch = float(Decimal(decimal_days(clock[0], "JD TDB")) - Decimal(data.origin))
    period, hours = map(float, clock[1:])
    if (
        not 0.05 <= period <= 1000
        or not 0.01 <= hours <= 240
        or period <= hours / 6
        or origin not in ("fixed", "searched", "unknown")
    ):
        raise CaseError("Check the trial clock. Use a period longer than four durations.")
    flux = Flux.resolve(data.sectors[0]["column"], state, host)
    events = series(data, epoch, period, hours, flux)
    aggregate = pool(events, flux)
    clock_fit = clocks(data, events, hours)
    return dict(
        version="contacts/1",
        target=data.target,
        specification=data.spec,
        origin=data.origin,
        sectors=data.sectors,
        rows=data.rows,
        flux=asdict(flux),
        period_bounds=data.limits.periods,
        trial=dict(epoch=clock[0], period_days=period, hours=hours, origin=origin),
        events=events,
        aggregate=aggregate,
        clock=clock_fit,
        status="measured" if aggregate else "no supported measurement",
    )


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        d = analyze(args.spec, args.clock, args.origin, args.flux_state, args.host_fraction)
        if args.html:
            report = render_view(d, "contacts")
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(report)
        if args.json:
            print(encode(d))
        else:
            print("Transit measurement", d["status"], "·", d["trial"]["origin"], "clock")
            for e in d["events"]:
                print("Cycle", e["cycle"], e["status"], e["timing"]["jd"] if e["timing"] else "")
            if a := d["aggregate"]:
                for label, value in a["depth"].items():
                    if value:
                        print(
                            label,
                            "depth",
                            round(value["ppm"], 2),
                            "+/-",
                            round(value["error_ppm"], 2),
                            "ppm",
                        )
                print("Conditional S/N", round(a["snr"], 2))
            print("Ephemeris", d["clock"]["status"])
            if fit := d["clock"]["primary"]:
                print("Period", fit["period_days"], "+/-", fit["sigma_days"], "days")
            print("Descriptive fits only. Keep observation reports private.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (OSError, ImportError, ValueError, ArithmeticError, TypeError) as exc:
        reason = f"Check inputs and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="contacts/1", status="failed", reason=reason)))
    else:
        print("Measurement failed.", reason, file=sys.stderr)
    return 2
