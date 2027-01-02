"""Matched packet-loss localization and sensitivity to unavailable backup probes."""

import json
from collections import Counter
from pathlib import Path

from . import guard_eval, recovery_eval, validation
from .benchmark import Row

CONFIG_HASH = "6ec80a8dd351c978d5aa24fd5206dd85da1846325b6f798712418a53151c147b"
REFERENCE = Path("docs/examples/guard.json")


def protocol() -> Row:
    path = Path("configs/packet.json")
    if validation.fingerprint(path) != CONFIG_HASH:
        raise ValueError("packet protocol drift")
    cfg = json.loads(path.read_bytes())
    if (
        cfg["guard_sha256"] != guard_eval.CONFIG_HASH
        or validation.fingerprint(REFERENCE) != cfg["guard_reference_sha256"]
    ):
        raise ValueError("guard reference drift")
    return {**guard_eval.protocol(), **cfg}


def outcomes(rows: list[Row], probability: float) -> Row:
    if not 0 <= probability <= 1:
        raise ValueError("invalid outage probability")
    before = sum(r["stable_top1"] for r in rows)
    after = sum(r["new_stable_top1"] for r in rows)
    withheld = sum(r["without_backup"] for r in rows)
    return dict(
        observations=len(rows),
        control=before,
        acquisition=sum(r["acquisition_top1"] for r in rows),
        packet=after,
        gains=sum(r["new_stable_top1"] > r["stable_top1"] for r in rows),
        losses=sum(r["new_stable_top1"] < r["stable_top1"] for r in rows),
        without_backup=withheld,
        expected_hits=after + probability * (withheld - after),
    )


def summarize(rows: list[Row], cfg: Row) -> Row:
    result = recovery_eval.summarize(rows, cfg)
    probability = cfg["backup_loss_probability"]
    result["backup_loss_probability"] = probability
    for metric, change in zip(result["metrics"], result["changes"], strict=True):
        cohort = [
            r for r in rows if r["split"] == metric["split"] and r["scenario"] == metric["scenario"]
        ]
        cap = metric["budget"]
        part = [r for r in cohort if r["budget"] == cap]
        change["outcomes"] = outcomes(part, probability)
        change["backups"] = dict(Counter(r["backup"] for r in part if r["backup"]))
        change["support"] = dict(Counter(r["supported"] for r in part if r["supported"]))
        change["by_system"] = {
            s: outcomes([r for r in part if r["system"] == s], probability)
            for s in sorted({r["system"] for r in part})
        }
        loss = [r for r in part if r["fault"] == "loss"]
        change["packet_loss"] = {
            s: outcomes([r for r in loss if r["service"] == s], probability)
            for s in sorted({r["service"] for r in loss})
        }
        if cap > min(cfg["budgets"]):
            shifts = guard_eval.transitions(part, [r for r in cohort if r["budget"] == cap - 1])
            shifts["packet"] = shifts.pop("guard")
            change["transitions"] = shifts
    return result


def run_packet(out: Path, fetch: bool = False) -> Row:
    return recovery_eval.run_paired(out, fetch, protocol(), CONFIG_HASH, "packet", summarize)
