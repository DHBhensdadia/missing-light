"""Finite audits, tied budgets, clock contamination, changed claims and watch recovery."""

import json
import math
import os
import sqlite3
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from missing_light import snapshots
from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.survey_budget import evaluate, population_interval, workload
from missing_light.survey_changes import calibration, compare
from missing_light.survey_signals import fit, release, screen, unusual
from missing_light.survey_watch import watch
from missing_light.transit_kernel import shape


@pytest.fixture(scope="module")
def study(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("releases")
    script = Path(__file__).parents[1] / "examples/release_trial.py"
    subprocess.run([sys.executable, "-I", str(script), str(folder)], check=True)
    return folder


def save(path: Path, value: object) -> Path:
    path.write_text(encode(value), encoding="utf-8")
    return path


def run(d: Document, benchmark: bool = True) -> Document:
    return evaluate(d, gate=7, audit=80, budget=80, seed=2901, benchmark=benchmark)


def test_interval_exact_coverage() -> None:
    assert population_interval(80, 80, 24) == [24, 24]
    assert population_interval(17, 0, 0) == [0, 17]
    assert population_interval(10, 2, 0) == [0, 7]
    for n in range(1, 19):
        for size in range(n + 1):
            ranges = [population_interval(n, size, k) for k in range(size + 1)]
            for total in range(n + 1):
                covered = sum(
                    math.comb(total, k) * math.comb(n - total, size - k)
                    for k, (lo, hi) in enumerate(ranges)
                    if lo <= total <= hi
                )
                assert covered * 100 >= 95 * math.comb(n, size)


def test_do_not_split_ties_or_assume_unlabelled_negative() -> None:
    records = [
        dict(id=str(i), route="pass", truth=t, fit=dict(score=s))
        for i, (s, t) in enumerate([(2, "positive"), (2, None), (3, "negative")])
    ]
    w = workload(records, 2, False)
    assert w["choice"] == 1
    assert [q["reviews"] for q in w["points"]] == [0, 1, 3]
    assert w["points"][1]["unknown_outside"] == 1
    assert w["points"][1]["missed"] == 1
    assert w["points"][2]["retained"] == 1 and w["points"][2]["unknown"] == 1


def test_exact_template_between_bins(study: Path) -> None:
    f = release(study / "current.json")["records"][1]["flux"]
    f.update(cadence=1800.0, hours=3.0, noise_ppm=50.0)
    t = np.linspace(-1.5, 1.5, 31)
    f["loss_ppm"] = (25 + 48 * t + 700 * shape("limb", t - 0.2, 1.25, 1 / 6)).tolist()
    full = fit(f, "flexible")
    assert full["depth_ppm"] == pytest.approx(700.0)
    assert full["offset_hours"] == pytest.approx(0.6)
    assert full["rms_ppm"] < 1e-8 and full["kind"] == "limb"
    assert full["score"] > fit(f, "central")["score"]
    f["loss_ppm"] = [None] * 31
    assert screen(f) is None


def test_actual_compute_and_label_independence(study: Path) -> None:
    original = release(study / "current.json")
    selective = run(deepcopy(original), False)
    full = run(deepcopy(original))
    assert full["workload"] == selective["workload"]
    s = selective["screening"]
    assert s["actual_high"] is None and s["sampled"] == 80
    assert s["skipped_fits"] == s["supported"] - s["passed"] - 80
    assert s["interval"][0] <= full["screening"]["actual_high"] <= s["interval"][1]
    assert full["screening"]["actual_high"] > s["hits"]
    assert full["uniform"]["points"][-1]["reviews"] == s["supported"]
    for a, b in zip(selective["release"]["records"], full["release"]["records"], strict=True):
        if a["route"] == "skipped":
            assert a["fit"] is None and b["fit"]
        else:
            assert a["fit"] == b["fit"]
    for row in original["records"]:
        row.update(truth=None, review="dismiss", probability=1)
    blind = run(original, False)
    assert blind["workload"]["order"] == full["workload"]["order"]
    assert blind["screening"]["sample_ids"] == s["sample_ids"]
    assert blind["workload"]["known"] == 0
    assert blind["novelty"] == full["novelty"]


def test_synchrony_then_novelty(study: Path) -> None:
    records = release(study / "current.json")["records"]
    result = unusual(records)
    cluster = result["clusters"][0]
    assert cluster["ids"] == [f"T0{i}" for i in range(200, 206)]
    assert not set(cluster["ids"]).intersection(result["ranked"])
    assert records[210]["novelty"]["similar_group"] == cluster["anchor"]
    assert {"T0210", "T0220", "T0221"} <= set(result["ranked"][:5])
    sub = records[200:203]
    sub[0]["tick"] = None
    assert not unusual(sub)["clusters"]
    sub[0]["tick"] = sub[1]["tick"]
    sub[0]["catalogue"]["host"] = sub[1]["catalogue"]["host"]
    assert not unusual(sub)["clusters"]
    sub[0]["catalogue"]["host"] = "distinct"
    sub[0]["detector"] = "elsewhere"
    assert not unusual(sub)["clusters"]


def test_shift_controls_and_single_changes(study: Path) -> None:
    old = release(study / "previous.json")
    new = release(study / "current.json")
    mix = release(study / "mixture.json")
    for d in [old, new, mix]:
        run(d)
    pure = compare(old, mix)
    assert pure["reopen"] == []
    assert pure["drift"]["population"]["sector"]["total_variation"] == pytest.approx(0.1)
    ctrl = pure["drift"]["controls"]
    assert ctrl["harms"] == ctrl["fixes"] == 0 and ctrl["paired"] > 100
    result = compare(old, new)
    controls = result["drift"]["controls"]
    assert controls["harms"] > controls["fixes"] and controls["exact_p"] < 0.05
    assert len(result["added"]) == len(result["removed"]) == 100
    cases = {c["id"]: c for c in result["changes"]}
    assert 0 < len(result["reopen"]) < len(cases)
    changed = cases["T0250"]
    assert changed["steps"]["catalogue"]["claim"]["score"] == changed["before"]["score"]
    assert "period_days" in changed["steps"]["observation"]["changed"]
    assert cases["T0281"]["isolated"]["host"] == ["catalogue"]
    assert cases["T0282"]["isolated"]["review"] == ["review"]
    assert cases["T0283"]["isolated"]["truth"] == ["truth"]
    old["records"][250]["review"] = "unreviewed"
    new["records"][1]["flux"]["magnitude"] += 1
    updated = compare(old, new)
    assert "T0250" not in updated["reopen"] and "T0250" in updated["affected"]
    assert "T0001" in updated["drift"]["controls"]["excluded"]


def test_probability_diagnostics() -> None:
    a = calibration(
        [
            dict(truth="positive", probability=1),
            dict(truth="negative", probability=0.2),
            dict(truth=None, probability=0.9),
        ]
    )
    assert a["n"] == 2
    assert a["ece"] == pytest.approx(0.1)
    assert a["brier"] == pytest.approx(0.02)
    assert calibration([])["brier"] is None


@pytest.mark.parametrize(
    "issue", ["duplicate", "alias", "clock", "cadence", "future", "kind", "probability", "extra"]
)
def test_input_failures(study: Path, tmp_path: Path, issue: str) -> None:
    data = json.loads((study / "current.json").read_bytes())
    data["records"] = data["records"][:4]
    first, second = data["records"][:2]
    match issue:
        case "duplicate":
            first["flux"]["roots"] = second["flux"]["roots"]
        case "alias":
            first["target"], second["target"] = "tic0006", "TIC:6"
        case "clock":
            second["tick"] = -1
        case "cadence":
            first["flux"]["cadence"] = 0
        case "future":
            first["flux"]["available"] = "2027-01-01"
        case "kind":
            data["kind"] = "unlabelled"
        case "probability":
            second["probability"] = 1.5
        case "extra":
            first["disposition"] = "seen"
    with pytest.raises(CaseError):
        release(save(tmp_path / "input", data))


def test_partial_and_ineligible_cases(study: Path, tmp_path: Path) -> None:
    d = release(study / "current.json")
    d["records"] = d["records"][:1]
    result = run(d, False)
    assert result["screening"]["saved_fraction"] is None
    assert result["workload"]["choice"] == 0
    cmd = [
        "survey",
        "assess",
        str(study / "current.json"),
        "--gate",
        "7",
        "--audit",
        "0",
        "--budget",
        "0",
    ]
    assert main([*cmd, "--against", str(study / "previous.json")]) == 2
    dest = save(tmp_path / "kept.html", dict(saved=True))
    assert main([*cmd, "--html", str(dest)]) == 2
    assert json.loads(dest.read_bytes()) == {"saved": True}


def test_late_delivery_and_repeat(study: Path, tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    start = watch(study / "gap.json", db)
    if os.name == "posix":
        assert db.stat().st_mode & 0o077 == 0
    assert start["cursor"] == 1 and start["gaps"] == [2] and start["duplicates"] == 1
    backup = tmp_path / "backup"
    restored = tmp_path / "restored"
    receipt = snapshots.create(db, backup)
    assert receipt["store"] == "watch"
    snapshots.restore(backup, restored, receipt["sha256"])
    current = watch(study / "backfill.json", db)
    assert watch(study / "backfill.json", restored) == current
    assert current["cursor"] == 3 and not current["gaps"]
    assert [e["kind"] for e in current["additions"]] == ["reprocessed", "new sector"]
    assert current["coverage"][0]["missing"] == []
    assert current["coverage"][1]["missing"] == ["TIC:78"]
    again = watch(study / "backfill.json", db)
    assert again["duplicates"] == 2 and not again["additions"]
    assert again["events"] == current["events"]


def test_delivery_is_atomic_and_order_independent(study: Path, tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    feed = json.loads((study / "gap.json").read_bytes())
    first, _, third = feed["notices"]
    path = tmp_path / "chunk"
    feed["notices"] = [third]
    before = watch(save(path, feed), db)
    assert before["cursor"] == 0 and before["events"][-1]["kind"] == "first disposition"
    feed["notices"] = [first, dict(third, sector="3")]
    with pytest.raises(CaseError, match="changed in place"):
        watch(save(path, feed), db)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT seq FROM watch_batches").fetchall() == [(3,)]
    con.close()
    after = watch(study / "gap.json", db)
    assert after["superseded"][-1]["kind"] == "first disposition"
    assert after["events"][-1]["kind"] == "revised disposition"
    feed.update(stream="wrong", notices=[])
    with pytest.raises(CaseError, match="Stream"):
        watch(save(path, feed), db)


def test_inventory_and_second_product(tmp_path: Path) -> None:
    db = tmp_path / "watch.sqlite"
    save(
        tmp_path / "index.json",
        dict(
            sector=1,
            cadence_s=120,
            expected_ids=[42, 78, 999],
            archive=dict(selected_ids=[42, 999], processing="0152"),
        ),
    )
    feed = dict(
        stream="slice",
        targets=["tic:42", "TIC 78"],
        through=2,
        notices=[
            dict(seq=1, inventory="index.json"),
            dict(
                seq=2,
                sector="1",
                product="fast",
                expected=["TIC 42"],
                available={"TIC 42": "v2"},
                dispositions={},
            ),
        ],
    )
    state = watch(save(tmp_path / "notice", feed), db)
    assert [e["kind"] for e in state["events"]] == ["new sector", "additional product"]
    assert state["coverage"][0]["missing"] == ["TIC:78"]
    with pytest.raises(CaseError):
        watch(tmp_path / "notice", tmp_path / "notice")


def test_only_relevant_changes_reopen_and_joint_effect(study: Path) -> None:
    old = release(study / "previous.json")
    old["records"] = old["records"][1:4]
    run(old)
    new = deepcopy(old)
    new.update(name="Revision", date="2025-05-02")
    row = old["records"][0]
    r = new["records"][0]
    row["catalogue"]["radius_solar"] = None
    r["catalogue"]["radius_solar"] = 2.0
    # The deeper observation and the lower cut must both change to flip this decision.
    row["flux"]["loss_ppm"] = [0.0] * 31
    row["fit"] = fit(row["flux"], old["method"])
    r["flux"]["loss_ppm"] = [
        float(x)
        for x in shape("central", np.linspace(-1.5, 1.5, 31), 1.0, 0.0)
        * r["flux"]["noise_ppm"]
        * 1.5
    ]
    r["fit"] = fit(r["flux"], new["method"])
    assert 2.0 < r["fit"]["score"] < 5.0
    new["threshold"] = 2.0
    c = compare(old, new)["changes"][0]
    assert "signal" in c["joint_only"]
    assert c["status"] == "gained"
    new["records"][0]["target"] = "elsewhere"
    with pytest.raises(CaseError, match="identity"):
        compare(old, new)
    with pytest.raises(CaseError, match="date order"):
        compare(old, old)


def test_no_evidence_cannot_be_mistaken_for_stability(study: Path) -> None:
    old = release(study / "previous.json")
    old["records"] = old["records"][:10]
    run(old)
    later = deepcopy(old)
    later.update(name="Changed reference", date="2025-03-01", method="central")
    for r in later["records"]:
        r["truth"] = None
    run(later)
    c = compare(old, later)
    assert c["drift"]["after"]["error_rate"] is None
    assert c["drift"]["controls"]["paired"] == 0
    assert all("method" in row["steps"] for row in c["changes"])
    assert all(
        row["steps"]["truth"]["claim"]["score"] == row["before"]["score"] for row in c["changes"]
    )


def test_outer_bins_are_symmetric_and_exclude_both_boundaries() -> None:
    y = [0.0] * 31
    y[8] = 1e4
    y[22] = 2e4
    f = dict(loss_ppm=y, cadence=120.0, hours=2.0, noise_ppm=1.0)
    assert screen(f) == 0
    y[23] = 8.0
    expected = -0.5 / math.sqrt(1 / 7 + 1 / 16)
    assert screen(f) == pytest.approx(expected)
    y.reverse()
    assert screen(f) == pytest.approx(expected)
