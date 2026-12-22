"""Append-only investigation API. Entry numbers are local to one case."""

from dataclasses import asdict, dataclass
from pathlib import Path

from .evidence import CaseError, Document, Observation, signals, text
from .journal import Entry, Journal, initialize, transaction
from .measurement import METHOD, Window, changes, compare, compute, environment


def _result(tx: Journal, run: int) -> Entry | None:
    tx.get(run, "plan")
    return next((e for e in tx.entries if e.kind == "result" and e.data["run"] == run), None)


def _selection(tx: Journal, revision: int) -> tuple[Document, Observation]:
    data = tx.get(revision, "revision").data
    return data, tx.load(data["input"])


def _findings(tx: Journal, revision: int) -> list[Document]:
    """Trace from each plan to its output and most recent judgement per field."""
    runs: dict[int, Document] = {}
    for entry in tx.entries:
        data = entry.data
        if entry.kind == "plan" and data["revision"] == revision:
            runs[entry.id] = {
                "run": entry.id,
                "parameters": data["parameters"],
                "result": None,
                "reviews": {},
            }
        elif entry.kind == "result" and data["run"] in runs:
            out = data["output"]
            runs[data["run"]].update(
                result=entry.id,
                status=out["status"],
                counts=out["counts"],
                loss_ppm=out.get("loss_ppm"),
            )
        elif entry.kind == "review" and data["run"] in runs:
            runs[data["run"]]["reviews"][data["field"]] = {
                "id": entry.id,
                "value": data["value"],
                "reason": data["reason"],
            }
    return list(runs.values())


def _mask(
    obs: Observation, previous: Document, exclude: dict[int, str], restore: list[int]
) -> Document:
    mask = previous.copy()
    for cadence in restore:
        obs.sample(cadence)
        if str(cadence) not in mask or cadence in exclude:
            raise CaseError("Restore each excluded cadence once, without excluding it again.")
        del mask[str(cadence)]
    for cadence, reason in exclude.items():
        obs.sample(cadence)
        mask[str(cadence)] = text(reason, "exclusion reason", 1024)
    return mask


