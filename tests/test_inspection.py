import base64
import hashlib
import json
import re
from pathlib import Path

import pytest

from missing_light.cli import main
from missing_light.evidence import Document, Observation, encode
from missing_light.inspection import evidence, render
from missing_light.measurement import Window, compute

EXAMPLE = Path(__file__).parents[1] / "examples/window.json"
WINDOW = Window("1", "1.2", 0, minimum=3)


def observation(**values: object) -> Observation:
    return Observation.parse(encode({**json.loads(EXAMPLE.read_bytes()), **values}).encode())


def test_members_and_time_precision() -> None:
    obs = observation()
    expected = compute(obs, {}, WINDOW)
    view = evidence(obs, WINDOW, simulated=True)
    assert view["fingerprint"] == obs.fingerprint
    assert view["simulated"]
    assert view["initial"] == 4
    assert view["rows"][4]["time"] == "1.000000000000000001"
    for band, cadences in expected.pop("members").items():
        assert [int(r["cadence"]) for r in view["rows"] if r["band"] == band] == cadences
    assert expected == view["result"]
    assert view["medians"] == dict(pre=1000, center=997.5, post=1000)
    assert view["rows"][6]["excluded"] == ["Flag 8"]
    assert view["rows"][7]["excluded"] == ["Missing flux"]
    assert "y" not in view["rows"][6]
    assert float(view["ticks"][0]) == 996


def sample(i: int, t: str | None, f: float | None, q: int = 0) -> Document:
    return dict(row=i, cadence=2**63 - 1 - i, time=t, flux=f, quality=q)


def test_sort_ties_edges_exclusions_and_untimed() -> None:
    obs = observation(
        samples=[
            sample(5, "1.1", 1),
            sample(4, "1", 1),
            sample(2, "0.90", 1),
            sample(0, "1.000000000000000000", None, 2**61 + 1),
            sample(3, "1.100000000000000001", 1),
            sample(1, None, 12),
        ]
    )
    view = evidence(obs, WINDOW)
    assert [s["row"] for s in view["rows"]] == ["2", "0", "4", "5"]
    assert view["initial"] == 2 and view["untimed"] == 1
    point = view["rows"][1]
    assert point["quality"] == str(2**61 + 1) and point["cadence"] == str(2**63 - 1)
    assert len(point["excluded"]) == 2 and point["band"] is None
    assert len(view["ticks"]) == 1 and view["rows"][0]["y"] == 0.5
    assert "loss_ppm" not in view["result"]


@pytest.mark.parametrize("stamp", [None, "0", "1"])
def test_no_usable_samples(stamp: str | None) -> None:
    view = evidence(observation(samples=[sample(3, stamp, None)]), WINDOW)
    assert not view["ticks"]
    assert view["initial"] == (0 if stamp == "1" else None)
    assert view["result"]["status"] == "insufficient_samples"


def test_tiny_ranges_and_nonmember() -> None:
    obs = observation(samples=[sample(4, "1", 1.0), sample(2, "1.04", 1.0000000000000002)])
    view = evidence(obs, WINDOW)
    assert len(set(view["ticks"])) == 5
    assert [s["y"] for s in view["rows"]] == [0, 1]
    assert view["rows"][1]["band"] is None and view["rows"][1]["excluded"] == []


def test_markup_is_inert_and_script_allowed() -> None:
    name = "</script><img src=x onerror=alert(1)> @DATA@ & 星"
    view = evidence(observation(target=name), WINDOW)
    page = render(view)
    assert name not in page and page.count("</script>") == 2
    raw = page.split('id="data">')[1].split("</script>")[0]
    assert json.loads(raw)["meta"]["target"] == name
    script = page.split("<script>")[1].split("</script>")[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in page
    assert not re.search(r"<(?:script|link|img) [^>]*(?:src|href)=", page)


def test_export_once(tmp_path: Path) -> None:
    out = tmp_path / "new report.html"
    args = [
        "inspect",
        str(EXAMPLE),
        "--center",
        "1",
        "--duration-hours",
        "1.2",
        "--simulated",
        "--output",
    ]
    assert main([*args, str(out)]) == 0
    original = out.read_bytes()
    assert main([*args, str(out)]) == 2
    assert out.read_bytes() == original
    assert main([*args, str(tmp_path / "bad.txt")]) == 2
    assert main([*args, str(tmp_path / "invalid.html"), "--minimum", "0"]) == 2
    assert not (tmp_path / "invalid.html").exists()
