"""Matched, same-cadence comparisons across local baseline and shape assumptions."""

from decimal import Decimal
from math import log
from pathlib import Path

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, fields, text
from .follow_photometry import extract
from .light_shapes import templates
from .night_clock import bounded, epoch, items

SPECIAL = ("Leading tail", "Trailing tail", "Ring", "Extra dip")


class Contest:
    def __init__(self, t: Vector, y: Vector, sigma: float, order: int) -> None:
        self.order = order
        self.x = np.column_stack([t**k for k in range(order + 1)])
        self.y = y
        self.sigma = sigma
        self.choices: dict[str, Document] = {}
        self.counts: dict[str, int] = {}
        self.test("Baseline", {}, None, None)
        resid = y - self.x @ np.linalg.lstsq(self.x, y, rcond=1.0e-8)[0]
        i = int(np.argmin(resid))
        self.test("Impulse", dict(index=i), np.arange(len(t)) == i, None)
        self.counts["Impulse"] = len(t)

    def test(self, name: str, params: Document, a: Vector | None, b: Vector | None) -> None:
        self.counts[name] = self.counts.get(name, 0) + 1
        if a is not None and name != "Impulse" and sum(abs(a) > 0.2) < 3:
            return
        if b is not None and sum(abs(b) > 0.2) < 3:
            return
        x = self.x
        if a is not None:
            x = np.column_stack((x, -a.astype(float)))
        if b is not None:
            x = np.column_stack((x, -b))
        coef, _, rank, s = np.linalg.lstsq(x, self.y, rcond=1e-8)
        if rank != x.shape[1]:
            return
        scale = coef[self.order + 1 :]
        if len(scale) and scale[0] <= 0 and name != "Step":
            return
        if b is not None and name != "Disk and step" and not 0 < scale[1] < scale[0]:
            return
        prediction = x @ coef
        z = (self.y - prediction) / self.sigma
        chi = float(z @ z)
        cost = chi + x.shape[1] * log(len(z))
        if name in self.choices and cost >= self.choices[name]["cost"]:
            return
        se = np.linalg.norm(np.linalg.pinv(x), axis=1) * self.sigma
        reduced = chi / (len(z) - x.shape[1])
        lag = None
        gap = np.diff(self.x[:, 1])
        adjacent = gap < 1.6 * np.median(gap)
        if (
            adjacent.sum() >= 10
            and np.std(z[:-1][adjacent]) > 1.0e-8
            and np.std(z[1:][adjacent]) > 1.0e-8
        ):
            lag = float(np.corrcoef(z[:-1][adjacent], z[1:][adjacent])[0, 1])
        self.choices[name] = dict(
            lag=lag,
            name=name,
            params=params,
            cost=cost,
            chi2=chi,
            reduced=reduced,
            model=prediction.tolist(),
            amplitudes=scale.tolist(),
            errors=(se[self.order + 1 :] * np.sqrt(max(1.0, reduced))).tolist(),
            condition=float(s[0] / s[-1]),
            baseline=coef[: self.order + 1].tolist(),
        )

    def finish(self) -> Document:
        rows = list(self.choices.values())
        for row in rows:
            count = self.counts[row["name"]]
            row.update(trials=count, score=row["cost"] + 2 * log(count))
        rows.sort(key=lambda v: v["score"])
        best = rows[0]
        for v in rows:
            v["delta"] = v["score"] - best["score"]
        precise = bool(best["amplitudes"]) and all(
            abs(v) > 5 * s for v, s in zip(best["amplitudes"], best["errors"], strict=True)
        )
        lead = len(rows) > 1 and rows[1]["delta"] >= 10
        warnings = []
        if not precise:
            warnings.append("Weak or absent amplitude")
        if not lead:
            warnings.append("Competing fit within 10 points")
        if best["reduced"] >= 4:
            warnings.append("Large residual scatter")
        if best["lag"] is None or abs(best["lag"]) >= 0.5:
            warnings.append("Residual correlation high or unresolved")
        return dict(
            warnings=warnings,
            order=self.order,
            rows=rows,
            leader=best["name"],
            clear=not warnings,
        )


