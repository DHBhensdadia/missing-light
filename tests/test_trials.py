"""Control scientific and operational failure modes in paired trial comparisons."""

import json
import math
from pathlib import Path
from random import Random

import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.trial_design import build
from missing_light.trial_methods import run_method, search
from missing_light.trial_models import Orbit, control_test, nulls, overlap, templates
from missing_light.trial_score import _paired, compare, match, select

ORBIT = Orbit(1.0, 0.25, 0.1, 0.0, 1.4, 0.4)


def test_uniform_disks_and_duration() -> None:
    assert overlap(0, 0.1) == pytest.approx(0.01)
    assert overlap(1.1, 0.1) == 0
    assert overlap(1, 1) == pytest.approx(2 / 3 - math.sqrt(3) / (2 * math.pi))
    assert 4 < ORBIT.scaled_axis < 4.3
    angle = math.pi * ORBIT.duration
    assert math.sin(angle) * ORBIT.scaled_axis == pytest.approx(1.1)
    with pytest.raises(CaseError, match="detached"):
        _ = Orbit(0.1, 0.03, 0.2, 0, 0.05, 1).duration


def test_exposure_and_matched_depth() -> None:
    times = [0.25 + i * 0.0005 for i in range(-100, 101)]
    models, support = templates(times, ORBIT, 120 / 86400)
    fine = templates(times, ORBIT, 120 / 86400, 1001)[0]
    depth = models["injected"]
    assert depth == pytest.approx(list(reversed(depth)), abs=1e-12)
    assert max(depth) == pytest.approx(0.004)
    assert depth == pytest.approx(fine["injected"], abs=0.0000002)
    assert models["twin"] == depth
    assert support["matched"] and not support["eligible"]
    for name, series in models.items():
        assert max(series) == pytest.approx(0.004, abs=1e-14)
        if name not in ("injected", "twin"):
            assert series != depth
    edge = ORBIT.epoch + ORBIT.duration / 2
    assert templates([edge], ORBIT, 0.01)[0]["injected"][0] > 0
    assert templates([0.0, 1.0, 2.0], ORBIT, 0.001)[1]["eligible"] is False
    with pytest.raises(CaseError, match="exposure"):
        templates(times, ORBIT, 1.0)


def test_original_at_injected_phase_is_vetoed() -> None:
    times = [i / 100 for i in range(600)]
    y = [1.0 + (i % 5 - 2) * 0.0002 for i in range(600)]
    assert not control_test(times, y, ORBIT, 7)["veto"]
    blended = [
        v - (0.01 if abs(t % 1 - 0.25) < 0.04 else 0.0) for t, v in zip(times, y, strict=True)
    ]
    assert control_test(times, blended, ORBIT, 7)["veto"]


def test_null_sign_runs_and_gaps() -> None:
    times = [i * 0.01 + (i >= 20) for i in range(40)]
    y = [1 + (i % 5 - 2) * 0.0001 for i in range(40)]
    y[18:22] = [1.05] * 4
    controls, info = nulls(times, y, 6, Random(41))
    assert controls == nulls(times, y, 6, Random(41))[0]
    assert info["segments"] == 2 and info["movable_blocks"] == 6
    assert sorted(controls["blocks"][:20]) == sorted(y[:20])
    assert controls["blocks"][18:20] == y[18:20]
    d = info["diagnostics"]
    assert d["original"]["bright"] == {"points": 4, "runs": 2, "longest": 2}
    assert d["original"]["bright"] == d["inverted"]["dim"]
    assert d["original"]["lag1"]["pairs"] == 38
    assert d["original"]["lag5"]["pairs"] == 30
    assert d["original"]["lag1"]["correlation"] == pytest.approx(
        d["inverted"]["lag1"]["correlation"]
    )
    assert d["correlated"]["lag5"] != d["original"]["lag5"]
    _, flat = nulls(times, [1.0] * 40, 32, Random(41))
    assert flat["changed"] == flat["movable_blocks"] == 0
    assert flat["diagnostics"]["original"]["lag1"]["correlation"] is None


def test_budget_keeps_ties_together() -> None:
    items = {key: dict(score=value) for key, value in zip("abcd", [10, 9, 9, 7], strict=True)}
    assert select(items, dict(threshold=7, capacity=2)) == ({"a"}, {"b", "c"})
    assert select(items, dict(threshold=7, capacity=3)) == ({"a", "b", "c"}, set())
    assert select(items, dict(threshold=10, capacity=4)) == ({"a"}, set())


