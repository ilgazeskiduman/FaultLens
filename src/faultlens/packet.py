"""Late hub and sparse probes from observable roles and already paid summaries."""

from math import log, log1p
from uuid import UUID

from . import corroboration, latency, multimodal
from .contracts import BACKUPS, EvidenceRecord, Feature
from .loss import Tail
from .stopping import Rule

type Paid = tuple[EvidenceRecord, ...]
type Key = tuple[UUID, Feature]


def weak(paid: Paid, tail: Tail) -> bool:
    return (
        len(paid) >= 8
        and any(r.availability == "unavailable" for r in paid)
        and all(
            multimodal.cpu_change(r) < log1p(tail.weak_ratio - 1)
            for r in paid[:6]
            if r.query.feature == "re1_cpu" and r.availability == "observed"
        )
    )


def redirect(
    planned: Key,
    order: tuple[UUID, ...],
    added: tuple[UUID, ...],
    paid: Paid,
    rule: Rule,
    tail: Tail,
) -> Key:
    if len(paid) not in (8, 9) or not weak(paid, tail):
        return planned
    hub, relay, sparse = order[:3]
    seen = {(r.query.service_id, r.query.feature): r for r in paid}

    def missing(node: UUID, f: Feature) -> bool:
        r = seen.get((node, f))
        return r is not None and r.availability == "unavailable"

    if added:
        leaf = seen.get((added[0], "call-gap"))
        if len(paid) == 8:
            if leaf and leaf.availability == "unavailable" and (hub, "call-gap") not in seen:
                return hub, "call-gap"
        elif missing(hub, "call-gap") and leaf:
            if leaf.availability == "unavailable":
                return hub, "workload"
            if latency.burst(leaf, rule) and (hub, "span-p90") not in seen:
                return hub, "span-p90"
        elif missing(relay, "latency-90") and (hub, "call-gap") not in seen:
            checks = [r for r in paid[7:] if r.query.feature in ("latency-90", "span-p90")]
            if len(checks) == 2 and all(
                corroboration.rise(r, tail.minimum)[1] < tail.peak_multiple for r in checks
            ):
                return hub, "call-gap"
    elif len(paid) == 9 and missing(sparse, "span-p90"):
        gaps = [r for r in paid if r.query.feature == "call-gap"]
        if (
            gaps
            and not any(latency.burst(r, rule) for r in gaps)
            and not any(
                r.query.feature in ("span-p90", "latency-90")
                and corroboration.rise(r, tail.minimum)[0] >= tail.latency_ratio
                for r in paid
            )
        ):
            return sparse, "socket"
    return planned


def support(paid: Paid, rule: Rule, tail: Tail, maximum: float) -> tuple[UUID, float, str] | None:
    """Return a score floor and a reason, never infer a positive signal from absence."""
    if not weak(paid, tail):
        return None
    last = paid[-1]
    hub = paid[0].query.service_id
    sparse = paid[2].query.service_id
    if last.query.feature in BACKUPS:
        s = last.summary
        if (
            last.availability != "observed"
            or min(s.before_count, s.after_count) < tail.minimum
            or s.before is None
            or s.after is None
            or s.after <= s.before
        ):
            return None
        if last.query.feature == "socket" and s.mad == 0:
            return last.query.service_id, log1p(s.after - s.before), "socket"
        if (
            last.query.feature == "workload"
            and s.before > 0
            and s.after >= rule.median_ratio * s.before
        ):
            return last.query.service_id, log(s.after / s.before), "workload"
        return None
    if len(paid) == 10 and last.query.service_id == hub and last.query.feature == "span-p90":
        leaf, probe = paid[7:9]
        if (
            leaf.query.feature == "call-gap"
            and leaf.query.service_id == paid[5].query.service_id
            and latency.burst(leaf, rule)
            and probe.query.feature == "call-gap"
            and probe.query.service_id == hub
            and probe.availability == "unavailable"
        ):
            median, peak = corroboration.rise(last, tail.minimum)
            if median >= tail.peak_multiple:
                return hub, log(peak), "hub-span"
    if (
        paid[2].availability != "unavailable"
        or maximum >= log(tail.weak_ratio)
        or not any(r.query.feature == "call-gap" for r in paid)
        or any(
            r.query.feature == "span-p90"
            and r.query.service_id != sparse
            and corroboration.rise(r, tail.minimum)[0] >= tail.latency_ratio
            for r in paid
        )
    ):
        return None
    for r in paid[:6]:
        if r.query.service_id == sparse and r.query.feature == "span-p90":
            median, peak = corroboration.rise(r, tail.minimum)
            if median > 1 and peak >= tail.weak_ratio:
                return sparse, log(peak), "sparse-span"
    return None
