"""Check the public task graph, local command handoffs and exact report boundaries."""

import base64
import hashlib
import json
import re
from importlib.resources import files
from pathlib import Path

import pytest

from missing_light.atlas_cli import workspace
from missing_light.cli import command_parser, main
from missing_light.evidence import Document, encode
from missing_light.inspection import render_view


def signature(script: str) -> str:
    value = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return f"'sha256-{value}'"


@pytest.fixture(scope="module")
def page() -> str:
    return workspace(command_parser())


@pytest.fixture(scope="module")
def book(page: str) -> Document:
    data = page.split('id="catalog" type="application/json">')[1].split("</script>")[0]
    assert "<" not in data
    result: Document = json.loads(data)
    return result


def test_complete_action_graph(book: Document) -> None:
    sizes = [13, 13, 14, 14, 13, 13, 14, 12, 15, 13, 13, 14, 8, 10]
    expected = {
        f"{letter}{number:02}"
        for letter, count in zip("ABCDEFGHIJKLMN", sizes, strict=True)
        for number in range(1, count + 1)
    }
    assert set(book["topics"]) == set("ABCDEFGHIJKLMN")
    tools = book["tools"]
    assert set(tools) == expected
    assert len({t["name"] for t in tools.values()}) == len(expected)
    assert set(book["inputs"]) == {t["command"] for t in tools.values()}
    for key, tool in tools.items():
        assert tool["level"] in {"Standard", "Conditional", "Experimental"}
        assert tool["keywords"] and tool["action"] and book["inputs"][tool["command"]]
        neighbours = set(tool["related"])
        assert len(neighbours) == 2 and neighbours <= expected and key not in neighbours
        if "view" in tool:
            header = book["shells"][tool["view"]]["head"]
            assert header.count(f'id="{tool["anchor"]}"') == 1
        else:
            assert "anchor" not in tool
    assert "I09" in tools["M01"]["related"]
    assert "A08" in tools["I09"]["related"]


def test_installed_command_paths(book: Document, capsys: pytest.CaptureFixture[str]) -> None:
    parser = command_parser()
    assert set(book["inputs"]) <= book["commands"].keys()
    for reference in book["commands"].values():
        program, *tokens = reference["command"].split()
        assert program == "missing-light" and tokens[-1] == "--help"
        with pytest.raises(SystemExit) as stop:
            parser.parse_args(tokens)
        assert stop.value.code == 0
        assert capsys.readouterr().out.strip() == reference["help"]


def test_only_packaged_scripts_and_inert_payloads(page: str, book: Document) -> None:
    assert page.count("</script>") == 2
    script = page.split("<script>", 1)[1].split("</script>")[0]
    policy = page.split("default-src 'none'; script-src ")[1].split(";")[0]
    allowed = {signature(script), signature(book["bridge"])}
    assert book["bridgeHash"] == signature(book["bridge"])
    assert "allow-same-origin" not in script
    assert "allow-scripts" in script
    assert "</script" not in book["bridge"]
    views = {
        item.name[:-5]
        for item in files("missing_light").joinpath("view").iterdir()
        if item.name.endswith(".html")
    }
    assert set(book["shells"]) == views
    record = {"target": "</script><img src=x> & @DATA@ <script>", "label": "β"}
    for view, shell in book["shells"].items():
        data = encode(record).replace("<", r"\u003c")
        assert render_view(record, view) == shell["head"] + data + shell["tail"]
        assert shell["head"].count("<body>") == 1
        assert shell["head"].count("script-src ") == 1
        assert re.search(r'(<script [^>]*id="data"[^>]*>)\s*$', shell["head"])
        assert shell["tail"].lstrip().startswith("</script>")
        code = shell["tail"].split("<script>")[1].split("</script>")[0]
        assert signature(code) in shell["head"]
        allowed.add(signature(code))
    assert allowed == set(policy.split())
    assert book["example"]["simulated"] is True
    assert book["example"]["result"]["loss_ppm"] == pytest.approx(2500)


def test_create_offline_page_exclusively(tmp_path: Path) -> None:
    output = tmp_path / "tool atlas.html"
    assert main(["atlas", str(output.with_suffix(".md"))]) == 1
    assert not list(tmp_path.iterdir())
    assert main(["atlas", str(output)]) == 0
    data = output.read_bytes()
    assert data.startswith(b"<!doctype html>")
    assert b"@PAYLOAD@" not in data and b"@ALLOW@" not in data
    output.write_bytes(b"private work")
    assert main(["atlas", str(output)]) == 1
    assert output.read_bytes() == b"private work"
    assert main(["atlas", str(tmp_path / "missing" / "tools.html")]) == 1


def test_collections_and_exposure_route(book: Document) -> None:
    guide = book["guide"]
    pages = guide["pages"]
    keys = [key for family in guide["families"] for key in family["pages"]]
    assert len(guide["families"]) == 8
    assert len(keys) == len(set(keys)) == 42
    assert set(keys) == set(pages)
    shared = {key for key, page in pages.items() if not page["methods"]}
    assert shared == {"study", "library", "preferences", "atlas", "transfer"}
    methods = [method for page in pages.values() for method in page["methods"]]
    assert sorted(methods) == sorted(book["tools"])
    assert pages["curve"]["methods"] == ["J01", "J02", "J12"]
    assert all(p["title"] and p["question"] for p in pages.values())


def test_series_a_plot_contract(book: Document) -> None:
    demo = book["example"]
    rows = {r["cadence"]: r for r in demo["rows"]}
    assert len(rows) == len(demo["rows"]) == 11
    assert demo["rows"][demo["initial"]] == rows["105"]
    assert rows["105"]["time"] == "1.000000000000000001"
    assert demo["meta"]["time_scale"] == "TDB"
    assert demo["meta"]["reference_jd"] == "2457000"
    assert demo["meta"]["flux_unit"] == "electron / s"
    assert rows["107"]["quality"] == "8" and rows["107"]["flux"] == "10.0"
    assert rows["108"]["flux"] is None
    assert demo["medians"] == {"pre": 1000, "center": 997.5, "post": 1000}
    assert demo["result"]["counts"] == {"pre": 3, "center": 3, "post": 3}
    for key, row in rows.items():
        assert row["x"] == pytest.approx((float(row["time"]) - 0.9) / 0.2)
        if key in {"107", "108"}:
            assert "y" not in row and row["excluded"]
        else:
            assert row["y"] == pytest.approx((float(row["flux"]) - 996) / 5)
            assert not row["excluded"]