@pytest.mark.parametrize(
    ("period", "epoch", "kind"),
    [
        (1, 0.25, "exact"),
        (0.5, 0.25, "half"),
        (2, 0.25, "double"),
        (2, 1.25, "double"),
        (1, 0.5, "none"),
        (1.01, 0.25, "none"),
    ],
)
def test_alias_and_accumulated_drift(period: float, epoch: float, kind: str) -> None:
    target: Document = dict(
        orbit=dict(period=1, epoch=0.25), support=dict(cycles=[0, 1, 2, 3, 100], duration=0.1)
    )
    assert match(target, dict(period=period, epoch=epoch)) == kind
    target["support"]["cycles"] = [0, 3]
    assert match(target, dict(period=2.0, epoch=0.25)) == "none"


def test_group_uncertainty_preserves_pairing() -> None:
    def entry(group: str, a: bool, b: bool) -> Document:
        return dict(
            group=group,
            eligible=True,
            a=dict(outcome="exact" if a else "wrong_clock"),
            b=dict(outcome="exact" if b else "wrong_clock"),
        )

    rows = [entry("one", False, True), entry("one", True, False)]
    assert _paired(rows, 1)["interval95"] is None
    result = _paired([*rows, entry("two", False, True)], 1)
    assert result["groups"] == 2 and result["group_mean_delta"] == 0.5
    assert result["a_only"] == 1 and result["b_only"] == 2
    assert result["interval95"] == [0.0, 1.0]


@pytest.fixture
def spec(tmp_path: Path) -> Path:
    data = json.loads((Path(__file__).parents[1] / "examples/window.json").read_bytes())
    data["samples"] = [
        dict(
            row=i,
            cadence=i,
            quality=int(i == 10),
            time=str(i / 100),
            flux=1 + (i % 7 - 3) * 0.0001 if i != 41 else None,
        )
        for i in range(500)
    ]
    (tmp_path / "input.json").write_text(encode(data), encoding="utf-8")
    settings = dict(
        seed=20,
        block=10,
        search=dict(periods=[0.5, 1, 1.2, 2], hours=2, capacity=10, threshold=7),
        sources=[
            dict(
                table="input.json",
                stage="simulated",
                group="family",
                exposure_s=300,
                draw=dict(
                    period=[1, 1],
                    phase=[0.25, 0.25],
                    radius=[0.09, 0.09],
                    impact=[0.1, 0.1],
                    density=[1.4, 1.4],
                    fraction=[1, 1],
                ),
            )
        ],
    )
    path = tmp_path / "trial.json"
    path.write_bytes(encode(settings).encode())
    return path


@pytest.fixture
def study(spec: Path, tmp_path: Path) -> Path:
    root = tmp_path / "study"
    build(spec, root)
    return root


