"""Fit an explicitly paired comparison without loading the held-out sample."""

import platform
import tempfile
from collections.abc import Callable
from functools import partial
from pathlib import Path

import numpy as np

from . import orbital_net as net
from .evidence import CaseError, Document, decode, encode, fields, read_input
from .job_plan import fingerprint
from .orbital_data import FAMILIES, Study
from .pixel_inputs import Array
from .storage import check_directory, write_private

FORMAT = "orbital-model/1"
PAIR = ["local", "orbit"]
PROBES = ("signal", "mission", "cadence")


def implementation() -> str:
    return fingerprint(
        [
            FORMAT,
            np.__version__,
            platform.python_version(),
            platform.machine(),
            *(
                Path(__file__).with_name(name + ".py").read_text(encoding="utf-8")
                for name in ("orbital_data", "orbital_net", "orbital_fit")
            ),
        ]
    )


def split(study: Study, role: str, view: str = "nominal") -> tuple[list[Document], list[Document]]:
    indices = [
        i
        for i, m in enumerate(study.info)
        if m["role"] == role and study.views[view][i]["supported"]
    ]
    return [study.views[view][i] for i in indices], [study.info[i] for i in indices]


def enough(info: list[Document]) -> bool:
    return all(len({m["group"] for m in info if m["label"] == y}) >= 3 for y in (0, 1))


def probe_label(meta: Document, question: str) -> int | None:
    if question == "mission":
        return int(meta["mission"] == "TESS")
    if meta["mission"] != "TESS":
        return None
    if question == "cadence":
        return int(meta["cadence"] <= 300)
    label: int | None = meta["label"]
    return label


def embeddings(batch: list[Document], weights: net.Weights) -> Array:
    return net.encode_batch(net.windows(batch, PAIR), weights)[0]


def probes(batch: list[Document], info: list[Document], weights: net.Weights) -> Document:
    matrix = embeddings(batch, weights)
    classifiers: Document = {}
    for question in PROBES:
        labels = [probe_label(m, question) for m in info]
        if any(
            len({r["group"] for r, label in zip(info, labels, strict=True) if label == v}) < 3
            for v in (0, 1)
        ):
            continue
        keep = [i for i, label in enumerate(labels) if label is not None]
        x = matrix[keep]
        y = np.array([labels[i] for i in keep], dtype=float)
        mass = net.equal_mass([info[i]["group"] for i in keep])
        center = mass @ x
        x = x - center
        weighted = x.T * mass
        coef = np.linalg.solve(weighted @ x + 0.01 * np.eye(x.shape[1]), weighted @ (y - mass @ y))
        classifiers[question] = dict(center=center.tolist(), coef=coef.tolist())
    return dict(weights=serialize(weights), classifiers=classifiers)


def serialize(weights: net.Weights) -> Document:
    return {k: v.tolist() for k, v in weights.items()}


def fit(study: Study, cache: Path | None = None) -> tuple[Document, list[str]]:
    target, info = split(study, "target")
    source, original = split(study, "source")
    pool, pool_info = split(study, "unlabelled")
    if not enough(info):
        raise CaseError("Use three supported target groups per class or more.")
    reused = []
    engine = implementation()

    def stage(name: str, compute: Callable[[], Document]) -> Document:
        if cache is None:
            return compute()
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        check_directory(cache)
        key = fingerprint([engine, study.key, name])
        path = cache / (key + ".json")
        if path.exists():
            content = fields(decode(read_input(path)), {"value", "checksum"})
            if content["checksum"] != fingerprint([key, content["value"]]):
                raise CaseError("Damaged fit checkpoint. Select a new cache.")
            reused.append(name)
            value: Document = content["value"]
            return value
        value = compute()
        payload = encode(dict(value=value, checksum=fingerprint([key, value])))
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            tmp = Path(directory) / "stage.json"
            write_private(tmp, payload)
            tmp.replace(path)
        return value

    def model(
        kinds: list[str],
        families: list[str],
        *,
        epochs: int = net.EPOCHS,
        initial: net.Weights | None = None,
        coarse: bool = False,
    ) -> Document:
        batch = split(study, "target", "coarse")[0] if coarse else target
        params, spec = net.learn(batch, info, kinds, families, study.seed, initial, epochs)
        return dict(**spec, weights=serialize(params), coarse=coarse)

    models: Document = {}
    for key, kinds in (("local", ["local"]), ("orbit", ["orbit"]), ("paired", PAIR)):
        models[key] = stage(key, partial(model, kinds, []))
    models["coarse"] = stage("coarse", lambda: model(PAIR, [], coarse=True))
    models["fusion"] = stage("fusion", lambda: model(PAIR, list(FAMILIES)))
    for family in FAMILIES:
        name = "without_" + family
        keep = [f for f in FAMILIES if f != family]
        models[name] = stage(name, partial(model, PAIR, keep))
    models["longer"] = stage("longer", lambda: model(PAIR, [], epochs=2 * net.EPOCHS))
    history: Document = {}
    unavailable: Document = {}
    if enough(original):

        def transfer() -> Document:
            params, stats = net.learn(source, original, PAIR, [], study.seed)
            return dict(result=model(PAIR, [], initial=params), source=stats)

        adapt = stage("transfer", transfer)
        models["transfer"] = adapt["result"]
        history["source"] = adapt["source"]
    else:
        unavailable["transfer"] = "Fewer than three supported Kepler groups per class."
    readouts = {"random": probes(source + target, original + info, net.initialize(study.seed))}
    if len({r["group"] for r in pool_info}) >= 4:

        def masked() -> Document:
            encoder, metrics = net.pretrain(pool, study.seed)
            return dict(
                result=model(PAIR, [], initial=encoder),
                probe=probes(source + target, original + info, encoder),
                reconstruction=metrics,
            )

        pre = stage("masked", masked)
        models["masked"] = pre["result"]
        history["reconstruction"] = pre["reconstruction"]
        readouts["masked"] = pre["probe"]
    else:
        unavailable["masked"] = "Fewer than four supported unlabelled groups."
    counts = {}
    for role, used in [("target", info), ("source", original), ("unlabelled", pool_info)]:
        counts[role] = dict(
            groups=len({r["group"] for r in used}),
            used=len(used),
            supplied=sum(r["role"] == role for r in study.info),
        )
    result = dict(
        version=FORMAT,
        engine=engine,
        source=study.source,
        development=study.key,
        capacity=study.capacity,
        seed=study.seed,
        history=history,
        unavailable=unavailable,
        counts=counts,
        models=models,
        probes=readouts,
        exclusions=sorted(study.exclusions),
    )
    return dict(model=result, checksum=fingerprint(result)), reused
