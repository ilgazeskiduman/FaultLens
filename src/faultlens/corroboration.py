"""Cross-check a suspected slowdown with a second purchased signal."""

from math import exp, isfinite, log
from uuid import UUID

from . import latency
from .contracts import DistributionSummary, EvidenceRecord, Feature
from .loss import Tail
from .stopping import Rule
from .tabular import Matrix


def rise(record: EvidenceRecord, minimum: int) -> tuple[float, float]:
    s = record.summary
    if (
        record.availability != "observed"
        or not isinstance(s, DistributionSummary)
        or min(s.before_count, s.after_count) < minimum
        or not s.before
        or s.after is None
        or s.peak is None
    ):
        return 0.0, 0.0
    return s.after / s.before, s.peak / s.before


def priority(
    order: tuple[UUID, ...],
    added: tuple[UUID, ...],
    child: UUID | None,
    paid: tuple[EvidenceRecord, ...],
    rule: Rule,
    tail: Tail,
) -> tuple[UUID, Feature] | None:
    """Use only the original seven observations to start a new probe sequence."""
    if not 7 <= len(paid) < 10 or any(r.availability != "observed" for r in paid[:7]):
        return None
    hub, relay = order[:2]
    probe = paid[6]
    if (
        added
        and child is not None
        and probe.query.feature == "latency-90"
        and probe.query.service_id == relay
    ):
        median, peak = rise(probe, tail.minimum)
        if median < rule.median_ratio or peak < tail.peak_multiple:
            return None
        if len(paid) == 7:
            return child, "latency-90"
        if paid[7].query.feature != "latency-90" or paid[7].query.service_id != child:
            return None
        if len(paid) == 8:
            if rise(paid[7], tail.minimum)[1] >= tail.peak_multiple:
                return child, "call-gap"
            return relay, "span-p90"
        return (added[1], "re1_cpu") if len(added) > 1 else (added[0], "call-gap")
    if (
        not added
        and probe.query.feature == "call-gap"
        and paid[0].query.feature == "re1_cpu"
        and not latency.burst(probe, rule)
        and not any(r.query.feature == "span-p90" and r.query.service_id == hub for r in paid[:7])
    ):
        median, peak = rise(paid[0], tail.minimum)
        if median >= rule.median_ratio and peak >= tail.latency_ratio:
            if len(paid) == 7:
                return hub, "span-p90"
            if len(paid) == 8:
                return order[4], "call-gap"
            return relay, "span-p90"
    return None


def adjust(
    nodes: tuple[UUID, ...], paid: tuple[EvidenceRecord, ...], scores: Matrix, tail: Tail
) -> Matrix:
    result = scores.copy()
    if len(paid) >= 8 and paid[6].query.feature == paid[7].query.feature == "latency-90":
        median, peak = rise(paid[7], tail.minimum)
        if peak >= tail.peak_multiple:
            # Replace the median component instead of counting the same channel twice.
            result[nodes.index(paid[7].query.service_id)] += log(peak) - log(max(1.0, median))
    return result


def smooth(logs: tuple[float, ...], mass: float) -> tuple[float, ...]:
    if not logs or not 0 <= mass < 1 or any(not isfinite(x) or x > 0 for x in logs):
        raise ValueError("invalid log probabilities or uniform mass")
    return tuple((1 - mass) * exp(x) + mass / len(logs) for x in logs)