def test_blind_projection_and_replay(study: Path, spec: Path, tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    build(spec, copy)
    truth = json.loads((study / "truth.json").read_bytes())["targets"][0]
    assert truth["metadata"]["excluded"] == 2
    arms = truth["arms"]
    files = study / "curves"
    assert len(set(arms.values())) == 10
    assert (files / (arms["twin"] + ".json")).read_bytes() == (
        files / (arms["injected"] + ".json")
    ).read_bytes()
    for path in files.iterdir():
        raw = path.read_bytes()
        assert raw == (copy / "curves" / path.name).read_bytes()
        assert b"Simulated star" not in raw and b"epoch" not in raw
        if path.name != "manifest.json":
            data = json.loads(raw)
            assert set(data) == {"time", "flux"}
            assert len(data["time"]) == len(data["flux"]) == 498
            assert 0.1 not in data["time"] and 0.41 not in data["time"]
    (study / "truth.json").unlink()
    run_method(files, "box", tmp_path / "predictions.json")


def _frozen(study: Path) -> tuple[Path, Path, Document]:
    a, b = study / "a.json", study / "b.json"
    run_method(study / "curves", "box", a)
    run_method(study / "curves", "cap-bright", b)
    arms = json.loads((study / "truth.json").read_bytes())["targets"][0]["arms"]
    return a, b, arms


def test_method_trial_and_leakage_alarm(study: Path) -> None:
    a, b, arms = _frozen(study)
    report = compare(study, a, b)
    assert report["paired"]["both"] == 1
    assert report["a"]["twin_abstentions"] == 1 and report["a"]["missed_centers"] == 0
    assert report["a"]["peak_bytes"] > 0 and report["a"]["seconds"] > 0
    data = json.loads(b.read_bytes())
    data["predictions"][arms["twin"]]["decision"] = "planet"
    data["predictions"][arms["injected"]].update(period=0.5, epoch=0.25)
    b.write_bytes(encode(data).encode())
    report = compare(study, a, b)
    assert report["b"]["twin_disagreements"] == 1
    assert report["b"]["aliases"] == 1 and report["paired"]["a_only"] == 1
    assert report["b"]["missed"] == 1 and report["b"]["missed_centers"] == 0


def test_one_control_match_vetoes_both_methods(study: Path) -> None:
    a, b, arms = _frozen(study)
    data = json.loads(b.read_bytes())
    data["predictions"][arms["original"]].update(period=1.0, epoch=0.25, score=7)
    b.write_bytes(encode(data).encode())
    report = compare(study, a, b)
    assert report["eligible"] == 0 and report["pre_existing"] == 1
    for side in ("a", "b"):
        assert report[side]["recovered"] == report[side]["missed"] == 0
        assert report["items"][0][side]["outcome"] == "pre_existing"


@pytest.mark.parametrize(
    "bad", ["missing", "modified", "key", "unknown", "budget", "negative", "period", "same"]
)
def test_mismatched_predictions(study: Path, bad: str) -> None:
    a, b, arms = _frozen(study)
    data = json.loads(b.read_bytes())
    token = arms["injected"]
    if bad == "missing":
        del data["predictions"][token]
    elif bad == "modified":
        path = study / "curves" / f"{token}.json"
        path.write_bytes(path.read_bytes() + b" ")
    elif bad == "key":
        (study / "truth.json").write_bytes(b"{}")
    elif bad == "budget":
        path = study / "curves" / "manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["search"]["capacity"] = 2
        path.write_bytes(encode(manifest).encode())
    elif bad == "negative":
        data["predictions"][token]["seconds"] = -1
    elif bad == "period":
        data["predictions"][token]["period"] = 1.15
    elif bad == "same":
        data["method"] = "box"
    else:
        data["predictions"][token]["decision"] = "unsure"
    b.write_bytes(encode(data).encode())
    with pytest.raises(CaseError):
        compare(study, a, b)


@pytest.mark.parametrize(
    "bad", ["stage", "duplicates", "grid", "seed", "density", "duration", "exposure"]
)
def test_invalid_design(spec: Path, tmp_path: Path, bad: str) -> None:
    data = json.loads(spec.read_bytes())
    source = data["sources"][0]
    if bad == "stage":
        source["stage"] = "sap"
    elif bad == "duplicates":
        data["sources"].append(source)
    elif bad == "seed":
        data["seed"] = True
    elif bad == "density":
        source["draw"]["density"] = [0, 1.0]
    elif bad == "duration":
        data["search"]["hours"] = 15
    elif bad == "grid":
        data["search"]["periods"] = [1.0, 0.7]
    else:
        source["exposure_s"] = 0
    spec.write_bytes(encode(data).encode())
    with pytest.raises(CaseError):
        build(spec, tmp_path / "invalid")


def test_flat_has_no_clock() -> None:
    assert search(dict(time=[0, 1, 2], flux=[1.0, 1.0, 1.0]), {}, "box")["period"] is None


def test_cli(spec: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["trials", "--help"])
    assert "compare" in capsys.readouterr().out
    folder = tmp_path / "demo"
    prepare = ["trials", "prepare", str(spec), "--out", str(folder)]
    assert main(prepare) == 0
    assert "truth.json" in capsys.readouterr().out
    assert main(prepare) == 2
    assert capsys.readouterr().err
    for name in ("box", "cap-bright"):
        assert (
            main(
                [
                    "trials",
                    "search",
                    str(folder / "curves"),
                    "--method",
                    name,
                    "--out",
                    str(folder / name),
                ]
            )
            == 0
        )
    capsys.readouterr()
    cmd = ["trials", "compare", str(folder), str(folder / "box"), str(folder / "cap-bright")]
    assert main(cmd) == 0
    out = capsys.readouterr().out
    assert "B - A" in out and "Interval unavailable" in out
    assert "\x1b" not in out and max(map(len, out.splitlines())) < 80
    assert main([*cmd, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["eligible"] == 1
    assert main([*cmd, "--target", "Simulated star"]) == 0
    detail = capsys.readouterr().out
    assert "Lag 5" in detail and "Bright runs" in detail and "correlated" in detail
    assert main([*cmd, "--target", "absent"]) == 2
