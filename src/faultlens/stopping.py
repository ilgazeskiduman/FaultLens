"""Stop before the next purchase using only already observed Sprint 20 scores."""

from dataclasses import dataclass
from math import log
from uuid import UUID

from . import coverage, multimodal, network
from .benchmark import Row
from .contracts import EvidenceRecord
from .tabular import Matrix


@dataclass(frozen=True, slots=True)
class Rule:
    min_trace_seconds: int
    median_ratio: float
    peak_floor_ms: float
    burst_minimum_after: int
    burst_ratio: float
    burst_scale: float
    earliest: int
    cpu_ratio: float
    margin_ratio: float
    streak: int


def scores(
    nodes: tuple[UUID, ...], paid: tuple[EvidenceRecord, ...], cfg: Rule
) -> tuple[Matrix, Matrix]:
    ordinary = tuple(r for r in paid if r.query.feature != "call-gap")
    x = multimodal.features(nodes, ordinary, cfg.min_trace_seconds)
    original = network.bonus(
        nodes, paid, cfg.min_trace_seconds, cfg.median_ratio, cfg.peak_floor_ms
    )
    extra = coverage.bonus(
        nodes,
        paid,
        original,
        minimum=cfg.min_trace_seconds,
        after=cfg.burst_minimum_after,
        floor=cfg.peak_floor_ms,
        ratio=cfg.burst_ratio,
        scale=cfg.burst_scale,
    )
    return x[:, 0], x[:, :3].sum(axis=1) + extra


@dataclass(frozen=True)
class Check:
    step: int
    leader: UUID | None = None
    margin: float = 0.0
    streak: int = 0
    reason: str = "continue"

    @property
    def stop(self) -> bool:
        return self.reason in ("margin", "persistent")

    def wire(self) -> Row:
        return dict(
            step=self.step,
            leader=str(self.leader) if self.leader else None,
            margin=self.margin,
            streak=self.streak,
            reason=self.reason,
        )


def check(
    nodes: tuple[UUID, ...],
    required: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    last: Check,
    cfg: Rule,
) -> Check:
    """One check per new record. Neither the budget cap nor evaluation metadata enters."""
    step = len(paid)
    if last.stop or last.step + 1 != step:
        raise ValueError("invalid stopping sequence")
    observed = {
        r.query.service_id
        for r in paid
        if r.query.feature == "re1_cpu" and r.availability == "observed"
    }
    if step < cfg.earliest or not observed.issuperset(required):
        return Check(step, reason="incomplete")
    if paid[-1].availability != "observed":
        return Check(step, reason="missing")
    cpu, logits = scores(nodes, paid, cfg)
    first, second = logits.argsort()[-2:][::-1]
    margin = float(logits[first] - logits[second])
    if margin <= 0:
        return Check(step, reason="tie")
    leader = nodes[first]
    if cpu[first] < log(cfg.cpu_ratio):
        return Check(step, leader, margin, reason="weak")
    streak = last.streak + 1 if leader == last.leader else 1
    reason = "continue"
    if margin >= log(cfg.margin_ratio):
        reason = "margin"
    elif streak >= cfg.streak:
        reason = "persistent"
    return Check(step, leader, margin, streak, reason)
