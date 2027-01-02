"""Paired evaluation of relay purchases and late ranking reversals."""

import json
from collections import Counter
from pathlib import Path

from . import recovery_eval, validation
from .benchmark import Row

CONFIG_HASH = "7deaea414364fc041a5877fe23e033fe276b842264f3881aae7402375564d362"
REFERENCE = Path("docs/examples/recovery.json")


def protocol() -> Row:
    p = Path("configs/guard.json")
    if validation.fingerprint(p) != CONFIG_HASH:
        raise ValueError("guard protocol drift")
    cfg = json.loads(p.read_bytes())
    if (
        cfg["recovery_sha256"] != recovery_eval.CONFIG_HASH
        or validation.fingerprint(REFERENCE) != cfg["recovery_reference_sha256"]
    ):
        raise ValueError("recovery reference drift")
    return {**recovery_eval.protocol(), **cfg}


def totals(part: list[Row]) -> Row:
    return dict(
        observations=len(part),
        control=sum(r["stable_top1"] for r in part),
        acquisition=sum(r["acquisition_top1"] for r in part),
        guard=sum(r["new_stable_top1"] for r in part),
    )


def transitions(part: list[Row], previous: list[Row]) -> Row:
    """Compare only matched incidents, graph views and masks across adjacent caps."""
    index = {(r["incident_id"], r["seed"]): r for r in previous}
    keys = [(r["incident_id"], r["seed"]) for r in part]
    if len(keys) != len(set(keys)) or len(index) != len(previous) or set(keys) != index.keys():
        raise ValueError("unmatched reversal cohort")
    result: Row = {}
    for name, field in (
        ("control", "stable_top1"),
        ("acquisition", "acquisition_top1"),
        ("guard", "new_stable_top1"),
    ):
        delta = [r[field] - index[k][field] for r, k in zip(part, keys, strict=True)]
        result[name] = dict(gains=delta.count(1), losses=delta.count(-1))
    return result


def summarize(rows: list[Row], cfg: Row) -> Row:
    # Control fields refer to the previous candidate, now the first acquisition arm.
    result = recovery_eval.summarize(rows, cfg)
    for metric, change in zip(result["metrics"], result["changes"], strict=True):
        cohort = [
            r for r in rows if r["split"] == metric["split"] and r["scenario"] == metric["scenario"]
        ]
        cap = metric["budget"]
        part = [r for r in cohort if r["budget"] == cap]
        metric["acquisition_top1"] = sum(r["acquisition_top1"] for r in part)
        metric["retained"] = sum(r["retained"] is not None for r in part)
        change["reasons"] = dict(Counter(r["retained"] for r in part if r["retained"]))
        change["systems"] = {
            s: totals([r for r in part if r["system"] == s])
            for s in sorted({r["system"] for r in part})
        }
        order = [r for r in part if r["service"] == "ts-order-service" and r["fault"] == "mem"]
        if order:
            change["order_memory"] = totals(order)
        if cap > min(cfg["budgets"]):
            change["transitions"] = transitions(part, [r for r in cohort if r["budget"] == cap - 1])
    return result


def run_guard(out: Path, fetch: bool = False) -> Row:
    return recovery_eval.run_paired(out, fetch, protocol(), CONFIG_HASH, "guard", summarize)
