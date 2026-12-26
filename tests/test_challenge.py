"""Prospective aperture comparisons, physical rivals and independent observations."""

import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.challenge_cli import analyze
from missing_light.challenge_forecast import score, sensitivity
from missing_light.challenge_inputs import prepare, reveal
from missing_light.challenge_model import fit, likelihood, ranking, response, simulate
from missing_light.challenge_pixels import moments, pixel_visit
from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("apertures")
    for example, out in (("host_challenge", "study"), ("pixel_study", "pixels")):
        subprocess.run(
            [
                sys.executable,
                "-I",
                str(Path(__file__).parents[1] / f"examples/{example}.py"),
                str(root / out),
            ],
            check=True,
        )
    return root / "study"


@pytest.fixture
def plan(demo: Path) -> Document:
    cfg: Document = json.loads((demo / "study.json").read_bytes())
    return cfg


@pytest.fixture(scope="module")
def frozen(demo: Path) -> Document:
    f = analyze(demo / "study.json")
    assert f["result"] is None
    (demo / "frozen.json").write_text(encode(f["forecast"]))
    prediction: Document = f["forecast"]
    return prediction


def test_aperture_divergence_and_repeat(frozen: Document) -> None:
    rotated, repeat, east = frozen["designs"]
    assert frozen["primary"] == 0 and frozen["rival"] == 3
    assert frozen["best_design"] == 0
    a, _, _, b = rotated["predictions"]
    assert abs(a["mean"][0] - 1125) < 10 and abs(b["mean"][0] - 100) < 10
    assert a["transfer"] == pytest.approx(1.125)
    assert b["transfer"] == pytest.approx(0.1)
    assert rotated["pairs"][0]["distance"] > east["pairs"][0]["distance"] > 2
    assert not repeat["changed"] and repeat["pairs"][0]["distance"] < 0.2
    assert a["sigma"][0] > 50 and np.linalg.eigvalsh(a["covariance"]).min() > 0
    assert frozen["ranking"]["assignment"] is None


def test_reveal_reverses_leader_without_refitting(demo: Path, frozen: Document) -> None:
    d = analyze(demo / "study.json", [demo / "frozen.json", demo / "rotated.json"])
    r = d["result"]
    assert d["forecast"] == frozen
    assert r["ranking"]["assignment"] == "Faint"
    assert "background" in r["ranking"]["inadequate_without"]
    assert r["centroid_only"]["assignment"] is None
    assert r["individual_scores"][3] > r["individual_scores"][0]
    assert r["variable_log_gain"] < 0


def test_replay_before_access(demo: Path, frozen: Document, tmp_path: Path) -> None:
    changed = copy.deepcopy(frozen)
    changed["designs"][0]["predictions"][0]["mean"][0] += 1
    path = tmp_path / "changed.json"
    path.write_text(encode(changed))
    for pixels in ("later", None):
        with pytest.raises(CaseError, match="replay"):
            analyze(demo / "study.json", [path, tmp_path / "never-read.json"], pixels)
    path.write_bytes((demo / "study.json").read_bytes() + b" ")
    with pytest.raises(CaseError, match="replay"):
        analyze(path, [demo / "frozen.json", tmp_path / "not-yet.json"])


def test_contradiction_and_no_follow_up(demo: Path, plan: Document) -> None:
    s = prepare(plan)

    def evaluate(name: str) -> Document:
        obs = json.loads((demo / (name + ".json")).read_bytes())
        return score(s, *reveal(s, obs), "sample")

    assert evaluate("repeat")["status"] == "unresolved"
    assert evaluate("changed")["variable_log_gain"] > math.log(10)
    bad = evaluate("contradiction")
    assert bad["ranking"]["assignment"] is None and bad["status"] == "incompatible fit"
    assert max(bad["ranking"]["model_mass"]) > 0.99
    missing = evaluate("gap")
    assert missing["observed"] is None and "ranking" not in missing


def test_joint_moment_geometry(plan: Document) -> None:
    s = prepare(plan)
    rates = s.training.response[:, 0]
    pos = s.training.response[:, 1:]
    origin = rates @ pos / rates.sum()
    predicted = simulate(s, s.training)
    for i, m in enumerate(s.models):
        after = rates.copy()
        after[m.host] *= 1 - m.losses[127]
        expected = after @ pos / after.sum() - origin
        np.testing.assert_allclose(predicted[i, 127, 1:], expected * 1e3, atol=1e-10)
        assert predicted[i, 127, 0] == pytest.approx((1 - after.sum() / rates.sum()) * 1e6)
    y = np.array([1000.0, 0.2, 0.1])
    cov = s.training.covariance
    logs, chi = likelihood(predicted, y, cov)
    error = predicted[0, 11] - y
    q = error @ np.linalg.solve(cov, error)
    assert chi[0, 11] == pytest.approx(q)
    assert logs[0, 11] == pytest.approx(-0.5 * (q + math.log(np.linalg.det(2 * math.pi * cov))))


