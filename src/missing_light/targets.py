"""Resolve aliases and cone searches against a local ICRS snapshot."""

import math

from .evidence import CaseError, Document, fields, number, text
from .reference import day, rows, star


def position(ra: object, dec: object) -> tuple[float, float]:
    a, d = number(ra, "RA"), number(dec, "declination")
    if not 0 <= a < 360 or not -90 <= d <= 90:
        raise CaseError("ICRS coordinates require RA in [0,360) and declination in [-90,90].")
    return a, d


def _move(a: float, d: float, east: float, north: float) -> tuple[float, float]:
    # Constant tangent velocity at unit distance, no radial velocity or parallax.
    a, d = math.radians(a), math.radians(d)
    x = math.cos(d) - north * math.sin(d)
    y = east
    z = math.sin(d) + north * math.cos(d)
    return math.degrees(a + math.atan2(y, x)) % 360, math.degrees(math.atan2(z, math.hypot(x, y)))


def _distance(left: tuple[float, float], right: tuple[float, float]) -> float:
    a, d = map(math.radians, left)
    b, e = map(math.radians, right)
    x = math.cos(e) * math.sin(b - a)
    y = math.cos(d) * math.sin(e) - math.sin(d) * math.cos(e) * math.cos(b - a)
    z = math.sin(d) * math.sin(e) + math.cos(d) * math.cos(e) * math.cos(b - a)
    return math.degrees(math.atan2(math.hypot(x, y), z)) * 3600


def resolve(
    catalog: object,
    *,
    epoch: float,
    radius: float = 30,
    name: str | None = None,
    coords: tuple[float, float] | None = None,
) -> Document:
    data = fields(catalog, {"source", "captured", "stars"})
    text(data["source"], "catalogue source", 1024)
    day(data["captured"])
    if (coords is None) == (name is None):
        raise CaseError("Supply one name or one ICRS coordinate pair.")
    if not 1800 <= number(epoch, "epoch") <= 2200 or not 0 < number(radius, "radius") <= 648000:
        raise CaseError(
            "Use a Julian year in 1800 to 2200 and a positive radius up to 180 degrees."
        )
    search = star(name).casefold() if name is not None else None
    centers = [position(*coords)] if coords is not None else []
    candidates: list[Document] = []
    seen = set()
    for item in rows(data["stars"], "stars"):
        s = fields(item, {"id", "aliases", "ra", "dec", "epoch", "pm_ra_cosdec", "pm_dec"})
        key = star(s["id"])
        if key.casefold() in seen:
            raise CaseError(f"Repeated catalogue ID {key}.")
        seen.add(key.casefold())
        names = [star(a) for a in rows(s["aliases"], "aliases")]
        hit = search in [n.casefold() for n in [key, *names]]
        origin = position(s["ra"], s["dec"])
        year = number(s["epoch"], "catalogue epoch")
        if not 1800 <= year <= 2200:
            raise CaseError("Catalogue epoch outside supported years.")
        x, y = s["pm_ra_cosdec"], s["pm_dec"]
        if (x is None) != (y is None):
            raise CaseError("Provide both proper motion components or neither.")
        point = origin
        if x is not None:
            scale = math.radians((epoch - year) / 3600000)
            point = _move(*origin, number(x, "RA motion") * scale, number(y, "Dec motion") * scale)
        if hit:
            centers.append(point)
        candidates.append(
            {
                "id": key,
                "aliases": names,
                "name_match": hit,
                "position": point,
                "motion_missing": x is None and year != epoch,
                "shift_arcsec": _distance(point, origin),
            }
        )
    if len(centers) > 32:
        raise CaseError("Too many matching aliases. Narrow the catalogue or use coordinates.")
    matches = []
    for candidate in candidates:
        if centers:
            sep = min(_distance(c, candidate["position"]) for c in centers)
            if sep <= radius:
                matches.append({**candidate, "separation_arcsec": sep})
    matches.sort(key=lambda c: (c["separation_arcsec"], c["id"]))
    exact = [c for c in matches if c["name_match"]]
    unique = exact if search is not None else matches
    identity = unique[0]["id"] if len(unique) == 1 else None
    return {
        "source": data["source"],
        "captured": data["captured"],
        "epoch": epoch,
        "radius_arcsec": radius,
        "query": name if name else coords,
        "identity": identity,
        "review": len(matches) != 1
        or any(c["motion_missing"] or c["shift_arcsec"] >= radius / 2 for c in matches),
        "matches": matches,
    }
