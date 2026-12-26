"""Short, planar Newtonian integrations for testing declared two-planet alternatives."""

from decimal import Decimal
from math import atan2, ceil, cos, pi, radians, sin, sqrt
from typing import NamedTuple

import numpy as np

from .dynamics_events import DAY, clock
from .evidence import CaseError, Document, fields, text
from .joint_orbit import GM_EARTH
from .night_clock import bounded, items
from .physical_orbit import AU, GM_SUN

# Days and AU. The observer lies along +y. Motion across the foreground is in +x.
SOLAR = GM_SUN * 86400**2 / AU**3
EARTH = GM_EARTH * 86400**2 / AU**3
W = 1 / (2 - 2 ** (1 / 3))


class State(NamedTuple):
    x: float
    y: float
    u: float
    v: float


class Encounter(ValueError):
    pass


def start(period: float, delay: float, e: float, omega: float, mu: float) -> State:
    """Astrocentric osculating elements at a common start time."""
    w = radians(omega)
    centre = atan2(sqrt(1 - e * e) * cos(w), e + sin(w))
    n = 2 * pi / period
    m = centre - e * sin(centre) - n * delay
    anomaly = m
    for _ in range(10):
        anomaly -= (anomaly - e * sin(anomaly) - m) / (1 - e * cos(anomaly))
    a = (mu / n**2) ** (1 / 3)
    c, s = cos(anomaly), sin(anomaly)
    q = sqrt(1 - e * e)
    f = n * a / (1 - e * c)
    return State(
        a * (s * q * sin(w) - (c - e) * cos(w)),
        a * (s * q * cos(w) + (c - e) * sin(w)),
        f * (s * cos(w) + c * q * sin(w)),
        f * (-s * sin(w) + c * q * cos(w)),
    )


def crossing(a: State, b: State, h: float) -> float:
    """Hermite zero within a bracket, in days from the left endpoint."""
    lo, hi = 0.0, 1.0
    for _ in range(38):
        s = (lo + hi) / 2
        x = (1 - s) ** 2 * ((1 + 2 * s) * a.x + s * h * a.u) + s * s * (
            (3 - 2 * s) * b.x - (1 - s) * h * b.u
        )
        if x < 0:
            lo = s
        else:
            hi = s
    return h * (lo + hi) / 2


def integrate(
    periods: list[float],
    offset: float,
    star: float,
    parameters: list[Document],
    counts: list[int],
    steps: int,
) -> tuple[list[list[float]], float, float]:
    """Fourth-order symmetric drift and kick composition including the star's recoil."""
    ma, mb = [p["mass_earth"] * EARTH for p in parameters]
    mu = SOLAR * star
    lead = 0.16 * periods[0]
    a, b = [
        start(p, d + lead, r["e"], r["omega_deg"], mu + m)
        for p, d, r, m in zip(periods, [0.0, offset], parameters, [ma, mb], strict=True)
    ]
    x, y, u, v = a
    X, Y, U, V = b
    h = periods[0] / steps
    cycles: list[list[float]] = [[], []]
    spacing = 1e9
    # Reject close approaches where the constant step would be inappropriate.
    radii = [(mu * (p / (2 * pi)) ** 2) ** (1 / 3) for p in periods]
    hill = sum(radii) / 2 * ((ma + mb) / (3 * mu)) ** (1 / 3)
    end = max(
        (n + 0.55) * p + d + lead for n, p, d in zip(counts, periods, [0.0, offset], strict=True)
    )

    def energy() -> float:
        kin = (
            ma * (u * u + v * v)
            + mb * (U * U + V * V)
            - ((ma * u + mb * U) ** 2 + (ma * v + mb * V) ** 2) / (mu + ma + mb)
        )
        return float(
            0.5 * kin
            - mu * ma / sqrt(x * x + y * y)
            - mu * mb / sqrt(X * X + Y * Y)
            - ma * mb / sqrt((X - x) ** 2 + (Y - y) ** 2)
        )

    if (X - x) ** 2 + (Y - y) ** 2 < hill**2:
        raise Encounter("Initial separation within one mutual Hill radius")
    initial = energy()
    drift = 0.0
    for j in range(ceil(end / h)):
        for dt in (h * W, h * (1 - 2 * W), h * W):
            half = dt / 2
            x += half * u
            y += half * v
            X += half * U
            Y += half * V
            dx, dy = X - x, Y - y
            dist = dx * dx + dy * dy
            spacing = min(spacing, dist)
            if dist < hill**2:
                raise Encounter("Close approach within one mutual Hill radius")
            i1 = (x * x + y * y) ** -1.5
            i2 = (X * X + Y * Y) ** -1.5
            both = dist**-1.5
            # Subtract acceleration of the moving origin in both relative equations.
            u += dt * (-(mu + ma) * x * i1 + mb * (dx * both - X * i2))
            v += dt * (-(mu + ma) * y * i1 + mb * (dy * both - Y * i2))
            U += dt * (-(mu + mb) * X * i2 - ma * (dx * both + x * i1))
            V += dt * (-(mu + mb) * Y * i2 - ma * (dy * both + y * i1))
            x += half * u
            y += half * v
            X += half * U
            Y += half * V
        aa, bb = State(x, y, u, v), State(X, Y, U, V)
        if a.x < 0 <= x and y > 0:
            cycles[0].append(j * h + crossing(a, aa, h) - lead)
        if b.x < 0 <= X and Y > 0:
            time = j * h + crossing(b, bb, h) - lead
            # A late outer epoch can put its preceding conjunction in the lead-in.
            if time >= offset - 0.5 * periods[1]:
                cycles[1].append(time)
        a, b = aa, bb
        if j % steps == 0:
            drift = max(drift, abs((energy() - initial) / initial))
    if any(len(t) <= n for t, n in zip(cycles, counts, strict=True)):
        raise Encounter("Missing predicted foreground crossing")
    return cycles, max(drift, abs((energy() - initial) / initial)), sqrt(spacing) / hill


