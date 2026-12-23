import base64
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.inspection import render
from missing_light.investigation import Case
from missing_light.linked import Clock, snapshot
from missing_light.measurement import Window

EXAMPLE = Path(__file__).parents[1] / "examples/window.json"
CLOCK = Clock("1", "2", "1.2", 3)


def make(tmp_path: Path, samples: list[Document] | None = None) -> Case:
    case = Case(tmp_path / "private.sqlite")
    case.create("Does this repeat?", "observer")
    spec = json.loads(EXAMPLE.read_bytes())
    if samples is not None:
        spec["samples"] = samples
    case.revise("First input", "observer", raw=encode(spec).encode())
    return case


def sample(i: int, time: str | None, flux: float = 1000) -> Document:
    return dict(cadence=i, row=i, time=time, flux=flux, quality=0)


def test_reopen_replays_mask_and_preserves_run_context(tmp_path: Path) -> None:
    case = make(tmp_path)
    case.plan(2, Window("1", "1.2", 17, minimum=3), "observer")
    case.execute(3, "observer")
    case.review(3, "label", "tentative", "test", "observer")
    case.review(3, "label", "ambiguous", "sparse", "observer", supersedes=5)
    revision = case.revise(
        "Sensitivity",
        "observer",
        base=2,
        exclude={105: "suspect", 107: "also bad"},
        hypotheses=[dict(name="binary?", host=None, period_days="2", events=[105])],
    )
    before = case.check()
    view = snapshot(case.path, 2, CLOCK)
    event = view["events"][0]
    assert event["loss"] == pytest.approx(2500)
    assert event["counts"] == {"pre": 3, "center": 3, "post": 3}
    assert view["reviews"][0]["reviews"]["label"]["value"] == "ambiguous"
    assert event["rejected"] == 2
    assert view["rows"][4]["time"] == "1.000000000000000001"
    assert view["rows"][4]["model"] == 997.5
    assert view["rows"][4]["residual"] == 0
    assert view["rows"][3]["residual"] == pytest.approx(500)
    assert view["rows"][6]["excluded"] == ["Flag 8"]
    assert view["rows"][7]["excluded"] == ["Missing flux"]
    assert all("residual" not in view["rows"][i] for i in (6, 7))
    changed = snapshot(case.path, revision.id, CLOCK)
    assert changed["signals"][0]["events"] == ["105"]
    assert changed["reviews"] == []
    assert changed["events"][0]["status"] == "insufficient_samples"
    assert changed["events"][0]["rejected"] == 3
    assert changed["rows"][6]["excluded"] == ["Flag 8", "Manual mask · also bad"]
    assert not any(changed["folded"])
    assert changed["key"] != view["key"]
    assert snapshot(case.path, 2, CLOCK) == view
    assert case.check() == before


def test_gaps_and_equal_event_weight(tmp_path: Path) -> None:
    samples = [
        sample(1, "-0.1"),
        sample(2, "0", 990),
        sample(3, "0.1"),
        sample(4, "3.9"),
        sample(5, "4", 970),
        sample(6, "4.0001", 970),
        sample(7, "4.1"),
        sample(8, None),
    ]
    view = snapshot(make(tmp_path, samples).path, 2, Clock("2", "2", "1.2", 1))
    assert view["untimed"] == 1
    assert [e["cycle"] for e in view["events"]] == ["-1", "0", "1"]
    assert view["events"][1]["indices"] == []
    assert "loss" not in view["events"][1]
    assert view["folded"][32]["count"] == 2
    assert view["folded"][32]["value"] == pytest.approx(-20000)
    assert view["folded"][31] is None
    assert view["rows"][0]["bin"] == 0
    assert view["rows"][-1]["bin"] == 63


def test_cycle_ties_endpoints_and_contacts(tmp_path: Path) -> None:
    times = ["-1.5", "-0.500000000000000001", "-0.5", "-0.1", "-0.025", "0", "0.025", "0.1", "0.5"]
    samples = [sample(2**63 - 1 - i, t, 999 if t == "0" else 1000) for i, t in enumerate(times)]
    case = make(tmp_path, samples)
    rows = snapshot(case.path, 2, Clock("0", "1", "1.2", 1))["rows"]
    assert [r["cycle"] for r in rows[:3]] == ["-1", "-1", "0"]
    assert rows[0]["phase"] == -0.5 and rows[-1]["phase"] == -0.5
    assert rows[0]["cadence"] == str(2**63 - 1)
    assert rows[4]["model"] == rows[6]["model"] == 999
    assert rows[4]["band"] is None


