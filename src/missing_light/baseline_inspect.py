"""Inspect changes on one prepared product without rewriting its measurements."""

from dataclasses import asdict
from decimal import Context, Decimal, localcontext
from statistics import median

from .baseline import Series, Settings
from .evidence import CaseError, Document, Observation
from .linked import Clock

STAGES = ("intact", "positive", "protected")


def inspect(obs: Observation, config: Settings, breaks: list[int], clock: Clock | None) -> Document:
    with localcontext(Context(prec=60)):
        return _inspect(obs, config, breaks, clock)


def _inspect(
    obs: Observation, config: Settings, breaks: list[int], clock: Clock | None
) -> Document:
    rows: list[Document] = []
    cuts = []
    for cadence in breaks:
        if obs.sample(cadence).time is None:
            raise CaseError("A break needs a timed cadence.")
    samples = sorted(
        obs.samples.values(), key=lambda s: (s.time is None, Decimal(s.time or "0"), s.row)
    )
    if samples[0].time is None:
        raise CaseError("No timed samples.")
    origin = Decimal(samples[0].time)
    times: list[float] = []
    flux = []
    usable = []
    protected = set()
    stages = STAGES if clock else STAGES[:2]
    for s in samples:
        row: Document = dict(
            cadence=str(s.cadence),
            row=str(s.row),
            time=s.time,
            quality=str(s.quality),
            flux=s.flux,
            manual_break=s.cadence in breaks,
            segment=None,
            edge=False,
            flag=None,
            event=False,
            omission_ppm=None,
            values=dict.fromkeys(stages),
            day=None,
        )
        rows.append(row)
        if s.time is None:
            continue
        time = Decimal(s.time)
        row["day"] = float(time - origin)
        if row["manual_break"]:
            cuts.append(len(times))
        if clock:
            phase = (time - Decimal(clock.epoch)).remainder_near(Decimal(clock.period))
            row["event"] = abs(phase) * 48 <= Decimal(clock.duration)
            if row["event"]:
                row["distance"] = float(abs(phase))
        if s.quality or s.flux is None:
            continue
        if row["event"]:
            protected.add(len(times))
        times.append(row["day"])
        flux.append(s.flux)
        usable.append(row)
    series = Series.prepare(times, flux, config, tuple(cuts))
    intact, flags, positive, clean = series.initial()
    trends = [intact, clean]
    if clock:
        trends.append(series.fit(positive | protected) if protected - positive else clean)
    omissions = series.fit(set(), omit_self=set(flags)) if flags else intact
    for seg, (a, b) in enumerate(series.segments, 1):
        for i in range(a, b):
            row = usable[i]
            row.update(
                segment=seg,
                flag=flags.get(i),
                edge=min(times[i] - times[a], times[b - 1] - times[i]) < series.radius,
            )
            for name, trend in zip(stages, trends, strict=True):
                level = trend[i]
                if level is not None:
                    row["values"][name] = dict(
                        baseline=level, residual=flux[i] - level, ppm=(flux[i] / level - 1) * 1e6
                    )
            omitted = omissions[i]
            if i in flags and omitted is not None and intact[i] is not None:
                row["omission_ppm"] = (flux[i] / omitted - 1) * 1e6 - row["values"]["intact"]["ppm"]
    common = [r for r in usable if all(r["values"].values()) and r["event"]]
    losses = {
        name: -median(r["values"][name]["ppm"] for r in common) if common else None
        for name in stages
    }
    return dict(
        version="baseline-inspection/1",
        source=obs.fingerprint,
        metadata=obs.metadata,
        settings=asdict(config),
        clock=asdict(clock) if clock else None,
        segments=len(series.segments),
        stages=stages,
        rows=rows,
        usable=len(usable),
        flagged=len(flags),
        positive=len(positive),
        predicted=len(protected),
        common=len(common),
        loss_ppm=losses,
        unsupported={name: sum(r["values"][name] is None for r in usable) for name in stages},
    )
