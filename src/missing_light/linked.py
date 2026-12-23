"""Link a case revision to a supplied periodic clock without editing the case."""

import argparse
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal, localcontext
from pathlib import Path
from statistics import mean, median

from .evidence import CaseError, Document, Observation, decimal_days, digest, encode
from .inspection import render
from .investigation import _findings
from .journal import transaction
from .measurement import Window, compute

BINS = 64
MAX_EVENTS = 256


@dataclass(frozen=True)
class Clock:
    epoch: str
    period: str
    duration: str
    minimum: int = 10

    def __post_init__(self) -> None:
        Window(self.epoch, self.duration, 0, minimum=self.minimum)
        period = Decimal(decimal_days(self.period, "period in days"))
        with localcontext(Context(prec=60)):
            if period * 24 <= Decimal(self.duration) * 4:
                raise CaseError("Period must exceed four durations to separate comparison bands.")


def _floor(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def _place(obs: Observation, mask: Document, clock: Clock) -> tuple[list[Document], list[Document]]:
    epoch, period, duration = map(Decimal, (clock.epoch, clock.period, clock.duration))
    timed = sorted(
        (Decimal(s.time), s.row, s.cadence) for s in obs.samples.values() if s.time is not None
    )
    if not timed:
        raise CaseError("No timed samples. Check the input time column.")
    start, stop = timed[0][0], timed[-1][0]
    first = int(((start - epoch) / period).to_integral_value(rounding=ROUND_CEILING))
    last = _floor((stop - epoch) / period)
    if last - first + 1 > MAX_EVENTS:
        raise CaseError(f"More than {MAX_EVENTS} events. Check the period or narrow the input.")
    events: list[Document] = [
        dict(cycle=str(i), center=format(epoch + period * i, "f"), indices=[])
        for i in range(first, last + 1)
    ]
    rows: list[Document] = []
    for t, _, cadence in timed:
        sample = obs.sample(cadence)
        # Nearest centre, ties to the later event, including before epoch zero.
        cycle = _floor((t - epoch) / period + Decimal("0.5"))
        delta = t - epoch - cycle * period
        hours = delta * 24
        reasons = []
        if sample.quality:
            reasons.append(f"Flag {sample.quality}")
        if sample.flux is None:
            reasons.append("Missing flux")
        if str(cadence) in mask:
            reasons.append("Manual mask · " + mask[str(cadence)])
        row = dict(
            cadence=str(cadence),
            row=str(sample.row),
            time=sample.time,
            x=float((t - start) / (stop - start)) if start != stop else 0.5,
            hours=str(hours),
            phase=float(delta / period),
            cycle=str(cycle),
            flux=sample.flux,
            quality=str(sample.quality),
            excluded=reasons,
        )
        if first <= cycle <= last and abs(hours) <= 2 * duration:
            events[cycle - first]["indices"].append(len(rows))
            row.update(offset=float(hours / duration))
        rows.append(row)
    return rows, events


def _measure(
    obs: Observation, mask: Document, clock: Clock, event: Document, rows: list[Document]
) -> dict[int, float]:
    """Each sample can enter at most one window. Preserve the existing support rule."""
    subset = [rows[i] for i in event["indices"]]
    samples = {int(r["cadence"]): obs.sample(int(r["cadence"])) for r in subset}
    window = Window(event["center"], clock.duration, 0, minimum=clock.minimum)
    result = compute(Observation(obs.fingerprint, obs.metadata, samples), mask, window)
    event.update(
        counts=result["counts"],
        status=result["status"],
        rejected=sum(bool(r["excluded"]) for r in subset),
    )
    levels = {c: band for band, members in result["members"].items() for c in members}
    for row in subset:
        row["band"] = levels.get(int(row["cadence"]))
    if result["status"] != "measured":
        return {}
    medians = {
        key: median([r["flux"] for r in subset if r["band"] == key])
        for key in ("pre", "center", "post")
    }
    base = (medians["pre"] + medians["post"]) / 2
    event.update(baseline=base, core=medians["center"], loss=result["loss_ppm"])
    bins: dict[int, list[float]] = defaultdict(list)
    duration = Decimal(clock.duration)
    for r in subset:
        if r["excluded"]:
            continue
        hours = Decimal(r["hours"])
        model = medians["center"] if abs(hours) <= duration / 2 else base
        relative = (r["flux"] / base - 1) * 1e6
        residual = ((r["flux"] - model) / base) * 1e6
        if not all(map(math.isfinite, (relative, residual))):
            raise CaseError("Relative flux overflow. Check the baseline and units.")
        index = min(BINS - 1, _floor((hours / duration + 2) * BINS / 4))
        r.update(relative=relative, model=model, residual=residual, bin=index)
        bins[index].append(relative)
    return {index: mean(values) for index, values in bins.items()}


def _profiles() -> list[Document]:
    """Transcribed values and synthetic exposure means of symmetric trapezoids."""
    profiles = []
    for base, depth, total, slope, flat in (
        (1.000259, 14618.6, 2.633, 0.444, 1.745),
        (0.998898, 14330.5, 3.752, 1.433, 0.886),
    ):
        a, b = total / 2, flat / 2

        # Antiderivative of the unit trapezoid, using four linear hinges.
        def area(t: float, a: float = a, b: float = b, slope: float = slope) -> float:
            return (
                max(t + a, 0) ** 2 - max(t + b, 0) ** 2 - max(t - b, 0) ** 2 + max(t - a, 0) ** 2
            ) / (2 * slope)

        means = []
        for i in range(-5, 6):
            t = i / 2
            fraction = min(1.0, max(0.0, (area(t + 0.25) - area(t - 0.25)) * 2))
            means.append([t, -depth * fraction])
        profiles.append(
            dict(
                base=base,
                depth=depth,
                total=total,
                slope=slope,
                flat=flat,
                contacts=[-a, -b, b, a],
                means=means,
            )
        )
    return profiles


def snapshot(path: Path, revision: int, clock: Clock, *, simulated: bool = False) -> Document:
    with transaction(path) as tx:
        case = tx.get(1, "case").data
        selection = tx.get(revision, "revision").data
        obs = tx.load(selection["input"])
        reviews = [run for run in _findings(tx, revision) if run["reviews"]]
    with localcontext(Context(prec=60)):
        rows, events = _place(obs, selection["mask"], clock)
        bins: dict[int, list[float]] = defaultdict(list)
        for event in events:
            for i, value in _measure(obs, selection["mask"], clock, event, rows).items():
                bins[i].append(value)
    proposed = [
        dict(signal, events=[str(c) for c in signal["events"]]) for signal in selection["signals"]
    ]
    data = dict(
        case=case,
        revision=revision,
        reason=selection["reason"],
        signals=proposed,
        reviews=reviews,
        fingerprint=obs.fingerprint,
        meta=obs.metadata,
        simulated=simulated,
        epoch=clock.epoch,
        period=clock.period,
        duration=clock.duration,
        minimum=clock.minimum,
        rows=rows,
        events=events,
        untimed=len(obs.samples) - len(rows),
        profiles=_profiles(),
        folded=[
            dict(value=mean(bins[i]), count=len(bins[i])) if bins[i] else None for i in range(BINS)
        ],
    )
    return dict(data, key=digest(encode(data).encode()))


def configure(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("case", type=Path, help="local case database")
    cmd.add_argument("--revision", type=int, required=True)
    cmd.add_argument("--epoch", required=True, help="predicted centre in TDB offset days")
    cmd.add_argument("--period-days", required=True)
    cmd.add_argument("--duration-hours", required=True)
    cmd.add_argument("--minimum", type=int, default=10, help="samples per band (default 10)")
    cmd.add_argument("--simulated", action="store_true", help="label simulated observations")
    cmd.add_argument("--output", type=Path, required=True, help="new private .html report")


def run(args: argparse.Namespace) -> int:
    try:
        if args.output.suffix.lower() != ".html":
            raise CaseError("Choose a new .html file.")
        clock = Clock(args.epoch, args.period_days, args.duration_hours, args.minimum)
        data = snapshot(args.case, args.revision, clock, simulated=args.simulated)
        content = render(data, linked=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            output.write(content)
        print(f"Saved {len(data['events'])} predicted windows. Keep the report private.")
        return 0
    except FileExistsError:
        print("Output exists. Choose a new .html file.", file=sys.stderr)
    except CaseError as error:
        print(f"Investigation error: {error}", file=sys.stderr)
    except (ImportError, OSError) as error:
        print(
            f"Investigation failed ({type(error).__name__}). Check files and run doctor.",
            file=sys.stderr,
        )
    return 2