@pytest.mark.parametrize("period", ["-1", "0", "0.2", "1e3", "NaN"])
def test_reject_invalid_or_overlapping_clock(period: str) -> None:
    with pytest.raises(CaseError):
        Clock("0", period, "1.2")


def test_bounds_and_unsupported_input(tmp_path: Path) -> None:
    case = make(tmp_path, [sample(0, "-0.1", -1), sample(1, "0"), sample(2, "0.1", -1)])
    assert (
        snapshot(case.path, 2, Clock("0", "1", "1.2", 1))["events"][0]["status"]
        == "nonpositive_baseline"
    )
    assert snapshot(case.path, 2, Clock("0.5", "1", "1.2"))["events"] == []
    with pytest.raises(CaseError, match="More than"):
        snapshot(case.path, 2, Clock("0", "0.0001", "0.00001"))
    with pytest.raises(CaseError, match="revision"):
        snapshot(case.path, 1, CLOCK)
    with closing(sqlite3.connect(case.path, autocommit=True)) as db:
        db.execute("UPDATE inputs SET content = x'00'")
    with pytest.raises(CaseError, match="damaged"):
        snapshot(case.path, 2, CLOCK)


def test_untimed(tmp_path: Path) -> None:
    with pytest.raises(CaseError, match="No timed"):
        snapshot(make(tmp_path, [sample(0, None)]).path, 2, CLOCK)


def test_synthetic_exposure_integrals(tmp_path: Path) -> None:
    a, b = snapshot(make(tmp_path).path, 2, CLOCK)["profiles"]
    assert a["depth"] - b["depth"] == pytest.approx(288.1)
    assert a["contacts"] == [-1.3165, -0.8725, 0.8725, 1.3165]
    assert b["contacts"] == [-1.876, -0.443, 0.443, 1.876]
    for p in a, b:
        assert p["flat"] + 2 * p["slope"] == pytest.approx(p["total"], abs=0.001)
        means = [v for _, v in p["means"]]
        assert means == pytest.approx(means[::-1], abs=1e-9)
        assert means[5] == pytest.approx(-p["depth"])
        assert min(means) >= -p["depth"] and max(means) <= 0
        # Exposure integration preserves the analytic area across the entire profile.
        assert -sum(means) * 0.5 == pytest.approx((p["flat"] + p["slope"]) * p["depth"])


def test_cli_safe_snapshot_and_no_overwrite(tmp_path: Path) -> None:
    case = make(tmp_path)
    case.revise("</script><script>alert(1)</script>", "observer", base=2)
    path = tmp_path / "linked.html"
    args = [
        "investigate",
        str(case.path),
        "--revision",
        "3",
        "--epoch",
        "1",
        "--period-days",
        "2",
        "--duration-hours",
        "1.2",
        "--minimum",
        "3",
        "--simulated",
        "--output",
        str(path),
    ]
    assert main(args) == 0
    html = path.read_text(encoding="utf-8")
    view = snapshot(case.path, 3, CLOCK, simulated=True)
    assert html == render(view, linked=True)
    assert html.count("<script>") == 1 and "@DATA@" not in html
    script = html.split("<script>")[1].split("</script>")[0]
    assert base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() in html
    block = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    assert block is not None and json.loads(block[1]) == view
    assert Decimal(view["rows"][4]["time"]) > 1
    assert main(args) == 2 and path.read_text(encoding="utf-8") == html
    assert main([*args[:-1], str(tmp_path / "wrong.txt")]) == 2


def test_walkthrough(tmp_path: Path) -> None:
    case = make(tmp_path, json.loads((EXAMPLE.parent / "repeating.json").read_bytes())["samples"])
    data = snapshot(case.path, 2, CLOCK, simulated=True)
    first, gap, last = data["events"]
    assert first["loss"] == pytest.approx(2500)
    assert gap["indices"] == []
    assert last["loss"] == pytest.approx(4500)
