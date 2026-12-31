"""Prioritize additional evidence only from the current paid prefix."""

from math import log1p
from uuid import UUID

from . import coverage, multimodal
from .contracts import EvidenceRecord, Feature
from .stopping import Rule


def priority(
    order: tuple[UUID, ...],
    added: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    rule: Rule,
    weak_cpu: float,
    ratio: float,
) -> tuple[UUID, Feature] | None:
    """Return None to use the unchanged Sprint 21 schedule."""
    if len(paid) < 6:
        return None
    cpu = [r for r in paid[:6] if r.query.feature == "re1_cpu"]
    if (
        len(cpu) != 5 + bool(added)
        or any(r.availability != "observed" for r in cpu)
        # Match cpu_change at the exact boundary even when libm rounds log and log1p differently.
        or max(map(multimodal.cpu_change, cpu)) >= log1p(weak_cpu - 1.0)
    ):
        return None
    hub, relay = order[:2]
    if added:
        if len(paid) == 6:
            return relay, "latency-90"
        metric = paid[6]
        s = metric.summary
        confirm = metric.availability != "observed" or (
            s.before is not None and s.after is not None and s.after >= ratio * max(1e-6, s.before)
        )
        if confirm and len(paid) == 7:
            return relay, "span-p90"
        if len(added) > 1 and len(paid) == (8 if confirm else 9):
            return added[1], "re1_cpu"
        # Keep the original burst follow-up even if a CPU query was deferred.
        probes = tuple(r for r in paid[7:] if r.query.feature == "call-gap")
        return coverage.next_query(
            order,
            added[:1],
            paid[:6] + probes,
            minimum=rule.min_trace_seconds,
            after=rule.burst_minimum_after,
            floor=rule.peak_floor_ms,
            ratio=rule.burst_ratio,
        )

    if len(paid) < 7 or paid[6].query.feature != "call-gap":
        return None
    downstream = paid[6]
    after = downstream.summary.after
    if after is None or after <= rule.peak_floor_ms or not burst(downstream, rule):
        return None
    if len(paid) == 7:
        return hub, "call-gap"
    if burst(paid[7], rule):
        return (hub, "latency-90") if len(paid) == 8 else (hub, "span-p90")
    return (order[4], "call-gap") if len(paid) == 8 else (relay, "span-p90")


def burst(record: EvidenceRecord, rule: Rule) -> bool:
    return (
        coverage.burst(
            record,
            rule.min_trace_seconds,
            rule.burst_minimum_after,
            rule.peak_floor_ms,
            rule.burst_ratio,
        )
        > 0
    )
