import json
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from threading import Barrier

import pytest

from missing_light import investigation
from missing_light.evidence import CaseError, Document, Observation, digest
from missing_light.investigation import Case
from missing_light.journal import transaction
from missing_light.measurement import Window, compute, environment

RAW = (Path(__file__).parents[1] / "examples/window.json").read_bytes()
WINDOW = Window("1", "1.2", 17, minimum=3)


@pytest.fixture
def case(tmp_path: Path) -> Case:
    c = Case(tmp_path / "series #1.sqlite")
    c.create("Where is the loss?", "A")
    c.revise("initial", "B", raw=RAW)
    return c


def test_atomic_case_creation_and_failed_writes(case: Case) -> None:
    with pytest.raises(CaseError, match="already exists"):
        case.create("overwrite", "A")
    with pytest.raises(CaseError, match="absent"):
        case.revise("fail", "B", base=2, raw=RAW + b" ", exclude={999: "missing"})
    with pytest.raises(InterruptedError), transaction(case.path, write=True) as tx:
        tx.append("note", "A", {})
        raise InterruptedError
    assert [e.id for e in case.history()] == [1, 2]
    with closing(sqlite3.connect(case.path)) as db:
        assert db.execute("SELECT content FROM inputs").fetchall() == [(RAW,)]
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_read_never_creates_a_missing_case(tmp_path: Path) -> None:
    c = Case(tmp_path / "missing.sqlite")
    with pytest.raises(CaseError):
        c.history()
    assert not c.path.exists()
    c.path.write_bytes(b"")
    with pytest.raises(CaseError, match="not a Missing Light"):
        c.history()


@pytest.mark.parametrize(
    ("statement", "message"),
    [
        ("UPDATE history SET body='{}' WHERE id=2", "checksum"),
        ("DELETE FROM history WHERE id=2", "incomplete"),
        ("UPDATE history SET id=10 WHERE id=2", "sequence"),
        ("PRAGMA user_version=999", "schema"),
        ("UPDATE inputs SET content=x'1234'", "damaged input"),
        ("DELETE FROM inputs", "damaged input"),
    ],
)
def test_damaged_evidence(case: Case, statement: str, message: str) -> None:
    with closing(sqlite3.connect(case.path)) as db:
        db.execute(statement)
        db.commit()
    with pytest.raises(CaseError, match=message):
        case.show(2)


def test_late_result_and_note_follow_original_selection(case: Case) -> None:
    plan = case.plan(2, WINDOW, "A")
    note = case.note(2, "check the central point", "A", cadence=105, run=plan.id)
    changed = case.revise("try stricter mask", "B", base=2, exclude={105: "suspect"})
    assert case.compare(2, changed.id)["mask"] == {"105": {"before": None, "after": "suspect"}}
    result = case.execute(plan.id, "worker")
    assert result.data["revision"] == 2
    out = result.data["output"]
    assert out["loss_ppm"] == pytest.approx(2500, abs=1e-6)
    assert out["members"]["center"] == [104, 105, 106]
    assert out["resampling_sd_ppm"] > 0
    assert case.execute(plan.id, "other worker") == result
    assert len(case.history()) == 6
    assert plan.data["input"] == digest(RAW)
    assert plan.data["parameters"]["seed"] == 17
    assert plan.data["bounds"]["draws"] == [2, 512]
    assert plan.data["environment"] == environment()
    assert plan.data["generator"] == "PCG64" and plan.data["model"] is None
    assert note.data["sample"]["time"] == "1.000000000000000001"
    assert note.data["metadata"]["time_scale"] == "TDB"
    assert (
        datetime.fromisoformat(note.utc).utcoffset()
        == datetime.fromisoformat("2000-01-01T00:00Z").utcoffset()
    )
    assert case.show(2, 105)["notes"] == [note.id]
    assert case.show(changed.id, 105)["notes"] == []
    plan2 = case.plan(changed.id, WINDOW, "A")
    out2 = case.execute(plan2.id, "A").data["output"]
    assert out2["counts"] == {"pre": 3, "center": 2, "post": 3}
    assert out2["status"] == "insufficient_samples" and "loss_ppm" not in out2
    assert case.replay(plan2.id, "A").data["comparison"]["passed"]
    restored = case.revise("restore", "A", base=changed.id, restore=[105])
    assert case.compare(2, restored.id)["mask"] == {}
    copy = Case(case.path.with_name("moved.sqlite"))
    shutil.copyfile(case.path, copy.path)
    assert copy.history() == case.history()
    for _ in range(2):
        replay = copy.replay(plan.id, "B")
        assert replay.data["original"] == result.id
        assert replay.data["comparison"]["passed"]
        assert replay.data["output"] == out
    assert len(copy.history()) == len(case.history()) + 2


def test_distinct_reduction_never_inherits_anchors(case: Case) -> None:
    original = case.revise(
        "keep artifacts visible",
        "A",
        base=2,
        exclude={107: "flag"},
        hypotheses=[dict(name="one", host="A", period_days="2", events=[105])],
    )
    case.note(original.id, "flagged", "B", cadence=107)
    new = json.loads(RAW)
    new["samples"].reverse()
    new["samples"][4].update(flux=32, quality=0)
    new["release"] = "2"
    replacement = case.revise("new reduction", "A", base=original.id, raw=json.dumps(new).encode())
    detail = case.show(replacement.id, 107)
    assert detail["sample"]["flux"] == 32 and not detail["notes"]
    assert detail["exclusion"] is None and detail["data"]["signals"] == []
    assert case.show(original.id, 107)["sample"]["quality"] == 8
    diff = case.compare(original.id, replacement.id)
    assert not diff["same_input"] and diff["metadata"]["release"] == {"before": "1", "after": "2"}


