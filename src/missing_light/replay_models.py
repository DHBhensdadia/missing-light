"""Train comparison methods on dated references only. No aggregation of their scores."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .class_models import increment, probabilities, train
from .event_sequence import loss
from .evidence import CaseError, Document, decode, fields, read_input
from .job_plan import fingerprint
from .orbital_net import Weights, adam, logistic
from .pixel_inputs import Array
from .replay_features import MORPH, Archive, domain, extract, features, pixel_path
from .replay_inputs import SOURCES, snapshot

LEGACY = "model-replay/1"
FORMAT = "model-replay/2"
ARMS = ("box", "disk", "tree", "neural", *SOURCES)


def flux_vector(row: Document, kind: str) -> Array:
    d = row["fit"]

    def template(name: str) -> list[float]:
        t = d[name]
        return [
            float(np.log(t["depth_ppm"])),
            float(np.log(t["snr"])),
            float(np.log1p(t["residual"])),
            t["stretch"],
            float(t["kind"] == "limb"),
        ]

    if kind in ("box", "disk"):
        return np.array(template(kind))
    return np.asarray(
        np.r_[features(d)[: len(MORPH)], template("box"), template("disk")], dtype=float
    )


def vector(row: Document, kind: str, offset: float | None = None) -> Array:
    flux = flux_vector(row, kind)
    if kind == "pixels":
        x = pixel_path(row[kind])[2]["offset"] if offset is None else offset
        return np.append(flux, np.log1p(x))
    if kind == "repeat":
        p = row[kind]
        original = row["fit"]["disk"]
        joint = np.hypot(p["error_ppm"], original["error_ppm"])
        return np.asarray(
            np.r_[
                flux,
                np.arcsinh(p["depth_ppm"] / p["error_ppm"]),
                np.log1p(abs(p["depth_ppm"] - original["depth_ppm"]) / joint),
            ],
            dtype=float,
        )
    if kind == "resolved":
        return np.append(flux, np.arcsinh(row[kind]["contrast_sigma"]))
    return flux


def enough(rows: list[Document]) -> bool:
    return all(
        sum(r["label"]["value"] == label for r in rows) >= 6 for label in ("negative", "positive")
    )


def logistic_fit(x: Array, y: Array) -> Array:
    """Ridge logistic readout for each profiled template."""
    coef = np.zeros(x.shape[1])
    for _ in range(25):
        p = logistic(x @ coef)
        hessian = (x.T * (p * (1 - p))) @ x + np.eye(len(coef))
        step = np.linalg.solve(hessian, x.T @ (p - y) + coef)
        coef -= step
        if np.linalg.norm(step) < 1e-8:
            break
    return coef


@dataclass
class Method:
    kind: str
    center: Array
    scale: Array
    model: Document

    @classmethod
    def build(cls, kind: str, rows: list[Document], seed: int) -> "Method":
        raw = np.stack([vector(r, kind) for r in rows])
        center = raw.mean(0)
        scale = np.maximum(raw.std(0), 1e-6)
        x = np.column_stack((np.clip((raw - center) / scale, -6, 6), np.ones(len(rows))))
        y = np.array([float(r["label"]["value"] == "positive") for r in rows])
        model: Document
        if kind in ("box", "disk"):
            model = dict(coef=logistic_fit(x, y).tolist())
        elif kind == "neural":
            rng = np.random.default_rng(seed)
            weights: Weights = dict(
                filters=rng.normal(0, 0.12, (x.shape[1], 10)),
                readout=rng.normal(0, 0.1, 10),
                bias=np.zeros(1),
            )
            a: Weights = {}
            b: Weights = {}
            for i in range(1, 81):
                _, grads = loss(x, y, weights)
                adam(weights, grads, a, b, i)
            model = {k: v.tolist() for k, v in weights.items()}
        else:
            model = train(x, y, 2, "natural", seed, "replay", None)
        return cls(kind, center, scale, model)

    def score(self, raw: Array) -> Array:
        m = self.model
        x = np.column_stack((np.clip((raw - self.center) / self.scale, -6, 6), np.ones(len(raw))))
        if self.kind in ("box", "disk"):
            return logistic(x @ np.array(m["coef"]))
        if self.kind == "neural":
            return logistic(
                np.tanh(x @ np.array(m["filters"])) @ np.array(m["readout"]) + m["bias"][0]
            )
        z = np.tile(np.log(m["prior"]), (len(x), 1))
        for tree in m["trees"]:
            z += increment(tree, x, 2)
        return probabilities(z)[:, 1]

    def predict(self, rows: list[Document]) -> Array:
        return self.score(np.stack([vector(r, self.kind) for r in rows]))


def apply_source(
    kind: str, training: list[Document], queries: list[Document], seed: int
) -> Document:
    eligible = [r for r in training if r[kind] is not None]
    common = [r for r in queries if r.get("fit") and r[kind] is not None]
    meta: Document = dict(
        trained=len(eligible),
        available=len(common),
        positives=sum(r["label"]["value"] == "positive" for r in eligible),
    )
    if not enough(eligible):
        return dict(**meta, reason="Need six references of each class with this measurement.")
    if not common:
        return dict(**meta, reason="No supported query with this measurement.")
    models = {k: Method.build(k, eligible, seed) for k in ("tree", "neural", kind)}
    scores = {k: model.predict(common) for k, model in models.items()}
    paths = [pixel_path(r[kind]) for r in common] if kind == "pixels" else []
    if paths:
        matrix = np.stack(
            [
                vector(row, kind, p["offset"])
                for row, path in zip(common, paths, strict=True)
                for p in path
            ]
        )
        changes = models[kind].score(matrix).reshape(len(common), -1)
    for i, r in enumerate(common):
        panel = {k: float(values[i]) for k, values in scores.items()}
        r["matched"][kind] = panel
        r["scores"][kind] = panel[kind]
        if paths:
            r["sweep"] = [
                dict(p, score=float(s), delta=float(s - panel[kind]))
                for p, s in zip(paths[i], changes[i], strict=True)
            ]
    return dict(**meta, reference=fingerprint(sorted(r["id"] for r in eligible)))


def evidence(r: Document) -> Document:
    flux = set(r["flux"]["roots"])
    ancestry: Document = {k: sorted(flux) for k in ARMS if k not in SOURCES}
    added: Document = {}
    for name in SOURCES:
        if r[name] is not None:
            roots = set(r[name]["roots"])
            added[name] = dict(shared=sorted(roots & flux), new=sorted(roots - flux))
            ancestry[name] = sorted(roots | flux)
    return dict(ancestry=ancestry, added=added)


def freeze(path: Path, *, version: str = FORMAT) -> Document:
    if version not in (LEGACY, FORMAT):
        raise CaseError("Unknown replay algorithm.")
    study = snapshot(path)
    seed = study["seed"]
    references = []
    queries = []
    used = set()
    for r in sorted(study["records"], key=lambda row: row["id"]):
        r["fit"] = extract(r, legacy=version == LEGACY)
        for kind in ("flux", *SOURCES):
            if r[kind] is not None:
                used.update(r[kind]["roots"])
        if r["label"] is not None:
            if r["fit"]:
                references.append(r)
        else:
            r.update(domain=domain(r), scores={}, matched={}, sweep=[], **evidence(r))
            queries.append(r)
    train_rows = [r for r in references if r["label"]["value"] != "ambiguous"]
    if not enough(train_rows):
        raise CaseError("Need six supported references per binary class by the cutoff.")
    library = Archive(train_rows, references)
    supported = [r for r in queries if r["fit"]]
    for r in supported:
        r["support"] = library.compare(r["fit"])
    if supported:
        for kind in ("box", "disk", "tree", "neural"):
            model = Method.build(kind, train_rows, seed)
            for r, score in zip(supported, model.predict(supported), strict=True):
                r["scores"][kind] = float(score)
    methods = {k: apply_source(k, train_rows, queries, seed) for k in SOURCES}
    for row in queries:
        flags = {k: s >= 0.5 for k, s in row["scores"].items()}
        row["disagreement"] = len(set(flags.values())) > 1
        if not row["fit"]:
            row["support"] = dict(abstain=True, reason="Insufficient shape or exposure support.")
        row["decision"] = None if row["support"]["abstain"] else flags["tree"]
    data = dict(
        version=version,
        **{k: v for k, v in study.items() if k != "records"},
        roots=sorted(fingerprint(x) for x in used),
        cases=queries,
        arms=methods,
        scale=library.scale.tolist(),
        limit=library.cut,
        trained=len(train_rows),
        ambiguous=len(references) - len(train_rows),
        excluded=len(study["records"]) - len(queries) - len(references),
    )
    return dict(record=data, checksum=fingerprint(data))


def restore(path: Path) -> Document:
    wrapper = fields(decode(read_input(path)), {"record", "checksum"})
    record = wrapper["record"]
    if (
        not isinstance(record, dict)
        or record.get("version") not in (LEGACY, FORMAT)
        or fingerprint(record) != wrapper["checksum"]
    ):
        raise CaseError("Frozen replay checksum or version mismatch.")
    return record
