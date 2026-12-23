import json
from decimal import Decimal
from pathlib import Path

import pytest

from missing_light.evaluation import evaluate
from missing_light.evidence import CaseError, Document, digest, encode
from missing_light.partitions import audit, partition, project, verify_tables
from missing_light.reference import Collection
from missing_light.toi import import_toi

TABLE = (Path(__file__).parents[1] / "examples/window.json").read_bytes()
CSV = (
    b"toi,tid,tfopwg_disp,pl_orbper,pl_tranmid,pl_trandurh,rowupdate\n"
    b"12.01,100,CP,5.0,2457001.00,2.30,2023-02-01 12:00:00\n"
    b"12.02,100,FP,3,2457002,1,2023-03-01 12:00:00\n"
    b"13.01,300,,2,2457000,3,2023-03-01 12:00:00\n"
)


def record(key: str, **values: object) -> Document:
    return {
        "id": key,
        "target": key,
        "sector": 5,
        "start_bjd": "2457000",
        "end_bjd": "2457010",
        "sha256": digest(key.encode()),
        "known": False,
        "neighbors": [],
        "parents": [],
        **values,
    }


def study(*records: Document) -> Document:
    data = import_toi(CSV, "2024-01-02", 5)
    data.update(clock="BJD_TDB", observations=list(records))
    return data


def parse(data: Document) -> Collection:
    return Collection.parse(encode(data).encode())


def test_toi_source_and_multiplicity() -> None:
    data = import_toi(CSV, "2024-01-02", 5)
    book = parse(data)
    assert [s.target for s in book.signals.values()] == ["TIC:100", "TIC:100", "TIC:300"]
    first = book.signals["TOI:12.01"]
    assert first.epoch_bjd == "2457001.00" and first.duration_hours == "2.30"
    assert first.claims[0].host == "TIC:100" and first.available == book.captured
    assert digest(CSV) in first.source and "2023-02-01" in first.source
    assert book.signals["TOI:12.02"].claims[0].host is None
    assert book.signals["TOI:13.01"].verdicts(book.as_of)["latest"] == "unresolved"
    with pytest.raises(CaseError, match="time convention"):
        evaluate(book, b"{}")


@pytest.mark.parametrize(
    "raw",
    [
        CSV.replace(b"CP", b"invalid"),
        CSV.replace(b"12.02", b"12.01"),
        CSV.replace(b"tid", b"toi"),
        CSV.replace(b"5.0,", b","),
        CSV.replace(b"2023", b"2029"),
        CSV + b"short,row\n",
        CSV + b"\xff",
    ],
)
def test_bad_extract_is_never_partially_imported(raw: bytes) -> None:
    with pytest.raises(CaseError):
        import_toi(raw, "2024-01-02", 5)


@pytest.mark.parametrize(
    "patch",
    [
        {"parents": ["missing"]},
        {"known": 1},
        {"sector": True},
        {"neighbors": ["TIC 42", "tic:042"]},
        {"sha256": "unknown"},
        {"start_bjd": "2457010"},
        {"features": ["disposition"]},
        {"end_bjd": 2457010},
        {"parents": ["a"]},
    ],
)
def test_invalid_records(patch: Document) -> None:
    with pytest.raises(CaseError):
        partition(parse(study(record("a", **patch))))


def test_cycles_duplicates_and_unsupported_schema() -> None:
    with pytest.raises(CaseError, match="Cyclic"):
        partition(parse(study(record("a", parents=["b"]), record("b", parents=["a"]))))
    with pytest.raises(CaseError, match="Duplicate"):
        parse(study(record("a"), record("a")))
    with pytest.raises(CaseError, match="schema"):
        parse({**study(), "schema": 2})


