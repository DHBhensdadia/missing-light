"""Exercise the measurement and scoring boundary on a small synthetic detector."""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.pixel_inputs import load
from missing_light.recovery import analyze, trace, verdict
from missing_light.recovery_counts import STAGES, flow, fraction, survey
from missing_light.recovery_pixels import implant, prepare
from missing_light.trial_models import Orbit


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("pixel") / "example"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/stellar_recovery.py"),
            str(path),
        ],
        check=True,
    )
    return path


@pytest.fixture
def plan(demo: Path) -> Document:
    data: Document = json.loads((demo / "plan.json").read_bytes())
    data["study"] = str(demo / "field.json")
    return data


@pytest.fixture(scope="module")
def result(demo: Path) -> Document:
    return analyze(demo / "plan.json")


def test_trace_conserves_draws(result: Document) -> None:
    draws = [d for s in result["slices"] for c in s["cells"] for d in c["draws"]]
    assert len({d["id"] for d in draws}) == result["draws"] == 411
    assert result["frames"] == 143
    assert result["excluded"] == 1
    assert result["inject_sigma"] != result["model_sigma"]
    left = 411
    for step in result["flow"]:
        assert step["entered"] == left
        left -= sum(d["stop"] == step["stage"] for d in draws)
        assert left == step["passed"]
    assert left == sum(d["stop"] == "recovered" for d in draws)
    assert all(
        any(d["stop"] == key for d in draws)
        for key in ("geometry", "coverage", "classification", "ranking", "search")
    )
    assert flow([dict(stop=s) for s in STAGES])[-1]["passed"] == 0
    with pytest.raises(CaseError):
        flow([dict(stop="unknown")])


@pytest.mark.parametrize(("index", "radius"), [(0, 0.12), (1, 0.16)])
def test_blended_host_with_mismatched_width(result: Document, index: int, radius: float) -> None:
    layer = result["slices"][index]
    c = next(x for x in layer["cells"] if x["period"] == 0.4 and x["radius"] == radius)
    assert c["total"]["rate"] >= 0.8
    for d in c["draws"]:
        if d["stop"] == "recovered":
            assert d["peaks"]["clean"]["vet"]["host"] == layer["star"]
            assert d["peaks"]["clean"]["match"] == "exact"
            assert d["support"]["intrinsic_ppm"] > d["aperture_ppm"] > 0
    large = next(x for x in layer["cells"] if x["period"] == 0.4 and x["radius"] == 0.28)
    assert large["total"]["hits"] == 0 and large["detection"]["hits"] >= 8
    assert any(d["stop"] == "classification" for d in large["draws"])


def test_unconditional_conditional_sparse_and_empty(result: Document) -> None:
    cells = result["slices"][0]["cells"]
    a = next(c for c in cells if c["radius"] == 0.12 and c["period"] == 0.9)
    assert a["eligible"]["total"] < a["total"]["total"]
    assert a["eligible"]["hits"] == a["total"]["hits"]
    assert [d["phase"] for d in a["draws"]] == [d["phase"] for d in cells[0]["draws"]]
    assert not any(c["radius"] == 0.35 and c["period"] == 0.4 for c in cells)
    assert cells[-1]["total"] == fraction(0, 3)
    assert fraction(0, 0)["rate"] is None and fraction(7, 7)["interval"] is None
    assert fraction(0, 10)["interval"] == pytest.approx([0, 0.2775328])
    assert fraction(10, 10)["interval"] == pytest.approx([0.7224672, 1])
    assert fraction(5, 10)["interval"] == pytest.approx([0.2365931, 0.7634069])


def test_center_loss_and_partial_overlap() -> None:
    o = Orbit(0.4, 0.1, 0.1, 0.1, 4, 1)
    h = o.duration / 2
    times = np.array([0.1 - h, 0.1, 0.1 + h, 0.3, 0.5])
    loss, info = implant(times, o, 0.004)
    assert loss[1] == pytest.approx(0.01)
    assert 0 < loss[0] < 0.005 and loss[0] == pytest.approx(loss[2])
    assert loss[3] == 0 and loss[4] == pytest.approx(0.01)
    assert info["cycles"] == [0]


def test_original_control_and_cleaning_are_distinct(demo: Path) -> None:
    s = load(demo / "field.json")
    o = Orbit(0.4, 0.126, 0.08, 0.2, 4, 1)
    exposure = 600 / 86400
    loss, _ = implant(prepare(s).time, o, exposure)
    s.flux[s.good] = np.nanmedian(s.flux[s.good], axis=0) + np.random.default_rng(32).normal(
        0, 1.5, s.flux[s.good].shape
    )
    s.shifts[s.good, 0] = loss
    s.shifts[s.good, 1] = 0
    f = prepare(s)
    grid = dict(periods=[0.3, 0.4, 0.5], threshold=6, hours=1, capacity=1)
    original = f.flux.copy()
    a = trace(f, f.profiles[0], "Target", o, exposure, grid, f.measure(f.flux, grid), [])
    assert np.array_equal(f.flux, original)
    assert a["stop"] == "cleaning" and a["retained_power"] < 1e-10
    assert a["peaks"]["raw"]["match"] == "exact"
    f.flux -= loss[:, None] * f.profiles[0]
    b = trace(f, f.profiles[0], "Target", o, exposure, grid, f.measure(f.flux, grid), [])
    assert b["stop"] == "control" and "peaks" not in b


