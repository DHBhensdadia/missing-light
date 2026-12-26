"""Site arrival, projected sky and continuous intersections between sampled points."""

import re
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from itertools import pairwise
from math import ceil
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from astropy.coordinates import AltAz, EarthLocation, get_body, get_sun  # type: ignore[import-untyped]
from astropy.time import Time, TimeDelta  # type: ignore[import-untyped]

from .activity import Vector
from .evidence import CaseError, Document, fields, text
from .night_clock import bounded, items, threshold


def timezone(name: str) -> ZoneInfo:
    if not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", name):
        raise CaseError("Use an IANA zone name.")
    try:
        with files("tzdata").joinpath("zoneinfo", *name.split("/")).open("rb") as f:
            return ZoneInfo.from_file(f, key=name)
    except (OSError, ValueError) as exc:
        raise CaseError("Unknown IANA time zone.") from exc


def utc(value: object) -> datetime:
    label = text(value, "available time", 24)
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?Z", label):
        raise CaseError("Use an unambiguous UTC slot such as 2026-01-15T02:00Z.")
    return datetime.fromisoformat(label)


class Observatory:
    def __init__(self, value: object):
        s = fields(
            value,
            {
                "name",
                "lon",
                "lat",
                "height_m",
                "zone",
                "alt_min",
                "sun_max",
                "moon_min",
                "max_visit_min",
                "slots",
                "instrument",
            },
        )
        self.name = text(s["name"], "site name", 80)
        self.zone = timezone(text(s["zone"], "IANA time zone", 64))
        self.height = bounded(s["height_m"], "site elevation", -500, 9500)
        self.location = EarthLocation.from_geodetic(
            bounded(s["lon"], "east longitude", -180, 180),
            bounded(s["lat"], "latitude", -90, 90),
            self.height,
        )
        self.alt = bounded(s["alt_min"], "minimum altitude", 10, 90)
        self.sun = bounded(s["sun_max"], "maximum solar altitude", -90, 0)
        self.moon = bounded(s["moon_min"], "minimum Moon distance", 0, 180)
        self.limit = bounded(s["max_visit_min"], "maximum visit", 1, 1440)
        self.slots: list[tuple[datetime, datetime]] = []
        for slot in items(s["slots"], "availability", 0, 128):
            a, b = map(utc, items(slot, "UTC boundaries", 2, 2))
            if b <= a or (self.slots and self.slots[-1][1] > a):
                raise CaseError("Provide sorted, disjoint UTC slots of positive length.")
            self.slots.append((a, b))


def arrive(jd: float, offsets: Vector, place: Any, target: Any) -> Any:
    """Solve t + light travel time(t) = barycentric arrival time."""
    bjd = Time(jd, format="jd", scale="tdb", location=place) + TimeDelta(offsets * 60, format="sec")
    guess = bjd
    for _ in range(4):
        guess = bjd - guess.light_travel_time(target, kind="barycentric", ephemeris="builtin")
    residual = (
        guess + guess.light_travel_time(target, kind="barycentric", ephemeris="builtin") - bjd
    )
    if np.max(np.abs(residual.sec)) > 0.001:
        raise CaseError("Could not invert the barycentric delay.")
    return guess.utc


def angles(times: Any, target: Any) -> Vector:
    frame = AltAz(obstime=times, location=times.location, pressure=0)
    star = target.transform_to(frame)
    sun = get_sun(times).transform_to(frame)
    moon = get_body("moon", times, location=times.location, ephemeris="builtin").transform_to(frame)
    return np.array([star.alt.deg, sun.alt.deg, moon.alt.deg, star.separation(moon).deg])


def segments(site: Observatory, grid: Vector, sky: Vector, origin: datetime) -> list[Document]:
    """Partition at each limit, including lunar rise/set and exact availability edges."""
    margins = np.array([sky[0] - site.alt, site.sun - sky[1], -sky[2], sky[3] - site.moon])
    cuts = {float(grid[0]), float(grid[-1])}
    for values in margins:
        for i in np.flatnonzero(np.diff(values >= 0)):
            cuts.add(
                float(grid[i] + values[i] * (grid[i + 1] - grid[i]) / (values[i] - values[i + 1]))
            )
    slots = []
    for pair in site.slots:
        a, b = [(edge - origin).total_seconds() / 60 for edge in pair]
        slots.append((a, b))
        cuts.update(v for v in (a, b) if grid[0] < v < grid[-1])
    result: list[Document] = []
    for a, b in pairwise(sorted(cuts)):
        if b - a < 1e-9:
            continue
        x = (a + b) / 2
        alt, sun, below, far = [np.interp(x, grid, v) for v in margins]
        reasons = []
        if alt < 0:
            reasons.append("Low target")
        if sun < 0:
            reasons.append("Sun")
        if below < 0 and far < 0:
            reasons.append("Moon")
        if slots and not any(u <= x <= v for u, v in slots):
            reasons.append("Outside slot")
        if result and reasons == result[-1]["reasons"]:
            result[-1]["end"] = b
        else:
            result.append(dict(start=a, end=b, reasons=reasons))
    return result