def compare(
    table: Document,
    control: Document | None,
    width: float,
    exp: float,
    sigma: float,
    k: float,
    b: float,
) -> Document:
    t = np.asarray(table["times"]) / width
    y = np.asarray(table["ppm"])
    if (
        len(t) < 30
        or min(sum(t < -1.55), sum(t > 1.55), sum(abs(t) < 0.4)) < 5
        or exp / width > 0.2
    ):
        return dict(reason="Insufficient profile or baseline coverage", fits=[], preference=None)
    fits = [Contest(t, y, sigma, i) for i in (1, 2)]
    if control is not None:
        lookup = dict(zip(control["cadences"], control["times"], strict=True))
        if table["cadences"] != control["cadences"] or any(
            abs(lookup[c] - x) > 1.0e-5
            for c, x in zip(table["cadences"], table["times"], strict=True)
        ):
            raise CaseError("Comparison light must cover the same timed cadences.")
        for fit in fits:
            fit.test("Comparison light", {}, np.negative(control["ppm"]), None)
    for name, params, a, second in templates(t, exp / width, k, b):
        for fit in fits:
            fit.test(name, params, a, second)
    outcomes = [fit.finish() for fit in fits]
    same = outcomes[0]["leader"] == outcomes[1]["leader"]
    preference = outcomes[0]["leader"] if same and all(m["clear"] for m in outcomes) else None
    return dict(
        fits=outcomes,
        preference=preference,
        reason=None,
        sensitive=not same or outcomes[0]["clear"] != outcomes[1]["clear"],
    )


def analyze(plan: Document, path: Path) -> Document:
    fields(plan, {"format", "kind", "target", "clock", "visits", "radius_ratio", "impact"})
    k = bounded(plan["radius_ratio"], "radius ratio", 0.02, 0.3)
    b = bounded(plan["impact"], "impact", 0.0, 1 - k)
    visits = []
    seen: set[tuple[str, str]] = set()
    intervals: list[tuple[Decimal, Decimal]] = []
    for entry in items(plan["visits"], "visits", 1, 32):
        v = fields(
            entry,
            {"name", "bjd_tdb", "duration_min", "exposure_s", "noise_ppm", "selection", "control"},
        )
        name = text(v["name"], "visit", 80)
        epoch(v["bjd_tdb"])
        width = bounded(v["duration_min"], "duration", 2, 600)
        exp = bounded(v["exposure_s"], "exposure", 0.1, 3600) / 60
        sigma = bounded(v["noise_ppm"], "noise", 0.01, 1e6)
        obs = dict(v, aperture=plan["target"])
        table = extract(path, v["selection"], obs, plan["kind"])
        if len(table["times"]) > 900:
            raise CaseError("Limit each comparison to 900 exposures.")
        when = Decimal(v["bjd_tdb"])
        lo, hi = [when + Decimal(str(t)) / 1440 for t in table["limits_min"]]
        if any(lo < end and hi > start for start, end in intervals):
            raise CaseError("Do not overlap the declared visits.")
        intervals.append((lo, hi))
        keys = {
            ("name", name),
            ("observation", table["observation"]),
            ("table", table["table_sha256"]),
        }
        if table["upstream"]:
            keys.add(("source", table["upstream"]))
        if keys & seen:
            raise CaseError("Use independent products and labels for repeat visits.")
        seen.update(keys)
        control = None
        if v["control"] is not None:
            channel = fields(v["control"], {"target", "selection"})
            target = text(channel["target"], "comparison target", 120)
            if target == plan["target"]:
                raise CaseError("Use another target for the comparison.")
            control = extract(path, channel["selection"], dict(obs, aperture=target), plan["kind"])
        result = compare(table, control, width, exp, sigma, k, b)
        visits.append(dict(name=name, table=table, control=control, **result))
    repeated = []
    for label in SPECIAL:
        support = [v["name"] for v in visits if v["preference"] == label]
        if len(support) >= 2:
            repeated.append(dict(name=label, visits=support))
    return dict(visits=visits, repeated=repeated)