def test_calibration_couples_stars(plan: Document, frozen: Document) -> None:
    s = prepare(plan)
    x = frozen["sensitivity"]["change"]
    assert x["winner"] == 3 and x["sigma"] == pytest.approx(0.774, abs=0.001)

    def winner(z: float) -> int:
        v = s.training
        assert v.observed is not None
        ll, q = likelihood(simulate(s, v, z), v.observed, v.covariance)
        return int(fit(s, ll, q).posterior.argmax())

    assert [winner(v) for v in x["bracket"]] == [0, 3]
    before, arm = response(s, s.training)
    after, new = response(s, s.training, x["sigma"])
    assert after.sum() == pytest.approx(1) and np.all(before != after)
    assert not np.array_equal(arm, new)
    plan["sigma_mag"] = 0.001
    fixed = prepare(plan)
    assert fixed.training.observed is not None
    assert sensitivity(fixed, [(fixed.training, fixed.training.observed)])["change"] is None


def test_priors_and_external_exclusion(plan: Document, frozen: Document, tmp_path: Path) -> None:
    rank = frozen["ranking"]
    assert rank["conditional_fp"] - rank["leave_out"]["background"] > 0.3
    plan["scenarios"][3]["constraint"] = 0
    plan["controls"] = dict(source="Detector resampling", maxima=[0.0, 10.0, 2000.0])
    path = tmp_path / "control.json"
    path.write_text(encode(plan))
    changed = analyze(path)["forecast"]
    assert changed["ranking"]["conditional_fp"] == pytest.approx(rank["leave_out"]["background"])
    assert changed["ranking"]["omitted"] == ["background"]
    assert changed["ranking"]["model_mass"][3] == 0
    assert changed["noise"]["detector_controls"]["rank"] == 0.5
    assert changed["noise"]["gaussian_null_tail"] < 1e-10


def test_prior_alone_cannot_break_an_exact_degeneracy(plan: Document) -> None:
    plan["training"]["response"]["Faint"] = plan["training"]["response"]["Target"]
    model = plan["scenarios"][0]
    plan["scenarios"] = [model, dict(model, name="Second", host="Faint", prior=0.0001)]
    s = prepare(plan)
    v = s.training
    assert v.observed is not None
    result = fit(s, *likelihood(simulate(s, v), v.observed, v.covariance))
    r = ranking(s, result)
    assert r["host_mass"]["Target"] > 0.99 and r["assignment"] is None
    assert r["conditional_fp"] is None
    model["prior"] = 0.0001
    s = prepare(plan)
    assert sensitivity(s, [(v, v.observed)])["status"] == "tied at baseline"


@pytest.mark.parametrize(
    "key", ["visit", "sector", "mask", "mid_jd", "band", "target", "simulated"]
)
def test_measurement_identity(plan: Document, demo: Path, key: str) -> None:
    data = json.loads((demo / "rotated.json").read_bytes())
    data[key] = False if key == "simulated" else 5 if key == "sector" else "different"
    with pytest.raises(CaseError):
        reveal(prepare(plan), data)


def test_unsupported_inputs(plan: Document) -> None:
    design = plan["designs"][0]
    for field, value in [
        ("observed", [100, 0, 0]),
        ("mid_jd", "2459000"),
        ("mid_jd", "2459003"),
        ("covariance", [[1, 0, 0], [0, 1, 1], [0, 1, 1]]),
        ("covariance", [[1, 0, 1], [0, 1, 0], [0, 0, 1]]),
        ("response", {"Target": [1, 0, 0]}),
    ]:
        clone = copy.deepcopy(plan)
        clone["designs"][0] = dict(design, **{field: value})
        with pytest.raises(CaseError):
            prepare(clone)
    for key, number in [("impact", 1.5), ("brightness", 0.5), ("prior", -1), ("constraint", 1.1)]:
        clone = copy.deepcopy(plan)
        clone["scenarios"][0][key] = number
        with pytest.raises(CaseError):
            prepare(clone)


def test_pixel_export_and_precision_gate(demo: Path, plan: Document) -> None:
    base = demo.parent / "pixels"
    m = moments(base / "blend.json", "discovery")
    v = m["training"]
    assert v["observed"][1] < 0 and v["observed"][0] == pytest.approx(10446, abs=10)
    assert np.linalg.eigvalsh(v["covariance"]).min() > 0
    assert v["covariance"][0][1] < 0
    with pytest.raises(CaseError, match="stationary"):
        moments(base / "crossing.json", "cross")
    plan["training"]["mid_jd"] = "2458975"
    plan["training"]["visit"] = "earlier"
    plan["designs"][0].update(mid_jd=v["mid_jd"], visit="discovery", mask="Pipeline", sector=1)
    with pytest.raises(CaseError, match="precision"):
        pixel_visit(prepare(plan), m)
    plan["designs"][0]["covariance"] = (2 * np.array(v["covariance"])).tolist()
    assert pixel_visit(prepare(plan), m)["observed"] == v["observed"]


