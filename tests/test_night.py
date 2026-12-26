"""Observing windows, time conventions, missing baselines and precision safeguards."""

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from astropy.coordinates import EarthLocation, SkyCoord  # type: ignore[import-untyped]
from astropy.time import Time  # type: ignore[import-untyped]
from astropy.utils import iers  # type: ignore[import-untyped]

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.night_cli import calculate
from missing_light.night_clock import compare, forecasts
from missing_light.night_precision import historical, integrated, precision
from missing_light.night_sky import Observatory, coverage, segments, timezone


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("night") / "visit"
    script = Path(__file__).parents[1] / "examples/night_trial.py"
    subprocess.run([sys.executable, "-I", str(script), str(folder)], check=True)
    return folder


def read(demo: Path) -> Document:
    obj: Document = json.loads((demo / "plan.json").read_bytes())
    return obj


@pytest.fixture(scope="module")
def reports(demo: Path) -> Document:
    return calculate((demo / "plan.json").read_bytes(), later=(demo / "later.json").read_bytes())


def test_clock_pivot_and_separate_assignments(demo: Path) -> None:
    a, b = read(demo)["models"]
    first = forecasts([a, b], 20, 35)
    assert first[1]["cycle"] == first[3]["cycle"] == 1
    assert first[1]["mid"] != first[3]["mid"]
    assert first[1]["sigma_min"] == pytest.approx(1440 * 0.003)
    assert first[1]["visit_min"][0] == pytest.approx(first[1]["ingress_min"][0] - 20)
    assert first[1]["visit_min"][1] == pytest.approx(first[1]["egress_min"][1] + 35)
    assert first[3]["stale"] and not first[1]["stale"]
    a["solution"].update(
        pivot=1, epoch="2461060.163080055", covariance_days2=[[9e-6, 7e-6], [7e-6, 9e-6]]
    )
    for x, y in zip(first[:3], forecasts([a], 20, 35), strict=True):
        assert x["mid"] == pytest.approx(y["mid"], abs=1e-9)
        assert x["visit_min"] == pytest.approx(y["visit_min"])


@pytest.mark.parametrize("cov", [[[1, 1], [0, 1]], [[1, 2], [2, 1]], [[-1, 0], [0, 1]], [[1], [1]]])
def test_covariance_rejections(cov: list[list[int]], demo: Path) -> None:
    m = read(demo)["models"][0]
    m["solution"]["covariance_days2"] = cov
    with pytest.raises(CaseError):
        forecasts([m], 30, 30)


def test_correlated_drift_draws_keep_contact_pairing() -> None:
    # Equal early contact times despite varying duration and midpoints.
    draws = [[f"{2461000 + i / 1440:.12f}", 2.0, 0.001, 30 + 2 * i] for i in range(100)]
    m = dict(name="drift", cycles=[4], solution=dict(pivot=0, draws=draws))
    w = forecasts([m], 10, 25)[0]
    assert w["mid"] == pytest.approx(2461008.006 + 49.5 / 1440, abs=1e-9)
    assert np.ptp(w["ingress_min"]) < 2e-6
    assert np.ptp(w["egress_min"]) > 190
    draws[0][2] = -1
    with pytest.raises(CaseError):
        forecasts([m], 10, 25)


def test_historical_results_are_separate(reports: Document, demo: Path) -> None:
    a, b = reports["later"]
    assert a["inside"] and not a["stale"]
    assert not b["inside"] and b["stale"]
    assert reports["windows"] == forecasts(read(demo)["models"], 30, 30)
    obs = json.loads((demo / "later.json").read_bytes())
    with pytest.raises(CaseError, match="one requested"):
        compare(reports["windows"], obs * 2)


def test_baseline_is_not_the_event(reports: Document) -> None:
    west, island, sun, partial = reports["visits"][:4]
    assert west["status"] == "Baseline cut short"
    assert west["coverage"]["transit"]["lost_min"] == 0
    assert west["coverage"]["after"]["lost_min"] == pytest.approx(15, abs=0.01)
    assert west["coverage"]["after"]["total_min"] == pytest.approx(30)
    assert west["coverage"]["after"]["reasons"] == ["Outside slot"]
    assert island["status"] == "Full envelope"
    assert sun["status"] == "No transit coverage"
    assert partial["status"] == "Partial transit"
    assert "Sun" in partial["coverage"]["transit"]["reasons"]
    assert reports["visits"][6]["status"] == "Nominal visit only"