@dataclass(frozen=True)
class Case:
    path: Path

    def create(self, question: str, by: str) -> Entry:
        return initialize(self.path, question, by)

    def history(self) -> list[Entry]:
        with transaction(self.path) as tx:
            return tx.entries

    def check(self) -> Document:
        """Read every referenced snapshot, even on branches no longer being studied."""
        with transaction(self.path) as tx:
            if tx.db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise CaseError("SQLite consistency check failed.")
            snapshots = {e.data["input"] for e in tx.entries if e.kind == "revision"}
            for fingerprint in snapshots:
                tx.load(fingerprint)
            return {
                "case_id": tx.get(1).data["case_id"],
                "entries": len(tx.entries),
                "snapshots": len(snapshots),
                "head": tx.head,
            }

    def show(self, entry: int, cadence: int | None = None) -> Document:
        with transaction(self.path) as tx:
            item = tx.get(entry)
            detail = asdict(item)
            if item.kind == "revision":
                data, obs = _selection(tx, entry)
                detail.update(metadata=obs.metadata, samples=len(obs.samples))
                if cadence is not None:
                    sample = obs.sample(cadence)
                    detail.update(
                        sample=asdict(sample),
                        exclusion=data["mask"].get(str(cadence)),
                        notes=[
                            e.id
                            for e in tx.entries
                            if e.kind == "note"
                            and e.data["revision"] == entry
                            and e.data["cadence"] == cadence
                        ],
                    )
            elif cadence is not None:
                raise CaseError("Inspect a cadence on its revision.")
            return detail

    def revise(
        self,
        reason: str,
        by: str,
        *,
        base: int | None = None,
        raw: bytes | None = None,
        exclude: dict[int, str] | None = None,
        restore: list[int] | None = None,
        hypotheses: list[Document] | None = None,
    ) -> Entry:
        with transaction(self.path, write=True) as tx:
            parent: Document = {}
            if base is not None:
                parent = tx.get(base, "revision").data
            elif any(e.kind == "revision" for e in tx.entries):
                raise CaseError("Specify a base revision, including for a new reduction.")
            if raw is not None:
                obs = tx.store(raw)
            elif parent:
                obs = tx.load(parent["input"])
            else:
                raise CaseError("Supply a prepared table for the first revision.")
            # No cadence, annotation or signal is implicitly transferred across products.
            inherit = parent if parent.get("input") == obs.fingerprint else {}
            mask = _mask(obs, inherit.get("mask", {}), exclude or {}, restore or [])
            proposed = (
                inherit.get("signals", []) if hypotheses is None else signals(hypotheses, obs)
            )
            return tx.append(
                "revision",
                by,
                {
                    "base": base,
                    "reason": text(reason, "reason", 2048),
                    "input": obs.fingerprint,
                    "mask": mask,
                    "signals": proposed,
                },
            )

    def compare(self, before: int, after: int) -> Document:
        with transaction(self.path) as tx:
            left, a = _selection(tx, before)
            right, b = _selection(tx, after)
            same = a.fingerprint == b.fingerprint
            return {
                "before": before,
                "after": after,
                "base_of_after": right["base"],
                "findings": {"before": _findings(tx, before), "after": _findings(tx, after)},
                "reasons": [left["reason"], right["reason"]],
                "same_input": same,
                "inputs": [a.fingerprint, b.fingerprint],
                "metadata": changes(a.metadata, b.metadata),
                "mask": changes(left["mask"], right["mask"])
                if same
                else {"before": left["mask"], "after": right["mask"]},
                "signals": {}
                if same and left["signals"] == right["signals"]
                else {"before": left["signals"], "after": right["signals"]},
            }

    def note(
        self,
        revision: int,
        body: str,
        by: str,
        *,
        cadence: int | None = None,
        run: int | None = None,
    ) -> Entry:
        with transaction(self.path, write=True) as tx:
            _, obs = _selection(tx, revision)
            if run is None and cadence is None:
                raise CaseError("Attach the note to a cadence, a run or both.")
            if run is not None and tx.get(run, "plan").data["revision"] != revision:
                raise CaseError("The run belongs to a different revision.")
            sample = asdict(obs.sample(cadence)) if cadence is not None else None
            return tx.append(
                "note",
                by,
                {
                    "revision": revision,
                    "input": obs.fingerprint,
                    "metadata": obs.metadata,
                    "sample": sample,
                    "cadence": cadence,
                    "run": run,
                    "text": text(body, "note", 4096),
                },
            )

    def review(
        self,
        run: int,
        field: str,
        value: str,
        reason: str,
        by: str,
        *,
        supersedes: int | None = None,
    ) -> Entry:
        with transaction(self.path, write=True) as tx:
            result = _result(tx, run)
            if result is None:
                raise CaseError("Execute the run before reviewing its result.")
            if field not in ("fit", "host", "label"):
                raise CaseError("Review the fit interpretation, host or label.")
            if supersedes is not None:
                tx.get(supersedes, "review")
            latest = next(
                (
                    e.id
                    for e in reversed(tx.entries)
                    if e.kind == "review" and e.data["run"] == run and e.data["field"] == field
                ),
                None,
            )
            if supersedes != latest:
                raise CaseError("Stale review. Reference the latest review for this run and field.")
            return tx.append(
                "review",
                by,
                {
                    "run": run,
                    "result": result.id,
                    "field": field,
                    "value": text(value, "judgement", 1024),
                    "reason": text(reason, "reason", 2048),
                    "supersedes": supersedes,
                },
            )

    def plan(self, revision: int, window: Window, by: str) -> Entry:
        with transaction(self.path, write=True) as tx:
            _, obs = _selection(tx, revision)
            return tx.append(
                "plan",
                by,
                {
                    "revision": revision,
                    "input": obs.fingerprint,
                    "metadata": obs.metadata,
                    "environment": environment(),
                    **window.manifest(),
                },
            )

    def execute(self, run: int, by: str) -> Entry:
        """Return the first result if a worker has already finished."""
        return self._measure(run, by, replay=False)

    def replay(self, run: int, by: str) -> Entry:
        return self._measure(run, by, replay=True)

    def _measure(self, run: int, by: str, *, replay: bool) -> Entry:
        with transaction(self.path) as tx:
            case_id = tx.get(1).data["case_id"]
            original = _result(tx, run)
            if replay and original is None:
                raise CaseError("Execute the run once before replay.")
            plan = tx.get(run)
            spec = plan.data
            selection, obs = _selection(tx, spec["revision"])
            if obs.fingerprint != spec["input"] or spec["method"] != METHOD:
                raise CaseError("Incompatible method or input for this plan.")
            if original and not replay:
                return original
            window = Window(**spec["parameters"])

        # The investigator can revise the selection while the calculation is running.
        runtime = environment()
        output = compute(obs, selection["mask"], window)
        data: Document = {
            "run": run,
            "revision": spec["revision"],
            "input": obs.fingerprint,
            "output": output,
            "environment": runtime,
        }
        with transaction(self.path, write=True) as tx:
            if (
                tx.get(1).data["case_id"] != case_id
                or tx.get(run) != plan
                or tx.get(spec["revision"]).data != selection
            ):
                raise CaseError("Case or plan changed while computing.")
            current = _result(tx, run)
            if replay:
                if original is None or current != original:
                    raise CaseError("Original result changed while replaying.")
                data.update(
                    original=original.id,
                    comparison=compare(original.data["output"], output, window),
                    environment_changes=changes(original.data["environment"], runtime),
                )
                return tx.append("replay", by, data)
            if current:
                if current.data["output"] != output:
                    raise CaseError("Conflicting result. Replay to inspect the difference.")
                return current
            data.update(environment_changes=changes(spec["environment"], runtime))
            return tx.append("result", by, data)
