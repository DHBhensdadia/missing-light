"""Prepare correlated event moments from an independently observed pixel study."""

from pathlib import Path

import numpy as np

from .challenge_inputs import Study, _visit
from .evidence import CaseError, Document
from .localize_images import contrast, profile
from .pixel_inputs import load
from .pixel_scene import model
from .pixel_series import measure
from .reference import identifier


def moments(path: Path, name: str) -> Document:
    identifier(name)
    s = load(path)
    p, ref, cov, inside = measure(s)
    scene = model(s, p, ref, cov, inside, 2016)
    c = contrast(s, inside, None) if p["apertures"] else None
    if c is None or p["tracks"]:
        raise CaseError("Require supported stationary pixel photometry.")
    if c.audit["motion"] == "unavailable" or c.audit["extrapolation"]:
        raise CaseError("Pointing outside control support.")
    field = scene["stars"]
    target = field[0]["id"]
    if not s.info["simulated"] and target != "TIC:" + str(s.info["identity"]["TICID"]):
        raise CaseError("Match the scene target to the TESS identifier.")
    mask = s.masks[0][c.valid]
    yy, xx = np.nonzero(s.masks[0])
    coords = np.column_stack([xx, yy])
    before = c.reference[mask]
    after = before - c.loss[mask]
    if min(before.sum(), after.sum()) <= 0:
        raise CaseError("Require positive aperture totals.")
    origin = before @ coords / before.sum()
    center = after @ coords / after.sum()
    observed = [float(1e6 * (1 - after.sum() / before.sum())), *(1000 * (center - origin)).tolist()]
    # Differentiate both observables with respect to the SAME signed lost
    # pixel fluxes. Condition on the predicted reference and pointing.
    jac = np.column_stack(
        [np.full(len(xx), 1e6 / before.sum()), 1000 * (center - coords) / after.sum()]
    )
    basis = jac * c.noise[mask, None]
    covariance = basis.T @ basis
    inputs = scene["inputs"]
    xy = np.array([[a["x"], a["y"]] for a in field]) + c.shift
    shapes = profile(c.valid.shape, xy, inputs["sigma"])[:, s.masks[0]]
    response = {}
    for a, g in zip(field, shapes, strict=True):
        if g.sum() < 1e-10:
            raise CaseError("A catalogue entry has no measurable response in this mask.")
        rate = 10 ** (0.4 * (inputs["zero_point"] - a["mag"])) * g.sum()
        response[a["id"]] = [float(rate), *(g @ coords / g.sum()).tolist()]
    row = dict(
        visit=name,
        sector=s.info["identity"]["SECTOR"],
        mask="Pipeline",
        mid_jd=s.info["mid_jd"],
        observed=observed,
        covariance=covariance.tolist(),
        response=response,
    )
    _visit(row, sorted(response), True)
    return dict(
        version="aperture-moments/1",
        target=target,
        band="T",
        simulated=s.info["simulated"],
        source=s.info["study"],
        pixels=s.info["sha256"],
        training=row,
        audit=c.audit,
        missing_motion=[a["id"] for a in field if a["motion_missing"]],
        model_to_measured=float(sum(x[0] for x in response.values()) / before.sum()),
    )


def pixel_visit(study: Study, record: Document) -> Document:
    from .challenge_inputs import IDENTITY, reveal

    train = record["training"]
    summary = {k: record[k] for k in ("target", "band", "simulated", "source")}
    summary.update({k: train[k] for k in IDENTITY | {"observed"}})
    index, _, _ = reveal(study, summary)
    # Compare ellipsoids in their natural units. A narrower observed error
    # leaves the original design conservative. Never shrink it after reveal.
    predicted = study.designs[index].covariance
    inverse = np.linalg.inv(np.linalg.cholesky(predicted))
    variance = inverse @ np.array(train["covariance"]) @ inverse.T
    if np.linalg.eigvalsh(variance)[-1] > 1.000001:
        raise CaseError("Pixel uncertainty exceeds the frozen precision budget.")
    return summary