def test_site_arrival_roundtrip(reports: Document) -> None:
    w = reports["windows"][0]
    target = SkyCoord(185, 22, unit="deg")
    with iers.conf.set_temp("auto_download", False):
        for site, visit in zip(reports["sites"], reports["visits"][:2], strict=True):
            loc = EarthLocation.from_geodetic(site["lon"], site["lat"], site["height_m"])
            stamps = [visit["mid"], *visit["boundaries"]["transit"]]
            for row in stamps:
                utc = datetime.fromisoformat(row["utc"])
                local = datetime.fromisoformat(row["local"])
                assert local.astimezone(UTC) == utc
            t = Time([datetime.fromisoformat(row["utc"]) for row in stamps], location=loc)
            bjd = t.tdb + t.light_travel_time(target)
            np.testing.assert_allclose(
                (bjd.jd - w["mid"]) * 86400, [0, -1500, 1500], rtol=0, atol=0.002
            )


def test_duplicate_civil_hour_and_zone_rules() -> None:
    zone = timezone("America/New_York")
    a = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    b = a + timedelta(hours=1)
    x, y = [t.astimezone(zone) for t in (a, b)]
    assert x.hour == y.hour == 1 and x.fold == 0 and y.fold == 1
    assert x.utcoffset() != y.utcoffset()
    assert x.astimezone(UTC) == a and y.astimezone(UTC) == b
    with pytest.raises(CaseError):
        timezone("../UTC")


def test_disjoint_constraints_and_moon_with_both_crossings(demo: Path) -> None:
    s = read(demo)["sites"][0]
    s["slots"] = [["2026-01-01T00:00Z", "2026-01-01T00:02:45Z"]]
    grid = np.arange(4, dtype=float)
    sky = np.array(
        [
            [29.0, 31.0, 31.0, 31.0],
            [-30.0, -30.0, -30.0, -6.0],
            [-1.0, -1.0, 1.0, 1.0],
            [12.0, 12.0, 12.0, 38.0],
        ]
    )
    parts = segments(Observatory(s), grid, sky, datetime(2026, 1, 1, tzinfo=UTC))
    assert parts[0]["end"] == 0.5
    assert parts[1]["reasons"] == [] and parts[1]["end"] == 1.5
    assert parts[2]["reasons"] == ["Moon"] and parts[2]["end"] == 2.5
    assert set(parts[-1]["reasons"]) == {"Outside slot", "Sun"}
    assert coverage(parts, 0, 3)["usable_min"] == pytest.approx(1.25)


def test_outside_earth_orientation_and_overlapping_forecasts(demo: Path) -> None:
    plan = read(demo)
    a, b = plan["models"]
    a["cycles"] = [0]
    a["solution"]["epoch"] = "2470000"
    b["solution"]["covariance_days2"] = [[1, 0], [0, 0.01]]
    results = calculate(encode(plan).encode())
    assert results["visits"][0]["status"] == "No site times"
    assert results["visits"][-1]["status"] == "Unresolved window"
    assert "mid" not in results["visits"][-1]


def test_case_clock_guardrails(demo: Path) -> None:
    m = read(demo)["models"][0]
    s = m["solution"]
    m["solution"] = dict(contact=0, duration_min=50, duration_error_min=1)
    source = dict(s, status="timing tension")
    fit = dict(clock=dict(primary=source, alternatives=[], truncated=False))
    with pytest.raises(CaseError, match="timing fit"):
        forecasts([m], 30, 30, fit)
    source["status"] = "two times only"
    assert forecasts([m], 30, 30, fit)[0]["warnings"] == ["two times only"]


