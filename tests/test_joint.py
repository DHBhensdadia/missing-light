"""Independent checks and deliberately incompatible follow-up records."""

import hashlib
import json
import math
import subprocess
import sys
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document
from missing_light.joint_cli import perform
from missing_light.joint_fit import analyze
from missing_light.joint_imaging import imaging
from missing_light.joint_orbit import Orbit
from missing_light.joint_spectra import Spectra


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("joint") / "test data"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/joint_trial.py"),
            str(folder),
        ],
        check=True,
    )
    return folder


def read(path: Path) -> Document:
    d: Document = json.loads(path.read_bytes())
    return d


@pytest.fixture
def plan(work: Path) -> Document:
    d = read(work / "combined.json")
    d["period_days"] = [3.995, 4.005]
    return d


def test_recover_geometry_clock_and_independent_velocity_mass(work: Path, tmp_path: Path) -> None:
    path = work / "combined.json"
    dest = tmp_path / "report"
    rec = perform(path, dest)
    out = read(dest / "result.json")
    assert rec["result_sha256"] == hashlib.sha256((dest / "result.json").read_bytes()).hexdigest()
    assert out["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert not out["flags"]
    a = out["fits"][0]
    assert a["cycles"] == 200 and out["fits"][1]["delta"] > 1000
    assert abs(a["period_days"] - 4) < 3 * a["period_error_days"]
    assert abs(float(a["epoch"]) - 2457600) * 1440 < 0.6
    assert abs(a["radius_ratio"] - 0.091) < 0.001
    assert abs(a["impact"] - 0.42) < 0.05
    assert abs(a["scaled_axis"] - 10.6) < 0.2
    assert np.linalg.eigvalsh(a["covariance"]).min() > 0
    assert a["visits"][0]["depth_ppm"] - a["visits"][1]["depth_ppm"] > 1500
    assert abs(a["colours"]["pairs"][0]["z"]) < 1
    velocity = a["velocity"]
    assert abs(velocity["amplitude_ms"] - 62) < 3 * velocity["error_ms"]
    assert velocity["dof"] == 27
    slopes = [c["value"] for c in velocity["offsets"] if c["term"] == "activity"]
    assert slopes == pytest.approx([12, -8], abs=2)
    physical = out["physical"]
    mu = physical["mass_earth"] * 3.986004e14
    radius = physical["radius_earth"] * 6.3781e6
    period = a["period_days"] * 86400
    sini = math.sin(math.radians(a["inclination_deg"]))
    predicted = (2 * math.pi / period) ** (1 / 3) * mu * sini / (1.3271244e20 + mu) ** (2 / 3)
    assert velocity["amplitude_ms"] == pytest.approx(predicted)
    assert physical["density_g_cm3"] == pytest.approx(
        mu / 6.67430e-11 / (4 * math.pi * radius**3 / 3) / 1000
    )
    assert physical["mass_earth"] == pytest.approx(154, abs=5)
    assert min(physical["errors"]) > 0
    with pytest.raises(CaseError, match="new output"):
        perform(path, dest)


def test_cycle_count_ambiguity_without_spectra(work: Path) -> None:
    r = analyze(read(work / "gap.json"), work / "gap.json")
    assert {v["cycles"] for v in r["fits"]} == {199, 200, 201}
    assert all(0 <= v["delta"] < 1 for v in r["fits"])
    assert "Competing orbital solutions" in r["flags"]
    assert not r["physical"] and not r["fits"][0]["velocity"]["samples"]


def test_intermediate_transit_distinguishes_aliases(work: Path, tmp_path: Path) -> None:
    plan = read(work / "gap.json")
    for v in plan["visits"]:
        v["selection"]["table"] = str(work / v["selection"]["table"])
    middle = deepcopy(plan["visits"][0])
    table = read(work / "Survey A.json")
    table.update(reference_jd="2458000", observation="Middle")
    # A fresh light curve evaluated on the same sampling grid.
    for sample in table["samples"]:
        sample["flux"] = 1 - 0.008 * max(0, min(1, (90 - abs(float(sample["time"]) * 1440)) / 18))
    (tmp_path / "middle.json").write_text(json.dumps(table))
    middle.update(id="Middle", mission="Third survey", bjd_tdb="2458000")
    middle["selection"]["table"] = "middle.json"
    plan["visits"].insert(1, middle)
    result = analyze(plan, tmp_path / "plan.json")
    assert [x["cycles"] for x in result["fits"]] == [200]
    assert [x["cycles"] for x in result["skipped"]] == [199, 201]
    assert result["fits"][0]["visits"][1]["cycle"] == 100


def test_eccentric_conjunction_motion_and_no_secondary() -> None:
    x = np.array([0.0, 0.0, 0.07, 0.3, 13.0])
    e = 0.4
    orbit = Orbit(3, 3 * 6000.0, e, math.pi / 2)
    sep, rv = orbit.position(x, np.array([0.0, 3000.0, 6000.0]))
    assert sep[0] == pytest.approx(0.3) and sep[2] == pytest.approx(0.3)
    assert math.isinf(sep[1])
    assert max(abs(rv)) < 1e-12
    # Choose an eccentric anomaly independently, then predict the time and velocity.
    u = 0.8
    t = (u - e * math.sin(u)) * 6000 / (2 * math.pi)
    speed = orbit.position(x, np.array([t]))[1]
    assert speed[0] == pytest.approx(-math.sqrt(1 - e**2) * math.sin(u) / (1 - e * math.cos(u)))
    orb = Orbit(1, 6000, 0.3, 0.4)
    z, v = orb.position(x, np.array([0.0]))
    assert z[0] == pytest.approx(0.3)
    assert v[0] == pytest.approx(0.3 * math.cos(0.4))


def test_choose_between_shapes(work: Path) -> None:
    f = work / "eccentric.json"
    fit = analyze(read(f), f)
    assert [s["e"] for s in fit["fits"]] == [0, 0.2]
    assert fit["fits"][1]["delta"] > 100


def test_selection_never_extrapolates_contrast(plan: Document) -> None:
    raw = plan["imaging"]
    report = imaging(raw)
    assert report is not None
    inner, bright, faint, gap, bound, outer, unknown = report["trials"]
    assert all(r["limit_mag"] is None and r["remaining"] == 1 for r in (inner, gap, outer))
    assert bright["limit_mag"] == pytest.approx(4.25)
    assert bright["remaining"] == bound["remaining"] == pytest.approx(0.05)
    assert faint["remaining"] == 1 and not faint["can_mimic"]
    assert unknown["status"] == "Unknown colour"
    assert report["total"] == 7 and report["possible"] == pytest.approx(4.1)
    raw["trials"][1]["weight"] = 4
    raw["trials"][1]["contrasts"].pop("red")
    r = imaging(raw)
    assert r and r["trials"][1]["can_mimic"] is None
    assert r["remaining"] == pytest.approx(5.25)


def test_passband_mismatch_suppresses_mass(work: Path) -> None:
    f = work / "colour.json"
    m = read(f)
    m["period_days"] = [3.995, 4.005]
    r = analyze(m, f)
    assert "Passband depth tension" in r["flags"] and r["physical"] is None
    assert r["fits"][0]["colours"]["pairs"][0]["z"] > 8


def test_spectrograph_zero_points_do_not_create_a_binary(plan: Document, work: Path) -> None:
    a = analyze(plan, work / "combined.json")["fits"][0]
    for obs in plan["instruments"][1]["observations"]:
        obs["velocity_ms"] += 92000
    result = analyze(plan, work / "combined.json")
    assert result["physical"]
    b = result["fits"][0]
    assert a["velocity"]["amplitude_ms"] == pytest.approx(b["velocity"]["amplitude_ms"])
    assert a["period_days"] == pytest.approx(b["period_days"])
    assert not b["flags"]


def test_sparse_velocities_cannot_clear_missing_phases(work: Path) -> None:
    path = work / "sparse.json"
    r = analyze(read(path), path)
    assert not r["physical"]
    assert {"Sparse velocity sampling", "Missing orbital phases"} <= set(r["flags"])


@pytest.mark.parametrize(
    ("issue", "flag"),
    [
        ("double", "Multiple line systems"),
        ("excursion", "Large velocity excursion"),
        ("line", "Uncertain line identification"),
        ("gravity", "Spectroscopic gravity tension"),
        ("host", "Host parameters or identification missing"),
        ("scale", "Stellar scale inconsistent"),
        ("activity", "Orbit confounded"),
        ("jitter", "No secure positive"),
        ("ambiguous", "Competing orbital solutions"),
        ("proxy", "Activity term is not identifiable"),
    ],
)
def test_guard_conditions(plan: Document, work: Path, issue: str, flag: str) -> None:
    obs = plan["instruments"][0]["observations"]
    if issue == "double":
        obs[1]["lines"] = "double"
    elif issue == "line":
        obs[1]["lines"] = "uncertain"
    elif issue == "excursion":
        obs[1]["velocity_ms"] += 4000
    elif issue == "gravity":
        plan["star"]["logg"] = [3, 0.03]
    elif issue == "host":
        plan["star"]["host_verified"] = False
    elif issue == "scale":
        plan["star"].update(radius_sun=2, logg=None)
    elif issue == "jitter":
        for inst in plan["instruments"]:
            inst["jitter_ms"] = 150
    elif issue == "ambiguous":
        plan["orbits"].append([0.0001, 90])
    elif issue == "proxy":
        for r in obs:
            r["activity"] = 0
    else:
        for inst in plan["instruments"]:
            for r in inst["observations"]:
                r["activity"] = math.sin((float(r["bjd_tdb"]) - 2457600) * math.pi / 2)
    result = analyze(plan, work / "combined.json")
    assert not result["physical"] and any(flag in s for s in result["flags"])
    if issue == "double":
        assert len(result["fits"][0]["velocity"]["samples"]) == 31


def test_activity_fit_against_weighted_simultaneous_solve(plan: Document) -> None:
    series = Spectra(plan, Decimal("2457600"))
    orb = Orbit(200, 200 * 5760.0, 0.0, 0.0)
    x = np.array([0.0, 0.0, 0.091, 0.42, 10.6])
    resid, k, error = series.fit(orb, x)
    full = np.column_stack([series.matrix, -np.sin(series.t * math.tau / 5760) / series.err])
    fit = np.linalg.lstsq(full, series.rv, rcond=None)[0]
    assert k == pytest.approx(fit[-1])
    assert error == pytest.approx(np.sqrt(np.linalg.inv(full.T @ full)[-1, -1]))
    assert np.allclose(resid, series.rv - full @ fit)


@pytest.mark.parametrize(
    "fault",
    [
        "clock",
        "duplicated",
        "visit",
        "limb",
        "source",
        "target",
        "velocity",
        "curve",
        "bounds",
        "count",
        "shape",
        "metadata",
    ],
)
def test_require_matched_data(work: Path, plan: Document, fault: str) -> None:
    site = plan["instruments"][0]
    a = plan["visits"][0]
    if fault == "clock":
        a["clock"] = "UTC"
    elif fault == "duplicated":
        plan["visits"].insert(1, dict(a, id="copy"))
    elif fault == "visit":
        a["target"] = "Another star"
    elif fault == "limb":
        a["limb_q"] = [0.2, 1.1]
    elif fault == "source":
        site["observations"] *= 2
    elif fault == "target":
        site["target"] = "Not the target"
    elif fault == "velocity":
        site["clock"] = "HJD"
    elif fault == "curve":
        plan["imaging"]["segments"][1][0][0] = 0.25
    elif fault == "bounds":
        plan["period_days"] = [3.986, 3.99]
    elif fault == "count":
        plan["period_days"] = [2.0, 5.0]
    elif fault == "shape":
        plan["orbits"] = [[0, 0], [0, 90]]
    else:
        plan["imaging"]["target"] = "Elsewhere"
    with pytest.raises(CaseError):
        analyze(plan, work / "combined.json")


def test_cli_safe_offline_view(
    work: Path, plan: Document, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for v in plan["visits"]:
        v["selection"]["table"] = str(work / v["selection"]["table"])
    plan["star"]["source"] = "</script><script>alert(1)</script>"
    f = tmp_path / "case.json"
    out = tmp_path / "out"
    f.write_text(json.dumps(plan))
    assert main(["joint", str(f), str(out), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["physical"] == "conditional"
    page = (out / "report.html").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in page and plan["star"]["source"] not in page
    f.write_text('{"a":1,"a":2}')
    assert main(["joint", str(f), str(out / "bad"), "--json"]) == 2
    assert "Repeated" in json.loads(capsys.readouterr().out)["error"]
    assert not (out / "bad").exists()


def test_separate_zero_points_can_absorb_orbit(plan: Document) -> None:
    # Four phases represented, but almost no motion within any instrument.
    instruments = []
    for i in range(4):
        rows = []
        for j in range(6):
            phase = (i + 0.5) / 4 + j * 0.00001
            rows.append(
                dict(
                    id=f"{i}-{j}",
                    bjd_tdb=f"{2457600 + 4 * (phase + j):.11f}",
                    velocity_ms=2000 * i - 1e4 * math.sin(math.tau * phase),
                    sigma_ms=0.01,
                    activity=None,
                    lines="single",
                )
            )
        instruments.append(
            dict(plan["instruments"][0], name=str(i), proxy=None, jitter_ms=0, observations=rows)
        )
    s = Spectra(dict(plan, instruments=instruments), Decimal("2457600"))
    result = s.inspect(
        Orbit(200, 200 * 5760.0, 0.0, 0.0), np.array([0.0, 0.0, 0.09, 0.4, 10.6]), 0.0
    )
    assert result["amplitude_ms"] == pytest.approx(10000, rel=1e-4)
    assert result["leverage"] < 1e-6
    assert "Orbit confounded with activity or instrument" in result["flags"]
