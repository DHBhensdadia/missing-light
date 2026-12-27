"""Build from an sdist, then exercise a clean installation outside the checkout."""

import argparse
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def verify(directory: Path, wheel: Path | None = None) -> None:
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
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
        if report["version"] != metadata["version"] or report["schema_version"] != 1:
            raise RuntimeError("Unexpected distribution or diagnostic format")
        if report["passed"] is not (expected == 0):
            raise RuntimeError("Exit code and diagnostic report disagree")
        return report

    if wheel is None:
        artifacts = directory / "dist"
        uv("build", "--no-sources", "--out-dir", str(artifacts))
        (wheel,) = artifacts.glob("*.whl")
    wheel = wheel.resolve(strict=True)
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

    def case(*args: str, database: str = "test case.sqlite") -> dict[str, object]:
        result = subprocess.run(
            [
                python,
                "-I",
                "-m",
                "missing_light",
                "case",
                database,
                *args,
                "--by",
                "observer",
                "--json",
            ],
            cwd=directory,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        data: dict[str, object] = json.loads(result.stdout)["data"]
        return data

    case("init", "--question", "How much light was lost?")
    case("revise", "--input", str(ROOT / "examples/window.json"), "--reason", "First window")
    case(
        "plan",
        "--revision",
        "2",
        "--center",
        "1",
        "--duration-hours",
        "1.2",
        "--seed",
        "17",
        "--minimum",
        "3",
    )
    output = case("execute", "3")["output"]
    if not isinstance(output, dict) or abs(output["loss_ppm"] - 2500) > 1e-6:
        raise RuntimeError("Unexpected loss from installed wheel")
    comparison = case("replay", "3")["comparison"]
    if not isinstance(comparison, dict) or comparison["passed"] is not True:
        raise RuntimeError("Replay failed after restart")

    def snapshot(*args: str) -> dict[str, object]:
        proc = subprocess.run(
            [command, "snapshot", *args, "--json"],
            cwd=directory,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        receipt: dict[str, object] = json.loads(proc.stdout)
        return receipt

    backup = snapshot("create", "test case.sqlite", "--out", "saved.db")
    identity = ("--expect", str(backup["sha256"]))
    if (
        snapshot("verify", "saved.db", *identity) != backup
        or snapshot("restore", "saved.db", "--out", "copy.db", *identity) != backup
    ):
        raise RuntimeError("Recovery receipt mismatch")
    if case("replay", "3", database="copy.db")["output"] != output:
        raise RuntimeError("Restored measurement differs")
    atlas = directory / "tool atlas.html"
    subprocess.run([command, "atlas", str(atlas)], cwd=directory, env=env, check=True)
    index = atlas.read_text(encoding="utf-8")
    if 'id="catalog"' not in index or '"N10":' not in index or "@PAYLOAD@" in index:
        raise RuntimeError("Incomplete installed tool atlas")
    view = directory / "event report.html"
    subprocess.run(
        [
            command,
            "inspect",
            str(ROOT / "examples/window.json"),
            "--center",
            "1",
            "--duration-hours",
            "1.2",
            "--minimum",
            "3",
            "--simulated",
            "--output",
            str(view),
        ],
        cwd=directory,
        env=env,
        check=True,
    )
    content = view.read_text(encoding="utf-8")
    if 'id="chart"' not in content or "1.000000000000000001" not in content or "@DATA@" in content:
        raise RuntimeError("Incomplete offline event inspector")
    linked = directory / "linked report.html"
    subprocess.run(
        [
            command,
            "investigate",
            "test case.sqlite",
            "--revision",
            "2",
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
            str(linked),
        ],
        cwd=directory,
        env=env,
        check=True,
    )
    html = linked.read_text(encoding="utf-8")
    if 'id="views"' not in html or '"cadence":"105"' not in html or "@JS@" in html:
        raise RuntimeError("Incomplete linked investigation")
    survey = directory / "survey"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/survey_trial.py"), str(survey)],
        cwd=directory,
        env=env,
        check=True,
    )
    paired = subprocess.run(
        [
            command,
            "survey",
            "flux",
            "early.fits",
            "--epoch",
            "0.5",
            "--period-days",
            "1",
            "--duration-hours",
            "1.44",
            "--threshold-ppm",
            "9000",
            "--html",
            "pair.html",
            "--json",
        ],
        cwd=survey,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    states = [event["state"] for event in json.loads(paired.stdout)["events"]]
    if states != ["SAP only", "unsupported", "both", "both"]:
        raise RuntimeError("Unexpected paired loss classification")
    if 'id="curve"' not in (survey / "pair.html").read_text(encoding="utf-8"):
        raise RuntimeError("Missing paired comparison")

    def jobs(*args: str, expected: int = 0) -> dict[str, object]:
        result = subprocess.run(
            [command, "jobs", *args, "--json"], env=env, cwd=survey, capture_output=True, text=True
        )
        if result.returncode != expected:
            raise RuntimeError(result.stderr or "Unexpected job status")
        output: dict[str, object] = json.loads(result.stdout)
        return output

    jobs("prepare", "jobs.json", "--out", "request")
    if jobs("estimate", "request")["evaluations"] != 25920:
        raise RuntimeError("Unexpected workload")
    worker = ("request", "--store", "worker.sqlite")
    if jobs("run", *worker, "--targets", "1", expected=1)["verified"] != 1:
        raise RuntimeError("Expected one checkpoint")
    if jobs("run", *worker)["added"] != 1:
        raise RuntimeError("Failed to resume the pending target")
    jobs("export", *worker, "--out", "return")
    home = ("request", "--store", "home.sqlite")
    if jobs("accept", *home, "--bundle", "return")["added"] != 2:
        raise RuntimeError("Incomplete return")
    if jobs("status", *home)["verified"] != 2:
        raise RuntimeError("Could not reopen returned targets")

    experiment = directory / "trial inputs"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/transit_trial.py"), str(experiment)],
        cwd=directory,
        env=env,
        check=True,
    )

    def trials(*args: str) -> dict[str, object]:
        result = subprocess.run(
            [command, "trials", *args, "--json"],
            cwd=experiment,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        data: dict[str, object] = json.loads(result.stdout)
        return data

    if trials("prepare", "trial.json", "--out", "study")["curves"] != 20:
        raise RuntimeError("Incomplete trial study")
    for method in ("box", "cap-bright"):
        trials("search", "study/curves", "--method", method, "--out", method + ".json")
    comparison = trials("compare", "study", "box.json", "cap-bright.json")
    for side in ("a", "b"):
        metrics = comparison[side]
        if (
            not isinstance(metrics, dict)
            or metrics["recovered"] != 2
            or metrics["twin_disagreements"]
        ):
            raise RuntimeError("Unexpected paired search outcome")

    for args in (
        ["inspect", "north.json", "--html", "baseline.html"],
        ["audit", "study", "--method", "median"],
    ):
        subprocess.run(
            [command, "baseline", *args, "--window-hours", "6", "--gap-hours", "0.5"],
            cwd=experiment,
            env=env,
            capture_output=True,
            check=True,
        )
    html = (experiment / "baseline.html").read_text(encoding="utf-8")
    if "baseline-inspection/1" not in html or "@JS@" in html:
        raise RuntimeError("Incomplete baseline report")

    for args in (
        ["inspect", "north.json", "trial.json", "--html", "activity.html", "--exposure-s", "420"],
        ["audit", "study"],
    ):
        subprocess.run(
            [command, "variability", *args, "--gap-hours", "0.5"],
            cwd=experiment,
            env=env,
            capture_output=True,
            check=True,
        )
    activity = (experiment / "activity.html").read_text(encoding="utf-8")
    if "variability/1" not in activity or "Transit comparison" not in activity:
        raise RuntimeError("Incomplete variability report")

    visits = directory / "periodic example"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/periodic_trial.py"), str(visits)],
        env=env,
        cwd=directory,
        check=True,
    )
    subprocess.run(
        [command, "periodic", "search.json", "--html", "periods.html"],
        env=env,
        cwd=visits,
        capture_output=True,
        check=True,
    )
    review = (visits / "periods.html").read_text(encoding="utf-8")
    if "periodic/1" not in review or "unresolved candidate" not in review or "@JS@" in review:
        raise RuntimeError("Incomplete periodic search report")

    pair = directory / "transit pair"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/transit_pair.py"), str(pair)],
        cwd=directory,
        env=env,
        check=True,
    )
    for options in (
        ["--save", "prediction.json"],
        ["--reveal", "prediction.json", "later.json", "--html", "pair.html"],
    ):
        subprocess.run(
            [command, "templates", "search.json", *options],
            env=env,
            cwd=pair,
            capture_output=True,
            check=True,
        )
    page = (pair / "pair.html").read_text(encoding="utf-8")
    if "templates/1" not in page or "supports prediction" not in page or "@JS@" in page:
        raise RuntimeError("Incomplete transit prediction report")

    visits = directory / "sparse visits"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/sparse_trial.py"), str(visits)],
        cwd=directory,
        env=env,
        check=True,
    )
    sparse = subprocess.run(
        [command, "sparse", "pair.json", "--json", "--html", "windows.html"],
        env=env,
        cwd=visits,
        check=True,
        capture_output=True,
        text=True,
    )
    windows = json.loads(sparse.stdout)
    page = (visits / "windows.html").read_text(encoding="utf-8")
    if (
        windows["aliases"]["modes"][1]["past"][0]["status"] != "sensitive absence"
        or "sparse/1" not in page
        or "@JS@" in page
    ):
        raise RuntimeError("The installed search missed a covered prediction")

    contacts = directory / "transit measurements"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/contact_trial.py"), str(contacts)],
        cwd=directory,
        env=env,
        check=True,
    )
    measured = subprocess.run(
        [
            command,
            "measure",
            "train.json",
            "--clock",
            "2457001",
            "2.004",
            "2.633",
            "--host-fraction",
            "0.80",
            "0.01",
            "--json",
            "--html",
            "contacts.html",
        ],
        env=env,
        cwd=contacts,
        check=True,
        capture_output=True,
        text=True,
    )
    summary = json.loads(measured.stdout)
    page = (contacts / "contacts.html").read_text(encoding="utf-8")
    if (
        summary["aggregate"]["count"] != 5
        or abs(summary["clock"]["primary"]["period_days"] - 2.004) > 0.0002
        or "contacts/1" not in page
        or "@JS@" in page
    ):
        raise RuntimeError("The installed measurement missed the simulated transits")

    def folio(*args: str) -> dict[str, object]:
        done = subprocess.run(
            [command, "folio", *args, "--json"],
            cwd=contacts,
            env=env,
            check=True,
            capture_output=True,
        )
        result: dict[str, object] = json.loads(done.stdout)
        return result

    receipt = folio(
        "build",
        "triangle.json",
        "example",
        "--kind",
        "simulation",
        "--clock",
        "2457001",
        "2.004",
        "3",
        "--signal",
        "demo",
        "--author",
        "Observer",
        "--reason",
        "Test a single event",
    )
    (contacts / "example").rename(contacts / "moved")
    replay_receipt = folio("verify", "moved", "--expect", str(receipt["sha256"]))
    html = (contacts / "moved/v01/report.html").read_text(encoding="utf-8")
    if not replay_receipt["verified"] or "Print three pages" not in html or "@JS@" in html:
        raise RuntimeError("Installed case replay failed.")

    night = directory / "observing visit"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/night_trial.py"), str(night)],
        env=env,
        cwd=directory,
        check=True,
    )
    report_file = night / "visits.html"
    planning = subprocess.run(
        [
            command,
            "night",
            str(night / "plan.json"),
            "--later",
            str(night / "later.json"),
            "--html",
            str(report_file),
            "--json",
        ],
        env=env,
        cwd=night,
        check=True,
        capture_output=True,
    )
    visits = json.loads(planning.stdout)
    if (
        [v["status"] for v in visits["visits"][:2]] != ["Baseline cut short", "Full envelope"]
        or len(visits["later"]) != 2
        or "Compare visits" not in report_file.read_text(encoding="utf-8")
    ):
        raise RuntimeError("The installed planner missed a baseline or lost the timing comparison.")

    campaign_folder = directory / "follow up"
    generate = [python, "-I", str(ROOT / "examples/follow_trial.py"), str(campaign_folder)]
    subprocess.run(generate, env=env, cwd=directory, check=True)

    def follow(*args: str) -> dict[str, str]:
        done = subprocess.run(
            [command, "follow", *args, "--json"],
            env=env,
            cwd=campaign_folder,
            check=True,
            capture_output=True,
        )
        result: dict[str, str] = json.loads(done.stdout)
        return result

    signature = follow("freeze", "campaign.json", "forecast")["forecast"]
    subprocess.run(
        [*generate, str(campaign_folder / "forecast")], env=env, cwd=directory, check=True
    )
    follow("record", "forecast", "return-quiet.json", "returned", "--expect", signature)
    follow("replay", "forecast", "cases-reference.json", "policies", "--expect", signature)
    returned = json.loads((campaign_folder / "returned/result.json").read_bytes())
    policies = json.loads((campaign_folder / "policies/result.json").read_bytes())
    if (
        returned["history"][0]["status"] != "Informative absence"
        or returned["history"][0]["after"][0] > 0.02
        or len(policies["cases"]) != 400
        or "follow-result/1"
        not in (campaign_folder / "returned/report.html").read_text(encoding="utf-8")
    ):
        raise RuntimeError("The installed follow-up study lost evidence or replay cases.")

    joint_folder = directory / "joint fit"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/joint_trial.py"), str(joint_folder)],
        env=env,
        cwd=directory,
        check=True,
    )
    for label, expectation in [("combined", "conditional"), ("gap", "withheld")]:
        joint_run = subprocess.run(
            [command, "joint", label + ".json", label, "--json"],
            env=env,
            cwd=joint_folder,
            check=True,
            capture_output=True,
        )
        joint_record = json.loads(joint_run.stdout)
        joint_page = (joint_folder / label / "report.html").read_text(encoding="utf-8")
        if (
            joint_record["physical"] != expectation
            or joint_record["solutions"] != 3
            or "joint-result/1" not in joint_page
            or "Passbands" not in joint_page
        ):
            raise RuntimeError("Installed orbit analysis lost a solution or a mass safeguard.")

    transit_folder = directory / "transit changes"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/dynamics_trial.py"), str(transit_folder)],
        env=env,
        cwd=directory,
        check=True,
    )
    for trial_name in ("timing", "binary"):
        run_study = subprocess.run(
            [command, "dynamics", trial_name + ".json", trial_name, "--json"],
            env=env,
            cwd=transit_folder,
            check=True,
            capture_output=True,
        )
        receipt = json.loads(run_study.stdout)
        study_path = transit_folder / trial_name
        study_page = (study_path / "report.html").read_text(encoding="utf-8")
        evidence = json.loads((study_path / "result.json").read_bytes())
        if (
            "dynamics-result/1" not in study_page
            or "function plot(" not in study_page
            or "Passages" not in study_page
            or "@SERIES@" in study_page
        ):
            raise RuntimeError("Transit study is missing its interactive evidence.")
        if trial_name == "timing":
            if evidence["comparison"]["fits"][0]["name"] != "Circular":
                raise RuntimeError("Paired timing recovery failed.")
        elif (
            receipt["moving_matches"] != 1
            or evidence["tests"]["Moving"]["grid"][0]["period"] != 19.3
        ):
            raise RuntimeError("Moving binary recovery failed.")

    survey = directory / "population study"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/population_trial.py"), str(survey)],
        cwd=directory,
        env=env,
        check=True,
    )
    run_population = subprocess.run(
        [command, "population", "study.json", "result", "--json"],
        cwd=survey,
        env=env,
        check=True,
        capture_output=True,
    )
    survey_page = (survey / "result" / "report.html").read_text(encoding="utf-8")
    study_result = json.loads((survey / "result" / "result.json").read_bytes())
    if (
        json.loads(run_population.stdout)["supported"] != 10
        or study_result["forecast"]["extensions"][2]["gain"] != [0, 0, 0]
        or study_result["strata"][1]["profiles"][0]["contrast"][0] <= 0
        or "population-result/1" not in survey_page
        or "function split(" not in survey_page
        or "Observing calendar" not in survey_page
        or "@SERIES@" in survey_page
    ):
        raise RuntimeError("The installed survey lost its calibration, controls or report.")

    light_folder = directory / "orbital light"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/light_trial.py"), str(light_folder)],
        cwd=directory,
        env=env,
        check=True,
    )
    for light_case in ("phase", "twins", "profiles"):
        light_run = subprocess.run(
            [command, "light", light_case + ".json", light_case, "--json"],
            env=env,
            cwd=light_folder,
            check=True,
            capture_output=True,
        )
        light_path = light_folder / light_case
        light_page = (light_path / "report.html").read_text(encoding="utf-8")
        light_data = json.loads((light_path / "result.json").read_bytes())
        if (
            "light-result/1" not in light_page
            or "function plot(" not in light_page
            or "Paired eclipses" not in light_page
            or "@SERIES@" in light_page
        ):
            raise RuntimeError("Orbital light report lacks the shared chart or measurements.")
        if light_case == "phase" and len(json.loads(light_run.stdout)["stable"]) != 4:
            raise RuntimeError("The phase curve lost a component.")
        if light_case == "twins" and light_data["eclipses"]["verdict"] != "Depth order uncertain":
            raise RuntimeError("Equal eclipses were assigned a primary.")
        if light_case == "profiles" and [v["name"] for v in light_data["repeated"]] != [
            "Trailing tail"
        ]:
            raise RuntimeError("Failed to recover the repeated asymmetric profile.")

    physical = directory / "physical transit"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/physical_trial.py"), str(physical)],
        cwd=directory,
        env=env,
        check=True,
    )
    fitted = subprocess.run(
        [
            command,
            "physical",
            "train.json",
            "--clock",
            "2457001",
            "3.2",
            "2.7",
            "--assumptions",
            "hosts.json",
            "--json",
            "--html",
            "geometry.html",
        ],
        env=env,
        cwd=physical,
        check=True,
        capture_output=True,
        text=True,
    )
    cases = json.loads(fitted.stdout)["assumptions"]["hosts"]
    page = (physical / "geometry.html").read_text(encoding="utf-8")
    if (
        len(cases) != 2
        or abs(cases[0]["fits"][1]["intervals"]["k"][1] - 0.09) > 0.0045
        or "physical/1" not in page
        or "@JS@" in page
        or "@CSS@" in page
    ):
        raise RuntimeError("The installed transit fit failed to recover the injected radius")

    audit = directory / "noise trials"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/reliability_trial.py"), str(audit)],
        cwd=directory,
        env=env,
        check=True,
    )
    replay = subprocess.run(
        [
            command,
            "reliability",
            "search",
            "search.json",
            "--branches",
            "raw",
            "linear",
            "--trials",
            "2",
            "--json",
            "--html",
            "noise.html",
        ],
        env=env,
        cwd=audit,
        check=True,
        capture_output=True,
        text=True,
    )
    nulls = json.loads(replay.stdout)["nulls"]
    page = (audit / "noise.html").read_text(encoding="utf-8")
    if (
        len(nulls) != 3
        or any(n["tail"]["trials"] != 2 for n in nulls)
        or "reliability/1" not in page
        or "@JS@" in page
        or "@CSS@" in page
    ):
        raise RuntimeError("The installed search replay lost a branch or report asset")

    controls = directory / "vetting controls"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/vetting_trial.py"), str(controls)],
        cwd=directory,
        env=env,
        check=True,
    )
    comparison = subprocess.run(
        [
            command,
            "vet",
            "spec.json",
            "--clock",
            "2457005",
            "2",
            "3",
            "--trials",
            "39",
            "--html",
            "vet.html",
            "--json",
        ],
        cwd=controls / "binary",
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    scan = json.loads(comparison.stdout)["scan"]
    page = (controls / "binary/vet.html").read_text(encoding="utf-8")
    if (
        abs(scan["secondary"]["phase"] - 0.67) > 0.02
        or scan["bright"]["score"] >= 0
        or "vet/1" not in page
        or "@JS@" in page
        or "@CSS@" in page
    ):
        raise RuntimeError("The installed comparison lost a signed peak or report asset")

    signals = directory / "signal classes"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/signal_classes.py"), str(signals)],
        cwd=directory,
        env=env,
        check=True,
    )
    subprocess.run(
        [command, "classify", "fit", "development.json", "--save", "model.json"],
        cwd=signals,
        env=env,
        check=True,
        capture_output=True,
    )
    scored = subprocess.run(
        [command, "classify", "score", "model.json", "test.json", "--json", "--html", "audit.html"],
        cwd=signals,
        env=env,
        check=True,
        capture_output=True,
    )
    audit_page = (signals / "audit.html").read_text(encoding="utf-8")
    natural = json.loads(scored.stdout)["tasks"]["cause"]["methods"]["natural"]
    if (
        natural["missed"] != 12
        or natural["scored"] != 400
        or "classification/1" not in audit_page
        or "@JS@" in audit_page
        or "@CSS@" in audit_page
    ):
        raise RuntimeError("The installed classification audit lost scores or report assets")

    def training(*args: str, expected: int = 0) -> dict[str, object]:
        process = subprocess.run(
            [command, "training", *args, "--json"],
            cwd=signals,
            env=env,
            capture_output=True,
        )
        if process.returncode != expected:
            raise RuntimeError(f"Unexpected training result for {args[0]}: {process.stdout!r}")
        output: dict[str, object] = json.loads(process.stdout)
        return output

    training("prepare", "development.json", "test.json", "--out", "request")
    worker = ("request", "--store", "worker.sqlite")
    pilot = training("run", *worker, "--steps", "3", expected=1)
    resumed = training("run", *worker)
    training("export", *worker, "--out", "return")
    accepted = training("accept", "request", "return", "test.json", "--out", "verified")
    if (
        pilot["completed"] != 3
        or resumed["reused"] != 3
        or accepted["compared"] != 412 * 12
        or (signals / "verified" / "model.json").read_bytes()
        != (signals / "model.json").read_bytes()
        or (signals / "verified" / "audit.html").read_text(encoding="utf-8") != audit_page
    ):
        raise RuntimeError("Resumed worker disagrees with the direct classifier")

    edition_dir = directory / "release study"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/release_trial.py"), str(edition_dir)],
        cwd=directory,
        env=env,
        check=True,
    )

    def survey_result(*args: str) -> dict[str, object]:
        process = subprocess.run(
            [command, "survey", *args, "--json"],
            cwd=edition_dir,
            env=env,
            check=True,
            capture_output=True,
        )
        result: dict[str, object] = json.loads(process.stdout)
        return result

    report = survey_result(
        "assess",
        "current.json",
        "--budget",
        "80",
        "--gate",
        "7",
        "--audit",
        "80",
        "--benchmark",
        "--against",
        "previous.json",
        "--html",
        "assessment.html",
    )
    if "comparison" not in report or "Review capacity" not in (
        edition_dir / "assessment.html"
    ).read_text(encoding="utf-8"):
        raise RuntimeError("The release comparison is incomplete.")
    for feed, expected_cursor in (("gap", 1), ("backfill", 3)):
        status = survey_result("watch", feed + ".json", "--state", "watch.db")
        if status["cursor"] != expected_cursor:
            raise RuntimeError("Incorrect survey cursor after backfill.")

    subprocess.run(
        [python, "-I", str(ROOT / "examples/review_trial.py"), "current.json", "plan.json"],
        cwd=edition_dir,
        env=env,
        check=True,
    )

    def review_result(*args: str) -> dict[str, object]:
        process = subprocess.run(
            [command, "review", *args, "--json"],
            cwd=edition_dir,
            env=env,
            check=True,
            capture_output=True,
        )
        result: dict[str, object] = json.loads(process.stdout)
        return result

    db_name = "independent.db"
    review_result("plan", db_name, "current.json", "plan.json")
    for i, name in enumerate(("North", "South")):
        review_result("packet", db_name, name, "--html", name + ".html", "--save", name + ".json")
        packet = json.loads((edition_dir / (name + ".json")).read_bytes())
        answers = [
            dict(
                ticket=c["ticket"],
                verdict="uncertain",
                confidence="low",
                access="private",
                bin=next(j for j, x in enumerate(c["loss_ppm"]) if x is not None),
                reason="Check the local baseline.",
            )
            for c in packet.pop("cards")
        ]
        packet.update(mode="return", answers=answers)
        (edition_dir / "return.json").write_text(json.dumps(packet), encoding="utf-8")
        review_result("receive", db_name, "return.json")
        result = review_result("report", db_name, "--html", name + "-progress.html")
        stats = result["agreement"]
        if not isinstance(stats, dict) or stats["n"] != i * 24:
            raise RuntimeError("Expected only completed pairs in the agreement table.")

    replay_dir = directory / "dated study"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/replay_trial.py"), str(replay_dir)],
        cwd=directory,
        env=env,
        check=True,
    )

    def run_replay(*args: str) -> dict[str, object]:
        process = subprocess.run(
            [command, "replay", *args, "--json"],
            cwd=replay_dir,
            env=env,
            check=True,
            capture_output=True,
        )
        receipt: dict[str, object] = json.loads(process.stdout)
        return receipt

    frozen = run_replay("freeze", "snapshot.json", "--save", "scores.json")
    receipt = run_replay("verify", "snapshot.json", "scores.json")
    if not receipt.get("verified") or receipt["checksum"] != frozen["checksum"]:
        raise RuntimeError("The replay changed when repeated.")
    revealed = run_replay("reveal", "scores.json", "outcomes.json", "--html", "replay.html")
    if revealed["record"] != frozen["record"] or "analysis" not in revealed:
        raise RuntimeError("Revealing outcomes changed the predictions.")
    if "Matched comparisons" not in (replay_dir / "replay.html").read_text(encoding="utf-8"):
        raise RuntimeError("Missing evidence report.")

    direct = directory / "event study"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/event_trial.py"), str(direct)],
        cwd=directory,
        env=env,
        check=True,
    )

    def events(*args: str) -> dict[str, object]:
        process = subprocess.run(
            [command, "events", *args, "--json"],
            cwd=direct,
            env=env,
            check=True,
            capture_output=True,
        )
        receipt: dict[str, object] = json.loads(process.stdout)
        return receipt

    events("fit", "--save", "model.json")
    events(
        "find",
        "model.json",
        "visits.json",
        "--save",
        "proposals.json",
        "--html",
        "events.html",
        "--refit",
    )
    compared = events("audit", "proposals.json", "visits.truth.json")
    methods = compared["methods"]
    if (
        not isinstance(methods, dict)
        or len(methods["sequence"]["matches"]) != 2
        or len(methods["box"]["matches"]) != 2
        or "Individual events" not in (direct / "events.html").read_text(encoding="utf-8")
    ):
        raise RuntimeError("Check direct event detection and independent scoring")

    trial = directory / "orbit trial"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/orbital_trial.py"), str(trial)],
        cwd=directory,
        env=env,
        check=True,
    )
    subprocess.run(
        [command, "views", "fit", "train.json", "--save", "model.json", "--cache", "cache"],
        cwd=trial,
        env=env,
        check=True,
    )
    scored = subprocess.run(
        [command, "views", "score", "model.json", "test.json", "--json", "--html", "orbit.html"],
        cwd=trial,
        env=env,
        check=True,
        capture_output=True,
    )
    result = json.loads(scored.stdout)
    if (
        result["conditions"]["nominal"]["overall"]["supported"] != 11
        or "transfer" not in result["fits"]
        or result["probes"]["masked"]["cadence"]["groups"] != 11
        or "Orbital comparison" not in (trial / "orbit.html").read_text(encoding="utf-8")
    ):
        raise RuntimeError("Orbital comparison failed in the installed wheel")

    recover = directory / "stellar recovery"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/stellar_recovery.py"), str(recover)],
        cwd=directory,
        env=env,
        check=True,
    )
    recovery_run = subprocess.run(
        [command, "recovery", "plan.json", "--json", "--html", "map.html"],
        cwd=recover,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    recovery_data = json.loads(recovery_run.stdout)
    page = (recover / "map.html").read_text(encoding="utf-8")
    if (
        "recovery/1" not in page
        or "@JS@" in page
        or "@CSS@" in page
        or recovery_data["draws"] != 411
        or not any(c["total"]["hits"] for c in recovery_data["slices"][1]["cells"])
    ):
        raise RuntimeError("The installed recovery map lost a phase trial or report asset")

    future = directory / "host predictions"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/host_challenge.py"), str(future)],
        cwd=directory,
        env=env,
        check=True,
    )
    for action in (["--save", "prior.json"], ["--reveal", "prior.json", "rotated.json"]):
        host_run = subprocess.run(
            [
                command,
                "challenge",
                "study.json",
                *action,
                "--json",
                "--html",
                action[0][2:] + ".html",
            ],
            cwd=future,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        comparison_data = json.loads(host_run.stdout)
        page = (future / (action[0][2:] + ".html")).read_text(encoding="utf-8")
        if (
            "challenge/2" not in page
            or "@JS@" in page
            or "@CSS@" in page
            or comparison_data["forecast"] != json.loads((future / "prior.json").read_bytes())
            or (
                action[0] == "--reveal"
                and comparison_data["result"]["ranking"]["assignment"] != "Faint"
            )
        ):
            raise RuntimeError("The installed host comparison lost a forecast or a report asset")

    local = directory / "localization"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/localization.py"), str(local)],
        cwd=directory,
        env=env,
        check=True,
    )
    comparison = subprocess.run(
        [command, "localize", "periodic.json", "--json", "--html", "periodic.html"],
        cwd=local,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    layers = json.loads(comparison.stdout)["layers"]
    page = (local / "periodic.html").read_text(encoding="utf-8")
    if (
        [a["near"] for a in layers] != [["Companion"], ["Target"], ["Target"]]
        or "localize/1" not in page
        or "@JS@" in page
        or "@CSS@" in page
    ):
        raise RuntimeError("The installed localization lost signal separation or a report asset")

    stamp = directory / "aperture study"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/pixel_study.py"), str(stamp)],
        cwd=directory,
        env=env,
        check=True,
    )
    study = subprocess.run(
        [command, "pixels", "blend.json", "--html", "blend.html", "--json"],
        cwd=stamp,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    results = json.loads(study.stdout)
    page = (stamp / "blend.html").read_text(encoding="utf-8")
    if (
        results["photometry"]["common"] != 142
        or results["scene"]["stars"][1]["budgets"][0]["status"] != "possible"
        or "pixels/1" not in page
        or "@JS@" in page
        or "@CSS@" in page
    ):
        raise RuntimeError("The installed pixel study lost an exposure, light budget or report")

    field = directory / "field"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/shared_signals.py"), str(field)],
        cwd=directory,
        env=env,
        check=True,
    )
    field_result = subprocess.run(
        [command, "signals", "field.json", "--trials", "39", "--html", "field.html", "--json"],
        cwd=field,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    signals = json.loads(field_result.stdout)
    page = (field / "field.html").read_text(encoding="utf-8")
    if (
        signals["links"]["groups"] != [["copy", "primary"]]
        or signals["detectors"][0]["maximum"] != 6
        or "signals/1" not in page
        or "@JS@" in page
        or "@CSS@" in page
    ):
        raise RuntimeError("The installed field review lost a shared signal or report asset")

    trial = directory / "reference trial"
    subprocess.run(
        [python, "-I", str(ROOT / "examples/reference_trial.py"), str(trial)],
        cwd=directory,
        env=env,
        check=True,
    )
    checked = subprocess.run(
        [command, "reference", "compare", "study.json", "alerts.json", "--tables", ".", "--json"],
        cwd=trial,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    scores = json.loads(checked.stdout)
    if scores["table_check"]["verified"] != 4 or scores["changed"] != ["alert-b"]:
        raise RuntimeError("The installed evaluator missed a table or a changed classification")
    night = directory / "night one"
    inspection = subprocess.run(
        [
            command,
            "ingest",
            "read",
            str(ROOT / "examples/night.csv"),
            "--map",
            str(ROOT / "examples/night.json"),
            "--exclude",
            "3=cloud",
            "--save",
            str(night),
            "--json",
        ],
        cwd=directory,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    audit = json.loads(inspection.stdout)
    table = json.loads((night / "table.json").read_bytes())
    if (
        audit["coverage"]["duty"] != 0.5
        or audit["rows"][0]["bjd_tdb"] != "2457001"
        or [s["row"] for s in table["samples"]] != [0, 1, 2, 4]
    ):
        raise RuntimeError("Unexpected support, clock or row selection in installed importer")
    case("init", "--question", "Which measurements can we use?", database="night.sqlite")
    case(
        "revise",
        "--input",
        str(night / "table.json"),
        "--reason",
        "Check imported table",
        database="night.sqlite",
    )
    print(f"Verified {wheel.name} with locked runtime dependencies.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, help="exercise this trusted local build directly")
    with TemporaryDirectory(prefix="wheel check ") as scratch:
        verify(Path(scratch), parser.parse_args().wheel)
