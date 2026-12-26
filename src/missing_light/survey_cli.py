"""Offline survey and stellar evidence commands."""

import argparse
import csv
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode
from .flux_pair import compare_flux
from .inspection import render_view
from .linked import Clock
from .seasons import compare_seasons
from .survey_context import stellar_profile, validation
from .survey_inventory import inventory


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)

    def action(name: str, description: str) -> argparse.ArgumentParser:
        cmd = actions.add_parser(
            name, help=description, description=description, allow_abbrev=False
        )
        cmd.add_argument("--json", action="store_true", help="print the full audit as JSON")
        return cmd

    assessment = action("assess", "screen profiles, audit rejects and set a review budget")
    assessment.add_argument("release", type=Path)
    assessment.add_argument("--budget", type=int, required=True, help="maximum cases to review")
    assessment.add_argument("--gate", type=float, required=True, help="fast contrast cut")
    assessment.add_argument("--audit", type=int, required=True, help="random rejects to fit")
    assessment.add_argument("--seed", type=int, default=2901)
    assessment.add_argument("--benchmark", action="store_true", help="also run uniform fits")
    assessment.add_argument("--against", type=Path, help="older release, requires --benchmark")
    assessment.add_argument("--html", type=Path, help="write an offline investigation")
    monitor = action("watch", "reconcile a local feed of sector and disposition notices")
    monitor.add_argument("feed", type=Path)
    monitor.add_argument("--state", type=Path, required=True, help="dedicated SQLite file")
    count = action("inventory", "reconcile a sector and audit an optional parent population")
    count.add_argument("targets", type=Path, help="MIT target list CSV")
    count.add_argument(
        "archive", type=Path, help="MAST filename list or download script read as text"
    )
    count.add_argument("--sector", type=int, required=True)
    count.add_argument("--cadence", choices=(20, 120), type=int, required=True, help="seconds")
    count.add_argument("--processing", required=True, help="four-digit archive code")
    count.add_argument(
        "--local", type=Path, nargs="+", help="local SPOC light curves or directories"
    )
    count.add_argument("--release", type=int, help="FITS DATA_REL required for local checks")
    count.add_argument("--parent", type=Path, help="eligible population CSV")
    count.add_argument("--other-cadence-targets", type=Path, help="same sector, other cadence CSV")
    flux = action("flux", "compare SAP and PDCSAP in one SPOC light curve")
    flux.add_argument("source", type=Path)
    flux.add_argument("--epoch", required=True, help="BTJD midpoint")
    flux.add_argument("--period-days", required=True)
    flux.add_argument("--duration-hours", required=True)
    flux.add_argument("--minimum", type=int, default=10, help="common samples per band")
    flux.add_argument("--threshold-ppm", required=True, type=float, help="descriptive loss cut")
    flux.add_argument("--html", type=Path, help="write a new private interactive comparison")
    dv = action("validation", "withhold or inspect a specific TCE in a SPOC DVR XML file")
    dv.add_argument("source", type=Path)
    dv.add_argument("--tic", type=int, required=True)
    dv.add_argument("--tce", type=int, required=True)
    dv.add_argument("--reveal", action="store_true", help="explicitly unblind this diagnostic")
    profile = action("profile", "inspect one source solution and compare alternatives")
    profile.add_argument("source", type=Path)
    profile.add_argument("--tic", type=int, required=True)
    profile.add_argument("--solution", required=True)
    seasons = action("seasons", "rank trial clocks with separate seasonal levels and noise")
    seasons.add_argument("tables", type=Path, nargs="+", help="prepared observation JSON files")
    seasons.add_argument("--reference-jd", required=True, help="trial epoch origin in TDB")
    seasons.add_argument("--epoch", action="append", required=True, help="offset days, repeatable")
    seasons.add_argument("--period-days", action="append", required=True, help="repeatable")
    seasons.add_argument("--duration-hours", required=True)
    seasons.add_argument("--minimum", type=int, default=3, help="per season inside and outside")


