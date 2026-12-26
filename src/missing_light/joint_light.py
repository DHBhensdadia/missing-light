"""Integrate each passband at its own exposure midpoints and fit local baselines."""

from decimal import Decimal
from math import hypot
from pathlib import Path

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, fields, text
from .follow_photometry import extract
from .joint_orbit import DAY, Orbit
from .night_clock import bounded, epoch, items
from .physical_disk import intensity


class Visit:
    def __init__(self, v: Document, table: Document, start: float):
        self.v, self.table, self.start = v, table, start
        self.t = np.array(table["times"])
        self.y = np.array(table["ppm"])
        if len(self.t) < 12 or len(self.t) > 600:
            raise CaseError("Select 12 to 600 usable integrations in each transit window.")
        exp = v["exposure_s"] / 60
        # Average the instantaneous, limb-darkened signal across each exposure.
        nodes, weights = np.polynomial.legendre.leggauss(11 if exp > 5 else 5)
        self.grid = self.t[:, None] + start + nodes * exp / 2
        self.weights = weights / 2
        self.law = intensity(np.array([v["limb_q"]]))[0]
        self.trend = np.column_stack([np.ones(len(self.t)), self.t / np.ptp(self.t)])
        self.white = None
        if v["red_ppm"]:
            corr = np.exp(-abs(self.t[:, None] - self.t) / v["decay_min"])
            cov = v["white_ppm"] ** 2 * np.eye(len(self.t)) + v["red_ppm"] ** 2 * corr
            self.white = np.linalg.inv(np.linalg.cholesky(cov))
        self.basis = self.whiten(self.trend)
        self.inverse = np.linalg.pinv(self.basis)
        self.data = self.project(self.y)

    def whiten(self, values: Vector) -> Vector:
        if self.white is None:
            return np.asarray(values / self.v["white_ppm"])
        return np.asarray(self.white @ values)

    def project(self, values: Vector) -> Vector:
        r = self.whiten(values)
        return r - self.basis @ (self.inverse @ r)

    def solve(self, loss: Vector) -> tuple[Vector, float]:
        # Profile the host light fraction with a Gaussian measurement and physical bounds.
        h = self.project(loss)
        mean, sd = self.v["share"], self.v["share_sigma"]
        f = mean
        if sd:
            f = float(np.clip((mean - sd**2 * (h @ self.data)) / (1 + sd**2 * (h @ h)), 0.0, 1.0))
        residual = self.data + f * h
        return np.append(residual, (f - mean) / sd if sd else 0.0), f

    def profile(self, orb: Orbit, x: Vector) -> Vector:
        return orb.loss(x, self.grid, self.law, self.weights)

    def inspect(self, orb: Orbit, x: Vector, cycle: int) -> Document:
        y = self.profile(orb, x)
        shift = orb.period(x) * cycle + x[0] - self.start
        projected = self.project(y)
        den = float(projected @ projected)
        res, share = self.solve(y)
        baseline = self.trend @ (self.inverse @ self.whiten(self.y + share * y))
        nom = self.v["share"]
        scale = -float(projected @ self.data) / den / nom if den > 1e-14 else None
        err = hypot(1 / np.sqrt(den), self.v["share_sigma"]) / nom if scale is not None else None
        mid = self.t - shift
        before, after = [int(np.sum((y == 0) & (mid * s > 0))) for s in (-1, 1)]
        inside = int(np.sum(y > 0.5 * max(y)))
        flags = []
        if min(before, after, inside) < 3 or scale is None:
            flags.append("Incomplete transit or baseline")
        elif err is not None and scale < 3 * err:
            flags.append("Weak transit evidence")
        if share == 0 or (self.v["share_sigma"] and abs(res[-1]) > 4):
            flags.append("Host fraction tension")
        if float(res @ res) > 3 * (len(y) - 2):
            flags.append("Flux residual tension")
        return dict(
            id=self.v["id"],
            band=self.v["band"],
            mission=self.v["mission"],
            cycle=cycle,
            shift_min=shift,
            scale=scale,
            scale_error=err,
            flags=flags,
            counts=[before, inside, after],
            share=share,
            chi2=float(res @ res),
            observed_ppm=(self.y - baseline).tolist(),
            model_ppm=(-share * y).tolist(),
            residual_ppm=(self.y - baseline + share * y).tolist(),
            depth_ppm=float(max(y) * share),
        )


