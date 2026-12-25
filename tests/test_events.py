"""Period-free localization, empirical joint intervals and separate timing references."""

import json
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.event_learning import calibrate, estimate, fit, neighbors, restore
from missing_light.event_search import audit, evaluate, find, match
from missing_light.event_sequence import (
    CHANNELS,
    WIDTHS,
    Curve,
    loss,
    noise,
    overlap,
    peaks,
    read,
    windows,
)
from missing_light.event_shape import physical, trapezoid
from missing_light.evidence import CaseError, Document, encode
from missing_light.job_plan import fingerprint
from missing_light.orbital_net import Weights


def save(path: Path, data: Document) -> Path:
    path.write_text(encode(data), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("direct") / "uneven"
    script = Path(__file__).parents[1] / "examples/event_trial.py"
    subprocess.run([sys.executable, "-I", str(script), str(directory)], check=True)
    frozen = save(directory / "model.json", fit(2701))
    save(directory / "result.json", find(directory / "visits.json", frozen, refit=True))
    return directory


def test_half_open_bins_and_translation() -> None:
    t = np.arange(-9.0, 10)
    exp = np.full_like(t, 0.12)
    curve = Curve(t, np.where(abs(t + 0.5) < 3, 0.999, 1.0), exp, 0.0005)
    x, box, ok = windows(curve, np.array([0.0]), np.array([6.0]))
    assert ok[0] and x.shape == (1, CHANNELS)
    assert np.allclose(x[0, 6:12], np.arcsinh(2) / 2)
    assert box[0] == pytest.approx(2 / (1 / 6 + 1 / 8) ** 0.5)
    # Time and duration in a common new unit give identical observed bins.
    other = Curve((t + 50) * 2, curve.flux, exp * 2, curve.sigma)
    y, z, _ = windows(other, np.array([100.0]), np.array([12.0]))
    np.testing.assert_allclose(y, x)
    np.testing.assert_allclose(z, box)


def test_missing_windows_are_not_zero_flux() -> None:
    t = np.r_[np.arange(25) / 10, 20.0 + np.arange(25) / 10]
    c = Curve(t, np.ones_like(t), np.full_like(t, 0.05), 1e-4)
    x, score, ok = windows(c, np.array([2.0, 10.0]), np.array([2.0, 3.0]))
    assert not ok.any()
    assert not x[1, :36].any() and not score.any()
    assert noise(t, c.flux) > 0
    assert physical(c, dict(hour=2.4, hours=2.0))["status"] == "withheld"


def test_temporal_filter_gradient() -> None:
    rng = np.random.default_rng(77)
    x = rng.normal(size=(9, CHANNELS))
    y = np.arange(9, dtype=np.float64) % 2.0
    params: Weights = {
        "filters": rng.normal(size=(CHANNELS, 4)) * 0.05,
        "bias": np.array([0.3]),
        "readout": rng.normal(size=4),
    }
    _, grads = loss(x, y, params)
    for key, p in params.items():
        index = np.argmax(abs(grads[key]))
        p.flat[index] += 1e-6
        hi = loss(x, y, params)[0]
        p.flat[index] -= 2e-6
        lo = loss(x, y, params)[0]
        p.flat[index] += 1e-6
        assert (hi - lo) / 2e-6 == pytest.approx(grads[key].flat[index], abs=1e-8)


def test_scale_suppression_order_ties_and_limits() -> None:
    t = np.arange(100.0) * 0.75
    c = Curve(t, t, t, 0.1)
    surface = np.full((len(WIDTHS), len(t)), -np.inf)
    surface[0, 1::2] = 2
    surface[1, 1] = 3
    surface[3, 3] = 4
    detected, truncated = peaks(c, surface, 1.0)
    assert truncated and len(detected) == 32
    assert detected[0]["index"] == 3 and detected[1]["index"] == 7
    assert all(
        a["hour"] + 0.5 * a["hours"] <= b["hour"] - 0.5 * b["hours"] for a, b in pairwise(detected)
    )
    assert peaks(c, surface, 5.0) == ([], False)


def test_trapezoid_exposure_averages() -> None:
    x = np.array([-0.5, 0.0, 0.5, 0.0, 1.0])
    width = np.array([0.2, 0.2, 0.2, 2.0, 0.1])
    y = trapezoid(x, width, np.array(0.2))
    np.testing.assert_allclose(y, [0.125, 1.0, 0.125, 0.4, 0.0], atol=1e-12)
    grid = np.linspace(-1, 1, 41)
    for length in (0.01, 0.19, 0.6):
        z = grid[:, None] + np.linspace(-0.5, 0.5, 10001) * length
        brute = np.clip((0.5 - abs(z)) / 0.34, 0, 1).mean(1)
        exact = trapezoid(grid, np.array(length), np.array(0.34))
        np.testing.assert_allclose(exact, brute, atol=1e-4)


def test_match_once_even_if_order_differs() -> None:
    assert overlap(0.5, 1.0, 1.0) == pytest.approx(1 / 3)
    assert overlap(0.51, 3.0, 1.0) == 0
    reference = [dict(center=x, hours=4.0, depth_ppm=None) for x in (1.0, 2.0)]
    candidates = [dict(center=x, hours=3.0) for x in (2.01, 1.01, 1.0)]
    pairs = match(candidates, reference)
    assert len(pairs) == 2
    assert len({j for _, j, _ in pairs}) == 2
    result = evaluate(candidates, reference)
    assert len(result["extra"]) == 1 and not result["missed"]
    assert evaluate([], reference)["missed"] == [0, 1]
    assert evaluate(candidates, [])["median_absolute_minutes"] is None


def test_calibration_rank_and_support() -> None:
    assert calibrate([float(i) for i in range(1, 41)]) == 37
    with pytest.raises(CaseError, match="Insufficient"):
        calibrate([0.5])
    ids, distance = neighbors(np.zeros(2), np.zeros((40, 2)), np.ones(2))
    assert distance == 0
    np.testing.assert_array_equal(ids, np.arange(32))


def test_recovery_and_disk_geometry(demo: Path) -> None:
    model = restore(demo / "model.json")["model"]
    assert model["training"]["after"] < model["training"]["before"]
    assert model["training"]["calibration"] >= 40
    data = json.loads((demo / "result.json").read_text())["result"]
    events = sorted(data["methods"]["sequence"]["events"], key=lambda x: x["center"])
    assert len(events) == 2
    for p, expected in zip(events, [0.08, 0.064], strict=True):
        check = p["physical"]
        assert check["best"]["k"] == pytest.approx(expected, abs=0.02)
        assert check["delta_chi2"] > 0
        assert check["alternative"]["grazing"] != check["best"]["grazing"]
        assert check["alternative"]["chi2"] >= check["best"]["chi2"]
        est = p["estimate"]
        assert len(est["draws"]) == 32 and all(len(r) == 3 for r in est["draws"])
        for name in ("center", "hours", "depth_ppm"):
            a, b, c = est[name]
            assert 0 < a < b < c
    answer = audit(demo / "result.json", demo / "visits.truth.json")
    assert answer["methods"]["sequence"]["coverage"]["joint"]["tested"] == 2
    assert all(len(v["matches"]) == 2 and not v["extra"] for v in answer["methods"].values())


def test_replay_and_null(demo: Path) -> None:
    new = find(demo / "visits.json", demo / "model.json", refit=True)
    assert encode(new) == (demo / "result.json").read_text()
    quiet = find(demo / "quiet.json", demo / "model.json")
    assert all(not m["events"] for m in quiet["result"]["methods"].values())


def test_withholding_unknowns_and_distant_draws(demo: Path) -> None:
    c, _ = read(demo / "visits.json")
    model = restore(demo / "model.json")["model"]
    fitrow = dict(
        hours=3.0, depth=0.01, snr=1.0e50, scatter=1.0, gap=0.1, ratio=0.1, ingress=0.1, flags=[]
    )
    assert estimate(c, fitrow, model) is None
    assert fitrow["flags"] == ["No close simulation support"]
    assert estimate(c, dict(flags=["Unknown"]), model) is None


def test_physical_fallback_and_absent_depth(demo: Path, tmp_path: Path) -> None:
    model = restore(demo / "model.json")["model"]
    model["bank"] = (np.array(model["bank"]) + 100).tolist()
    alt = save(tmp_path / "test.json", dict(model=model, checksum=fingerprint(model)))
    search = find(demo / "visits.json", alt)
    for event in search["result"]["methods"]["sequence"]["events"]:
        assert event["estimate"] is None
        assert event["physical"]["status"] == "checked"
    truth = json.loads((demo / "visits.truth.json").read_text())
    truth["events"][0]["depth_ppm"] = None
    answer = audit(demo / "result.json", save(tmp_path / "ref.json", truth))
    coverage = answer["methods"]["sequence"]["coverage"]
    assert coverage["depth_ppm"]["tested"] == coverage["joint"]["tested"] == 1
    assert coverage["center"]["tested"] == 2


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("period", 3),
        ("time", [1, 2]),
        ("time", [2457000] * 30),
        ("seconds", 0),
        ("seconds", [120] * 30),
        ("seconds", True),
        ("flux", [1] * 2),
        ("epoch", None),
    ],
)
def test_reject_unusable_or_leaking_inputs(
    field: str, value: object, demo: Path, tmp_path: Path
) -> None:
    raw = json.loads((demo / "visits.json").read_text())
    raw[field] = value
    with pytest.raises(CaseError):
        read(save(tmp_path / "invalid.json", raw))