def _evaluate(a: argparse.Namespace) -> Document:
    if a.action == "watch":
        import sqlite3

        from .survey_watch import watch

        try:
            return watch(a.feed, a.state)
        except sqlite3.Error as exc:
            raise CaseError("Cannot update watch database. Check file type and access.") from exc
    if a.action == "assess":
        from .survey_budget import evaluate
        from .survey_changes import compare
        from .survey_signals import release

        if a.against and not a.benchmark:
            raise CaseError("Use --benchmark to compare every matched signal.")
        current = release(a.release)
        data = evaluate(
            current, gate=a.gate, audit=a.audit, budget=a.budget, seed=a.seed, benchmark=a.benchmark
        )
        if a.against:
            previous = release(a.against)
            evaluate(
                previous, gate=a.gate, audit=a.audit, budget=a.budget, seed=a.seed, benchmark=True
            )
            data["comparison"] = compare(previous, current)
        return data
    if a.action == "inventory":
        paths = None
        if a.local:
            paths = []
            for p in a.local:
                if p.is_dir():
                    paths.extend(sorted(p.glob("*.fits")))
                else:
                    paths.append(p)
        return inventory(
            a.targets,
            a.archive,
            sector=a.sector,
            cadence=a.cadence,
            processing=a.processing,
            parent=a.parent,
            local=paths,
            release=a.release,
            other_cadence_targets=a.other_cadence_targets,
        )
    if a.action == "profile":
        return stellar_profile(a.source, a.tic, a.solution)
    if a.action == "validation":
        return validation(a.source, a.tic, a.tce, reveal=a.reveal)
    if a.action == "seasons":
        return compare_seasons(
            a.tables, a.reference_jd, a.epoch, a.period_days, a.duration_hours, a.minimum
        )
    return compare_flux(
        a.source, Clock(a.epoch, a.period_days, a.duration_hours, a.minimum), a.threshold_ppm
    )


