"""Limit correlated caller evidence without freezing a diagnosis or changing purchases."""

from dataclasses import dataclass
from math import log
from uuid import UUID

from . import corroboration, latency, loss, stopping
from .contracts import DependencyEdge, EvidenceRecord
from .tabular import Matrix


@dataclass(frozen=True)
class Limit:
    step: int
    caller: UUID
    callee: UUID
    span_id: str
    gap_id: str
    deficit: float
    removed: float

    def wire(self) -> dict[str, object]:
        return dict(
            step=self.step,
            caller=str(self.caller),
            callee=str(self.callee),
            span_id=self.span_id,
            gap_id=self.gap_id,
            deficit=self.deficit,
            removed=self.removed,
        )


def original(
    nodes: tuple[UUID, ...], paid: tuple[EvidenceRecord, ...], rule: stopping.Rule, tail: loss.Tail
) -> Matrix:
    scores = stopping.scores(nodes, paid, rule)[1]
    return corroboration.adjust(nodes, paid, loss.adjust(nodes, paid, scores, tail), tail)


def dependent_gap(
    paid: tuple[EvidenceRecord, ...], caller: UUID, callee: UUID, rule: stopping.Rule
) -> EvidenceRecord | None:
    """Require strong downstream evidence and rule out independent caller support."""
    gap = None
    quiet_cpu = False
    for r in paid:
        if r.availability != "observed":
            continue
        feature = r.query.feature
        s = r.summary
        if (
            min(s.before_count, s.after_count) < rule.min_trace_seconds
            or s.after is None
            or s.before is None
        ):
            continue
        if r.query.service_id == caller:
            if feature == "re1_cpu":
                quiet_cpu = s.before > 0 and s.after < rule.median_ratio * s.before
            elif s.after >= rule.median_ratio * max(s.before, 1e-6) or (
                feature == "call-gap" and latency.burst(r, rule)
            ):
                return None
        if (
            r.query.service_id == callee
            and feature == "call-gap"
            and s.after > rule.peak_floor_ms
            and s.after >= rule.median_ratio * max(s.before, 1.0)
            and latency.burst(r, rule)
        ):
            gap = r
    return gap if quiet_cpu else None


def compare(
    nodes: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    graph: tuple[DependencyEdge, ...],
    rule: stopping.Rule,
    tail: loss.Tail,
    retained: float,
) -> tuple[Matrix, Matrix, list[Limit]]:
    """Consume paid prefixes in order. A later observation cannot modify an earlier decision."""
    if not 0 < retained < 1 or not paid or len(set(nodes)) != len(nodes) or len(nodes) < 2:
        raise ValueError("invalid stability scope")
    links = {(e.caller, e.callee) for e in graph if e.observed and e.count}
    raw = original(nodes, paid, rule, tail)
    revised = raw.copy()
    limits = []
    for i, span in enumerate(paid):
        if (
            i < 2
            or span.query.feature != "span-p90"
            or span.availability != "observed"
            or min(span.summary.before_count, span.summary.after_count) < rule.min_trace_seconds
        ):
            continue
        caller = span.query.service_id
        prefix = paid[:i]
        if not any(
            r.query.feature == "call-gap" and (caller, r.query.service_id) in links for r in prefix
        ):
            continue
        before = original(nodes, prefix, rule, tail)
        first, second = before.argsort()[-2:][::-1]
        callee = nodes[first]
        if (caller, callee) not in links or before[first] - before[second] < log(rule.margin_ratio):
            continue
        gap = dependent_gap(prefix, caller, callee, rule)
        if gap is None:
            continue
        earlier = original(nodes, prefix[:-1], rule, tail)
        if earlier[first] <= max(v for j, v in enumerate(earlier) if j != first):
            continue
        j = nodes.index(caller)
        deficit = float(before[first] - before[j])
        after = raw if i + 1 == len(paid) else original(nodes, paid[: i + 1], rule, tail)
        excess = float(after[j] - before[j]) - (1 - retained) * deficit
        if excess > 0:
            revised[j] -= excess
            limits.append(
                Limit(i + 1, caller, callee, span.evidence_id, gap.evidence_id, deficit, excess)
            )
    return raw, revised, limits