def test_competing_assignments_are_branches(case: Case) -> None:
    raw = json.loads(RAW)
    for i, s in enumerate(raw["samples"]):
        s["time"] = str(2 * i)
    base = case.revise("event representatives", "A", base=2, raw=json.dumps(raw).encode())
    single = [dict(name="short", host=None, period_days="2", events=[101, 102, 103, 104])]
    split = [
        dict(name="first", host="A", period_days="4", events=[101, 103]),
        dict(name="second", host="B", period_days="4", events=[102, 104]),
    ]
    a = case.revise("one", "A", base=base.id, hypotheses=single)
    b = case.revise("two", "B", base=base.id, hypotheses=split)
    assert case.compare(a.id, b.id)["signals"] == {"before": single, "after": split}
    with pytest.raises(CaseError, match="Repeated event"):
        case.revise("ambiguous", "B", base=base.id, hypotheses=single + split)


@pytest.mark.parametrize("field", ["label", "fit", "host"])
def test_review_chain_and_stale_predecessors(case: Case, field: str) -> None:
    run = case.plan(2, WINDOW, "A").id
    with pytest.raises(CaseError):
        case.review(run, field, "uncertain", "no result", "A")
    result = case.execute(run, "A")
    first = case.review(run, field, "uncertain", "limited coverage", "A")
    second = case.review(run, field, "disputed", "check neighbor", "B", supersedes=first.id)
    for predecessor in (None, first.id):
        with pytest.raises(CaseError, match="Stale"):
            case.review(run, field, "lost update", "too late", "A", supersedes=predecessor)
    other = case.revise("branch", "A", base=2)
    review = case.compare(2, other.id)["findings"]["before"][0]["reviews"][field]
    assert review["id"] == second.id
    assert case.show(second.id)["data"]["supersedes"] == first.id
    assert case.show(first.id)["data"]["reason"] == "limited coverage"
    assert case.show(result.id)["data"] == result.data


def test_bad_links_are_rejected(case: Case) -> None:
    run = case.plan(2, WINDOW, "B").id
    other = case.revise("new branch", "B", base=2).id
    for attempt in (
        lambda: case.note(2, "unanchored", "B"),
        lambda: case.note(other, "wrong", "B", run=run),
        lambda: case.show(-1),
        lambda: case.show(1, 105),
        lambda: case.execute(2, "B"),
        lambda: case.replay(run, "B"),
        lambda: case.revise("silent root", "B", raw=RAW),
        lambda: case.revise("wrong", "B", base=2, restore=[101]),
        lambda: case.revise("", "B", base=2),
        lambda: case.revise("bad", "", base=2),
    ):
        with pytest.raises(CaseError):
            attempt()
    assert len(case.history()) == 4


def test_concurrent_completion_while_revising(case: Case, monkeypatch: pytest.MonkeyPatch) -> None:
    run = case.plan(2, WINDOW, "B").id
    barrier = Barrier(3, timeout=10)

    def paused(obs: Observation, mask: Document, window: Window) -> Document:
        barrier.wait()
        barrier.wait()
        return compute(obs, mask, window)

    monkeypatch.setattr(investigation, "compute", paused)
    with ThreadPoolExecutor(2) as pool:
        pending = [pool.submit(case.execute, run, by) for by in ("X", "Y")]
        barrier.wait()
        case.revise("while running", "A", base=2, exclude={105: "noise"})
        barrier.wait()
        assert pending[0].result() == pending[1].result()
    assert [e.kind for e in case.history()][-2:] == ["revision", "result"]
    assert len(case.history()) == 5


def test_check_covers_inactive_branches(case: Case) -> None:
    case.revise("alternate", "A", base=2, raw=RAW + b" ")
    assert case.check()["snapshots"] == 2
    with closing(sqlite3.connect(case.path)) as db:
        db.execute("DELETE FROM inputs WHERE fingerprint=?", (digest(RAW),))
        db.commit()
    assert case.show(3)["samples"] == 11
    with pytest.raises(CaseError, match="damaged input"):
        case.check()


def test_different_case_at_same_path_cannot_receive_result(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = case.plan(2, WINDOW, "A").id

    def replace_case(obs: Observation, mask: Document, window: Window) -> Document:
        case.path.rename(case.path.with_name("previous.sqlite"))
        case.create("Different investigation", "B")
        return compute(obs, mask, window)

    monkeypatch.setattr(investigation, "compute", replace_case)
    with pytest.raises(CaseError, match="changed"):
        case.execute(run, "A")
    assert len(case.history()) == 1
    assert len(Case(case.path.with_name("previous.sqlite")).history()) == 3


def test_conflicting_result_during_computation(case: Case, monkeypatch: pytest.MonkeyPatch) -> None:
    run = case.plan(2, WINDOW, "A").id

    def other_worker(obs: Observation, mask: Document, window: Window) -> Document:
        monkeypatch.setattr(investigation, "compute", compute)
        case.execute(run, "B")
        out = compute(obs, mask, window)
        out["loss_ppm"] += 1
        return out

    monkeypatch.setattr(investigation, "compute", other_worker)
    with pytest.raises(CaseError, match="Conflicting"):
        case.execute(run, "A")
    assert case.history()[-1].by == "B" and len(case.history()) == 4