def test_transitive_dependencies_and_deliberate_leaks() -> None:
    data = study(
        record("original", target="tic 00100", known=True, sector=1),
        record("new", target="TIC:100"),
        record("neighbor", target="TIC:101"),
        record("copy", sha256=digest(b"neighbor"), neighbors=["bridge"]),
        record("overlap", neighbors=["bridge"]),
        record("injection", parents=["overlap"]),
        record("independent"),
    )
    data["signals"][0]["claims"].append(
        {"source": "follow-up", "host": "TIC:101", "disposition": "EB", "available": "2024-01-01"}
    )
    book = parse(data)
    report = partition(book)
    group = next(g for g in report["groups"] if "original" in g["members"])
    assert set(group["members"]) == set(book.records) - {"independent"}
    assert report["counts"]["quarantine"] == 6
    assert report["assignments"]["independent"] == "blind"
    assert report["duplicate_tables"] == [digest(b"neighbor")]
    assert audit(book, report["assignments"]) == report
    for key in group["members"]:
        with pytest.raises(CaseError, match="Unsafe assignment"):
            audit(book, {**report["assignments"], key: "blind"})
    with pytest.raises(CaseError, match="cover every"):
        audit(book, {"independent": "blind"})
    assert book.signals["TOI:12.01"].verdicts(book.as_of)["latest"] == "host_conflict"


def test_split_is_label_independent_and_order_stable() -> None:
    observations = [
        record("early", sector=1),
        record("late", target="early", sector=5),
        record("distant"),
        *[record(str(i), sector=3) for i in range(5)],
    ]
    a = partition(parse(study(*observations)))
    b = partition(parse({**study(*reversed(observations)), "signals": []}))
    assert a["assignments"] == b["assignments"]
    assert a["counts"] == dict(train=3, tune=1, calibrate=1, blind=1, quarantine=2)
    assert a["assignments"]["early"] == a["assignments"]["late"] == "quarantine"


def test_duplicate_products_cannot_earn_repeated_credit() -> None:
    book = parse(study(record("a"), record("b", sha256=digest(b"a"))))
    with pytest.raises(CaseError, match="duplicate tables"):
        evaluate(
            book, encode({"snapshot": book.fingerprint, "alerts": [], "role": "blind"}).encode()
        )


def test_project_rejects_indirect_labels_and_unsafe_tables() -> None:
    data = json.loads(TABLE)
    data["release_notes"] = "planet outcome"
    data["observation"] = "candidate alias"
    data["product"] = "known false alarm"
    raw = encode(data).encode()

    def build(**values: object) -> Collection:
        return parse(
            study(record("a", **{"target": data["target"], "sha256": digest(raw), **values}))
        )

    packet = project(build(), "a", raw)
    assert set(packet) == {"columns", "time_scale", "reference_jd", "samples"}
    assert packet["samples"][4] == ["1.000000000000000001", 997.5, 0]
    assert packet["columns"] == ["time_days", "flux", "quality"]
    for forbidden in ("planet", "candidate", "false", "Simulated star", "row", "cadence"):
        assert forbidden not in encode(packet)
    for book in (build(known=True), build(target="other"), build(start_bjd="2457001")):
        with pytest.raises(CaseError):
            project(book, "a", raw)
    with pytest.raises(CaseError, match="differs"):
        project(build(), "a", TABLE)
    data["samples"][0]["vetter_score"] = 0.9
    with pytest.raises(CaseError, match="fields"):
        project(build(), "a", encode(data).encode())


@pytest.mark.parametrize("same_source", [True, False])
def test_hidden_copies_across_partitions(tmp_path: Path, same_source: bool) -> None:
    data = json.loads(TABLE)
    records = []
    for key, sector in [("a", 1), ("b", 6)]:
        data["target"] = key
        if same_source:
            data["source_sha256"] = digest(b"one original file")
        if key == "b":
            data["samples"].reverse()
            data["reference_jd"] = "2456999"
            for row in data["samples"]:
                row["time"] = str(Decimal(row["time"]) + 1)
                row["quality"] = 1
            if same_source:
                data["samples"][0]["flux"] = 0
        raw = encode(data).encode()
        (tmp_path / f"{key}.json").write_bytes(raw)
        records.append(record(key, sector=sector, sha256=digest(raw)))
    book = parse(study(*records))
    assert not partition(book)["duplicate_tables"]
    with pytest.raises(CaseError, match="Shared upstream" if same_source else "Duplicate time"):
        verify_tables(book, tmp_path)
