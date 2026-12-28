"""Scientific boundaries and custody of validation records in a local workspace."""

from pathlib import Path

import pytest

from missing_light import demo_validation, trial_design, trial_methods
from missing_light.desk_archive import binary, pack
from missing_light.desk_cli import VERSION, dispatch
from missing_light.evidence import CaseError, Document, decode, encode


def case(root: Path, operation: str, **data: object) -> Document:
    return dispatch(
        root, dict(format=VERSION, action="diagnostic", input=dict(operation=operation, **data))
    )


def packed(value: Document) -> str:
    return pack(encode(value).encode())


def attachments(paths: list[Path]) -> list[Document]:
    return [dict(name=p.name, file=pack(p.read_bytes())) for p in paths]


def test_replay_rank_is_not_zero_or_a_threshold_count(tmp_path: Path) -> None:
    first = case(tmp_path, "alarm", example=True, trials=3)
    result = first["result"]
    assert result["source_count"] == 5
    gaussian, short, long = result["nulls"]
    assert gaussian["crossings"] == 0 and short["crossings"] == long["crossings"] == 3
    for sample in result["nulls"]:
        assert sample["tail"]["exceedances"] == 0
        assert sample["tail"]["rank"] == sample["tail"]["resolution"] == 0.25
    second = case(tmp_path, "alarm", example=True, trials=3, range=[3, 3.25])
    assert second["result"]["experiment"] != result["experiment"]
    assert case(tmp_path, "load", id=first["id"])["result"] == result
    with pytest.raises(CaseError):
        case(tmp_path, "alarm", example=True, files=[dict(name="truth.json", file=packed({}))])


def test_collision_and_blind_claims_never_become_exported_labels(tmp_path: Path) -> None:
    failed = case(tmp_path, "cohort", example=True, collision=True)["result"]
    assert failed["assignments"] is None
    assert failed["blocked"]["partner"] == "series-0"
    fixed = case(tmp_path, "cohort", example=True)["result"]
    assert fixed["assignments"]["series-0"] == fixed["assignments"]["reduction"]
    assert fixed["policies"]

    folder = tmp_path / "reference"
    demo_validation.cohort(folder)
    snapshot = decode((folder / "study.json").read_bytes())
    for signal in snapshot["signals"]:
        if signal["target"] == "star-3":
            signal["claims"][0]["source"] = "blind-canary"
    assert "blind-canary" in encode(snapshot)
    files = attachments(sorted(folder.glob("series-*.json")))
    with pytest.raises(CaseError, match="complete set"):
        case(tmp_path, "cohort", file=packed(snapshot), files=files[:-1])
    audited = case(tmp_path, "cohort", file=packed(snapshot), files=files)
    assert audited["result"]["verified"]["verified"] == 4
    assert audited["result"]["assignments"]["series-3"] == "blind"
    assert "blind-canary" not in encode(audited)
    download = decode(binary(case(tmp_path, "export", id=audited["id"])["file"]))
    assert download["inputs"] == {} and "blind-canary" not in encode(download)


def test_only_complete_paired_returns_can_be_opened(tmp_path: Path) -> None:
    source, study = tmp_path / "input", tmp_path / "case"
    demo_validation.trial(source)
    trial_design.build(source / "trial.json", study)
    curves = study / "curves"
    manifest = curves / "manifest.json"
    files = attachments([p for p in curves.glob("*.json") if p != manifest])
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    trial_methods.run_method(curves, "box", a)
    trial_methods.run_method(curves, "cap-bright", b)
    truth = decode((study / "truth.json").read_bytes())
    arms = truth["targets"][0]["arms"]
    params = dict(
        manifest=pack(manifest.read_bytes()),
        files=files,
        a=pack(a.read_bytes()),
        b=pack(b.read_bytes()),
    )
    with pytest.raises(CaseError, match="anonymous"):
        case(tmp_path, "seal", **dict(params, files=files + attachments([study / "truth.json"])))
    missing = decode(a.read_bytes())
    del missing["predictions"][arms["injected"]]
    gap = case(tmp_path, "seal", **dict(params, a=packed(missing)))
    assert gap["result"]["gaps"] == [dict(arm="a", missing=[arms["injected"]])]
    with pytest.raises(CaseError, match="complete"):
        case(tmp_path, "compare", parent=gap["id"], file=packed(truth))

    # A signal already present in either unmodified control excludes both methods.
    second = decode(b.read_bytes())
    predictions = second["predictions"]
    predictions[arms["original"]] = predictions[arms["injected"]]
    frozen = case(tmp_path, "seal", **dict(params, b=packed(second)))
    exported = decode(binary(case(tmp_path, "export", id=frozen["id"])["file"]))
    assert set(exported["inputs"]) == {"manifest", "files", "a", "b"}
    assert "targets" not in exported["result"]
    for row in exported["inputs"]["files"]:
        assert set(decode(binary(row["file"]))) == {"time", "flux"}
    with pytest.raises(CaseError, match="private key"):
        case(tmp_path, "compare", parent=frozen["id"], file=packed(dict(truth, targets=[])))
    result = case(tmp_path, "compare", parent=frozen["id"], file=packed(truth))["result"]
    assert result["opened"] == 0 and result["pre_existing"] == 1
    assert (
        result["items"][0]["a"]["outcome"] == result["items"][0]["b"]["outcome"] == "pre_existing"
    )
    assert len(result["traces"]) == len(truth["targets"])
    assert case(tmp_path, "seal", **params)["result"]["prior_scores"] == 1


def test_intervals_account_for_missing_estimates(tmp_path: Path) -> None:
    source = tmp_path / "noise"
    demo_validation.noise(source)
    predictions = pack((source / "predictions.json").read_bytes())
    answers = decode((source / "answers.json").read_bytes())
    with pytest.raises(CaseError):
        case(tmp_path, "lock", file=predictions, answers=packed(answers))
    saved = case(tmp_path, "lock", file=predictions)
    with pytest.raises(CaseError, match="frozen"):
        case(tmp_path, "grade", parent=saved["id"], file=packed(dict(answers, study="other")))
    for prior in range(2):
        result = case(tmp_path, "grade", parent=saved["id"], file=packed(answers))["result"]
        assert result["prior_scores"] == prior
        overall = result["overall"]
        assert overall["counts"]["exact"] == 2 and overall["counts"]["harmonic"] == 1
        k = overall["parameters"]["k"]
        assert (k["covered"], k["measured"], k["truth"]) == (1, 2, 4)


def test_absent_coordinates_do_not_inherit_neighbouring_rates(tmp_path: Path) -> None:
    result = case(tmp_path, "sensitivity", example=True)["result"]
    cells = {(c["period"], c["radius"]): c["total"] for c in result["slices"][0]["cells"]}
    zero = cells[0.3, 0.015]
    assert zero["rate"] == 0 and zero["total"] == 12 and zero["interval"][1] > 0.24
    assert (0.9, 0.28) not in cells
    assert cells[0.9, 0.35]["total"] == 3 and cells[0.9, 0.35]["rate"] is None
    flow = result["flow"]
    assert sum(row["lost"] for row in flow) + flow[-1]["passed"] == result["draws"] == 411


def test_survey_cannot_extrapolate_past_missing_or_zero_support(tmp_path: Path) -> None:
    result = case(tmp_path, "survey", example=True, stress=True)["result"]
    cells = result["population"]["cells"]
    assert cells[0]["rate"] is not None
    for index in (2, 3):
        assert cells[index]["rate"] is None and cells[index]["reason"]
