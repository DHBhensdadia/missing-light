"""Evaluate trial companions only inside the measured contrast segments."""

import numpy as np

from .evidence import CaseError, Document, fields, text
from .night_clock import bounded, items


def imaging(raw: object) -> Document | None:
    if raw is None:
        return None
    study = fields(
        raw,
        {
            "source",
            "target",
            "band",
            "segments",
            "completeness",
            "trials",
            "signal_band",
            "depth_ppm",
        },
    )
    for k in ("source", "band", "signal_band"):
        text(study[k], k, 120)
    depth = bounded(study["depth_ppm"], "observed depth", 0.001, 1e6)
    completeness = bounded(study["completeness"], "completeness", 0, 1)
    domains = []
    previous = -1.0
    for segment in items(study["segments"], "contrast segments", 1, 64):
        points = []
        for row in items(segment, "measured contrast points", 2, 1024):
            r, d = items(row, "arcsec and magnitude", 2, 2)
            sep = bounded(r, "separation", 0, 1000)
            if sep <= previous:
                raise CaseError("Provide strictly ordered disjoint imaging segments.")
            previous = sep
            points.append([sep, bounded(d, "limiting contrast", -10, 50)])
        domains.append(np.array(points))
    trials = []
    seen = set()
    for entry in items(study["trials"], "companion trials", 1, 2000):
        t = fields(entry, {"name", "arcsec", "contrasts", "weight"})
        name = text(t["name"], "trial", 80)
        if name in seen:
            raise CaseError("Use distinct trial labels.")
        seen.add(name)
        radius = bounded(t["arcsec"], "separation", 0, 1e5)
        weight = bounded(t["weight"], "population weight", 1e-10, 1e10)
        if not isinstance(t["contrasts"], dict):
            raise CaseError("Supply measured or predicted contrasts by filter.")
        for b, v in t["contrasts"].items():
            text(b, "filter", 80)
            bounded(v, "magnitude difference", -30, 60)
        limit = next(
            (
                float(np.interp(radius, s[:, 0], s[:, 1]))
                for s in domains
                if s[0, 0] <= radius <= s[-1, 0]
            ),
            None,
        )
        delta = t["contrasts"].get(study["band"])
        signal = t["contrasts"].get(study["signal_band"])
        maximum = None if signal is None else 1e6 / (1 + 10 ** (0.4 * signal))
        if limit is None:
            state = "Outside coverage"
        elif delta is None:
            state = "Unknown colour"
        elif delta > limit:
            state = "Below sensitivity"
        else:
            state = "Within sensitivity"
        remaining = weight * (1 - completeness if state == "Within sensitivity" else 1)
        trials.append(
            dict(
                **t,
                status=state,
                limit_mag=limit,
                delta_mag=delta,
                max_depth_ppm=maximum,
                can_mimic=None if maximum is None else maximum >= depth,
                remaining=remaining,
            )
        )
    total = sum(t["weight"] for t in trials)
    return dict(
        trials=trials,
        total=total,
        remaining=sum(t["remaining"] for t in trials),
        uncovered=sum(
            t["weight"] for t in trials if t["status"] in ("Outside coverage", "Unknown colour")
        ),
        possible=sum(t["remaining"] for t in trials if t["can_mimic"] is not False),
    )
