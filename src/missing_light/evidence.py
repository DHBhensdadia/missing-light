"""Validate a bounded, single-product table prepared by the investigator."""

import hashlib
import json
import math
import os
import re
import stat
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

type Document = dict[str, Any]
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 40_000


class CaseError(ValueError):
    """An invalid request or unreadable case. Messages are safe for the terminal."""


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _unique(pairs: list[tuple[str, Any]]) -> Document:
    result: Document = {}
    for key, value in pairs:
        if key in result:
            raise CaseError("Repeated JSON field. Supply each field exactly once.")
        result[key] = value
    return result


def _invalid_number(token: str) -> None:
    raise CaseError("Use null for missing measurements and finite numbers otherwise.")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        _invalid_number(token)
    return value


def decode(raw: bytes | str) -> Any:
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(
            raw,
            object_pairs_hook=_unique,
            parse_constant=_invalid_number,
            parse_float=_finite_float,
        )
    except CaseError:
        raise
    except (ValueError, RecursionError) as error:
        raise CaseError("Expected valid UTF-8 JSON.") from error


def _open_input(path: str, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))


def read_regular(path: Path, limit: int) -> bytes:
    """Read at most one byte over budget from a local, regular file."""
    if path.is_symlink() or not path.is_file():
        raise CaseError("Choose an existing regular file without redirection.")
    with open(path, "rb", opener=_open_input) as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise CaseError("Choose a regular input file.")
        if info.st_size <= limit:
            data = source.read(limit + 1)
            if len(data) <= limit:
                return data
    raise CaseError(f"Input exceeds {limit:,} bytes. Prepare a smaller selection.")


def read_input(path: Path) -> bytes:
    return read_regular(path, MAX_BYTES)


def text(value: object, field: str, limit: int = 256) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or not value.isprintable()
        or len(value) > limit
    ):
        raise CaseError(f"Provide printable {field} text (1 to {limit} characters).")
    return value


def integer(value: object, field: str, low: int = 0, high: int = 2**63 - 1) -> int:
    if type(value) is not int or not low <= value <= high:
        raise CaseError(f"{field} must be an integer from {low} to {high}.")
    return value


def number(value: object, field: str) -> float:
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        try:
            result = float(value)
        except OverflowError:
            pass
        else:
            if math.isfinite(result):
                return result
    raise CaseError(f"{field} must be a finite number.")


def decimal_days(value: object, field: str) -> str:
    # Bounded plain decimals allow exact subtraction of the offsets in the window test.
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]{1,9}(?:\.[0-9]{1,18})?", value):
        raise CaseError(f"Provide {field} as decimal text with up to 18 fractional digits.")
    return value


def fields(value: object, expected: set[str]) -> Document:
    if not isinstance(value, dict) or set(value) != expected:
        raise CaseError("Expected exactly these fields: " + ", ".join(sorted(expected)))
    return value


@dataclass(frozen=True)
class Sample:
    row: int
    cadence: int
    time: str | None
    flux: float | None
    quality: int

    @classmethod
    def parse(cls, value: object) -> "Sample":
        data = fields(value, {"row", "cadence", "time", "flux", "quality"})
        return cls(
            integer(data["row"], "row"),
            integer(data["cadence"], "cadence"),
            None if data["time"] is None else decimal_days(data["time"], "time"),
            None if data["flux"] is None else number(data["flux"], "flux"),
            integer(data["quality"], "quality"),
        )


@dataclass(frozen=True)
class Observation:
    fingerprint: str
    metadata: Document
    samples: dict[int, Sample]

    def sample(self, cadence: int) -> Sample:
        item = self.samples.get(integer(cadence, "cadence"))
        if item is None:
            raise CaseError(f"Cadence {cadence} is absent from this product.")
        return item

    @classmethod
    def parse(cls, raw: bytes) -> "Observation":
        if len(raw) > MAX_BYTES:
            raise CaseError("Observation exceeds 8 MiB.")
        data = fields(
            decode(raw),
            {
                "target",
                "observation",
                "product",
                "release",
                "release_notes",
                "source_sha256",
                "flux_column",
                "flux_unit",
                "time_scale",
                "reference_jd",
                "samples",
            },
        )
        samples = data.pop("samples")
        if not isinstance(samples, list) or not 1 <= len(samples) <= MAX_ROWS:
            raise CaseError(f"Provide 1 to {MAX_ROWS} samples.")
        source = data.pop("source_sha256")
        if source is not None and (
            not isinstance(source, str) or not re.fullmatch("[0-9a-f]{64}", source)
        ):
            raise CaseError(
                "Use a lowercase source SHA-256 or null when there is no upstream file."
            )
        for key, val in data.items():
            text(val, key, 1024 if key == "release_notes" else 256)
        data["source_sha256"] = source
        decimal_days(data["reference_jd"], "reference_jd")
        if data["time_scale"] != "TDB":
            raise CaseError("This measurement requires prepared TDB offsets in days.")
        index: dict[int, Sample] = {}
        rows: set[int] = set()
        for raw_sample in samples:
            s = Sample.parse(raw_sample)
            if s.cadence in index or s.row in rows:
                raise CaseError("Duplicate cadence or source row within one product.")
            index[s.cadence] = s
            rows.add(s.row)
        return cls(digest(raw), data, index)


def signals(value: object, observation: Observation) -> list[Document]:
    """A hypothesis partitions representative event cadences among proposed signals."""
    if not isinstance(value, list):
        raise CaseError("Supply a list of proposed signals.")
    seen: set[int] = set()
    names: set[str] = set()
    result = []
    for entry in value:
        signal = fields(entry, {"name", "host", "period_days", "events"})
        name = text(signal["name"], "signal name")
        if name in names:
            raise CaseError("Signal names must be unique within a revision.")
        names.add(name)
        if signal["host"] is not None:
            text(signal["host"], "host")
        if Decimal(decimal_days(signal["period_days"], "period_days")) <= 0:
            raise CaseError("A proposed period must be positive.")
        events = signal["events"]
        if not isinstance(events, list) or not events:
            raise CaseError("Identify each event by a representative cadence.")
        for cadence in events:
            observation.sample(cadence)
            if cadence in seen:
                raise CaseError("Repeated event. Put competing assignments in separate revisions.")
            seen.add(cadence)
        result.append(signal)
    return result