def test_exposure_average_and_smearing() -> None:
    t = np.array([-32.0, -25.0, -21.0, 0.0, 21.0, 25.0, 32.0])
    assert integrated(t, 10, 50, 0) == pytest.approx([0, 0.5, 0.9, 1, 0.9, 0.5, 0])
    u = np.linspace(-5, 5, 20001)
    truth = [np.mean(np.clip((25 - np.abs(v + u)) / 10, 0, 1)) for v in t]
    np.testing.assert_allclose(integrated(t, 10, 50, 0.2), truth, atol=2e-5)
    assert integrated(np.array([0.0]), 100, 50, 0.5)[0] == pytest.approx(0.25)


def test_differential_precision_and_failures(reports: Document, demo: Path) -> None:
    v = reports["visits"][0]
    p = v["precision"]
    assert p["rejected"] == [1] and p["references"] == 2
    assert p["counts"] == [30, 50, 15]
    assert p["history"]["blocks"] >= 40 and p["history"]["ratio"] > 1.5
    assert p["depth_error_ppm"] == p["history"]["rms_ppm"] > p["white_ppm"]
    c = read(demo)["sites"][0]["instrument"]

    def status(**changes: object) -> str:
        return str(precision(v, {**c, **changes}, 2000, 2100, 180)["status"])

    assert "linearity" in status(mag=4)
    assert "unsaturated" in status(comparisons=[])
    assert "unsaturated" in status(comparisons=[4])
    assert "baseline" in status(exposure_s=1200, mag=17, comparisons=[17])
    assert "budget" in precision(v, c, 2000, 2100, 60)["status"]
    assert "Insufficient" in reports["visits"][3]["precision"]["status"]


def test_history_respects_sampling_and_mask() -> None:
    h = dict(
        cadence_s=10,
        source="test",
        residual_ppm=[1, None, 4, 2, 0, 5, 0, 0, 3, None, 0, 1, 0, 0, 3],
    )
    i = np.array([0.0, 2.0])
    w = np.array([-1.0, 1.0])
    report = historical(h, 10, i, w)
    assert report["blocks"] == 4 and report["excluded"] == 1
    assert report["rms_ppm"] == 3
    assert "Different" in historical(h, 11, i, w)["status"]
    assert "Fewer" in historical(h, 10, np.arange(8.0), np.ones(8))["status"]


def test_terminal_errors_and_inert_data(
    demo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = read(demo)
    plan["models"] = plan["models"][:1]
    plan["models"][0]["cycles"] = [0]
    plan["sites"] = plan["sites"][:1]
    plan["target"] = "</script><img>"
    p = tmp_path / "plan.json"
    p.write_text(encode(plan), encoding="utf-8")
    out = tmp_path / "night.html"
    args = ["night", str(p), "--html", str(out), "--json"]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    html = out.read_text(encoding="utf-8")
    assert "</script><img>" not in html
    assert json.loads(html.split('id="data">')[1].split("</script>")[0]) == result
    assert "residual_ppm" not in html
    assert main(args) == 2
    assert "new HTML" in json.loads(capsys.readouterr().out)["error"]
    plan["clock"] = "JD_UTC"
    p.write_text(encode(plan), encoding="utf-8")
    assert main(["night", str(p), "--json"]) == 2
    assert "BJD_TDB" in json.loads(capsys.readouterr().out)["error"]


def test_first_threshold_respects_covariance(demo: Path, reports: Document) -> None:
    model = read(demo)["models"][0]
    model["cycles"] = [0]
    model["solution"]["covariance_days2"] = [[25e-6, -3e-6], [-3e-6, 1e-6]]
    w = forecasts([model], 30, 30)[0]
    widths = (
        2 * 1.95996398454 * 1440 * np.sqrt((25 - 6 * np.arange(50) + np.arange(50) ** 2) * 1e-6)
    )
    assert int(np.flatnonzero(widths >= 50)[0]) == w["duration_threshold_cycle"]
    model["solution"]["covariance_days2"] = [[1e-6, 0], [0, 0]]
    assert forecasts([model], 30, 30)[0]["duration_threshold_cycle"] is None
    assert reports["windows"][-1]["duration_threshold_cycle"] == 1
    assert (
        reports["visits"][0]["budget_threshold_cycle"]
        > reports["windows"][0]["duration_threshold_cycle"]
    )
