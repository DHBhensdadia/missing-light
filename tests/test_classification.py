"""Audit that reference decisions stay out of prediction and queue selection."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.class_inputs import ARMS, TASKS, contacts, measurements, records
from missing_light.class_metrics import calibration, curve, queue
from missing_light.class_models import fit_task, probabilities, temperature
from missing_light.classify_cli import fit, score
from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode


def save(path: Path, data: Document) -> Path:
    path.write_text(encode(data), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("models") / "trial"
    script = Path(__file__).parents[1] / "examples/signal_classes.py"
    subprocess.run([sys.executable, "-I", str(script), str(root)], check=True)
    save(root / "model.json", fit(root / "development.json"))
    return root


@pytest.fixture
def plan(demo: Path) -> Document:
    result: Document = json.loads((demo / "development.json").read_bytes())
    return result


@pytest.fixture(scope="module")
def audit(demo: Path) -> Document:
    return score(demo / "test.json", demo / "model.json")


def test_repeatable_fit_and_exclusions(demo: Path) -> None:
    model = fit(demo / "development.json")
    assert model == json.loads((demo / "model.json").read_bytes())
    assert "fit-0001" not in encode(model)
    cause = model["model"]["tasks"]["cause"]
    assert "offset_sigma" not in cause["defaults"]
    assert sum(cause["training"]["rows"]) < 360
    assert cause["deployment"] == [0.05, 0.25, 0.7]


@pytest.mark.parametrize("key", ["id", "target", "group", "links", "features"])
def test_reject_dependent_systems(demo: Path, plan: Document, tmp_path: Path, key: str) -> None:
    row = plan["calibrate"][1]
    other = plan["train"][0]
    row[key] = [other["target"]] if key == "links" else other[key]
    with pytest.raises(CaseError, match="share"):
        fit(save(tmp_path / "bad.json", plan))
    test = json.loads((demo / "new.json").read_bytes())
    test["records"][0][key] = row[key]
    with pytest.raises(CaseError, match="overlap"):
        score(save(tmp_path / "new.json", test), demo / "model.json")


def test_every_input_remains_in_the_accounting(audit: Document) -> None:
    for task in TASKS:
        spec = audit["tasks"][task]
        assert set(spec["methods"]) == set(ARMS)
        for m in spec["methods"].values():
            assert m["scored"] + m["missed"] + m["unavailable"] == m["total"] == 412
            assert m["missed"] == 12
            assert m["unknown"] + np.sum(m["confusion"]) == m["total"]
            assert sum(x["n"] for x in m["segments"].values()) == m["calibration"]["n"]
            for r in m["predictions"]:
                if "p" in r:
                    for k in ("p", "raw", "calibrated"):
                        assert sum(r[k]) == pytest.approx(1, abs=1e-10)
                        assert all(0 <= p <= 1 for p in r[k])
            for cls in m["by_class"]:
                assert len(cls["review"]["selected"]) <= 20
    m = audit["tasks"]["cause"]["methods"]["natural"]
    assert m["abstained"] > 0 and m["mistakes"] > 0
    assert m["by_class"][0]["end_to_end"] < m["by_class"][0]["recall"]
    assert m["calibration"]["prevalence"][0] == 0.05


def test_partial_labels_do_not_train_other_tasks(plan: Document) -> None:
    args = records(plan["train"]), records(plan["calibrate"])
    before = fit_task("cause", *args, plan)
    for r in [*args[0], *args[1]]:
        r["labels"].pop("location", None)
        r["features"]["offset_sigma"] = 888.0
    assert before == fit_task("cause", *args, plan)
    assert not fit_task("location", *args, plan)["arms"]


def test_calibration_labels_never_refit_the_trees(plan: Document) -> None:
    train = records(plan["train"])
    cal = records(plan["calibrate"])
    before = fit_task("cause", train, cal, plan)
    for row in cal:
        if row["labels"].get("cause") == "other":
            row["labels"]["cause"] = "stellar eclipse"
        elif row["labels"].get("cause") == "stellar eclipse":
            row["labels"]["cause"] = "other"
    after = fit_task("cause", train, cal, plan)
    for method in ARMS[1:]:
        assert before["arms"][method]["trees"] == after["arms"][method]["trees"]
    assert before["arms"]["natural"]["temperature"] != after["arms"]["natural"]["temperature"]


def test_unseen_inference_and_label_invariance(demo: Path, tmp_path: Path, audit: Document) -> None:
    data = json.loads((demo / "test.json").read_bytes())
    for row in data["records"]:
        row["labels"] = {}
    res = score(save(tmp_path / "unlabelled.json", data), demo / "model.json")
    for task in TASKS:
        a, b = [d["tasks"][task]["methods"]["natural"] for d in (audit, res)]
        assert b["calibration"]["n"] == 0 and b["calibration"]["brier"]["p"] is None
        assert b["by_class"][0]["projection"] is None
        assert b["by_class"][0]["review"]["selected"] == a["by_class"][0]["review"]["selected"]
        for p, q in zip(a["predictions"], b["predictions"], strict=True):
            assert p.get("p") == q.get("p") and p["decision"] == q["decision"]
    assert res["tasks"]["cause"]["methods"]["natural"]["by_class"][0]["review"]["bounds"] == [0, 1]


def test_planet_on_neighbour_is_a_supported_outcome(demo: Path, tmp_path: Path) -> None:
    rows = json.loads((demo / "new.json").read_bytes())["records"]
    for i, row in enumerate(rows):
        row["features"] = dict(
            depth_ppm=2021.0,
            snr=30.0,
            events=5,
            hours=2.0,
            period_days=3.0,
            ingress=0.09,
            asymmetry=0.3,
            dominance=0.42,
            noise=1.2,
            offset_sigma=7.0 if i else 0.2,
        )
    res = score(
        save(tmp_path / "pair.json", dict(source="offset intervention", records=rows[:2])),
        demo / "model.json",
    )
    cause, origin = [
        res["tasks"][task]["methods"]["natural"]["predictions"] for task in ("cause", "location")
    ]
    assert cause[0]["p"] == cause[1]["p"] and cause[1]["decision"] == "planet-like"
    assert [x["decision"] for x in origin] == ["target", "neighbour"]


def test_ties_floor_and_precision_curve() -> None:
    points = [(0.8, 1), (0.9, 4), (0.8, 5), (0.7, 2)]
    assert queue(points, 2, 0.6) == ([4], [1, 5])
    assert queue(points, 4, 0.8) == ([4, 1, 5], [])
    pr = curve([(0.9, True, 1), (0.8, False, 1), (0.8, True, 1), (0.1, False, 1)])
    assert pr["points"] == [[0.9, 1, 0.5], [0.8, 2 / 3, 1], [0.1, 0.5, 1]]
    assert pr["average_precision"] == pytest.approx(5 / 6)
    assert curve([(0.9, False, 1)])["average_precision"] is None


def test_empirical_brier_and_bin_boundaries() -> None:
    rows = [
        dict(group="a", truth=k, p=p, raw=p, calibrated=p)
        for p, k in [([0.8, 0.2], "yes"), ([1.0, 0.0], "no"), ([0.8, 0.2], "no")]
    ]
    a = calibration(rows, ["yes", "no"])
    assert a["groups"] == 1 and a["n"] == 3
    assert a["brier"]["p"] == pytest.approx((0.08 + 2 + 1.28) / 3)
    assert a["bins"][0][8]["observed"] == 0.5
    assert a["bins"][0][9]["predicted"] == 1.0
    assert a["bins"][1][3]["observed"] is None


def test_temperature_log_loss_and_flat_logits() -> None:
    z = np.array([[3.0, 0.0]] * 4)
    t = temperature(z, np.array([0.0, 0.0, 1.0, 0.0]))
    assert probabilities(z / t)[0, 0] == pytest.approx(0.75)
    assert temperature(np.zeros((4, 2)), np.zeros(4)) == 1.0


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("depth_ppm", True),
        ("snr", float("inf")),
        ("events", 1.5),
        ("disposition", 2),
        ("ingress", 1.1),
    ],
)
def test_schema_excludes_metadata_and_invalid_numbers(plan: Document, key: str, bad: float) -> None:
    x = plan["train"][0]["features"]
    x[key] = bad
    with pytest.raises(CaseError):
        measurements(x)


def test_broken_group_or_prior(plan: Document, tmp_path: Path) -> None:
    plan["priors"]["cause"]["planet-like"] = 0.9
    with pytest.raises(CaseError, match="sum"):
        fit(save(tmp_path / "invalid.json", plan))
    plan["train"][0]["links"] = [plan["train"][1]["target"]]
    with pytest.raises(CaseError, match="group"):
        records(plan["train"])


def test_contacts_round_trip_and_no_measurement(tmp_path: Path) -> None:
    data: Document = dict(
        version="contacts/1",
        target="TIC 0008",
        trial=dict(period_days=1.2),
        aggregate=dict(depth={"input": {"ppm": 1110}}, snr=15),
        events=[
            dict(
                usable=True,
                contacts=dict(total={"hours": 1}, ingress={"hours": 0.2}),
                noise=dict(factor=1.3),
                symmetry=dict(delta_chi2=4),
                snr=10,
            )
        ],
    )
    path = save(tmp_path / "contact.json", data)
    item = contacts(path)
    assert item["target"] == "TIC:8"
    assert measurements(item["features"])["asymmetry"] == 2
    data["events"][0]["usable"] = False
    with pytest.raises(CaseError):
        contacts(save(path, data))


def test_model_integrity_and_report(
    demo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = demo / "model.json"
    model = json.loads(path.read_bytes())
    model["model"]["threshold"] = 0.99
    with pytest.raises(CaseError, match="checksum"):
        score(demo / "test.json", save(tmp_path / "fake.json", model))
    data = json.loads((demo / "new.json").read_bytes())
    data["source"] = "</script><img src=x>"
    out = tmp_path / "report.html"
    args = [
        "classify",
        "score",
        str(path),
        str(save(tmp_path / "new.json", data)),
        "--html",
        str(out),
        "--json",
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["version"] == "classification/1"
    body = out.read_text(encoding="utf-8")
    assert "</script><img" not in body and "@JS@" not in body and "@CSS@" not in body
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed"
    assert main(["classify", "fit", str(demo / "development.json"), "--save", str(path)]) == 2


def test_class_mix_at_fixed_scores(audit: Document) -> None:
    method = audit["tasks"]["cause"]["methods"]["natural"]
    c = method["by_class"][0]
    selected = [method["predictions"][i] for i in c["review"]["selected"]]
    counts = [sum(s["truth"] == k for s in selected) for k in TASKS["cause"]]
    assert counts[0] and sum(counts[1:])
    precision = (counts[0] / 20) / (counts[0] / 20 + counts[1] / 100 + counts[2] / 280)
    assert c["projection"]["equal_mix_precision"] == pytest.approx(precision)
    assert c["projection"]["fixed_selection_precision"] == pytest.approx(c["review"]["precision"])
    assert c["projection"]["precision"] == pytest.approx(c["review"]["precision"])
    assert c["projection"]["load"] == len(selected)
    assert [s["floor"] for s in c["policies"]] == [0, 0.6, 0.9]


def test_calibration_prior_shift_is_a_likelihood_ratio(audit: Document) -> None:
    m = audit["tasks"]["cause"]
    ratio = np.array(m["deployment"]) / np.array(m["calibration_prior"])
    for r in m["methods"]["balanced"]["predictions"]:
        if "p" in r:
            adjusted = ratio * np.array(r["calibrated"])
            assert adjusted / sum(adjusted) == pytest.approx(r["p"])


def test_missing_role_withholds_only_that_task(plan: Document, tmp_path: Path, demo: Path) -> None:
    for r in plan["calibrate"]:
        r["labels"].pop("location", None)
    model = fit(save(tmp_path / "sparse.json", plan))
    result = score(demo / "new.json", save(tmp_path / "sparse-model.json", model))
    assert result["tasks"]["location"]["methods"]["unavailable"]["unavailable"] == 8
    assert result["tasks"]["cause"]["methods"]["weighted"]["scored"] == 8
