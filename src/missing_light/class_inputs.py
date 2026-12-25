"""Project measured signal summaries without importing catalogue decisions as features."""

from pathlib import Path
from statistics import median

from .evidence import CaseError, Document, decode, digest, encode, fields, integer, read_input, text
from .pixel_inputs import bounded
from .reference import rows, star

TASKS = {
    "cause": ["planet-like", "stellar eclipse", "other"],
    "location": ["target", "neighbour"],
    "reliability": ["signal", "artifact"],
}
ARMS = ("rules", "natural", "weighted", "balanced")
LIMITS = {
    "depth_ppm": (0.0, 1e8),
    "period_days": (0.001, 1e6),
    "hours": (0.001, 1e5),
    "snr": (0.0, 1e8),
    "events": (1.0, 1e7),
    "impact": (0.0, 1e5),
    "ingress": (0.0, 1.0),
    "asymmetry": (0.0, 1e5),
    "noise": (0.0, 1e5),
    "dominance": (0.0, 1e5),
    "offset_sigma": (0.0, 1e6),
}
REQUIRED = {"depth_ppm", "period_days", "hours", "snr", "events"}


def measurements(value: object) -> Document:
    if not isinstance(value, dict) or not REQUIRED <= value.keys() <= LIMITS.keys():
        raise CaseError(
            "Use the measured features only, including depth, period, hours, SNR and events."
        )
    result: Document = {}
    for k, (low, high) in LIMITS.items():
        v = value.get(k)
        if v is None and k not in REQUIRED:
            continue
        result[k] = bounded(v, k, low, high)
    result["events"] = integer(value["events"], "events", 1, 10_000_000)
    return result


def contacts(path: Path) -> Document:
    data = decode(read_input(path))
    if (
        not isinstance(data, dict)
        or data.get("version") != "contacts/1"
        or not data.get("aggregate")
    ):
        raise CaseError("Supply a supported contacts/1 measurement.")
    events = [e for e in data["events"] if e["usable"]]
    if not events:
        raise CaseError("No usable event.")
    a = data["aggregate"]
    times = [e["contacts"] for e in events]
    snr = [abs(e["snr"]) for e in events]
    features = measurements(
        dict(
            period_days=data["trial"]["period_days"],
            hours=median(t["total"]["hours"] for t in times),
            depth_ppm=a["depth"]["input"]["ppm"],
            snr=a["snr"],
            events=len(events),
            ingress=median(t["ingress"]["hours"] / t["total"]["hours"] for t in times),
            noise=median(e["noise"]["factor"] for e in events),
            dominance=max(snr) / a["snr"] if a["snr"] > 0 else None,
            asymmetry=median(max(0.0, e["symmetry"]["delta_chi2"]) ** 0.5 for e in events),
        )
    )
    return dict(target=star(data["target"]), features=features)


def records(value: object) -> list[Document]:
    items = rows(value, "signal records")
    if not 1 <= len(items) <= 12000:
        raise CaseError("Supply 1 to 12000 signals per sample.")
    output = []
    seen = set()
    owners: dict[str, str] = {}
    for item in items:
        a = fields(item, {"id", "target", "links", "group", "segment", "features", "labels"})
        rid = text(a["id"], "signal ID", 96)
        if rid.casefold() in seen:
            raise CaseError("Duplicate signal ID.")
        seen.add(rid.casefold())
        target = star(a["target"])
        links = [star(v) for v in rows(a["links"], "linked stars")]
        if len(links) > 48:
            raise CaseError("Use group IDs for large families.")
        group = text(a["group"], "group", 96).strip().casefold()
        for name in (target, *links):
            if owners.setdefault(name.casefold(), group) != group:
                raise CaseError("Assign related systems to the same group.")
        segment = text(a["segment"], "segment", 64)
        labels = a["labels"]
        if not isinstance(labels, dict) or not labels.keys() <= TASKS.keys():
            raise CaseError("Provide partial labels by task.")
        for task, label in labels.items():
            if label is not None and label not in TASKS[task]:
                raise CaseError(f"Unsupported {task} label.")
        m = measurements(a["features"]) if a["features"] is not None else None
        output.append(
            dict(
                id=rid,
                target=target,
                group=group,
                links=links,
                segment=segment,
                labels=labels,
                features=m,
            )
        )
    if len({x["segment"] for x in output}) > 16:
        raise CaseError("Use at most 16 predefined subgroups.")
    return output


def identities(sample: list[Document]) -> set[str]:
    """Match any bridge, including a known contaminant in another aperture."""
    tokens = set()
    for r in sample:
        for name in [r["target"], *r["links"]]:
            tokens.add("star/" + name.casefold())
        for k in ("id", "group"):
            tokens.add(k + "/" + r[k].strip().casefold())
        if r["features"] is not None:
            tokens.add("measurements/" + encode(r["features"]))
    return {digest(x.encode()) for x in tokens}


def usable(r: Document, task: str) -> bool:
    return r["features"] is not None and (task != "location" or "offset_sigma" in r["features"])


def settings(plan: Document) -> None:
    integer(plan["seed"], "seed", 0, 2**32 - 1)
    integer(plan["capacity"], "capacity", 1, 12000)
    bounded(plan["threshold"], "threshold", 0, 1)
    priors = plan["priors"]
    if not isinstance(priors, dict) or not priors.keys() <= TASKS.keys():
        raise CaseError("Supply deployment class proportions by task.")
    for task, values in priors.items():
        p = fields(values, set(TASKS[task]))
        if abs(sum(bounded(v, "class prior", 1e-6, 1) for v in p.values()) - 1) > 1e-10:
            raise CaseError("Class proportions must sum to one.")
