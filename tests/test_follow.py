"""Round trips, counterexamples and independent checks on follow-up inference."""

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document
from missing_light.follow_campaign import campaign, receipt
from missing_light.follow_cli import perform
from missing_light.follow_decision import prepare, replay
from missing_light.follow_photometry import detector, schedule
from missing_light.follow_timing import timing


def read(path: Path) -> Document:
    doc: Document = json.loads(path.read_bytes())
    return doc


def run(root: Path, mode: str, path: str, dest: str, parent: str = "forecast") -> Document:
    args = argparse.Namespace(action=mode, input=root / path, output=root / dest)
    if mode in ("record", "replay"):
        args.forecast = root / parent
        args.expect = read(args.forecast / "result.json")["forecast"]
    record = perform(args)
    assert (
        record["result_sha256"]
        == hashlib.sha256((root / dest / "result.json").read_bytes()).hexdigest()
    )
    out = read(root / dest / "result.json")
    if out["forecast"]:
        assert (
            record["forecast"]
            == hashlib.sha256((root / dest / "forecast.json").read_bytes()).hexdigest()
        )
    return out


@pytest.fixture(scope="module")
def example(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("follow") / "working files"
    cmd = [
        sys.executable,
        "-I",
        str(Path(__file__).parents[1] / "examples/follow_trial.py"),
        str(root),
    ]
    subprocess.run(cmd, check=True)
    run(root, "freeze", "campaign.json", "forecast")
    subprocess.run([*cmd, str(root / "forecast")], check=True)
    return root


@pytest.fixture
def work(example: Path, tmp_path: Path) -> Path:
    return shutil.copytree(example, tmp_path / "copy")


def test_fixed_filter_and_gaussian_power_against_dense_covariance(work: Path) -> None:
    w = read(work / "campaign.json")["tests"][1]["window"]
    w.update(ramp=0, exposure_s=60, red_ppm=1450)
    for s in w["signals"].values():
        s["sigma_min"] = 0
    t = np.arange(-68, 69, 4, dtype=float)
    box = (abs(t) < 25).astype(float)
    y = 4 * t - 2110 * box + np.sin(t) * 300
    fit = detector(w, t, y)
    design = np.column_stack([np.ones(len(t)), t, -box])
    cov = np.eye(len(t)) * 1700**2 + 1450**2 * np.exp(-abs(t[:, None] - t) / 12)
    op = design.T @ np.linalg.inv(cov)
    variance = np.linalg.inv(op @ design)
    error = math.sqrt(variance[2, 2])
    assert fit["error_ppm"] == pytest.approx(error)
    assert fit["depth_ppm"] == pytest.approx((variance @ op @ y)[2])
    short, long, _ = fit["limits"]
    assert short["power"] == pytest.approx(
        0.01 + 0.49 * math.erfc((3 - 2520 / error) / math.sqrt(2))
    )
    assert short["matched_ppm"] == pytest.approx(short["required_ppm"])
    assert long["matched_ppm"] is None
    assert long["power"] == pytest.approx(0.01 + 0.49 * math.erfc(3 / math.sqrt(2)))


def test_gaps_and_uncertainty_limit_negative_evidence(work: Path) -> None:
    w = read(work / "campaign.json")["tests"][1]["window"]
    t = schedule(w, 120, [[-70, 70]])
    assert not detector(w, t[abs(t) > 25])["usable"]
    assert not detector(w, t[t < 25])["usable"]
    w["signals"]["Short orbit"]["sigma_min"] = 150
    limit = detector(w, t)["limits"][0]
    assert limit["power"] < 0.3 and limit["matched_ppm"] is None
    with pytest.raises(CaseError):
        schedule(w, 80, [[-70, 70]])
    with pytest.raises(CaseError):
        schedule(w, 120, [[-70, 0], [-1, 70]])


def test_archive_counts_planned_trials_including_lost_windows(work: Path) -> None:
    out = run(work, "archive", "archive.json", "screen")
    dip, near, empty, gap = out["searches"]
    assert dip["status"] == near["status"] == "Candidate dip"
    assert near["window"]["aperture"] == "Field 84 B"
    assert abs(near["best"]["shift_min"] - 4) <= 2
    assert empty["status"] == "No significant dip"
    assert gap["bound"] is None and gap["data"]["excluded"] == 31
    assert dip["trials"] == 44
    assert dip["bound"] == pytest.approx(22 * math.erfc(dip["best"]["z"] / math.sqrt(2)), abs=0)
    assert near["test"]["limits"][2]["loss_ppm"] == 50000


@pytest.mark.parametrize("fault", ["aperture", "time", "exposure", "mask", "origin", "clock"])
def test_archive_rejects_misbound_data(work: Path, fault: str) -> None:
    plan = read(work / "archive.json")
    s = plan["searches"][0]
    if fault == "aperture":
        s["window"]["aperture"] = "Field 84 B"
    elif fault == "time":
        t = read(work / "detected.json")
        t["samples"][4]["time"] = t["samples"][3]["time"]
        (work / "detected.json").write_text(json.dumps(t))
    elif fault == "exposure":
        s["window"]["exposure_s"] = 150
    elif fault == "origin":
        plan["kind"] = "observation"
    elif fault == "clock":
        plan["clock"] = "JD_UTC"
    else:
        s["selection"]["mask"] = [3000]
    (work / "bad.json").write_text(json.dumps(plan))
    with pytest.raises(CaseError):
        run(work, "archive", "bad.json", "bad")
    assert not (work / "bad").exists()


@pytest.mark.parametrize(
    ("name", "status", "weight"),
    [
        ("detected", "Detected", 0.97047),
        ("quiet", "Informative absence", 0.01672),
        ("cloud", "Inconclusive", 0.28),
        ("partial", "Inconclusive", 0.28),
    ],
)
def test_forecast_reopens_by_name_even_with_sorted_keys(
    work: Path, name: str, status: str, weight: float
) -> None:
    earlier = read(work / "forecast/result.json")
    raw = read(work / "campaign.json")
    tests = raw["tests"]
    assert next(iter(tests[1]["window"]["signals"])) == "Short orbit"
    (work / "sorted.json").write_text(json.dumps(raw, sort_keys=True))
    sorted_run = run(work, "freeze", "sorted.json", "sorted")
    assert sorted_run["modes"] == earlier["modes"]
    r = run(work, "record", "return-" + name + ".json", "after")
    assert r["initial"] == earlier["initial"]
    assert r["actions"] == earlier["actions"]
    assert r["spent"] == 2.4
    row = r["history"][0]
    assert row["status"] == status
    assert row["after"][0] == pytest.approx(weight, abs=1e-5)
    assert row["forecast"] == earlier["forecast"]
    assert r["modes"][0]["earliest"] == "Colour contrast"
    if status == "Inconclusive":
        assert row["before"] == row["after"] and not row["disfavoured"]


def test_actual_precision_and_alternative_model_failure(work: Path) -> None:
    event = read(work / "return-quiet.json")
    event["measurement"]["white_ppm"] = 7000
    (work / "weak.json").write_text(json.dumps(event))
    row = run(work, "record", "weak.json", "weak")["history"][0]
    assert row["status"] == "Weak absence" and row["after"][0] > 0.2
    book = read(work / "forecast/forecast.json")
    for s in book["plan"]["tests"][1]["window"]["signals"].values():
        s["offset_min"] = 0
        s.update(depth_ppm=2800, share=0.9)
    run(work, "record", "return-quiet.json", "quiet")
    raw = read(work / "quiet/forecast.json")["events"][0]
    raw["forecast"] = receipt(book)
    book["events"].append(raw)
    r = campaign(book)["history"][0]
    assert r["status"] == "Shared mismatch" and not r["disfavoured"]


def test_history_is_bound_to_each_parent_and_independent_group(work: Path) -> None:
    first = run(work, "record", "return-quiet.json", "first")
    event = read(work / "return-image.json")
    with pytest.raises(CaseError, match="different forecast"):
        run(work, "record", "return-image.json", "second", "first")
    event.update(forecast=first["forecast"], note="</script><script>alert(1)</script>")
    (work / "next.json").write_text(json.dumps(event))
    second = run(work, "record", "next.json", "second", "first")
    assert second["history"][1]["before"] == first["history"][0]["after"]
    assert second["history"][1]["after"][0] == pytest.approx(0.00260952)
    assert event["note"] not in (work / "second/report.html").read_text(encoding="utf-8")
    book = read(work / "second/forecast.json")
    book["events"][0]["note"] = "rewritten"
    with pytest.raises(CaseError, match="history"):
        campaign(book)
    (work / "first/forecast.json").write_bytes(b"{}")
    with pytest.raises(CaseError, match="trusted receipt"):
        run(work, "record", "next.json", "bad", "first")


@pytest.mark.parametrize("fault", ["group", "repeated", "budget", "expired", "overlap", "source"])
def test_reject_double_counting_and_expired_actions(work: Path, fault: str) -> None:
    run(work, "record", "return-quiet.json", "first")
    book = read(work / "first/forecast.json")
    first = book["events"].pop()
    second: Document = dict(first, test="Colour contrast")
    second["data"] = dict(first["data"], table_sha256="b" * 64)
    tests = book["plan"]["tests"]
    if fault == "group":
        tests[2]["group"] = tests[1]["group"]
    elif fault == "budget":
        book["plan"]["cost"]["budget_h"] = 4
    elif fault == "expired":
        second["test"] = "Shared crossing"
    elif fault == "overlap":
        tests[2]["window"]["bjd_tdb"] = "2461060.01"
    elif fault == "source":
        first["data"]["upstream"] = second["data"]["upstream"] = "c" * 64
    else:
        second["test"] = first["test"]
    for event in (first, second):
        event["forecast"] = receipt(book)
        book["events"].append(event)
    with pytest.raises(CaseError, match=r"over-budget|underlying exposures"):
        campaign(book)


def test_passband_error_is_actionable_and_atomic(
    work: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    event = read(work / "return-quiet.json")
    event["measurement"]["band"] = "g"
    (work / "bad.json").write_text(json.dumps(event))
    assert (
        main(
            [
                "follow",
                "record",
                str(work / "forecast"),
                str(work / "bad.json"),
                str(work / "bad"),
                "--expect",
                event["forecast"],
                "--json",
            ]
        )
        == 2
    )
    assert "passband" in json.loads(capsys.readouterr().out)["error"]
    assert not (work / "bad").exists()


def test_information_cost_and_unusable_channel(work: Path) -> None:
    book = read(work / "forecast/forecast.json")
    p = book["plan"]
    obs = p["tests"][3]
    names = [s["name"] for s in p["scenarios"]]
    obs.update(
        hours=2,
        clear=0.8,
        likelihoods={
            "Yes": dict(zip(names, [1, 1, 0], strict=True)),
            "No": dict(zip(names, [0, 0, 1], strict=True)),
        },
    )
    p["tests"] = [dict(obs, id="Impossible", clear=0), obs]
    ref, _, poor, low = campaign(book)["modes"]
    assert ref["earliest"] == ref["next_test"] == "Close pair"
    score, none = ref["ranked"]
    h = -0.52 * math.log2(0.52) - 0.48 * math.log2(0.48)
    assert score["per_hour"] == pytest.approx(0.8 * h / 2)
    assert score["per_usable"] == pytest.approx(h / 2)
    assert score["net"] == pytest.approx(0.8 * 1.3 - 0.2)
    assert none["bits"] == 0 and none["per_usable"] is None
    assert poor["ranked"][0]["bits"] == pytest.approx(0.35 * score["bits"])
    assert low["ranked"][0]["bits"] < score["bits"]
    p["cost"]["per_hour"] = 2
    assert campaign(book)["modes"][0]["next_test"] is None
    obs["likelihoods"]["Yes"][names[0]] = 0
    with pytest.raises(CaseError, match="sum to one"):
        campaign(book)


def test_benchmark_uses_only_selected_outcomes_and_scores_truth_later(work: Path) -> None:
    p = read(work / "campaign.json")
    actions = prepare(p)
    case = read(work / "cases-reference.json")["cases"][0]
    out = dict(case["outcomes"])
    out["Colour contrast"] = "Quiet"
    other = dict(out)
    other["Shared crossing"] = "Quiet" if out["Shared crossing"] == "Dip" else "Dip"
    a = dict(case, truth="Short orbit", outcomes=out)
    b = dict(case, system="control", truth="Nearby binary", outcomes=other)
    result = replay(p, actions, [a, b])
    one, two = [c["runs"]["Adaptive"] for c in result["cases"]]
    assert one["trace"] == two["trace"]
    assert one["trace"][0]["id"] == "Colour contrast"
    assert "Shared crossing" not in [v["id"] for v in one["trace"]]
    for row in result["cases"]:
        assert row["runs"]["Fixed"]["trace"][0]["id"] == "Shared crossing"
        assert row["runs"]["Full budget"]["hours"] <= 9.5
    assert one["false_dismiss"] and not two["false_dismiss"]
    assert one["loss"] - two["loss"] == pytest.approx(18)
    with pytest.raises(CaseError, match="one held-out"):
        replay(p, actions, [a, a])
    with pytest.raises(CaseError):
        replay(p, actions, [a, dict(b, outcomes={})])


def test_timing_predicts_new_epoch_or_withholds(work: Path) -> None:
    r = run(work, "timing", "timing.json", "clock")
    assert not r["flags"] and len(r["epochs"]) == 5
    assert r["revision"]["period_days"] == pytest.approx(3, abs=4e-5)
    pred = r["revision"]["prediction"]
    assert abs(float(pred["bjd_tdb"]) - 2461147) * 1440 < 3 * pred["sigma_min"]
    bad = timing(read(work / "offset.json"))
    assert "Systematic observer offset" in bad["flags"]
    assert bad["revision"] is None and 3.5 < bad["offsets"][0]["offset_min"] < 4.5


@pytest.mark.parametrize(
    "fault", ["time", "source", "observer", "unshared", "cycle", "clock", "tension"]
)
def test_timing_rejects_ambiguous_submissions(work: Path, fault: str) -> None:
    p = read(work / "timing.json")
    a, b = p["records"][:2]
    if fault == "clock":
        a["clock"] = "HJD_UTC"
        with pytest.raises(CaseError, match="BJD_TDB"):
            timing(p)
        return
    if fault == "time":
        b["bjd_tdb"] = a["bjd_tdb"] + "0"
    elif fault == "unshared":
        b["observer"] = "Other site"
    elif fault == "tension":
        a["bjd_tdb"] = "2461057.02"
        b["bjd_tdb"] = "2461057.0201"
    elif fault == "cycle":
        b["cycle"] = 1
    else:
        b[fault] = a[fault]
    result = timing(p)
    assert result["revision"] is None
    assert result["duplicates"] == int(fault in ("time", "source", "observer"))
    if fault == "tension":
        assert "Linear timing tension" in result["flags"]
