"""Dated reference snapshots. The catalogue target and claimed host can differ."""

import re
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from .evidence import (
    MAX_BYTES,
    CaseError,
    Document,
    decimal_days,
    decode,
    digest,
    fields,
    integer,
    text,
)

PLANETS = {"CP", "KP"}
NEGATIVES = {"FP", "FA", "EB"}
DISPOSITIONS = PLANETS | NEGATIVES | {"PC", "APC", "UNKNOWN"}


def identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:+-]{0,95}", value):
        raise CaseError("Expected a short, case-sensitive identifier without spaces.")
    return value


def star(value: object) -> str:
    """Normalize common TIC spellings while preserving other catalogue namespaces."""
    name = text(value, "star identifier", 96)
    match = re.fullmatch(r"TIC[ :]*0*([1-9][0-9]*)", name, re.IGNORECASE)
    if match:
        return "TIC:" + match[1]
    if name.strip() != name or "  " in name:
        raise CaseError("Use a canonical star identifier.")
    return name


def day(value: object) -> str:
    if isinstance(value, str):
        try:
            if date.fromisoformat(value).isoformat() == value:
                return value
        except ValueError:
            pass
    raise CaseError("Dates must be valid YYYY-MM-DD values.")


def quantity(value: object, name: str, *, positive: bool = False) -> Fraction:
    result = Fraction(decimal_days(value, name))
    if positive and result <= 0:
        raise CaseError(f"{name} must be positive.")
    return result


def rows(value: object, name: str) -> list[object]:
    if not isinstance(value, list):
        raise CaseError(f"Expected a list for {name}.")
    return value


def identifiers(value: object, name: str) -> tuple[str, ...]:
    parse = star if name == "neighbors" else identifier
    keys = tuple(parse(v) for v in rows(value, name))
    if len(keys) != len(set(keys)):
        raise CaseError(f"Duplicate {name}.")
    return keys


@dataclass(frozen=True)
class Claim:
    source: str
    available: str
    disposition: str
    host: str | None

    @classmethod
    def parse(cls, value: object) -> "Claim":
        d = fields(value, {"source", "available", "disposition", "host"})
        code = identifier(d["disposition"])
        if code not in DISPOSITIONS:
            raise CaseError(f"Unknown disposition {code}.")
        return cls(
            text(d["source"], "claim source", 1024),
            day(d["available"]),
            code,
            None if d["host"] is None else star(d["host"]),
        )


@dataclass(frozen=True)
class Signal:
    id: str
    target: str
    period_days: str
    epoch_bjd: str
    duration_hours: str
    source: str
    available: str
    claims: tuple[Claim, ...]

    @classmethod
    def parse(cls, value: object) -> "Signal":
        d = fields(
            value,
            {
                "id",
                "target",
                "period_days",
                "epoch_bjd",
                "duration_hours",
                "source",
                "available",
                "claims",
            },
        )
        identifier(d["id"])
        d["target"] = star(d["target"])
        period = quantity(d["period_days"], "period_days", positive=True)
        quantity(d["epoch_bjd"], "epoch_bjd")
        duration = quantity(d["duration_hours"], "duration_hours", positive=True) / 24
        if duration >= period:
            raise CaseError("Duration must be shorter than the period.")
        text(d["source"], "ephemeris source", 1024)
        day(d["available"])
        claims = tuple(Claim.parse(c) for c in rows(d.pop("claims"), "claims"))
        if len(set(claims)) != len(claims):
            raise CaseError("Duplicate claim.")
        return cls(**d, claims=claims)

    def verdicts(self, as_of: str) -> Document:
        visible = [c for c in self.claims if c.available <= as_of]
        hosts = {c.host for c in visible if c.host is not None}
        latest = max((c.available for c in visible), default=None)
        current = [c for c in visible if c.available == latest]

        def decide(claims: list[Claim]) -> str:
            if self.available > as_of:
                return "unavailable"
            if len(hosts) > 1:
                return "host_conflict"
            if not claims:
                return "unlabelled"
            codes = {c.disposition for c in claims}
            if codes & PLANETS and codes & NEGATIVES:
                return "conflict"
            if codes <= PLANETS:
                if any(c.host is None for c in claims):
                    return "unknown_host"
                return "planet" if hosts == {self.target} else "off_target"
            if codes <= NEGATIVES:
                return "rejected"
            return "unresolved"

        return {
            "agreement": decide(visible),
            "latest": decide(current),
            "hosts": sorted(hosts),
            "dispositions": sorted({c.disposition for c in visible}),
            "future_claims": len(self.claims) - len(visible),
        }


@dataclass(frozen=True)
class Record:
    id: str
    target: str
    sector: int
    start_bjd: str
    end_bjd: str
    sha256: str
    known: bool
    neighbors: tuple[str, ...]
    parents: tuple[str, ...]

    @classmethod
    def parse(cls, value: object) -> "Record":
        d = fields(
            value,
            {
                "id",
                "target",
                "sector",
                "start_bjd",
                "end_bjd",
                "sha256",
                "known",
                "neighbors",
                "parents",
            },
        )
        identifier(d["id"])
        d["target"] = star(d["target"])
        integer(d["sector"], "sector", 1)
        if quantity(d["start_bjd"], "start") >= quantity(d["end_bjd"], "end"):
            raise CaseError("Observation end must follow start.")
        if not isinstance(d["sha256"], str) or not re.fullmatch("[a-f0-9]{64}", d["sha256"]):
            raise CaseError("Expected a lowercase table SHA-256.")
        if type(d["known"]) is not bool:
            raise CaseError("Declare whether this observation has already been examined.")
        for k in ("parents", "neighbors"):
            d[k] = identifiers(d[k], k)
        return cls(**d)


@dataclass(frozen=True)
class Collection:
    fingerprint: str
    captured: str
    as_of: str
    clock: str
    first_blind_sector: int
    records: dict[str, Record]
    signals: dict[str, Signal]

    @classmethod
    def parse(cls, raw: bytes) -> "Collection":
        if len(raw) > MAX_BYTES:
            raise CaseError("Reference snapshot exceeds 8 MiB.")
        d = fields(
            decode(raw),
            {
                "schema",
                "captured",
                "as_of",
                "clock",
                "first_blind_sector",
                "observations",
                "signals",
            },
        )
        integer(d["schema"], "schema", 1, 1)
        if day(d["as_of"]) > day(d["captured"]):
            raise CaseError("Reference cutoff is later than collection.")
        if d["clock"] not in ("BJD_TDB", "BJD_unspecified"):
            raise CaseError("Specify BJD_TDB or BJD_unspecified.")
        integer(d["first_blind_sector"], "first_blind_sector", 1)
        records: dict[str, Record] = {}
        for item in rows(d["observations"], "observations"):
            record = Record.parse(item)
            if record.id in records:
                raise CaseError("Duplicate observation ID.")
            records[record.id] = record
        signals: dict[str, Signal] = {}
        for item in rows(d["signals"], "signals"):
            signal = Signal.parse(item)
            if signal.id in signals:
                raise CaseError("Duplicate signal ID.")
            if signal.available > d["captured"] or any(
                c.available > d["captured"] for c in signal.claims
            ):
                raise CaseError("Evidence postdates collection.")
            signals[signal.id] = signal
        return cls(
            digest(raw),
            d["captured"],
            d["as_of"],
            d["clock"],
            d["first_blind_sector"],
            records,
            signals,
        )