def test_separate_answer_and_checksums(demo: Path, tmp_path: Path) -> None:
    with pytest.raises(CaseError, match="different observation"):
        audit(demo / "result.json", demo / "quiet.truth.json")
    for name in ("result", "model"):
        wrapper = json.loads((demo / (name + ".json")).read_text())
        wrapper["checksum"] = "damaged"
        invalid = save(tmp_path / "bad.json", wrapper)
        with pytest.raises(CaseError, match="checksum"):
            if name == "result":
                audit(invalid, demo / "visits.truth.json")
            else:
                restore(invalid)
    truth = json.loads((demo / "visits.truth.json").read_text())
    truth["events"].reverse()
    with pytest.raises(CaseError, match="Order"):
        audit(demo / "result.json", save(tmp_path / "bad.json", truth))


def test_cli_outputs(demo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    original = json.loads((demo / "visits.json").read_text())
    original["target"] = "</script><script>unsafe"
    path = save(tmp_path / "series.json", original)
    html = tmp_path / "report.html"
    args = [
        "events",
        "find",
        str(demo / "model.json"),
        str(path),
        "--save",
        str(tmp_path / "result.json"),
        "--html",
        str(html),
        "--json",
    ]
    assert main(args) == 0
    saved = html.read_text(encoding="utf-8")
    assert "@DATA@" not in saved and original["target"] not in saved
    assert json.loads(capsys.readouterr().out)["result"]["info"]["target"] == original["target"]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed"
