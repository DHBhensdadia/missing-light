"""Velocity diagnostics and conditional linear fits for a shared Keplerian shape."""

from decimal import Decimal
from math import hypot, sqrt

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, fields, text
from .joint_orbit import DAY, Orbit
from .night_clock import bounded, epoch, items


class Spectra:
    def __init__(self, plan: Document, origin: Decimal):
        self.rows: list[Document] = []
        self.alerts: list[str] = []
        self.extremes = []
        self.columns = []
        self.centres: dict[str, float] = {}
        ids = set()
        labels = set()
        for item in items(plan["instruments"], "spectrographs", 0, 12):
            site = fields(
                item, {"name", "target", "clock", "source", "jitter_ms", "proxy", "observations"}
            )
            if site["target"] != plan["target"] or site["clock"] != "BJD_TDB":
                raise CaseError("Match the spectroscopic target and confirm BJD_TDB.")
            text(site["source"], "velocity provenance", 160)
            label = text(site["name"], "spectrograph", 64)
            if label in labels:
                raise CaseError("Use distinct spectrograph names.")
            labels.add(label)
            jitter = bounded(site["jitter_ms"], "jitter", 0, 1e5)
            proxy = site["proxy"]
            if proxy is not None:
                text(proxy, "activity indicator", 64)
            samples = []
            times = set()
            for value in items(site["observations"], "spectra", 1, 512):
                r = fields(value, {"id", "bjd_tdb", "velocity_ms", "sigma_ms", "activity", "lines"})
                key = text(r["id"], "spectrum identifier", 96)
                epoch(r["bjd_tdb"])
                stamp = Decimal(r["bjd_tdb"])
                if key in ids or stamp in times:
                    raise CaseError("Duplicate spectrum or instrument timestamp.")
                ids.add(key)
                times.add(stamp)
                if r["lines"] not in ("single", "double", "uncertain"):
                    raise CaseError("Describe the observed line system.")
                if proxy is None and r["activity"] is not None:
                    raise CaseError("Name the supplied activity indicator.")
                if proxy is not None:
                    bounded(r["activity"], "activity", -1e8, 1e8)
                bounded(r["velocity_ms"], "barycentric velocity", -1e7, 1e7)
                err = hypot(jitter, bounded(r["sigma_ms"], "velocity error", 0.001, 1e6))
                record = dict(
                    **r, instrument=label, dt_min=float(stamp - origin) * DAY, error_ms=err
                )
                if r["lines"] != "single":
                    self.alerts.append(
                        "Multiple line systems"
                        if r["lines"] == "double"
                        else "Uncertain line identification"
                    )
                    continue
                samples.append(record)
            if not samples:
                continue
            low = min(samples, key=lambda r: r["velocity_ms"])
            high = max(samples, key=lambda r: r["velocity_ms"])
            span = high["velocity_ms"] - low["velocity_ms"]
            sigma = span / hypot(high["error_ms"], low["error_ms"])
            self.extremes.append(
                dict(
                    instrument=label,
                    span_ms=span,
                    significance=sigma,
                    count=len(samples),
                    low=low["id"],
                    high=high["id"],
                )
            )
            if span >= plan["binary_span_ms"] and sigma >= 5:
                self.alerts.append("Large velocity excursion")
            self.rows.extend(samples)
            self.columns.append((label, "offset"))
            if proxy is not None:
                avg = float(np.mean([a["activity"] for a in samples]))
                self.centres[label] = avg
                self.columns.append((label, "activity"))
        if len(self.rows) > 1024:
            raise CaseError("Use at most 1024 single-line spectra.")
        self.t = np.array([a["dt_min"] for a in self.rows], dtype=float)
        self.err = np.array([a["error_ms"] for a in self.rows], dtype=float)
        self.rv = np.array([a["velocity_ms"] for a in self.rows]) / self.err
        self.offsets = self.design(False)
        self.matrix = self.design(True)
        self.inverse = np.linalg.pinv(self.matrix, rcond=1e-10)
        self.base = self.rv - self.matrix @ (self.inverse @ self.rv)
        self.rank = int(np.linalg.matrix_rank(self.matrix)) if self.rows else 0
        if self.rank < len(self.columns):
            self.alerts.append("Activity term is not identifiable")

    def design(self, activity: bool) -> Vector:
        blocks = []
        for label, kind in self.columns:
            row = np.array([r["instrument"] == label for r in self.rows], dtype=float)
            if kind == "activity":
                if not activity:
                    continue
                row = np.array(
                    [
                        r["activity"] - self.centres[label] if r["instrument"] == label else 0.0
                        for r in self.rows
                    ]
                )
            blocks.append(row / self.err)
        return np.column_stack(blocks) if blocks else np.zeros((0, 0))

    def fit(self, orbit: Orbit, x: Vector) -> tuple[Vector, float, float]:
        if not self.rows:
            return self.rv, 0.0, 0.0
        shape = orbit.position(x, self.t)[1] / self.err
        projected = shape - self.matrix @ (self.inverse @ shape)
        norm = float(projected @ projected)
        if norm < 1e-16:
            return self.base, 0.0, 0.0
        amplitude = float(self.base @ projected) / norm
        return self.base - max(0.0, amplitude) * projected, amplitude, 1 / sqrt(norm)

    def inspect(self, orbit: Orbit, x: Vector, extra: float) -> Document:
        flags = list(dict.fromkeys(self.alerts))
        if not self.rows:
            return dict(flags=[*flags, "No usable velocities"], samples=[], extremes=self.extremes)
        z, g = orbit.position(x, self.t)
        phase = ((self.t - x[0]) / orbit.period(x)) % 1
        ordered = np.sort(phase)
        gap = float(np.max(np.diff(np.append(ordered, ordered[0] + 1))))
        resid, k, se = self.fit(orbit, x)
        total = hypot(se, extra)
        coeff = self.inverse @ (self.rv - max(0.0, k) * g / self.err)
        null = np.linalg.pinv(self.offsets)
        uncorrected = g / self.err - self.offsets @ (null @ (g / self.err))
        norm = float(uncorrected @ uncorrected)
        raw = float(uncorrected @ self.rv) / norm if norm > 1e-16 else None
        # Measure leverage relative to a single systemic velocity. A separate
        # zero point can absorb an entire phase when instruments never overlap.
        centred = (g - np.average(g, weights=1 / self.err**2)) / self.err
        full = float(centred @ centred)
        fraction = min(1.0, 1 / (full * se**2)) if full > 1e-16 and se else 0.0
        dof = len(self.t) - self.rank - 1
        chi = float(resid @ resid)
        if dof < 5 or len(self.t) < 8:
            flags.append("Sparse velocity sampling")
        if gap > 0.34 or np.ptp(g) < 1.5:
            flags.append("Missing orbital phases")
        if np.any(z < 1 + x[2]):
            flags.append("Spectrum during transit")
        if fraction < 0.15:
            flags.append("Orbit confounded with activity or instrument")
        if not se or k < 5 * total:
            flags.append("No secure positive semi-amplitude")
        if dof > 0 and (chi > 3 * dof or max(abs(resid)) > 5):
            flags.append("Velocity residual tension")
        rows = []
        for i, r in enumerate(self.rows):
            model = max(0.0, k) * g[i]
            residual = float(resid[i] * self.err[i])
            rows.append(
                dict(
                    **r,
                    phase=float(phase[i]),
                    corrected_ms=float(model + residual),
                    orbital_ms=float(model),
                    residual_ms=residual,
                )
            )
        curve = np.linspace(0, 1, 301)
        return dict(
            flags=flags,
            extremes=self.extremes,
            amplitude_ms=max(0.0, k),
            signed_ms=k if se else None,
            error_ms=total or None,
            fixed_error_ms=se or None,
            without_activity_ms=raw,
            leverage=fraction,
            chi2=chi,
            dof=dof,
            gap=gap,
            chi2_gain=float(self.base @ self.base) - chi,
            offsets=[
                dict(instrument=a, term=b, value=float(v), centre=self.centres.get(a))
                for (a, b), v in zip(self.columns, coeff, strict=True)
            ],
            samples=rows,
            curve=(max(0.0, k) * orbit.position(x, x[0] + curve * orbit.period(x))[1]).tolist(),
        )