def test_indistinguishable_or_missing_rival(demo: Path, plan: Document) -> None:
    f = prepare(load(demo / "field.json"))
    grid = plan["search"]
    o = Orbit(0.4, 0.126, 0.12, 0.2, 4, 1)
    f.profiles[1] = f.profiles[0].copy()
    loss, _ = implant(f.time, o, 600 / 86400)
    changed = f.flux - loss[:, None] * f.profiles[0]
    vet = f.measure(changed, grid)["clean"]["vet"]
    assert vet["margin"] == 0 and vet["host"] is None
    f.profiles = f.profiles[:1]
    f.stars = f.stars[:1]
    single = f.measure(changed, grid)["clean"]["vet"]
    assert single["host"] is None and "alternative" in single["reason"]


def test_ties_wrong_star_and_alias() -> None:
    grid = dict(threshold=5, capacity=2)
    peak = dict(score=7, match="exact", vet=dict(host="B", cause="compatible"))
    d: Document = dict(peaks=dict(clean=peak, raw=dict(score=0, match="none")))
    assert verdict(d, "A", grid, [])[0] == "host"
    assert verdict(d, "B", grid, [8, 7])[0] == "ranking" and d["rank"] == [2, 3]
    assert verdict(d, "B", grid, [7])[0] == "recovered"
    peak["match"] = "half"
    assert "alias" in verdict(d, "B", grid, [])[1]


def test_complete_replicas_not_individual_peaks(plan: Document) -> None:
    cfg = plan["survey"]
    for i, r in enumerate(cfg["replicas"]):
        for j, p in enumerate(r["peaks"]):
            p.update(event="shared" if j < 5 else "other", score=(7 if j < 6 and i % 2 else 0))
    data = survey(cfg, 1)
    assert data and len(data["replicas"]) == 32
    all_stars, long, short = data["groups"]
    stats = all_stars["estimates"][1]
    assert stats["raw"]["mean"] == 3 and stats["unique"]["mean"] == 1
    assert stats["unique"]["standard_error"] == pytest.approx(1 / math.sqrt(31))
    assert sum(g["estimates"][1]["unique"]["mean"] for g in (short, long)) == 1.5
    assert stats["unique"]["any_alert"] == fraction(16, 32)
    empty = all_stars["estimates"][2]["unique"]
    assert empty["mean"] == 0 and empty["any_alert"]["interval"][1] > 0
    assert survey(None, 1) is None


@pytest.mark.parametrize("bad", ["missing", "copy", "repeat", "sector", "few", "event"])
def test_invalid_survey(plan: Document, bad: str) -> None:
    cfg = plan["survey"]
    reps = cfg["replicas"]
    peaks = reps[0]["peaks"]
    if bad == "missing":
        peaks.pop()
    elif bad == "copy":
        peaks[0] = peaks[1]
    elif bad == "repeat":
        reps.append(reps[0])
    elif bad == "sector":
        cfg["sector"] = 2
    elif bad == "event":
        peaks[0]["event"] = ""
    else:
        del reps[6:]
    with pytest.raises(CaseError):
        survey(cfg, 1)


@pytest.mark.parametrize(
    "bad", ["duplicate", "exposure", "orbit", "star", "draws", "queue", "impact"]
)
def test_invalid_plan(plan: Document, tmp_path: Path, bad: str) -> None:
    layer = plan["slices"][0]
    if bad == "duplicate":
        layer["cells"].append(layer["cells"][0])
    elif bad == "exposure":
        plan["exposure_s"] = 900
    elif bad == "orbit":
        layer["density"] = 0.05
    elif bad == "star":
        layer["star"] = "Missing"
    elif bad == "queue":
        plan["queue"] = [False]
    elif bad == "impact":
        layer["impact"] = -1
    else:
        layer["cells"][0][-1] = 257
    path = tmp_path / "plan.json"
    path.write_text(encode(plan))
    with pytest.raises(CaseError):
        analyze(path)


def test_offline_report_replay_and_no_overwrite(
    plan: Document, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan["slices"] = plan["slices"][:1]
    plan["slices"][0]["cells"] = [[0.4, 0.12, 9]]
    plan["survey"]["source"] = "</script><img src=x>"
    path = tmp_path / "study.json"
    path.write_text(encode(plan))
    output = tmp_path / "test.html"
    args = ["recovery", str(path), "--json", "--html", str(output)]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(encode(analyze(path)))
    page = output.read_text(encoding="utf-8")
    assert "recovery/1" in page and "@JS@" not in page and "</script><img" not in page
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed"
    assert output.read_text(encoding="utf-8") == page