def _summary(task: str, data: Document) -> None:
    if task == "watch":
        print(
            data["stream"],
            "· contiguous through",
            data["cursor"],
            "of",
            data["through"],
            "· missing",
            data["gaps"],
            "· duplicate batches",
            data["duplicates"],
        )
        for change in ("additions", "superseded"):
            for e in data[change]:
                print(
                    change,
                    e["seq"],
                    e["target"],
                    "sector",
                    e["sector"],
                    e["product"],
                    e["kind"],
                    e["old"],
                    "→",
                    e["new"],
                )
        for item in data["coverage"]:
            if item["missing"]:
                print("Coverage gap", item["sector"], item["product"], item["missing"])
    elif task == "assess":
        d = data["release"]
        summary = data["screening"]
        work = data["workload"]
        selected = work["points"][work["choice"]]
        print(d["name"], d["kind"], "·", d["population"])
        print(
            selected["reviews"],
            "reviews ·",
            selected["retained"],
            "positives retained ·",
            selected["missed"],
            "missed ·",
            selected["unknown_outside"],
            "unreviewed unknowns",
        )
        print(
            summary["skipped_fits"],
            "fits avoided in selective mode ·",
            summary["hits"],
            "high in",
            summary["sampled"],
            "audited rejects · total interval",
            summary["interval"],
        )
        if data["uniform"]:
            print("Uniform check ·", summary["actual_high"], "high rejects")
        print(
            len(data["novelty"]["clusters"]),
            "synchronized groups · most unusual",
            data["novelty"]["ranked"][:5],
        )
        if "comparison" in data:
            print(
                len(data["comparison"]["affected"]),
                "affected ·",
                len(data["comparison"]["reopen"]),
                "previously reviewed cases to reopen",
            )
    elif task == "inventory":
        archive = data["archive"]
        print(
            f"Sector {data['sector']} · {data['cadence_s']} s · processing {archive['processing']}"
        )
        print(
            f"Requested {data['expected']} targets · listed {len(archive['selected_ids'])} targets "
            f"in {archive['files_in_processing']} files"
        )
        print(
            f"Absent from index {len(data['absent_from_index'])} · "
            f"outside list {len(data['unrequested'])} · reprocessed {len(archive['reprocessed'])}"
        )
        if not archive["selected_ids"]:
            print("No records for this processing selection. Check the index.")
        for k, v in sorted(data["detectors"].items()):
            print(f"Camera/CCD {k} · {v['listed']} of {v['expected']} requested targets listed")
        if local := data["local"]:
            print(
                f"Local release {local['release']} · {len(local['files'])} files · "
                f"{len(local['accepted_ids'])} distinct targets · {len(local['missing'])} missing"
            )
        if not data["selection"]:
            print("No parent list. Selection fractions unavailable.")
        for group in (data["selection"], data.get("other_cadence")):
            if group:
                print(
                    f"Cadence {group.get('cadence_s', data['cadence_s'])} s · "
                    f"{group['selected_in_parent']} selected in parent · "
                    f"{len(group['outside_parent'])} outside"
                )
                for key, strata in group["strata"].items():
                    for label, c in sorted(strata.items()):
                        print(f"  {key} {label} · {c['selected']}/{c['parent']}")
    elif task == "flux":
        if data["simulated"]:
            print("Simulated photometry")
        print(
            f"TIC {data['identity']['TICID']} · {data['counts']['common']} common samples · "
            f"loss cut {data['threshold']} ppm · shared exposures"
        )
        print("Cycle     SAP ppm   PDCSAP ppm   Result")
        for event in data["events"]:

            def loss(series: Document) -> str:
                return f"{series['loss']:.2f}" if "loss" in series else "—"

            print(
                f"{event['cycle']:>5} {loss(event['sap']):>11} {loss(event['pdc']):>12}"
                f"   {event['state']}"
            )
        if not data["events"]:
            print("No predicted centres inside the timed span.")
    elif task == "validation":
        print(f"Validation · {data['status']}")
        if data["status"] == "matched":
            if data["simulated"] == "true":
                print("Simulated validation report")
            print(f"TIC {data['tic']} · TCE {data['tce']} · processing {data['run']}")
            print(
                f"Search period {data['search']['orbitalPeriodInDays']} d · "
                f"epoch {data['search']['epochTjd']} TJD"
            )
            if data["fit"]:
                fit = data["fit"]
                print(f"All-transits fit · converged {fit['converged']} · SNR {fit['snr']}")
                for name, entry in fit["parameters"].items():
                    print(f"  {name} · {entry['value']}")
            for k in ("summary", "report"):
                print(data[k]["name"], data[k]["status"])
    elif task == "profile":
        solution = data["solutions"][data["selected"]]
        print(f"TIC {data['tic']} · {data['selected']} · {solution['reference']}")
        for source in ("reported", "derived"):
            for name, estimate in solution[source].items():
                value = "missing" if estimate is None else f"{estimate['value']:.8g}"
                bounds = (
                    "" if estimate is None else f" · bounds {estimate['low']} to {estimate['high']}"
                )
                print(f"{source} {name} · {value} {data['units'][name]}{bounds}")
        for name, fields in data["comparisons"].items():
            conflicts = [k for k, v in fields.items() if v["disjoint"]]
            print(name, "· disjoint intervals ·", ", ".join(conflicts) or "none established")
    else:
        print(f"Trial clocks · {data['status']} · higher score favours the box over flat levels")
        for i, t in enumerate(data["trials"]):
            mark = "*" if i in data["best_indices"] else " "
            print(f"{mark} {t['epoch']} d + n * {t['period_days']} d · {t['score']}")
            for name, s in t["seasons"].items():
                print(f"  {name} · {s['status']} · loss {s.get('loss_ppm', '—')} ppm")
                if s["status"] == "fit":
                    print(
                        f"    baseline {s['baseline']:.8g} · residual RMS {s['noise_rms']:.8g} "
                        f"{data['identity']['flux_unit']}"
                    )


def run(args: argparse.Namespace) -> int:
    try:
        data = _evaluate(args)
        output = getattr(args, "html", None)
        if output:
            if output.suffix.lower() != ".html":
                raise CaseError("Choose a new .html path.")
            content = render_view(data, "survey_review" if args.action == "assess" else "flux")
            with output.open("x", encoding="utf-8", newline="\n") as f:
                f.write(content)
        if args.json:
            print(encode(data))
        else:
            _summary(args.action, data)
        return 0
    except CaseError as error:
        print(f"Survey error: {error}", file=sys.stderr)
    except FileExistsError:
        print("Output exists. Choose a new file.", file=sys.stderr)
    except (ValueError, ArithmeticError, csv.Error, OSError, ImportError) as error:
        print(
            f"Cannot read survey inputs ({type(error).__name__}). Check files and units.",
            file=sys.stderr,
        )
    return 2
