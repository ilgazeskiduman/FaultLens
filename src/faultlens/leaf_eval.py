"""Paired Sprint 31 control and late leaf timing under matched channel masks."""

import json
from collections import Counter
from pathlib import Path

from . import guard_eval, packet_eval, recovery_eval, validation
from .benchmark import Row
from .contracts import digest

CONFIG_HASH = "eac1581042cc7ee8b44078dedf1365c550a6fd65f45711865075784f21ea1ee5"
RELATIVE_HASH = "df21ee149888a3faf47ac10a883c55a4b83f948952c3a70c663fe3d8d214184b"
REFERENCE = Path("docs/examples/packet.json")


def protocol() -> Row:
    path = Path("configs/leaf.json")
    if validation.fingerprint(path) != CONFIG_HASH:
        raise ValueError("leaf protocol drift")
    cfg = json.loads(path.read_bytes())
    if (
        cfg["packet_sha256"] != packet_eval.CONFIG_HASH
        or validation.fingerprint(REFERENCE) != cfg["packet_reference_sha256"]
    ):
        raise ValueError("packet reference drift")
    return {**packet_eval.protocol(), **cfg}


def relative_protocol() -> Row:
    path = Path("configs/leaf-relative.json")
    if validation.fingerprint(path) != RELATIVE_HASH:
        raise ValueError("relative protocol drift")
    cfg = json.loads(path.read_bytes())
    if (
        cfg["leaf_sha256"] != CONFIG_HASH
        or validation.fingerprint(Path("docs/examples/leaf.json")) != cfg["leaf_reference_sha256"]
    ):
        raise ValueError("leaf reference drift")
    return {**protocol(), **cfg}


def outcomes(part: list[Row], previous: dict[tuple[str, int], Row]) -> Row:
    delta = [r["new_stable_top1"] - r["stable_top1"] for r in part]
    return dict(
        observations=len(part),
        control=sum(r["stable_top1"] for r in part),
        acquisition=sum(r["acquisition_top1"] for r in part),
        leaf=sum(r["new_stable_top1"] for r in part),
        gains=delta.count(1),
        losses=delta.count(-1),
        redirects=sum(r["changed"] for r in part),
        available=sum(r["redirect_available"] for r in part),
        without_span=sum(
            (previous[r["incident_id"], r["seed"]] if r["changed"] else r)["new_stable_top1"]
            for r in part
        ),
    )


def summarize(rows: list[Row], cfg: Row) -> Row:
    if "leaf_traces" in cfg and digest([r["new_audit_hash"] for r in rows]) != cfg["leaf_traces"]:
        raise ValueError("leaf purchases changed")
    result = recovery_eval.summarize(rows, cfg)
    for change in result["changes"]:
        cohort = [
            r for r in rows if r["split"] == change["split"] and r["scenario"] == change["scenario"]
        ]
        cap = change["budget"]
        part = [r for r in cohort if r["budget"] == cap]
        previous = [r for r in cohort if r["budget"] == cap - 1]
        index = {(r["incident_id"], r["seed"]): r for r in previous}
        if cap > min(cfg["budgets"]):
            shifts = guard_eval.transitions(part, previous)
            shifts["leaf"] = shifts.pop("guard")
            change["transitions"] = shifts
        change["outcomes"] = outcomes(part, index)
        change["support"] = dict(Counter(r["supported"] for r in part if r["supported"]))
        change["systems"] = {
            s: outcomes([r for r in part if r["system"] == s], index)
            for s in sorted({r["system"] for r in part})
        }
        email = [
            r for r in part if r["service"] == "emailservice" and r["fault"] in ("cpu", "socket")
        ]
        change["email"] = {
            f: outcomes([r for r in email if r["fault"] == f], index)
            for f in sorted({r["fault"] for r in email})
        }
        change["other"] = outcomes([r for r in part if r not in email], index)
        change["packet_loss"] = outcomes([r for r in part if r["fault"] == "loss"], index)
    return result


def run_leaf(out: Path, fetch: bool = False, *, relative: bool = False) -> Row:
    if relative:
        return recovery_eval.run_paired(
            out, fetch, relative_protocol(), RELATIVE_HASH, "leaf", summarize
        )
    return recovery_eval.run_paired(out, fetch, protocol(), CONFIG_HASH, "leaf", summarize)
