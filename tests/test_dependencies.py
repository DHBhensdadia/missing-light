"""Keep install sources and locked artifact digests reviewable offline."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_locked_sources_and_distribution_hashes() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    for package in lock["package"]:
        if package["name"] == "missing-light":
            assert package["source"] == {"editable": "."}
            continue
        assert package["source"] == {"registry": "https://pypi.org/simple"}
        artifacts = list(package.get("wheels", []))
        if "sdist" in package:
            artifacts.append(package["sdist"])
        assert artifacts, package["name"]
        for artifact in artifacts:
            assert artifact["url"].startswith("https://files.pythonhosted.org/packages/")
            assert re.fullmatch(r"sha256:[0-9a-f]{64}", artifact["hash"])
            assert artifact["size"] > 0