def coverage(parts: list[Document], a: float, b: float) -> Document:
    lost = 0.0
    causes = set()
    for p in parts:
        overlap = min(p["end"], b) - max(p["start"], a)
        if overlap > 0 and p["reasons"]:
            lost += overlap
            causes.update(p["reasons"])
    return dict(
        total_min=b - a, lost_min=lost, usable_min=max(0, b - a - lost), reasons=sorted(causes)
    )


def visibility(w: Document, site: Observatory, target: Any, limits: Document) -> Document:
    req = w["visit_min"]
    span = req[1] - req[0]
    out = dict(
        site=site.name,
        over_limit=span > site.limit,
        timing_exceeds_slot=w["span_min"] >= site.limit,
        budget_threshold_cycle=threshold(w, site.limit),
    )
    if span > 1440 or "Timing spans adjacent cycles" in w["warnings"]:
        return dict(
            **out, status="Unresolved window", reason="Refine the timing before planning a night."
        )
    half = w["duration_min"] / 2
    # Map each boundary separately. Even a single visit can change the light time by seconds.
    left, right = w["nominal_min"]
    offsets = np.array([0, -half, half, *w["centre_min"], *w["ingress_min"], *w["egress_min"]])
    jd = w["mid"]
    if not limits["first_mjd"] + 2 < jd - 2400000.5 < limits["last_mjd"] - 2:
        return dict(
            **out, status="No site times", reason="Outside the bundled Earth orientation range."
        )
    stamps = arrive(jd, offsets, site.location, target)
    center = stamps[0]
    origin: datetime = center.to_datetime(timezone=UTC)
    minutes = (stamps - center).sec / 60
    _, ing, egr = map(float, minutes[:3])
    # Booking padding is elapsed time at the observatory.
    before, after = -half - left, right - half
    start, end = ing - before, egr + after
    early, late = min(ing, float(minutes[5])) - before, max(egr, float(minutes[8])) + after
    low, high = -ceil(-early) - 60, ceil(late) + 60
    grid = np.arange(low, high + 1, dtype=float)
    # This rendering uses ordinary civil seconds. Never silently flatten a UTC leap.
    endpoints = (center + TimeDelta(grid[[0, -1]] * 60, format="sec")).to_datetime(timezone=UTC)
    if abs((endpoints[1] - endpoints[0]).total_seconds() - 60 * (high - low)) > 0.01:
        return dict(
            **out, status="No site times", reason="The displayed night crosses a UTC leap second."
        )
    sky = angles(center + TimeDelta(grid * 60, format="sec"), target)
    parts = segments(site, grid, sky, origin)
    intervals = dict(
        before=[start, ing],
        transit=[ing, egr],
        after=[egr, end],
        nominal=[start, end],
        envelope=[early, late],
        centre=minutes[3:5].tolist(),
        ingress=minutes[5:7].tolist(),
        egress=minutes[7:9].tolist(),
    )
    coverage_by_phase = {
        k: coverage(parts, *intervals[k])
        for k in ("before", "transit", "after", "nominal", "envelope")
    }
    usable = [p for p in parts if not p["reasons"]]
    longest = max((p["end"] - p["start"] for p in usable), default=0)
    out.update(
        over_limit=late - early > site.limit + 1e-6,
        longest_min=longest,
        timing_exceeds_slot=w["span_min"] >= site.limit
        or (longest > 0 and w["span_min"] >= longest),
    )
    if coverage_by_phase["transit"]["usable_min"] < 1e-6:
        status = "No transit coverage"
    elif coverage_by_phase["transit"]["lost_min"] > 1e-6:
        status = "Partial transit"
    elif coverage_by_phase["nominal"]["lost_min"] > 1e-6:
        status = "Baseline cut short"
    elif end - start > site.limit + 1e-6:
        status = "Visit too long"
    elif coverage_by_phase["envelope"]["lost_min"] > 1e-6 or out["over_limit"]:
        status = "Nominal visit only"
    else:
        status = "Full envelope"

    def stamp(x: float) -> Document:
        instant = origin + timedelta(minutes=x)
        local = instant.astimezone(site.zone)
        return dict(
            utc=instant.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            local=local.isoformat(timespec="milliseconds"),
            fold=local.fold,
        )

    boundaries = {k: [stamp(x) for x in v] for k, v in intervals.items()}
    for part in parts:
        part.update(opens=stamp(part["start"]), closes=stamp(part["end"]))
    return dict(
        **out,
        status=status,
        predicted_orientation=bool(
            endpoints[1].timestamp() / 86400 + 40587 >= limits["predictive_mjd"]
        ),
        mid=stamp(0),
        intervals=intervals,
        boundaries=boundaries,
        coverage=coverage_by_phase,
        segments=parts,
        grid_start=low,
        sky=sky.round(5).tolist(),
        local=[stamp(float(v))["local"] for v in grid],
    )
