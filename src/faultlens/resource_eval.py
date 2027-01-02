"""Paired recovery of sparse memory and downstream CPU under fixed channel masks."""

import json
from collections import Counter
from pathlib import Path

from . import guard_eval, leaf_eval, recovery_eval, validation
from .benchmark import Row

CONFIG_HASH = "09457bbe477b6ff67df72c0637c0b749d0e16168a5a0a490df257ac325ae4b87"
REFERENCE = Path("docs/examples/leaf-relative.json")
TARGETS = {"auth_memory": ("ts-auth-service", "mem"), "route_cpu": ("ts-route-service", "cpu")}


def protocol() -> Row:
    path = Path("configs/resource.json")
    if validation.fingerprint(path) != CONFIG_HASH:
        raise ValueError("resource protocol drift")
    cfg = json.loads(path.read_bytes())
    if (
        cfg["relative_sha256"] != leaf_eval.RELATIVE_HASH
        or validation.fingerprint(REFERENCE) != cfg["relative_reference_sha256"]
    ):
        raise ValueError("relative reference drift")
    return {**leaf_eval.relative_protocol(), **cfg}


def outcomes(rows: list[Row]) -> Row:
    delta = [r["new_stable_top1"] - r["stable_top1"] for r in rows]
    return dict(
        observations=len(rows),
        control=sum(r["stable_top1"] for r in rows),
        acquisition=sum(r["acquisition_top1"] for r in rows),
        resource=sum(r["new_stable_top1"] for r in rows),
        gains=delta.count(1),
        losses=delta.count(-1),
        probes=dict(Counter(r["probe"] for r in rows if r["probe"])),
        available=sum(r["redirect_available"] for r in rows),
        without_memory=sum(
            r["acquisition_top1"] if r["probe"] == "memory" else r["new_stable_top1"] for r in rows
        ),
    )


def groups(part: list[Row]) -> Row:
    targets = {
        name: outcomes([r for r in part if (r["service"], r["fault"]) == key])
        for name, key in TARGETS.items()
    }
    other = [r for r in part if (r["service"], r["fault"]) not in TARGETS.values()]
    return dict(
        outcomes=outcomes(part),
        targets=targets,
        other=outcomes(other),
        support=dict(Counter(r["supported"] for r in part if r["supported"])),
        systems={
            s: outcomes([r for r in part if r["system"] == s])
            for s in sorted({r["system"] for r in part})
        },
    )


def summarize(rows: list[Row], cfg: Row) -> Row:
    result = recovery_eval.summarize(rows, cfg)
    for change in result["changes"]:
        cohort = [
            r for r in rows if r["split"] == change["split"] and r["scenario"] == change["scenario"]
        ]
        cap = change["budget"]
        part = [r for r in cohort if r["budget"] == cap]
        change.update(groups(part))
        if cap > min(cfg["budgets"]):
            shifts = guard_eval.transitions(part, [r for r in cohort if r["budget"] == cap - 1])
            shifts["resource"] = shifts.pop("guard")
            change["transitions"] = shifts
    return result


def run_resource(out: Path, fetch: bool = False) -> Row:
    return recovery_eval.run_paired(out, fetch, protocol(), CONFIG_HASH, "resource", summarize)
