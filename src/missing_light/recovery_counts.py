"""Count outcomes on their actual sampling units, phases or complete surveys."""

import math
from statistics import fmean, stdev

from .evidence import CaseError, Document, fields, integer, text
from .pixel_inputs import bounded
from .reference import rows

STAGES = (
    "geometry",
    "coverage",
    "control",
    "cleaning",
    "search",
    "host",
    "classification",
    "ranking",
)
MIN_DRAWS = 8


def fraction(hits: int, total: int) -> Document:
    """Wilson 95% limits for independent draws conditional on one fixed background."""
    out: Document = dict(hits=hits, total=total, rate=None, interval=None)
    if total >= MIN_DRAWS:
        z = 1.95996398454
        p = hits / total
        center = (hits + z * z / 2) / (total + z * z)
        half = z * math.sqrt(hits * (1 - p) + z * z / 4) / (total + z * z)
        out.update(
            rate=p,
            interval=[0.0 if hits == 0 else center - half, 1.0 if hits == total else center + half],
        )
    return out


def flow(draws: list[Document]) -> list[Document]:
    left = len(draws)
    result = []
    for stage in STAGES:
        lost = sum(d["stop"] == stage for d in draws)
        result.append(dict(stage=stage, lost=lost, entered=left, passed=left - lost))
        left -= lost
    if left != sum(d["stop"] == "recovered" for d in draws):
        raise CaseError("Unaccounted injection.")
    return result


def summarize(draws: list[Document]) -> Document:
    route = flow(draws)
    kept = route[-1]["passed"]
    eligible = route[2]["passed"]
    return dict(
        total=fraction(kept, len(draws)),
        detection=fraction(route[4]["passed"], len(draws)),
        eligible=fraction(kept, eligible),
        flow=route,
        draws=draws,
    )


def _counts(samples: list[int]) -> Document:
    return dict(
        mean=fmean(samples),
        standard_error=stdev(samples) / math.sqrt(len(samples)),
        counts=samples,
        any_alert=fraction(sum(x > 0 for x in samples), len(samples)),
    )


def survey(spec: object, sector: int) -> Document | None:
    """Collapse copies only within each survey. Regime counts need not add."""
    if spec is None:
        return None
    data = fields(spec, {"source", "sector", "thresholds", "searches", "replicas"})
    source = text(data["source"], "null generation and grouping protocol")
    if integer(data["sector"], "sector", 1) != sector:
        raise CaseError("Null survey must cover the same sector.")
    cuts = [bounded(v, "threshold", 1e-6, 1e6) for v in rows(data["thresholds"], "thresholds")]
    if not 1 <= len(cuts) <= 16 or sorted(set(cuts)) != cuts:
        raise CaseError("Provide one to sixteen increasing survey thresholds.")
    roster: dict[str, str] = {}
    for item in rows(data["searches"], "searches"):
        slot = fields(item, {"id", "regime"})
        key = text(slot["id"], "search ID", 80)
        if key in roster:
            raise CaseError("Duplicate survey search.")
        roster[key] = text(slot["regime"], "regime", 60)
    regimes = sorted(set(roster.values()))
    if not roster or len(regimes) > 16:
        raise CaseError("Supply a survey roster with one to sixteen regimes.")
    replicas: dict[str, dict[str, tuple[str, float]]] = {}
    for item in rows(data["replicas"], "replicas"):
        replica = fields(item, {"id", "peaks"})
        name = text(replica["id"], "replicate ID", 80)
        if name in replicas:
            raise CaseError("Duplicate survey replica.")
        peaks: dict[str, tuple[str, float]] = {}
        for entry in rows(replica["peaks"], "peaks"):
            peak = fields(entry, {"search", "event", "score"})
            key = text(peak["search"], "search ID", 80)
            if key in peaks or key not in roster:
                raise CaseError("Each roster search must appear once per replica.")
            score = bounded(peak["score"], "maximum score", 0, 1e9)
            peaks[key] = (text(peak["event"], "shared event ID", 80), score)
        if roster.keys() != peaks.keys():
            raise CaseError("Missing null searches. Include zero maxima.")
        replicas[name] = peaks
    if not MIN_DRAWS <= len(replicas) <= 4096:
        raise CaseError("Supply 8 to 4096 independent complete null surveys.")
    groups = []
    for regime in [None, *regimes]:
        keys = [k for k in roster if regime is None or roster[k] == regime]
        estimates = []
        for cut in cuts:
            raw, unique = [], []
            for peaks in replicas.values():
                events = [peaks[k][0] for k in keys if peaks[k][1] >= cut]
                raw.append(len(events))
                unique.append(len(set(events)))
            estimates.append(dict(threshold=cut, raw=_counts(raw), unique=_counts(unique)))
        groups.append(dict(regime=regime, searches=len(keys), estimates=estimates))
    return dict(source=source, sector=sector, replicas=list(replicas), groups=groups)
