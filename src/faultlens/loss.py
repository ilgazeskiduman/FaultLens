"""Explore shared downstream calls and supported span peaks on paid records."""

from dataclasses import dataclass
from math import log, log1p
from uuid import UUID

from . import adaptive, latency, multimodal
from .contracts import DistributionSummary, EvidenceRecord, Feature
from .stopping import Rule
from .tabular import Matrix


@dataclass(frozen=True, slots=True)
class Tail:
    peak_multiple: float
    span_floor_ms: float
    cap_ratio: float
    weak_ratio: float
    latency_ratio: float
    minimum: int


def shared_terminal(order: tuple[UUID, ...], roles: dict[UUID, adaptive.Role]) -> UUID | None:
    """Only consider terminal roles already covered by the initial CPU plan."""
    common = roles[order[0]].regular & roles[order[1]].regular
    candidates = [n for n in order[2:5] if n in common and not roles[n].outgoing]
    return candidates[0] if len(candidates) == 1 else None


def priority(
    order: tuple[UUID, ...],
    added: tuple[UUID, ...],
    child: UUID | None,
    paid: tuple[EvidenceRecord, ...],
    rule: Rule,
    tail: Tail,
) -> tuple[UUID, Feature] | None:
    if child is None or not added or len(paid) < 7:
        return None
    initial = paid[:7]
    cpu = [r for r in initial if r.query.feature == "re1_cpu"]
    if any(r.availability != "observed" for r in cpu):
        return None
    latest = initial[-1]
    relay = latest.query.feature == "latency-90" and latest.query.service_id == order[1]
    if relay:
        s = latest.summary
        if (
            latest.availability != "observed"
            or not isinstance(s, DistributionSummary)
            or s.after is None
            or s.before is None
            or s.peak is None
            or s.after < tail.latency_ratio * max(1e-6, s.before)
            or s.peak <= tail.peak_multiple * s.after
        ):
            return None
    elif len(cpu) == 7:
        leader = max(cpu, key=multimodal.cpu_change)
        s = leader.summary
        if (
            leader.query.service_id not in order[3:5] + added
            or s.before is None
            or s.after is None
            or s.before - s.after < tail.weak_ratio - 1
        ):
            return None
    else:
        return None
    if len(paid) == 7:
        return child, "call-gap"
    if relay:
        if len(paid) == 8 and not latency.burst(paid[7], rule):
            return order[1], "span-p90"
        if len(added) > 1 and not any(
            r.query.service_id == added[1] and r.query.feature == "re1_cpu" for r in paid
        ):
            return added[1], "re1_cpu"
    if len(paid) == 8 or paid[8].query.feature != "call-gap":
        return added[0], "call-gap"
    if latency.burst(paid[8], rule):
        return order[0], "call-gap"
    return next(n for n in order[3:5] if n != child), "call-gap"


def adjust(
    nodes: tuple[UUID, ...], paid: tuple[EvidenceRecord, ...], scores: Matrix, tail: Tail
) -> Matrix:
    """Bound the contribution of rare long spans to otherwise weak rankings."""
    result = scores.copy()
    if scores.max() >= log1p(tail.weak_ratio - 1):
        return result
    observed = {
        r.query.service_id
        for r in paid
        if r.query.feature == "re1_cpu" and r.availability == "observed"
    }
    for r in paid:
        if (
            r.query.feature != "span-p90"
            or r.availability != "observed"
            or r.query.service_id not in observed
        ):
            continue
        s = r.summary
        if (
            not isinstance(s, DistributionSummary)
            or min(s.before_count, s.after_count) < tail.minimum
            or s.after is None
            or s.before is None
            or s.peak is None
            or s.after <= s.before
        ):
            continue
        threshold = max(tail.span_floor_ms, tail.peak_multiple * s.after)
        if s.peak > threshold:
            result[nodes.index(r.query.service_id)] += log(min(tail.cap_ratio, s.peak / threshold))
    return result
