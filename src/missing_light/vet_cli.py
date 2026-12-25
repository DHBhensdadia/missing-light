"""Audit a candidate clock against eclipses, stellar modulation and disturbances."""

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from .evidence import CaseError, Document, decimal_days, encode, integer
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("spec", type=Path, help="prepared periodic-search specification")
    parser.add_argument("--clock", nargs=3, required=True, metavar=("JD_TDB", "DAYS", "HOURS"))
    parser.add_argument("--origin", choices=("fixed", "searched", "unknown"), default="unknown")
    parser.add_argument(
        "--period-error", type=float, default=0.0, help="one standard error in days"
    )
    parser.add_argument("--rotation-days", type=float, help="trial stellar rotation period")
    parser.add_argument("--assumptions", type=Path, help="physical host scenarios")
    parser.add_argument("--trials", type=int, default=99, help="replays per noise family")
    parser.add_argument(
        "--blocks", type=int, nargs="+", default=[4, 12, 36], help="block sizes in samples"
    )
    parser.add_argument("--seed", type=int, default=1771)
    parser.add_argument("--html", type=Path)
    parser.add_argument("--json", action="store_true")


def analyze(
    path: Path,
    clock: list[str],
    *,
    origin: str = "unknown",
    error: float = 0.0,
    rotation: float | None = None,
    assumptions: Path | None = None,
    trials: int = 99,
    blocks: list[int] | None = None,
    seed: int = 1771,
) -> Document:
    from .periodic_inputs import load
    from .physical_events import collect
    from .reliability_search import blocks_checked
    from .vet_events import measure
    from .vet_evidence import evolution, explain, sizes
    from .vet_scan import scan
    from .vet_variability import compare

    blocks = [4, 12, 36] if blocks is None else blocks
    blocks_checked(blocks)
    integer(trials, "trials", 39, 999)
    integer(seed, "seed")
    data = load(path)
    if len(data.rows) < 12:
        raise CaseError("Supply at least twelve usable exposures.")
    epoch = float(Decimal(decimal_days(clock[0], "JD TDB")) - Decimal(data.origin))
    period, width = map(float, clock[1:])
    if (
        not 0.05 <= period <= 1000
        or not 0.01 <= width <= 240
        or period <= width / 6
        or not 0 <= error < period / 3
        or origin not in ("fixed", "searched", "unknown")
        or (rotation is not None and not 0.05 <= rotation <= 10000)
    ):
        raise CaseError("Check period, duration, period error, origin and rotation days.")
    events, audit = collect(data, epoch, period, width)
    local = measure(events, width, period, error, rotation)
    variability = compare(data, epoch, period, width, rotation, local["visits"])
    variability["evolution"] = evolution(local["visits"])
    orbit = scan(data, epoch, period, width, trials, blocks, seed)
    hosts = sizes(data, path, clock, assumptions, origin)
    status = (
        "no complete windows"
        if not local["visits"]
        else "one complete window"
        if len(local["visits"]) == 1
        else "conditional comparison"
    )
    return dict(
        version="vet/1",
        status=status,
        target=data.target,
        specification=data.spec,
        sectors=data.sectors,
        origin=data.origin,
        coverage=audit,
        seed=seed,
        trials=trials,
        blocks=blocks,
        clock=dict(
            epoch=clock[0],
            period_days=period,
            hours=width,
            origin=origin,
            error_days=error,
            rotation_days=rotation,
        ),
        local=local,
        variability=variability,
        scan=orbit,
        sizes=hosts,
        explanations=explain(local, orbit, variability, rotation),
    )


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        d = analyze(
            args.spec,
            args.clock,
            origin=args.origin,
            error=args.period_error,
            rotation=args.rotation_days,
            assumptions=args.assumptions,
            trials=args.trials,
            blocks=args.blocks,
            seed=args.seed,
        )
        if args.html:
            page = render_view(d, "vet")
            with args.html.open("x", encoding="utf-8", newline="\n") as output:
                output.write(page)
        if args.json:
            print(encode(d))
        else:
            print("Transit vetting ·", d["status"], "·", args.origin, "clock")
            for r in d["explanations"]:
                print(r["name"], "·", r["support"], r["tension"], r["next"])
            print("Host comparison ·", d["sizes"]["status"])
            print("No mass or validation inferred. Keep observation reports private.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (OSError, ImportError, ValueError, ArithmeticError, TypeError) as exc:
        reason = f"Check inputs and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="vet/1", status="failed", reason=reason)))
    else:
        print("Vetting failed.", reason, file=sys.stderr)
    return 2