def colours(visits: list[Document]) -> Document:
    bands = []
    for band in sorted({r["band"] for r in visits}):
        group = [r for r in visits if r["band"] == band and r["scale"] is not None]
        if not group:
            continue
        w = np.array([1 / r["scale_error"] ** 2 for r in group])
        y = np.array([r["scale"] for r in group])
        avg = float(np.average(y, weights=w))
        chi = float(w @ (y - avg) ** 2)
        bands.append(
            dict(
                band=band,
                count=len(group),
                scale=avg,
                chi2=chi,
                error=float(np.sqrt(max(1.0, chi / max(1, len(group) - 1)) / w.sum())),
            )
        )
    pairs = []
    for i, a in enumerate(bands):
        for b in bands[i + 1 :]:
            diff = a["scale"] - b["scale"]
            err = hypot(a["error"], b["error"])
            pairs.append(
                dict(first=a["band"], second=b["band"], difference=diff, error=err, z=diff / err)
            )
    flags = []
    if any(abs(p["z"]) >= 3 for p in pairs):
        flags.append("Passband depth tension")
    if any(a["chi2"] > 9 * (a["count"] - 1) for a in bands if a["count"] > 1):
        flags.append("Changing depth in one band")
    return dict(bands=bands, pairs=pairs, flags=flags)


def collect(plan: Document, path: Path) -> tuple[list[Visit], Decimal]:
    visits = []
    prior: set[tuple[str, str]] = set()
    ids = set()
    times = []
    total = 0
    for raw in items(plan["visits"], "photometry windows", 2, 12):
        v = fields(
            raw,
            {
                "id",
                "mission",
                "band",
                "target",
                "clock",
                "bjd_tdb",
                "limb_q",
                "share",
                "share_sigma",
                "exposure_s",
                "white_ppm",
                "red_ppm",
                "decay_min",
                "selection",
            },
        )
        if v["clock"] != "BJD_TDB" or v["target"] != plan["target"]:
            raise CaseError("Match targets and verify each clock as BJD_TDB.")
        for k in ("mission", "band", "id"):
            text(v[k], k, 80)
        if v["id"] in ids:
            raise CaseError("Use unique visit names.")
        ids.add(v["id"])
        epoch(v["bjd_tdb"])
        for k, lo, hi in [
            ("share", 0.001, 1),
            ("share_sigma", 0, 0.5),
            ("exposure_s", 0.1, 3600),
            ("white_ppm", 0.01, 1e6),
            ("red_ppm", 0, 1e6),
            ("decay_min", 0.01, 1e5),
        ]:
            bounded(v[k], k, lo, hi)
        for q in items(v["limb_q"], "quadratic limb law", 2, 2):
            bounded(q, "limb parameter", 0, 1)
        data = extract(path, v["selection"], dict(v, aperture=v["target"]), plan["kind"])
        keys = {
            (source, c)
            for source in (
                data["upstream"],
                data["table_sha256"],
                "observation:" + data["observation"],
            )
            if source
            for c in data["cadences"]
        }
        if prior.intersection(keys):
            raise CaseError("A selected exposure occurs in multiple visits.")
        prior.update(keys)
        total += len(data["times"])
        if total > 3000:
            raise CaseError("Limit the joint selection to 3000 integrations.")
        times.append(Decimal(v["bjd_tdb"]))
        if len(times) > 1 and times[-1] < times[-2]:
            raise CaseError("List visits in chronological order.")
        visits.append(Visit(v, data, float(times[-1] - times[0]) * DAY))
    if times[-1] == times[0]:
        raise CaseError("Supply distinct transit epochs to measure a period.")
    return visits, times[0]