def test_cli_and_inert_text(
    plan: Document, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    plan["source"] = "</script><script>unexpected()</script>"
    path = tmp_path / "spec.json"
    path.write_text(encode(plan))
    frozen = tmp_path / "f.json"
    html = tmp_path / "predictions.html"
    args = ["challenge", str(path), "--save", str(frozen), "--json", "--html", str(html)]
    assert main(args) == 0
    d = json.loads(capsys.readouterr().out)
    assert json.loads(frozen.read_bytes()) == d["forecast"]
    page = html.read_text(encoding="utf8")
    assert plan["source"] not in page and "challenge/2" in page and "@JS@" not in page
    assert main(args) == 2 and html.read_text(encoding="utf8") == page


def test_grid_resolution_and_weak_events(plan: Document) -> None:
    from missing_light.challenge_forecast import freeze

    plan["training"]["observed"] = [20.0, 0.0, 0.0]
    weak = freeze(prepare(plan), "weak")
    assert weak["ranking"]["status"] == "weak training event"
    plan["training"]["observed"] = [1000.0, 0.2, 0.1]
    plan["training"]["covariance"] = [[0.0001, 0, 0], [0, 16, 0], [0, 0, 16]]
    fine = freeze(prepare(plan), "narrow")
    assert fine["ranking"]["assignment"] is None
    assert fine["ranking"]["status"] in ("incompatible fit", "grid too coarse")


def test_end_to_end_pixel_reveal(demo: Path, plan: Document, tmp_path: Path) -> None:
    study = tmp_path / "train.json"
    pixel = demo.parent / "pixels/blend.json"
    m = moments(pixel, "later")
    v = m["training"]
    plan["training"]["mid_jd"] = "2458975"
    plan["designs"] = [
        dict(
            visit="later",
            sector=1,
            mask="Pipeline",
            mid_jd="2459000",
            covariance=(2 * np.array(v["covariance"])).tolist(),
            response=plan["training"]["response"],
        )
    ]
    study.write_text(encode(plan))
    saved = tmp_path / "prediction.json"
    saved.write_text(encode(analyze(study)["forecast"]))
    r = analyze(study, [saved, pixel], "later")["result"]
    assert r["observed"] == v["observed"] and r["measurement"]["pixels"] == m["pixels"]
    assert r["status"] == "incompatible fit"


@pytest.mark.parametrize("excluded", [True, False])
def test_possible_host_without_active_scenario(plan: Document, excluded: bool) -> None:
    for visit in [plan["training"], *plan["designs"]]:
        visit["response"]["Omitted"] = visit["response"]["Faint"].copy()
    if excluded:
        plan["scenarios"].append(
            dict(plan["scenarios"][-1], name="Excluded", host="Omitted", constraint=0)
        )
    s = prepare(plan)
    y = np.array([100.0, -0.05, 0.03])
    rank = score(s, 0, y, "follow-up", "fingerprint")["ranking"]
    assert rank["host_mass"]["Faint"] > 0.95
    assert rank["possible_omissions"] == ["Omitted"]
    assert rank["assignment"] is None and rank["status"] == "unmodelled source possible"
    # No missing light on the omitted source could account for the original dip.
    plan["training"]["response"]["Omitted"][0] = 0.01
    rank = score(prepare(plan), 0, y, "follow-up", "fingerprint")["ranking"]
    assert rank["assignment"] == "Faint" and not rank["possible_omissions"]


def test_motion_bound_and_separate_apertures() -> None:
    from missing_light.challenge_model import _loss_range

    cov = np.diag([25.0, 0.01, 0.01])
    lever = np.array([1.0, -1.0])
    y = np.array([1000.0, 1.0, -1.0])
    assert _loss_range(0.01, lever, y, cov, False)
    assert not _loss_range(0.01, -lever, y, cov, False)
    assert not _loss_range(1.0, lever, np.array([1000.0, 1.0, 3.0]), cov, True)
    # Motion-only evidence must never use an unavailable depth.
    y[0] = 500000
    assert not _loss_range(0.01, lever, y, cov, False)
    assert _loss_range(0.01, lever, y, cov, True)
    assert not _loss_range(0.01, np.zeros(2), y, cov, True)


def test_original_replay_applies_current_assignment_check(
    demo: Path, frozen: Document, tmp_path: Path
) -> None:
    saved = copy.deepcopy(frozen)
    saved["version"] = "host-forecast/1"
    for arm in ("ranking", "centroid_only"):
        del saved[arm]["possible_omissions"]
        del saved[arm]["variable_omissions"]
    path = tmp_path / "original.json"
    path.write_text(encode(saved), encoding="utf-8")
    report = analyze(demo / "study.json", [path, demo / "rotated.json"])
    assert report["legacy_replay"] and report["forecast"] == frozen
    assert report["result"]["ranking"]["assignment"] == "Faint"
    saved["models"][0]["name"] = "Another star"
    path.write_text(encode(saved), encoding="utf-8")
    with pytest.raises(CaseError, match="replay"):
        analyze(demo / "study.json", [path, tmp_path / "unread.json"])
