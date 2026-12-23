"""Reference-side evaluation of frozen periodic alerts."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

from .evidence import MAX_BYTES, CaseError, Document, decode, digest, fields
from .partitions import ROLES, partition
from .reference import Collection, Record, Signal, identifier, quantity, rows

POLICIES = ("agreement", "latest")


@dataclass(frozen=True)
class Alert:
    id: str
    observation: str
    epoch: Fraction
    period: Fraction
    planet: bool

    @classmethod
    def parse(cls, value: object) -> "Alert":
        d = fields(value, {"id", "observation", "epoch_bjd", "period_days", "planet"})
        if type(d["planet"]) is not bool:
            raise CaseError("Supply a Boolean planet decision for each alert.")
        return cls(
            identifier(d["id"]),
            identifier(d["observation"]),
            quantity(d["epoch_bjd"], "epoch"),
            quantity(d["period_days"], "period", positive=True),
            d["planet"],
        )


@dataclass(frozen=True)
class Sequence:
    first: Fraction
    period: Fraction
    steps: int
    tolerance: Fraction

    @classmethod
    def across(cls, record: Record, signal: Signal) -> "Sequence":
        start = quantity(record.start_bjd, "start")
        end = quantity(record.end_bjd, "end")
        epoch = quantity(signal.epoch_bjd, "epoch")
        period = quantity(signal.period_days, "period")
        first = epoch + ceil((start - epoch) / period) * period
        return cls(
            first,
            period,
            floor((end - first) / period),
            quantity(signal.duration_hours, "duration") / 96,
        )

    def match(self, alert: Alert) -> Document | None:
        # Compare *unwrapped* residuals. Taking a modulus at both ends can hide a lost cycle.
        for kind, stride, skip, offset in (
            ("exact", 1, 1, 0),
            ("half", 2, 1, 0),
            ("double", 1, 2, 0),
            ("double", 1, 2, 1),
        ):
            intervals = (self.steps - offset) // skip
            if intervals < 1:
                continue
            first = self.first + offset * self.period
            cycle = round((first - alert.epoch) / alert.period)
            left = alert.epoch + cycle * alert.period - first
            right = left + intervals * (stride * alert.period - skip * self.period)
            if max(abs(left), abs(right)) <= self.tolerance:
                return {
                    "kind": kind,
                    "centers": intervals + 1,
                    "first_error_s": float(left * 86400),
                    "last_error_s": float(right * 86400),
                    "limit_s": float(self.tolerance * 86400),
                }
        return None


def _predictions(
    book: Collection, raw: bytes, assignments: Document
) -> tuple[str, dict[str, list[Alert]]]:
    if len(raw) > MAX_BYTES:
        raise CaseError("Predictions exceed 8 MiB.")
    data = fields(decode(raw), {"snapshot", "role", "alerts"})
    if data["snapshot"] != book.fingerprint:
        raise CaseError("Predictions belong to another reference snapshot.")
    role = identifier(data["role"])
    if role not in ROLES[:-1] or role not in assignments.values():
        raise CaseError("Choose a populated evaluation role outside quarantine.")
    seen = set()
    grouped = defaultdict(list)
    for item in rows(data["alerts"], "alerts"):
        alert = Alert.parse(item)
        if alert.id in seen:
            raise CaseError("Duplicate alert ID.")
        if assignments.get(alert.observation) != role:
            raise CaseError(f"Alert {alert.id} refers to an observation outside this role.")
        seen.add(alert.id)
        grouped[alert.observation].append(alert)
    return role, grouped


def _associate(
    record: Record, signals: list[Signal], alerts: list[Alert]
) -> tuple[list[Document], list[Document]]:
    candidates: dict[str, list[Document]] = defaultdict(list)
    hits: dict[str, list[str]] = defaultdict(list)
    support = {}
    for signal in signals:
        sequence = Sequence.across(record, signal)
        support[signal.id] = max(sequence.steps + 1, 0)
        for alert in alerts:
            match = sequence.match(alert)
            if match:
                candidates[alert.id].append({"signal": signal.id, **match})
                if match["kind"] == "exact":
                    hits[signal.id].append(alert.id)

    pairs = []
    matched = set()
    for alert in alerts:
        options = candidates[alert.id]
        exact = [m["signal"] for m in options if m["kind"] == "exact"]
        chosen = None
        if len(exact) == 1 and len(hits[exact[0]]) == 1:
            chosen = exact[0]
            matched.add(chosen)
            status = "matched"
        elif exact:
            status = "ambiguous"
        elif options:
            status = "alias"
        else:
            status = "unmatched"
        pairs.append(
            {
                "observation": record.id,
                "alert": alert.id,
                "planet": alert.planet,
                "status": status,
                "signal": chosen,
                "candidates": options,
            }
        )
    missed = [
        {
            "observation": record.id,
            "signal": s.id,
            "centers": support[s.id],
            "reason": "short_span"
            if support[s.id] < 2
            else "ambiguous"
            if hits[s.id]
            else "no_unique_match",
        }
        for s in signals
        if s.id not in matched
    ]
    return pairs, missed


def _score(pairs: list[Document], policy: str) -> Document:
    counts: Counter[str] = Counter()
    excluded: Counter[str] = Counter()
    for row in pairs:
        outcome = row[policy]
        if outcome not in ("planet", "rejected"):
            excluded[outcome] += 1
            continue
        if row["planet"]:
            counts["tp" if outcome == "planet" else "fp"] += 1
        else:
            counts["fn" if outcome == "planet" else "tn"] += 1
    total = counts.total()
    return {
        "scored": total,
        "excluded": dict(excluded),
        "accuracy": (counts["tp"] + counts["tn"]) / total if total else None,
        **{k: counts[k] for k in ("tp", "tn", "fp", "fn")},
    }


def evaluate(book: Collection, raw: bytes) -> Document:
    if book.clock != "BJD_TDB":
        raise CaseError("Resolve the reference time convention before scoring.")
    report = partition(book)
    role, alerts = _predictions(book, raw, report["assignments"])
    duplicates = set(report["duplicate_tables"])
    targets: dict[str, list[Signal]] = defaultdict(list)
    decisions = {}
    for signal in book.signals.values():
        if signal.available <= book.as_of:
            targets[signal.target].append(signal)
            decisions[signal.id] = signal.verdicts(book.as_of)
    pairs = []
    missed = []
    unlabelled = []
    comparisons = 0
    for record in book.records.values():
        if report["assignments"][record.id] != role:
            continue
        if record.sha256 in duplicates:
            raise CaseError("Remove duplicate tables from the selected role before scoring.")
        signals = targets[record.target]
        if not signals:
            unlabelled.append(record.id)
        batch = alerts.get(record.id, [])
        comparisons += len(signals) * max(len(batch), 1)
        if comparisons > 250_000:
            raise CaseError("Too many candidate pairs. Prepare a smaller cohort.")
        matches, missing = _associate(record, signals, batch)
        pairs.extend(matches)
        missed.extend(missing)
    for row in pairs:
        for policy in POLICIES:
            row[policy] = decisions[row["signal"]][policy] if row["signal"] else row["status"]
    return {
        "method": "periodic-alerts/v1",
        "snapshot": book.fingerprint,
        "predictions": digest(raw),
        "role": role,
        "as_of": book.as_of,
        "observations": report["counts"][role],
        "unlabelled": unlabelled,
        "alerts": pairs,
        "unrecovered": missed,
        "changed": [r["alert"] for r in pairs if r["agreement"] != r["latest"]],
        "policies": {p: _score(pairs, p) for p in POLICIES},
    }
