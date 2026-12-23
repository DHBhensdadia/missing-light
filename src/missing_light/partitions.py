"""Partition whole dependency components before evaluating later sectors."""

from collections import Counter, defaultdict
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from .evidence import CaseError, Document, Observation, digest, encode, read_input
from .reference import Collection, quantity, star

ROLES = ("train", "tune", "calibrate", "blind", "quarantine")


def _components(book: Collection) -> list[Document]:
    families: dict[str, set[str]] = defaultdict(set)
    graph: dict[str, set[str]] = defaultdict(set)
    reasons: dict[str, list[Document]] = defaultdict(list)

    def connect(left: str, right: str, why: str) -> None:
        graph[left].add(right)
        graph[right].add(left)
        reasons[left].append({"from": left, "to": right, "via": why})

    parents: dict[str, tuple[str, ...]] = {}
    for rec in book.records.values():
        if any(p not in book.records for p in rec.parents):
            raise CaseError(f"Missing parent of {rec.id}.")
        parents[rec.id] = rec.parents
        key = "record/" + rec.id
        families[key].add(rec.id)
        connect(key, "star/" + rec.target, "target")
        connect(key, "table/" + rec.sha256, "content")
        for neighbor in rec.neighbors:
            connect(key, "star/" + neighbor, "contamination")
        for parent in rec.parents:
            connect(key, "record/" + parent, "derived")
    try:
        TopologicalSorter(parents).prepare()
    except CycleError as error:
        raise CaseError("Cyclic observation ancestry.") from error

    # Even a later disputed attribution can reveal dependence. Never expose it as a feature.
    for signal in book.signals.values():
        for c in signal.claims:
            if c.host and c.host != signal.target:
                connect("star/" + signal.target, "star/" + c.host, "claim/" + signal.id)

    seen = set()
    groups = []
    for root in sorted(families):
        if root in seen:
            continue
        queue = [root]
        members: list[str] = []
        links: list[Document] = []
        while queue:
            node = queue.pop()
            if node in seen:
                continue
            seen.add(node)
            members.extend(families.get(node, ()))
            links.extend(reasons.get(node, ()))
            queue.extend(graph[node] - seen)
        groups.append({"members": sorted(members), "links": sorted(links, key=encode)})
    return groups


def partition(book: Collection) -> Document:
    groups = _components(book)
    eligible = []
    for group in groups:
        data = [book.records[k] for k in group["members"]]
        sectors = [r.sector for r in data]
        if any(r.known for r in data):
            group.update(role="quarantine", reason="previously examined")
        elif min(sectors) >= book.first_blind_sector:
            group.update(role="blind", reason="later sectors")
        elif max(sectors) >= book.first_blind_sector:
            group.update(role="quarantine", reason="crosses sector boundary")
        else:
            eligible.append(group)
    # A reproducible rotation over whole groups. No class information enters the ordering.
    ordered = sorted(eligible, key=lambda g: digest(encode(g["members"]).encode()))
    rotation = ("train", "tune", "calibrate", "train", "train")
    for i, group in enumerate(ordered):
        group.update(role=rotation[i % len(rotation)], reason="earlier sectors")

    assignments = {k: g["role"] for g in groups for k in g["members"]}
    counts = Counter(assignments.values())
    duplicates = Counter(r.sha256 for r in book.records.values())
    return {
        "schema": 1,
        "snapshot": book.fingerprint,
        "first_blind_sector": book.first_blind_sector,
        "groups": groups,
        "assignments": assignments,
        "counts": {r: counts[r] for r in ROLES},
        "duplicate_tables": sorted(key for key, n in duplicates.items() if n > 1),
        "empty_roles": [role for role in ROLES[:-1] if not counts[role]],
    }


def audit(book: Collection, proposed: object) -> Document:
    report = partition(book)
    expected = report["assignments"]
    if not isinstance(proposed, dict) or set(expected) != set(proposed):
        raise CaseError("Assignments must cover every observation exactly once.")
    for group in report["groups"]:
        for key in group["members"]:
            if proposed[key] != expected[key]:
                raise CaseError(
                    f"Unsafe assignment for {key}. Expected {expected[key]} "
                    f"({group['reason']}). Inspect the group with split --json."
                )
    return report


def project(book: Collection, key: str, raw: bytes) -> Document:
    """Export only measured channels, with no identifiers or catalogue-derived features."""
    role = partition(book)["assignments"].get(key)
    if not role or role == "quarantine":
        raise CaseError("Unknown or quarantined observation.")
    obs = _verified(book, key, raw)
    return {
        "columns": ["time_days", "flux", "quality"],
        "reference_jd": obs.metadata["reference_jd"],
        "time_scale": "TDB",
        "samples": [[s.time, s.flux, s.quality] for s in obs.samples.values()],
    }


def _verified(book: Collection, key: str, raw: bytes) -> Observation:
    record = book.records[key]
    obs = Observation.parse(raw)
    if obs.fingerprint != record.sha256 or star(obs.metadata["target"]) != record.target:
        raise CaseError("Prepared table or target differs from the recorded input.")
    if book.clock != "BJD_TDB":
        raise CaseError("Resolve the observation time convention before projection.")
    origin = quantity(obs.metadata["reference_jd"], "reference")
    start = quantity(record.start_bjd, "start")
    end = quantity(record.end_bjd, "end")
    for sample in obs.samples.values():
        if sample.time is not None and not start <= origin + quantity(sample.time, "time") <= end:
            raise CaseError("Sample outside the declared observation span.")
    return obs


def verify_tables(book: Collection, directory: Path) -> Document:
    """Check the actual prepared series, including any previously examined ones."""
    roles = partition(book)["assignments"]
    if not roles:
        raise CaseError("No observation tables to verify.")
    seen: dict[str, str] = {}
    sources: dict[str, str] = {}
    for key in sorted(roles):
        obs = _verified(book, key, read_input(directory / f"{key}.json"))
        source = obs.metadata["source_sha256"]
        if source:
            other = sources.setdefault(source, key)
            if roles[other] != roles[key]:
                raise CaseError(f"Shared upstream file across roles for {other} and {key}.")
        origin = quantity(obs.metadata["reference_jd"], "reference")
        # Ignore row order, IDs, masks and wording. Different JD origins can describe
        # the same physical times. Preserve repeated measurements in the multiset.
        pairs = sorted(
            ((origin + quantity(s.time, "time")).as_integer_ratio(), s.flux or 0.0)
            for s in obs.samples.values()
            if s.time is not None and s.flux is not None
        )
        if not pairs:
            raise CaseError(f"No timed flux to verify for {key}.")
        signature = digest(encode(pairs).encode())
        if signature in seen:
            raise CaseError(f"Duplicate time and flux series for {seen[signature]} and {key}.")
        seen[signature] = key
    return {"snapshot": book.fingerprint, "verified": len(seen), "upstream_files": len(sources)}
