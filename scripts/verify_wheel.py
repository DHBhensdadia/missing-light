"""Build from an sdist, then exercise a clean installation outside the checkout."""

import json
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def verify(directory: Path) -> None:
    target = directory / "runtime"
    scripts = target / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = str(scripts / f"python{suffix}")
    command = str(scripts / f"missing-light{suffix}")
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    env.update(UV_PROJECT_ENVIRONMENT=str(target), UV_PYTHON=sys.executable)

    def uv(*args: str) -> None:
        subprocess.run(["uv", *args], cwd=ROOT, env=env, check=True)

    def doctor(*args: str, expected: int) -> dict[str, object]:
        process = subprocess.run(
            [*args, "doctor", "--json"], env=env, cwd=directory, capture_output=True, text=True
        )
        if process.returncode != expected:
            raise RuntimeError(f"Expected exit {expected}, received {process.returncode}")
        report: dict[str, object] = json.loads(process.stdout)
        if report["version"] != version("missing-light") or report["schema_version"] != 1:
            raise RuntimeError("Unexpected distribution or diagnostic format")
        if report["passed"] is not (expected == 0):
            raise RuntimeError("Exit code and diagnostic report disagree")
        return report

    artifacts = directory / "dist"
    uv("build", "--no-sources", "--out-dir", str(artifacts))
    (wheel,) = artifacts.glob("*.whl")
    uv("venv", str(target))
    install = ("pip", "install", "--python", python, "--no-deps", "--no-index", str(wheel))
    uv(*install)
    broken = doctor(command, expected=1)
    checks = broken["checks"]
    if not isinstance(checks, list) or [c["passed"] for c in checks] != [False, False, True]:
        raise RuntimeError("Expected only SQLite to work without scientific dependencies")

    # Sync may prune the untracked wheel. Install that exact file again without resolving.
    uv("sync", "--locked", "--no-dev", "--no-install-project")
    uv(*install)
    uv("pip", "check", "--python", python)
    report = doctor(command, expected=0)
    if doctor(python, "-I", "-m", "missing_light", expected=0) != report:
        raise RuntimeError("Console and module diagnostics disagree after restart")
    print(f"Verified {wheel.name} with locked runtime dependencies.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="wheel check ") as scratch:
        verify(Path(scratch))
