"""Check time, provenance and scientific exclusions at the workspace boundary."""

from datetime import UTC, datetime
from io import BytesIO
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

import pytest

from missing_light import demo_joint, demo_night
from missing_light.desk_archive import binary, pack
from missing_light.desk_review import dispatch, read
from missing_light.evidence import CaseError, Document, decode, digest, encode


def simulation(root: Path, page: str, choice: str) -> tuple[str, Document]:
    item = dispatch(root, dict(op="start", page=page, example=True, choice=choice))
    return item["meta"]["id"], item["result"]


def ask(root: Path, key: str, op: str, **values: object) -> Document:
    result: Document = dispatch(root, dict(id=key, op=op, **values))["result"]
    return result


def test_compare_the_same_event_before_opening_later_timings(tmp_path: Path) -> None:
    key, night = simulation(tmp_path, "forecast", "plan")
    west, island = night["visits"][:2]
    assert west["window"] == island["window"]
    assert west["coverage"]["transit"]["lost_min"] == 0
    assert west["coverage"]["after"]["lost_min"] == pytest.approx(15, abs=0.01)
    assert island["status"] == "Full envelope"
    assert night["windows"][-1]["stale"] and not night["later"]
    assert [v["inside"] for v in ask(tmp_path, key, "later")["later"]] == [True, False]
    assert ask(tmp_path, key, "load") == night


def test_elapsed_minutes_across_midnight_and_the_repeated_hour(tmp_path: Path) -> None:
    _, night = simulation(tmp_path, "forecast", "civil")
    visit = night["visits"][0]
    a, b = visit["boundaries"]["nominal"]
    assert a["local"].startswith("2026-10-31") and b["local"].startswith("2026-11-01")
    assert a["fold"] == 0 and b["fold"] == 1
    grid = [datetime.fromisoformat(t).astimezone(UTC) for t in visit["local"]]
    assert all((y - x).total_seconds() == 60 for x, y in pairwise(grid))
    assert b["local"][11:16] < visit["mid"]["local"][11:16]


def test_forecast_chain_retains_gaps_and_refuses_stale_submissions(tmp_path: Path) -> None:
    key, initial = simulation(tmp_path, "campaign", "campaign")
    original = initial["forecast"]
    partial = ask(tmp_path, key, "record", choice="partial", expect=original)
    row = partial["history"][0]
    assert row["status"] == "Inconclusive" and row["before"] == row["after"]
    with pytest.raises(CaseError, match="latest"):
        ask(tmp_path, key, "record", choice="blue", expect=original)
    linked = ask(tmp_path, key, "record", choice="blue", expect=partial["forecast"])
    assert linked["parent"] == partial["forecast"] and linked["history"][0] == row
    assert ask(tmp_path, key, "original") == initial
    assert ask(tmp_path, key, "load") == linked
    bench = ask(tmp_path, key, "benchmark", choice="low")
    assert bench["parent"] == original and len(bench["cases"]) == 400
    blob = ask(tmp_path, key, "forecast-copy")["file"]
    with ZipFile(BytesIO(binary(blob))) as archive:
        ledger = archive.read("forecast.json")
        assert len(decode(ledger)["events"]) == 2
        assert digest(ledger) == linked["forecast"]
    saved = tmp_path / ("review-" + key) / "return-001" / "record" / "forecast.json"
    saved.write_bytes(saved.read_bytes() + b" ")
    with pytest.raises(CaseError, match="receipt"):
        ask(tmp_path, key, "load")


def test_nondetection_requires_coverage_and_sensitivity(tmp_path: Path) -> None:
    for choice, status in [
        ("noisy", "Weak absence"),
        ("quiet", "Informative absence"),
        ("cloud", "Inconclusive"),
    ]:
        key, initial = simulation(tmp_path, "campaign", "campaign")
        event = ask(tmp_path, key, "record", choice=choice, expect=initial["forecast"])["history"][
            0
        ]
        assert event["status"] == status
        if choice == "cloud":
            assert not event["likelihood"] and event["before"] == event["after"]
    _, archive = simulation(tmp_path, "campaign", "archive")
    assert archive["searches"][-1]["status"] == "Insufficient coverage"


def test_stored_tables_bound_reanalysis_and_preserve_original_offsets(tmp_path: Path) -> None:
    inputs = tmp_path / "inputs"
    demo_joint.example(inputs)
    files = [
        dict(name=name, file=pack((inputs / name).read_bytes()))
        for name in ("Survey A.json", "Survey B.json")
    ]
    data = dict(op="start", page="instruments", file=pack((inputs / "combined.json").read_bytes()))
    with pytest.raises(CaseError):
        dispatch(tmp_path, dict(data, files=files[:1]))
    ref = dispatch(tmp_path, dict(data, files=files))
    key = ref["meta"]["id"]
    original = ref["result"]
    assert original["imaging"]["uncovered"] == 4
    assert original["fits"][0]["velocity"]["offsets"]
    changed = ask(tmp_path, key, "exclude", index=-1)
    assert changed["physical"] is None and "No usable velocities" in changed["flags"]
    assert ask(tmp_path, key, "load") == original
    (tmp_path / ("review-" + key) / "input" / "Survey A.json").write_bytes(b"{}")
    with pytest.raises(CaseError, match="table"):
        ask(tmp_path, key, "exclude", index=0)


def test_invalid_input_does_not_create_a_study(tmp_path: Path) -> None:
    path = tmp_path / "example"
    demo_night.prepare(path)
    plan = read(path / "plan.json")
    patches: list[Document] = [dict(clock="UTC"), dict(sites=[])]
    for patch in patches:
        with pytest.raises(CaseError):
            dispatch(
                tmp_path,
                dict(op="start", page="forecast", file=pack(encode(dict(plan, **patch)).encode())),
            )
    for name in ["../series.json", "/outside", "./table.json"]:
        with pytest.raises(CaseError):
            dispatch(
                tmp_path,
                dict(
                    op="start",
                    page="timing",
                    file=pack(encode(dict(table=name)).encode()),
                    files=[dict(name=name, file=pack(b"{}"))],
                ),
            )
    assert not dispatch(tmp_path, dict(op="index"))["studies"]


def test_clock_disagreement_and_sparse_light_keep_the_original(tmp_path: Path) -> None:
    _, timing = simulation(tmp_path, "timing", "offset")
    assert "Systematic observer offset" in timing["flags"] and timing["revision"] is None
    key, original = simulation(tmp_path, "orbital", "phase")
    assert ask(tmp_path, key, "alias")["stable"] == ["Occultation"]
    sparse = ask(tmp_path, key, "sparse")
    assert all(f["reason"] and not f["components"] for f in sparse["fits"])
    assert len(original["stable"]) == 4 and ask(tmp_path, key, "load") == original
