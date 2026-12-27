"""Audit masked training, held-out ranking and coverage across observation products."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light import orbital_net as net
from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.orbital_data import Study, bins, difference, fold, load
from missing_light.orbital_fit import fit
from missing_light.orbital_score import auc, heuristic, rank, score, summarize


def save(path: Path, content: Document) -> Path:
    path.write_text(encode(content), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("orbits") / "study"
    script = Path(__file__).parents[1] / "examples/orbital_trial.py"
    subprocess.run([sys.executable, "-I", str(script), str(folder)], check=True)
    return folder


@pytest.fixture(scope="module")
def training(demo: Path) -> Study:
    return load(demo / "train.json", training=True)


@pytest.fixture(scope="module")
def frozen(training: Study, demo: Path) -> Path:
    wrapper, used = fit(training, demo / "cache")
    assert not used
    return save(demo / "model.json", wrapper)


@pytest.fixture(scope="module")
def test_set(demo: Path) -> Study:
    return load(demo / "test.json", training=False)


@pytest.fixture(scope="module")
def report(frozen: Path, test_set: Study) -> Document:
    return score(test_set, frozen)


def test_medians_and_clock() -> None:
    result = bins(np.array([0, 0.1, 0.5, 0.74, 1, -0.1]), np.array([7.0, 1, 4, 6, 9, 2]), 4)
    assert result == dict(values=[4, None, 5, None], counts=[2, 0, 2, 0])
    meta = dict(period=2.0, epoch=0.0, hours=3.0)
    t = np.arange(-64, 65) / 32
    f = np.where(np.remainder(t, 2) == 0, 0.98, 1.0)
    original = fold(t, f, None, None, meta, None, "nominal")
    assert original["events"] == 3 and original["inside"] == 3 + 5 + 3
    assert original["local"]["values"][27] == original["orbit"]["values"][52] == 0.98
    assert original["orbit"]["counts"][0] == 2
    assert sum(original["orbit"]["counts"]) == len(t)
    gap = fold(t, f, None, None, meta, None, "gap")
    assert gap["local"]["values"][27] is None
    assert gap["observed"] == len(t) - 27
    drift = fold(t, f, None, None, meta, None, "drift")
    assert drift["local"]["counts"][27] == 1
    assert sum(drift["orbit"]["counts"]) == len(t)
    # Two samples fall exactly on last contact, with no interior measurements.
    t = np.array([0.0625, 0.1875, 0.25, 1.75, 2.0625])
    boundary = fold(t, np.array([0.99, 1.0, 1.0, 1.0, 0.99]), None, None, meta, None, "nominal")
    assert boundary["supported"] and heuristic(boundary) > 0.98


def test_pixel_location_and_missing_measurements() -> None:
    assert difference([[0, 0, 0], [0, -1, 3], [0, 0, 0]]) == [1.0, 1.0, 1.0]
    assert difference([[0] * 3] * 3) is difference(None) is None
    with pytest.raises(CaseError):
        difference([[1, 2], [3, 4]])
    batch = [dict(diagnostics=dict(image=x)) for x in ([1.0], [2.0], None)]
    x, scale = net.diagnostics(batch, ["image"])
    np.testing.assert_allclose(x[:, 0], [-1, 1, 0])
    assert scale["image"]["n"] == 2
    empty, _ = net.diagnostics(batch[2:], ["image"], scale)
    assert np.array_equal(empty, [[0.0]])
    assert net.diagnostics(batch[2:], ["image"])[1] == {}


def test_patch_visibility_and_reconstruction_gradient() -> None:
    z = np.arange(15, dtype=float)[None, :]
    visible = np.ones_like(z, dtype=bool)
    visible[0, 4] = False
    patches = net.patches(z, visible, "orbit")
    assert patches[0, 0, 2] == 14 and net.patches(z, visible, "local")[0, 0, 2] == 0
    z[0, 4] = 999
    assert np.array_equal(patches, net.patches(z, visible, "orbit"))
    params: net.Weights = dict(
        kernel=net.initialize(7)["orbit"], decoder=np.arange(6, dtype=np.float64) * 0.03
    )
    x, y = patches[0, :5], np.linspace(0, 1, 5)
    _, grad = net.reconstruct(x, y, params)
    for k in params:
        param = params[k]
        param.flat[0] += 1e-6
        plus = net.reconstruct(x, y, params)[0]
        param.flat[0] -= 2e-6
        minus = net.reconstruct(x, y, params)[0]
        param.flat[0] += 1e-6
        assert grad[k].flat[0] == pytest.approx((plus - minus) / 2e-6, abs=1e-8)


def test_pooled_gradient(training: Study) -> None:
    inputs = net.windows(training.views["nominal"][:3], ["local", "orbit"])
    mass = net.equal_mass(["a", "b", "b"])
    np.testing.assert_allclose(mass, [0.5, 0.25, 0.25])
    params = net.initialize(25)
    params["head"] = np.linspace(-0.2, 0.4, 62)
    y = np.array([1.0, 0.0, 0.0])

    def objective() -> tuple[float, net.Weights]:
        return net.loss(inputs, np.ones((3, 1)), params, y, mass)

    _, grad = objective()
    for k in params:
        p = params[k]
        i = int(abs(grad[k]).argmax())
        p.flat[i] += 1e-6
        plus = objective()[0]
        p.flat[i] -= 2e-6
        minus = objective()[0]
        p.flat[i] += 1e-6
        assert grad[k].flat[i] == pytest.approx((plus - minus) / 2e-6, abs=2e-8)


def test_system_weights_and_cutoff_ties() -> None:
    assert rank([0, 1, 1], [0.9, 0.9, 0.5]) == pytest.approx(7 / 12)
    assert auc([0, 1, 1], [0.9, 0.9, 0.5]) == 0.25
    assert rank([1], [0.1]) is None
    info = [dict(group=k, label=v) for k, v in zip("aabcd", [0, 0, 1, None, 1], strict=True)]
    s = summarize(info, list(range(5)), {"paired": [0.4, 1.0, 0.7, 0.9, None]}, 2, 5, resample=True)
    r = s["methods"]["paired"]
    assert (s["total"], s["supported"], s["labelled"]) == (4, 3, 2)
    assert r["selected"] == ["c"] and r["held"] == 2 and r["known"] == 0
    assert r["ap"] == 0.5 and r["vs_paired"]["interval"] == [0.0, 0.0]


def test_cache_and_frozen_encoder(training: Study, frozen: Path, tmp_path: Path) -> None:
    model, reused = fit(training, frozen.parent / "cache")
    assert encode(model) == frozen.read_text() and len(reused) == 12
    if os.name == "posix":
        folder = frozen.parent / "cache"
        assert folder.stat().st_mode & 0o077 == 0
        assert all(f.stat().st_mode & 0o077 == 0 for f in folder.iterdir())
    fresh, _ = fit(training)
    assert model == fresh
    m = model["model"]
    assert m["models"]["paired"]["epochs"] * 2 == m["models"]["longer"]["epochs"]
    assert m["models"]["paired"]["weights"] != m["models"]["transfer"]["weights"]
    assert m["probes"]["masked"]["weights"] != m["probes"]["random"]["weights"]
    assert all(v["after"] < v["before"] for v in m["history"]["reconstruction"].values())
    cache = next((frozen.parent / "cache").glob("*.json"))
    save(tmp_path / cache.name, dict(value={}, checksum="bad"))
    with pytest.raises(CaseError, match="checkpoint"):
        fit(training, tmp_path)


def test_observation_support_and_stress(report: Document) -> None:
    c = report["conditions"]
    first = c["nominal"]
    assert set(c) == {"nominal", "gap", "drift", "no_image"}
    assert len(first["scores"]) == 13 and len(first["products"]) == 2
    s = first["overall"]
    assert (s["supported"], s["total"], s["labelled"]) == (11, 12, 10)
    assert report["probes"]["masked"]["mission"]["groups"] == 19
    assert report["probes"]["random"]["signal"]["groups"] == 10
    assert report["probes"]["masked"]["cadence"]["positives"] == 11
    assert first["scores"]["paired"][22] is None
    assert first["scores"]["fusion"] != c["no_image"]["scores"]["fusion"]
    for key in ("paired", "without_image", "transfer", "masked"):
        assert first["scores"][key] == c["no_image"]["scores"][key]
    for change in ("gap", "drift"):
        assert "coarse" not in c[change]["scores"]
        assert c[change]["scores"]["paired"] != first["scores"]["paired"]
        a, b = c[change]["matched"].values()
        assert a["total"] == b["total"]
        assert all(r["diagnostics"]["image"] is None for r in report["views"][change])


def test_unlabelled_scores_identical(test_set: Study, frozen: Path, report: Document) -> None:
    from dataclasses import replace

    blind = replace(test_set, info=[dict(r, label=None) for r in test_set.info])
    result = score(blind, frozen)
    for key, test in result["conditions"].items():
        earlier = report["conditions"][key]
        assert test["scores"] == earlier["scores"]
        for name, method in test["overall"]["methods"].items():
            assert method["selected"] == earlier["overall"]["methods"][name]["selected"]
            assert method["ap"] is None and method["known"] == 0


@pytest.mark.parametrize("token", ["target", "id", "group", "links", "file"])
def test_reject_related_systems(demo: Path, frozen: Path, token: str) -> None:
    a = json.loads((demo / "train.json").read_bytes())["records"][-1]
    b = json.loads((demo / "test.json").read_bytes())["records"][0]
    b[token] = [a["target"]] if token == "links" else a[token]
    path = save(demo / ("overlap-" + token + ".json"), dict(records=[b], source="trial"))
    with pytest.raises(CaseError, match="overlap"):
        score(load(path, training=False), frozen)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("label", True),
        ("file", "../other.json"),
        ("role", "source"),
        ("period", 0.02),
        ("cadence", "60"),
        ("links", "bad"),
    ],
)
def test_reject_malformed(demo: Path, key: str, value: object) -> None:
    entry = json.loads((demo / "test.json").read_bytes())["records"][0]
    entry[key] = value
    with pytest.raises(CaseError):
        load(save(demo / "bad.json", dict(records=[entry], source="trial")), training=False)


def test_no_auxiliary_data(training: Study, test_set: Study, tmp_path: Path) -> None:
    from dataclasses import replace

    small = replace(
        training,
        info=[dict(m, role="unused") if m["role"] != "target" else m for m in training.info],
    )
    model, _ = fit(small)
    res = score(test_set, save(tmp_path / "small.json", model))
    assert set(res["unavailable"]) == {"transfer", "masked"}
    assert res["probes"]["random"]["mission"] is None
    with pytest.raises(CaseError, match="target groups"):
        fit(test_set)


def test_cli_failure(
    frozen: Path, demo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model = json.loads(frozen.read_bytes())
    model["model"]["capacity"] = 500
    bad = save(tmp_path / "damaged.json", model)
    assert main(["views", "score", str(bad), str(demo / "test.json"), "--json"]) == 2
    assert "checksum" in json.loads(capsys.readouterr().out)["reason"]
    assert main(["views", "fit", str(demo / "train.json"), "--save", str(frozen)]) == 2
    assert "new .json" in capsys.readouterr().err
