"""Chronology, input reuse, conditional perturbations and independently counted outcomes."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.inspection import render_view
from missing_light.replay_features import extract
from missing_light.replay_inputs import SOURCES, outcomes, snapshot
from missing_light.replay_metrics import change, curve, reveal
from missing_light.replay_models import Method, freeze, restore


@pytest.fixture(scope="module")
def trial(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("dated field")
    script = Path(__file__).parents[1] / "examples/replay_trial.py"
    subprocess.run([sys.executable, "-I", str(script), str(root)], check=True)
    assert (
        main(
            [
                "replay",
                "freeze",
                str(root / "snapshot.json"),
                "--save",
                str(root / "frozen"),
                "--html",
                str(root / "sealed.html"),
            ]
        )
        == 0
    )
    return root


def revised(root: Path, d: Document) -> Path:
    path = root / "mutation.json"
    path.write_text(encode(d), encoding="utf-8")
    return path


def test_no_labels_needed_for_scoring(
    trial: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = trial / "snapshot.json"
    frozen = trial / "frozen"
    sealed = restore(frozen)
    assert sealed["trained"] == 160 and sealed["ambiguous"] == 12
    assert "answers" not in sealed and "Simulated source identity" not in (
        trial / "sealed.html"
    ).read_text(encoding="utf-8")
    assert all(c["label"] is None for c in sealed["cases"])
    capsys.readouterr()
    assert main(["replay", "verify", str(path), str(frozen), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verified"]
    answers = trial / "outcomes.json"
    assert (
        main(["replay", "reveal", str(frozen), str(answers), "--html", str(tmp_path / "opened")])
        == 0
    )
    assert "Simulated source identity" in (tmp_path / "opened").read_text(encoding="utf-8")
    before = frozen.read_bytes()
    assert main(["replay", "reveal", str(frozen), str(answers), "--html", str(frozen)]) == 2
    assert frozen.read_bytes() == before
    altered = json.loads(before)
    altered["record"]["cases"][0]["decision"] = None
    altered["record"]["cases"][0]["scores"]["tree"] = -1
    with pytest.raises(CaseError, match="checksum"):
        restore(revised(tmp_path, altered))
    study = json.loads(path.read_bytes())
    study["task"] = "A different question?"
    mutated = revised(tmp_path, study)
    (tmp_path / "catalogue.json").write_bytes((trial / "catalogue.json").read_bytes())
    assert main(["replay", "verify", str(mutated), str(frozen)]) == 2


@pytest.mark.parametrize(
    "problem",
    [
        "early",
        "label",
        "product",
        "catalogue",
        "partial",
        "digest",
        "group",
        "alias",
        "acquisition",
        "copy",
        "scaled",
        "covariance",
        "reuse",
        "leaked",
        "time",
    ],
)
def test_unavailable_or_duplicated(trial: Path, tmp_path: Path, problem: str) -> None:
    data = json.loads((trial / "snapshot.json").read_bytes())
    (tmp_path / "catalogue.json").write_bytes((trial / "catalogue.json").read_bytes())
    a, b = data["records"][1], data["records"][-2]
    late = "2021-01-01"
    match problem:
        case "early":
            b["flux"]["available"] = "2010-01-01"
        case "label":
            a["label"]["available"] = late
        case "product":
            b["pixels"]["available"] = late
        case "catalogue":
            data["catalogue"]["available"] = late
        case "partial":
            data["catalogue"]["kind"] = "partial"
        case "digest":
            data["catalogue"]["sha256"] = "0" * 64
        case "group":
            b["group"] = a["group"].upper()
        case "alias":
            a["links"], b["target"] = ["TIC 00042"], "tic:42"
        case "acquisition":
            b["flux"]["roots"] = a["pixels"]["roots"]
        case "copy":
            b["flux"]["loss_ppm"] = a["flux"]["loss_ppm"]
        case "scaled":
            b["flux"]["loss_ppm"] = [x * 1.1 + 7 for x in a["flux"]["loss_ppm"]]
        case "covariance":
            a["pixels"]["rho"] = 1
        case "reuse":
            a["repeat"]["roots"] = a["pixels"]["roots"]
        case "leaked":
            b["outcome"] = "positive"
        case "time":
            a["flux"]["period_days"] = 0.1
    with pytest.raises(CaseError):
        snapshot(revised(tmp_path, data))


@pytest.mark.parametrize(
    "problem", ["date", "id", "repeat", "history", "cross", "basis", "snapshot", "late"]
)
def test_subsequent_truth_is_separate(trial: Path, tmp_path: Path, problem: str) -> None:
    r = restore(trial / "frozen")
    data = json.loads((trial / "outcomes.json").read_bytes())
    first, second = data["outcomes"][:2]
    first["basis"] = "independent"
    match problem:
        case "date":
            first["available"] = r["cutoff"]
        case "late":
            first["available"] = "2030-01-01"
        case "id":
            first["id"] = "missing"
        case "repeat":
            second["id"] = first["id"]
        case "history":
            first["roots"] = r["cases"][-1]["flux"]["roots"]
        case "cross":
            second.update(roots=first["roots"], basis="proxy")
        case "basis":
            first["basis"] = "assumed"
        case "snapshot":
            data["snapshot"] = "4" * 64
    with pytest.raises(CaseError):
        outcomes(revised(tmp_path, data), r)


def test_covariance_and_direct_prediction(trial: Path) -> None:
    record = restore(trial / "frozen")
    row = next(c for c in record["cases"] if any(abs(p["delta"]) > 0.01 for p in c["sweep"]))
    assert row["ancestry"]["tree"] == row["ancestry"]["neural"] == row["ancestry"]["pixels"]
    assert set(row["support"]["neighbors"]) == {"positive", "negative", "ambiguous"}
    train = []
    for r in sorted(snapshot(trial / "snapshot.json")["records"], key=lambda r: r["id"]):
        if r["pixels"] and r["label"] and r["label"]["value"] != "ambiguous":
            r["fit"] = extract(r)
            train.append(r)
    model = Method.build("pixels", train, record["seed"])
    measured = row["pixels"]
    assert len(row["sweep"]) == 9
    for p in row["sweep"]:
        dx = (p["x"] - measured["x"]) / measured["sx"]
        dy = (p["y"] - measured["y"]) / measured["sy"]
        a, b = (dx, dy) if p["axis"] == "x" else (dy, dx)
        assert a == pytest.approx(p["level"])
        assert b == pytest.approx(a * measured["rho"])
        assert p["distance"] == pytest.approx(abs(a))
        direct = dict(row, pixels=dict(measured, x=p["x"], y=p["y"]))
        assert model.predict([direct])[0] == pytest.approx(p["score"])
        assert p["delta"] == pytest.approx(p["score"] - row["scores"]["pixels"])


def test_reversal_and_matched_membership(trial: Path) -> None:
    r = restore(trial / "frozen")
    answers = outcomes(trial / "outcomes.json", r)
    before = encode(r)
    result = reveal(r, answers)
    assert encode(r) == before
    report = result["analysis"]["independent"]
    pooled = report["pooled"]
    assert not result["analysis"]["proxy"]["pooled"]["sources"]
    assert pooled["n"] == 128 and 0 < pooled["adjudicated"] < 128
    assert pooled["model"]["n"] > pooled["policy"]["known"]
    assert pooled["curves"]["support"][-1]["accepted"] == 127
    for k in SOURCES:
        m = pooled["sources"][k]
        assert sum(m["tree"].values()) == sum(m["added"]["confusion"].values()) == m["n"]
        assert m["added"]["gain"] - m["neural"]["gain"] == pytest.approx(m["vs_neural"]["gain"])
        assert m["n"] < m["eligible"]
        for rid in m["ids"]:
            a = answers["by_id"][rid]
            assert a["basis"] == "independent" and a["label"] != "ambiguous"
    pixels = pooled["sources"]["pixels"]
    assert pixels["shared"] == pixels["n"] and pixels["per_root"] is None
    assert pixels["added"]["gain"] > 0
    faint = next(g for g in report["groups"] if g["level"] == "faint")
    assert "pixels" in faint["alerts"]
    assert faint["sources"]["pixels"]["added"]["gain"] < 0
    assert any(c["decision"] is None and c["fit"] for c in r["cases"])
    assert any(c["disagreement"] for c in r["cases"])
    blind = reveal(r, dict(by_id={}))["analysis"]["independent"]["pooled"]
    assert blind["policy"]["risk"] is None and blind["policy"]["bounds"] == [0, 1]


def test_tied_scores_enter_together_and_keep_unknowns() -> None:
    rows: list[Document] = [
        dict(id=str(i), support=dict(distance=d), scores=dict(tree=s))
        for i, (d, s) in enumerate([(1, 0.75), (1, 0.25), (2, 0.5)])
    ]
    for metric in ["support", "confidence"]:
        pts = curve(rows, {"0": False, "2": True}, metric)
        assert [p["accepted"] for p in pts] == [0, 2, 3]
        assert pts[1]["risk"] == 1 and pts[1]["bounds"] == [0.5, 1]
        assert pts[2]["risk"] == 0.5 and pts[2]["coverage"] == 1
        assert np.allclose(pts[2]["interval"], [0.0945312, 0.9054688], atol=1e-6)
    tested = change([False] * 6, [True] * 6, [True] * 6, 0)
    assert tested["exact_p"] == 2 / 64 and tested["interval"] is None


def test_partial_reconstruction_and_gaps(trial: Path, tmp_path: Path) -> None:
    data = json.loads((trial / "snapshot.json").read_bytes())
    (tmp_path / "catalogue.json").write_bytes((trial / "catalogue.json").read_bytes())
    data["catalogue"].update(kind="partial", gaps=["Missing history </script><script>"])
    data["records"] = [*data["records"][:40], data["records"][-1]]
    for row in data["records"]:
        row.update(dict.fromkeys(SOURCES))
    frozen = freeze(revised(tmp_path, data))
    r = frozen["record"]
    assert all("reason" in arm for arm in r["arms"].values())
    case = r["cases"][0]
    assert case["decision"] is None and not case["scores"] and not case["sweep"]
    assert "Missing history </script>" not in render_view(frozen, "replay")
    with pytest.raises(CaseError, match="six"):
        data["records"] = [*data["records"][:5], data["records"][-1]]
        freeze(revised(tmp_path, data))


def test_integer_background_and_legacy_verification(trial: Path, tmp_path: Path) -> None:
    study = snapshot(trial / "snapshot.json")
    row = study["records"][0]
    profile = [float(i) for i in range(31)]
    profile[12:19] = [800.0] * 7
    profile[8] = profile[22] = 300.0
    row["flux"]["loss_ppm"] = profile
    corrected = extract(row)
    assert corrected and corrected["summary"]["depth_ppm"] == 785.0
    profile.reverse()
    reverse = extract(row)
    assert reverse and reverse["summary"]["depth_ppm"] == 785.0
    old = freeze(trial / "snapshot.json", version="model-replay/1")
    path = revised(tmp_path, old)
    assert restore(path)["version"] == "model-replay/1"
    assert restore(trial / "frozen")["version"] == "model-replay/2"
    assert main(["replay", "verify", str(trial / "snapshot.json"), str(path)]) == 0
