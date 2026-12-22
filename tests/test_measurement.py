import json
from dataclasses import replace
from decimal import localcontext
from pathlib import Path

import pytest

from missing_light.evidence import MAX_BYTES, CaseError, Observation, decode
from missing_light.measurement import Window, compare, compute

RAW = (Path(__file__).parents[1] / "examples/window.json").read_bytes()
WINDOW = Window("1", "1.2", 17, minimum=3)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"repeat":0,"repeat":1}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b"\xff",
        b"[" * 1500,
    ],
)
def test_reject_ambiguous_json(raw: bytes) -> None:
    with pytest.raises(CaseError):
        decode(raw)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("row", 1),
        ("row", False),
        ("cadence", 102),
        ("cadence", 1.5),
        ("flux", "NaN"),
        ("flux", True),
        ("flux", 10**400),
        ("time", 0.9),
        ("time", "9e-1"),
        ("time", "1." + "0" * 19),
        ("quality", -1),
        ("surprise", "unknown"),
    ],
)
def test_reject_invalid_sample(field: str, value: object) -> None:
    document = json.loads(RAW)
    document["samples"][0][field] = value
    with pytest.raises(CaseError):
        Observation.parse(json.dumps(document).encode())


def test_reject_invalid_metadata_and_limits() -> None:
    for raw in (
        RAW.replace(b"TDB", b"UTC"),
        RAW.replace(b"null", b'"short"', 1),
        b'{"samples":[]}',
        b"x" * (MAX_BYTES + 1),
    ):
        with pytest.raises(CaseError):
            Observation.parse(raw)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration_hours", "0"),
        ("duration_hours", "-1"),
        ("minimum", 0),
        ("seed", True),
        ("seed", -1),
        ("draws", 513),
        ("draws", 1),
        ("atol_ppm", float("nan")),
        ("rtol", -1.0),
    ],
)
def test_reject_unbounded_settings(field: str, value: object) -> None:
    with pytest.raises(CaseError):
        Window(**{**WINDOW.manifest()["parameters"], field: value})


def test_decimal_boundaries_and_missing_values() -> None:
    document = json.loads(RAW)
    document["samples"][6].update(time=None)
    document["samples"][7].update(time="1.015000000000000001", flux=1)
    with localcontext() as ctx:
        ctx.prec = 5
        out = compute(Observation.parse(json.dumps(document).encode()), {}, WINDOW)
    assert out["members"] == {
        "pre": [101, 102, 103],
        "center": [104, 105, 106],
        "post": [109, 110, 111],
    }
    assert out["product_exclusions"] == {
        "quality": 1,
        "manual": 0,
        "missing_flux": 0,
        "missing_time": 1,
    }
    assert out["status"] == "measured"


def test_seed_changes_spread_independently_of_point_estimate() -> None:
    obs = Observation.parse(RAW)
    original = compute(obs, {}, WINDOW)
    other = compute(obs, {}, replace(WINDOW, seed=18))
    assert original["loss_ppm"] == other["loss_ppm"]
    assert original["resampling_sd_ppm"] != other["resampling_sd_ppm"]
    assert original == compute(obs, {}, WINDOW)


@pytest.mark.parametrize(
    ("baseline", "center", "expected"),
    [(100, 100, 0), (100, 101, -10000), (-100, 100, None), (0, 100, None)],
)
def test_zero_brightening_and_invalid_baselines(
    baseline: int, center: int, expected: int | None
) -> None:
    document = json.loads(RAW)
    for row in document["samples"]:
        row["flux"] = center if 104 <= row["cadence"] <= 108 else baseline
    out = compute(Observation.parse(json.dumps(document).encode()), {}, WINDOW)
    if expected is None:
        assert out["status"] == "nonpositive_baseline" and "loss_ppm" not in out
    else:
        assert out["loss_ppm"] == pytest.approx(expected, abs=1e-6)
        assert out["resampling_sd_ppm"] == 0


def test_comparison_uses_original_as_reference_and_exact_support() -> None:
    window = replace(WINDOW, atol_ppm=1, rtol=0.5)
    original = {"loss_ppm": 2, "status": "measured", "members": [1, 2]}
    assert compare(original, {**original, "loss_ppm": 4}, window)["passed"]
    assert not compare(original, {**original, "loss_ppm": 5}, window)["passed"]
    for changed in ({"status": "insufficient_samples"}, {"members": [2, 1]}, {"new": 0}):
        assert not compare(original, {**original, **changed}, window)["passed"]
    assert not compare({"loss_ppm": 0.0}, {"loss_ppm": 1.1}, window)["passed"]
