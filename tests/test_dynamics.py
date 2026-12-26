"""Independent injections and falsification checks for transit variations."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.dynamics_binary import analyze as search
from missing_light.dynamics_binary import fit_arc, prepare, trial
from missing_light.dynamics_cli import perform
from missing_light.dynamics_events import analyze, read_series, trend
from missing_light.dynamics_gravity import Encounter, integrate, start
from missing_light.evidence import CaseError, Document


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("series") / "new data"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/dynamics_trial.py"),
            str(path),
        ],
        check=True,
    )
    return path


def read(root: Path, name: str) -> Document:
    doc: Document = json.loads((root / (name + ".json")).read_bytes())
    return doc


@pytest.fixture()
def plan(root: Path) -> Document:
    return read(root, "timing")


@pytest.fixture(scope="module")
def fit(root: Path) -> Document:
    return analyze(read(root, "timing"), root / "timing.json")


def test_time_controls(fit: Document) -> None:
    a, b = fit["planets"]
    for p in (a, b):
        c = p["clocks"]
        assert (
            c["Clean"]["training_chi2"]
            < c["Adjusted"]["training_chi2"]
            < c["Original"]["training_chi2"]
        )
        assert not any(q["flagged"] for q in c["Clean"]["points"])
        assert p["rows"][11]["corrected_min"] == pytest.approx(p["rows"][11]["raw_min"] + 4.5)
        assert p["rows"][11]["error_min"] == pytest.approx(np.hypot(0.45, 0.05))
    pair = fit["pairs"]["Clean"][0]
    assert pair["correlation"] < -0.6
    assert all(len({v[j] for v in pair["pairs"]}) == len(pair["pairs"]) for j in (2, 3))


def test_rk4_injection_and_competing_solutions(fit: Document) -> None:
    c = fit["comparison"]
    assert c["near"] == ["Circular", "Near circular"] and c["rejected"] == []
    best = c["fits"][0]
    assert best["test"] < 15 and best["step_min"] < 0.02
    assert best["energy_drift"] < 1e-7 and best["hill_distance"] > 10
    assert best["test"] < 0.25 * next(v["test"] for v in c["fits"] if v["name"] == "Linear clocks")


def test_holdout_cannot_train(plan: Document, fit: Document, root: Path) -> None:
    plan["planets"][0]["events"][-1]["measurement"]["bjd_tdb"] = "2457796.02"
    changed = analyze(plan, root)["comparison"]["fits"]
    for old, new in zip(fit["comparison"]["fits"], changed, strict=True):
        assert old["name"] == new["name"] and old["train"] == new["train"]
        assert old["test"] != new["test"]
        for a, b in zip(old["clocks"], new["clocks"], strict=True):
            assert a["correction"] == b["correction"]


def test_early_outer_conjunction_is_not_cycle_zero(plan: Document) -> None:
    families = plan["dynamics"]["families"]
    dates, _, _ = integrate([4.0, 8.3], 8.24, 1.0, families[0]["elements"], [5, 3], 384)
    assert abs(dates[1][0] - 8.24) < 0.02


@pytest.mark.parametrize("angle", [0.0, 87.0, 170.0, 270.0, 355.0])
def test_eccentric_conjunction(angle: float) -> None:
    s = start(5, 0, 0.28, angle, 0.000296)
    assert abs(s.x) < 1e-14 and s.y > 0 and s.u > 0


def test_close_approach_is_rejected(plan: Document) -> None:
    elements = plan["dynamics"]["families"][0]["elements"]
    with pytest.raises(Encounter):
        integrate([4.0, 4.00001], 0.0, 1.0, elements, [10, 8], 384)


def test_repeated_family(plan: Document, root: Path) -> None:
    families = plan["dynamics"]["families"]
    families[1]["elements"] = families[0]["elements"]
    with pytest.raises(CaseError, match="Repeated orbital"):
        analyze(plan, root)


def test_small_series_and_ambiguous_cycle(plan: Document, root: Path) -> None:
    a = plan["planets"][0]
    a["events"] = a["events"][:3]
    a["events"][0]["measurement"]["bjd_tdb"] = "2457602"
    f = analyze(plan, root)
    first = f["planets"][0]
    assert first["rows"][0]["reason"] == "Ambiguous cycle"
    assert first["clocks"]["Original"]["points"] == []
    assert f["comparison"]["fits"] == [] and f["comparison"]["reason"]
    assert first["changes"]["depth"]["clean"]["reason"]


@pytest.mark.parametrize("key", ["cycle", "source"])
def test_duplicate(plan: Document, root: Path, key: str) -> None:
    events = plan["planets"][0]["events"]
    events[1][key] = events[0][key]
    with pytest.raises(CaseError, match="Duplicate"):
        read_series(plan, root)


def test_settings_and_dilution(plan: Document, root: Path) -> None:
    for v in plan["planets"][0]["events"]:
        late = v["cycle"] >= 25
        v.update(setting="A" if late else "B", share=0.98 if late else 0.75)
        v["measurement"].update(duration=[145 + late * 12.0, 0.5], depth=[7000 * v["share"], 45])
    rows = read_series(plan, root)[0]["rows"]
    for k in ("duration", "depth"):
        assert trend(rows, k, False)["persistent"]
        assert abs(trend(rows, k, True)["slope"]) < 1e-7
        assert not trend(rows, k, True)["persistent"]
    for i, v in enumerate(rows):
        v["setting"] = str(i)
    assert trend(rows[:10], "depth", True)["slope"] is None


def test_omission_matches_brute_force(fit: Document) -> None:
    rows = [r for r in fit["planets"][0]["rows"] if not r["flagged"]]
    f = trend(rows, "duration", True)
    slopes = [trend(rows[:i] + rows[i + 1 :], "duration", True)["slope"] for i in range(len(rows))]
    assert f["omitted"] == pytest.approx([min(slopes), max(slopes)])
    assert f["persistent"] and abs(f["slope"] - 4.0) < 2 * f["error"]


@pytest.fixture
def exposure(plan: Document, tmp_path: Path, root: Path) -> Document:
    table = read(root, "field")
    table.update(target=plan["target"], samples=[])
    for j, t in enumerate(range(-150, 151, 4)):
        u = t + np.linspace(-1.99, 1.99, 200) - 3.7
        value = 1 - 0.009 * np.clip((60 - abs(u)) / 22, 0, 1).mean()
        table["samples"].append(
            dict(row=j, cadence=j, time=str(round(t / 1440, 15)), quality=int(j == 2), flux=value)
        )
    (tmp_path / "transit.json").write_text(json.dumps(table))
    plan["dynamics"] = None
    a = plan["planets"][0]
    a["events"] = a["events"][:1]
    event = a["events"][0]
    event.pop("measurement")
    event["window"] = dict(
        selection=dict(table="transit.json", limits_min=[-145, 145], mask=[4]),
        exposure_s=240,
        noise_ppm=100,
        duration_min=128,
    )
    return plan


def test_profile_and_reuse(exposure: Document, tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    a = read_series(exposure, path)[0]["rows"][0]
    assert a["table"]["excluded"] == 2
    assert a["raw_min"] == pytest.approx(3.7, abs=0.005)
    assert a["duration"][0] == pytest.approx(120, abs=0.005)
    assert a["depth"][0] == pytest.approx(9000, abs=1.0)
    assert np.linalg.eigvalsh(a["covariance"]).min() > 0
    clone = deepcopy(exposure["planets"][0])
    clone["name"] = "Alternative"
    clone["events"][0]["source"] = "copy"
    exposure["planets"] = [exposure["planets"][0], clone]
    with pytest.raises(CaseError, match="reuse"):
        read_series(exposure, path)


def test_window_withheld(exposure: Document, tmp_path: Path) -> None:
    exposure["planets"][0]["events"][0]["window"]["selection"]["limits_min"] = [-19, 20]
    assert read_series(exposure, tmp_path / "p")[0]["rows"][0]["reason"]


def test_moving_hosts(root: Path) -> None:
    result = search(read(root, "binary"), root / "binary.json")
    t = result["tests"]
    q = t["Moving"]["grid"][0]
    assert q["period"] == 19.3 and q["offset"] == 3 and q["passed"] == 5
    assert q["score"] > 3 * t["Stationary"]["grid"][0]["score"]
    assert abs(q["scale"] - 1) < 0.06 and q["match"]
    assert t["Unmasked"]["grid"][0]["period"] == 18
    assert result["table"]["masked"] > 0
    assert all(max(v) > 1000 for v in q["events"][0]["hosts"])


def test_masked_eclipses_and_short_baseline(root: Path) -> None:
    f, _ = prepare(read(root, "binary"), root / "p")
    f = f._replace(y=1e5 * f.eclipse.astype(float))
    assert not trial(f, 18, 0, True, False)["match"]
    assert trial(f, 18, 0, True, True)["match"]
    single = f._replace(y=f.y * (f.t < 25))
    assert not trial(single, 18, 0, True, True)["match"]


def test_projection_removes_gradient() -> None:
    x = np.linspace(-1.0, 1.0, 30)
    signal = (abs(x) < 0.35).astype(float)
    a, b = fit_arc(x, signal * 2 + x * 300 - 500, signal, 0.1)
    assert a / b == pytest.approx(2)
    assert fit_arc(x[9:], signal[9:], signal[9:], 0.1) == (0, 0)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("mask", [123456]),
        ("target", "unrelated"),
        ("kind", "observation"),
        ("radii_sun", [8, 5]),
        ("periods_days", [4.0]),
        ("offsets_days", [3.0, 3.0]),
        ("exposure_s", 1200),
        ("periods_days", list(range(20, 60))),
    ],
)
def test_invalid_binary(root: Path, key: str, value: object) -> None:
    p = read(root, "binary")
    p[key] = value
    with pytest.raises(CaseError):
        search(p, root / "p")


@pytest.mark.parametrize(
    ("key", "value"),
    [("clock", "UTC"), ("kind", "unknown"), ("train_through", 2457600), ("format", "variations/2")],
)
def test_failed_command(
    plan: Document, tmp_path: Path, key: str, value: object, capsys: pytest.CaptureFixture[str]
) -> None:
    plan[key] = value
    f = tmp_path / "input.json"
    f.write_text(json.dumps(plan))
    out = tmp_path / "new"
    assert main(["dynamics", str(f), str(out), "--json"]) == 2 and not out.exists()
    assert json.loads(capsys.readouterr().out)["error"]


def test_receipt_and_inert_data(plan: Document, tmp_path: Path) -> None:
    plan.update(dynamics=None, target="</script><b>Observation</b>")
    f = tmp_path / "input.json"
    f.write_text(json.dumps(plan))
    out = tmp_path / "new"
    receipt = perform(f, out)
    raw = (out / "result.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == receipt["result_sha256"]
    page = (out / "report.html").read_text()
    assert plan["target"] not in page and "@SERIES@" not in page and "function plot(" in page
    assert json.loads(raw)["input_sha256"] == hashlib.sha256(f.read_bytes()).hexdigest()
    with pytest.raises((CaseError, FileExistsError)):
        perform(f, out)
    assert (out / "result.json").read_bytes() == raw
