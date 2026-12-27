"""Command-line entry point for the local installation."""

import argparse
import json
import platform
from collections.abc import Sequence
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from . import (
    atlas_cli,
    baseline_cli,
    case_cli,
    challenge_cli,
    classify_cli,
    contact_cli,
    dynamics_cli,
    event_cli,
    folio_cli,
    follow_cli,
    import_cli,
    inspection,
    job_cli,
    joint_cli,
    light_cli,
    linked,
    localize_cli,
    night_cli,
    orbital_cli,
    periodic_cli,
    physical_cli,
    pixels_cli,
    population_cli,
    recovery_cli,
    reference_cli,
    reliability_cli,
    replay_cli,
    review_cli,
    signals_cli,
    snapshot_cli,
    sparse_cli,
    survey_cli,
    training_cli,
    transit_cli,
    trial_cli,
    variability_cli,
    vet_cli,
)
from .diagnostics import run_checks


def command_parser() -> argparse.ArgumentParser:
    release = version("missing-light")
    parser = argparse.ArgumentParser(prog="missing-light", description="Missing Light tools")
    parser.add_argument("--version", action="version", version=f"%(prog)s {release}")
    commands = parser.add_subparsers(dest="command", required=True)
    atlas = commands.add_parser(
        "atlas", help="create an offline tool atlas and report workspace", allow_abbrev=False
    )
    atlas_cli.configure(atlas)
    desk = commands.add_parser(
        "desk", help="open a private local study workspace", allow_abbrev=False
    )
    desk.add_argument("directory", type=Path, help="private local workspace directory")
    desk.add_argument("--no-browser", action="store_true", help="print a private link instead")
    population_cli.configure(
        commands.add_parser(
            "population",
            help="estimate occurrence, test radius gaps and compare seasons",
            allow_abbrev=False,
        )
    )
    light_cli.configure(
        commands.add_parser(
            "light",
            help="compare phase light, paired eclipses and transit shapes",
            allow_abbrev=False,
        )
    )
    dynamics_cli.configure(
        commands.add_parser(
            "dynamics", help="test transit changes and moving binary hosts", allow_abbrev=False
        )
    )
    joint_cli.configure(
        commands.add_parser(
            "joint", help="compare orbital solutions across instruments", allow_abbrev=False
        )
    )
    follow_cli.configure(
        commands.add_parser(
            "follow", help="compare and revisit follow-up observations", allow_abbrev=False
        )
    )
    night_cli.configure(
        commands.add_parser(
            "night", help="plan a transit visit from one or more sites", allow_abbrev=False
        )
    )
    folio_cli.configure(
        commands.add_parser(
            "folio", help="prepare reports, tables and practice", allow_abbrev=False
        )
    )
    review_cli.configure(
        commands.add_parser("review", help="collect independent judgements", allow_abbrev=False)
    )
    replay_cli.configure(
        commands.add_parser("replay", help="compare models with dated evidence", allow_abbrev=False)
    )
    event_cli.configure(
        commands.add_parser(
            "events", help="locate individual dips without a period", allow_abbrev=False
        )
    )
    orbital_cli.configure(
        commands.add_parser(
            "views", help="compare orbital views and mission transfer", allow_abbrev=False
        )
    )
    training_cli.configure(
        commands.add_parser(
            "training", help="resume and verify portable classifier fits", allow_abbrev=False
        )
    )
    classify_cli.configure(
        commands.add_parser(
            "classify", help="compare calibrated signal classifiers", allow_abbrev=False
        )
    )
    recovery_cli.configure(
        commands.add_parser(
            "recovery", help="map injected pixel signals and trace losses", allow_abbrev=False
        )
    )
    challenge_cli.configure(
        commands.add_parser(
            "challenge", help="forecast rival hosts and test a withheld visit", allow_abbrev=False
        )
    )
    localize_cli.configure(
        commands.add_parser(
            "localize", help="locate missing light in a blended field", allow_abbrev=False
        )
    )
    pixels_cli.configure(
        commands.add_parser(
            "pixels", help="inspect TESS frames and blended light", allow_abbrev=False
        )
    )
    signals_cli.configure(
        commands.add_parser(
            "signals", help="review shared events and detector artifacts", allow_abbrev=False
        )
    )
    vet_cli.configure(
        commands.add_parser(
            "vet", help="compare eclipses, activity and repeated dips", allow_abbrev=False
        )
    )
    reliability_cli.configure(
        commands.add_parser(
            "reliability",
            help="test noise triggers, fit assumptions and blind recovery",
            allow_abbrev=False,
        )
    )
    physical_cli.configure(
        commands.add_parser(
            "physical", help="compare physical transit fits and host stars", allow_abbrev=False
        )
    )
    contact_cli.configure(
        commands.add_parser(
            "measure", help="measure transit contacts, depth and timing", allow_abbrev=False
        )
    )
    sparse_cli.configure(
        commands.add_parser(
            "sparse",
            help="scan isolated dips and compare possible transit times",
            allow_abbrev=False,
        )
    )
    transit_cli.configure(
        commands.add_parser(
            "templates",
            help="compare integrated transit shapes and test a later visit",
            allow_abbrev=False,
        )
    )
    periodic_cli.configure(
        commands.add_parser(
            "periodic",
            help="search weighted transit boxes and trace competing clocks",
            allow_abbrev=False,
        )
    )
    variability_cli.configure(
        commands.add_parser(
            "variability",
            help="compare stellar activity and joint transit searches",
            allow_abbrev=False,
        )
    )
    baseline_cli.configure(
        commands.add_parser(
            "baseline",
            help="inspect baseline removal and audit transit preservation",
            allow_abbrev=False,
        )
    )
    trial_cli.configure(
        commands.add_parser(
            "trials", help="compare searches on controlled transit injections", allow_abbrev=False
        )
    )
    job_cli.configure(
        commands.add_parser(
            "jobs", help="estimate, resume and transfer seasonal searches", allow_abbrev=False
        )
    )
    survey_cli.configure(
        commands.add_parser(
            "survey", help="audit sector, target and seasonal evidence", allow_abbrev=False
        )
    )
    linked.configure(
        commands.add_parser(
            "investigate", help="link a case revision to a periodic clock", allow_abbrev=False
        )
    )
    inspection.configure(
        commands.add_parser("inspect", help="create an offline event inspector", allow_abbrev=False)
    )
    import_cli.configure(
        commands.add_parser(
            "ingest", help="resolve targets and audit observations", allow_abbrev=False
        )
    )
    reference_cli.configure(
        commands.add_parser(
            "reference", help="group evidence and evaluate periodic alerts", allow_abbrev=False
        )
    )
    case_cli.configure(
        commands.add_parser(
            "case", help="record and replay a local investigation", allow_abbrev=False
        )
    )
    snapshot_cli.configure(
        commands.add_parser(
            "snapshot", help="back up or restore one local store", allow_abbrev=False
        )
    )
    doctor = commands.add_parser(
        "doctor",
        help="check the local installation",
        description="Test synthetic flux, time precision and temporary storage offline.",
        allow_abbrev=False,
    )
    doctor.add_argument("--json", action="store_true", help="print a machine-readable report")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = command_parser()
    args = parser.parse_args(argv)

    if args.command == "snapshot":
        return snapshot_cli.run(args)
    if args.command == "desk":
        from . import desk_cli

        return desk_cli.run(args, parser)
    if args.command == "atlas":
        return atlas_cli.run(args, parser)

    if args.command == "population":
        return population_cli.run(args)
    if args.command == "light":
        return light_cli.run(args)
    if args.command == "dynamics":
        return dynamics_cli.run(args)
    if args.command == "joint":
        return joint_cli.run(args)
    if args.command == "follow":
        return follow_cli.run(args)
    if args.command == "night":
        return night_cli.run(args)
    if args.command == "folio":
        return folio_cli.run(args)
    if args.command == "review":
        return review_cli.run(args)
    if args.command == "replay":
        return replay_cli.run(args)
    if args.command == "events":
        return event_cli.run(args)
    if args.command == "views":
        return orbital_cli.run(args)
    if args.command == "training":
        return training_cli.run(args)
    if args.command == "classify":
        return classify_cli.run(args)
    if args.command == "recovery":
        return recovery_cli.run(args)
    if args.command == "challenge":
        return challenge_cli.run(args)
    if args.command == "localize":
        return localize_cli.run(args)
    if args.command == "pixels":
        return pixels_cli.run(args)
    if args.command == "signals":
        return signals_cli.run(args)
    if args.command == "vet":
        return vet_cli.run(args)
    if args.command == "reliability":
        return reliability_cli.run(args)
    if args.command == "physical":
        return physical_cli.run(args)
    if args.command == "measure":
        return contact_cli.run(args)
    if args.command == "sparse":
        return sparse_cli.run(args)
    if args.command == "templates":
        return transit_cli.run(args)
    if args.command == "periodic":
        return periodic_cli.run(args)
    if args.command == "variability":
        return variability_cli.run(args)
    if args.command == "baseline":
        return baseline_cli.run(args)
    if args.command == "trials":
        return trial_cli.run(args)
    if args.command == "jobs":
        return job_cli.run(args)
    if args.command == "survey":
        return survey_cli.run(args)
    if args.command == "investigate":
        return linked.run(args)
    if args.command == "inspect":
        return inspection.run(args)
    if args.command == "ingest":
        return import_cli.run(args)
    if args.command == "reference":
        return reference_cli.run(args)
    if args.command == "case":
        return case_cli.run(args)
    release = version("missing-light")
    checks = run_checks()
    passed = all(check.passed for check in checks)
    python = platform.python_version()
    if args.json:
        report = {
            "schema_version": 1,
            "version": release,
            "python": python,
            "passed": passed,
            "checks": [asdict(check) for check in checks],
        }
        print(json.dumps(report, allow_nan=False))
    else:
        print(f"Missing Light {release} / Python {python}")
        for check in checks:
            status = "PASS" if check.passed else "FAIL"
            component = f"{check.name} {check.version}" if check.version else check.name
            print(f"  {status}  {component:<16}  {check.detail}")
            if check.remedy:
                print(f"        {check.remedy}")
    return 0 if passed else 1