def score(name: str, clocks: list[Document]) -> Document:
    return dict(
        name=name,
        clocks=clocks,
        train=sum(c["training_chi2"] for c in clocks),
        test=sum(c["test_chi2"] for c in clocks),
    )


def compare(planets: list[Document], raw: object) -> Document | None:
    if raw is None:
        return None
    if len(planets) != 2:
        raise CaseError("Compare exactly two ordered signals for dynamics.")
    study = fields(raw, {"star_sun", "families"})
    star = bounded(study["star_sun"], "stellar mass", 0.1, 5)
    periods = [p["period_days"] for p in planets]
    offset = float(Decimal(planets[1]["epoch"]) - Decimal(planets[0]["epoch"]))
    if not 1.05 < periods[1] / periods[0] <= 8 or not 0 <= offset < periods[1]:
        raise CaseError("List inner then outer with cycle zero in the first outer orbit.")
    families = items(study["families"], "dynamical families", 2, 24)
    names = {"Linear clocks"}
    seen = set()
    for item in families:
        family = fields(item, {"name", "elements"})
        name = text(family["name"], "family", 80)
        if name in names:
            raise CaseError("Use unique family labels.")
        names.add(name)
        key = []
        for obj in items(family["elements"], "inner and outer elements", 2, 2):
            body = fields(obj, {"mass_earth", "e", "omega_deg"})
            m = bounded(body["mass_earth"], "planet mass", 0.01, 1000)
            e = bounded(body["e"], "eccentricity", 0, 0.35)
            w = bounded(body["omega_deg"], "argument", 0, 359.9999)
            if e == 0 and w != 0:
                raise CaseError("Use zero argument for a circular orbit.")
            key.append((m, e, w))
        if tuple(key) in seen:
            raise CaseError("Repeated orbital family.")
        seen.add(tuple(key))
    linear = [p["clocks"]["Clean"] for p in planets]
    if any(not c["points"] or c["training_dof"] < 4 or c["test_count"] < 2 for c in linear):
        return dict(
            fits=[], rejected=[], reason="Need six clean earlier and two later times per signal"
        )
    counts = [max(t["cycle"] for t in c["points"]) for c in linear]
    length = max(n * p for n, p in zip(counts, periods, strict=True)) / periods[0]
    if length > 600 or length * len(families) > 2800:
        raise CaseError("Shorten the time span or reduce the dynamical grid.")
    steps = max(384, ceil(384 * (length / 100) ** 0.25))
    results = [score("Linear clocks", linear)]
    rejected = []
    for option in families:
        f = fields(option, {"name", "elements"})
        params = f["elements"]
        try:
            coarse, _, _ = integrate(periods, offset, star, params, counts, steps)
            fine, energy, spacing = integrate(periods, offset, star, params, counts, steps * 2)
            clocks = []
            worst = 0.0
            for i, planet in enumerate(planets):
                n = counts[i] + 1
                drop = offset if i else 0.0
                delta = (np.array(fine[i][:n]) - np.arange(n) * periods[i] - drop) * DAY
                if max(abs(delta)) >= periods[i] * DAY * 0.4:
                    raise Encounter("Predicted cycle identity ambiguous")
                delays = {j: float(v) for j, v in enumerate(delta)}
                worst = max(worst, float(np.max(abs(np.array(coarse[i][:n]) - fine[i][:n]))) * DAY)
                clocks.append(clock(planet, "Clean", delays))
            if worst > 0.08 or energy > 1e-5:
                raise Encounter("Numerical tolerance exceeded")
            record = score(f["name"], clocks)
            record.update(
                elements=params,
                steps=steps * 2,
                step_min=worst,
                energy_drift=energy,
                hill_distance=spacing,
            )
            results.append(record)
        except Encounter as exc:
            rejected.append(dict(name=f["name"], reason=str(exc)))
    results.sort(key=lambda r: r["train"])
    best = results[0]
    for r in results:
        r["delta"] = r["train"] - best["train"]
    near = [r["name"] for r in results if r["delta"] <= 9]
    return dict(
        fits=results,
        rejected=rejected,
        near=near,
        reason="No reliable integrations" if len(results) == 1 else None,
    )
