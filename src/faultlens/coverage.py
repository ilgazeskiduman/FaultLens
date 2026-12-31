"""Extend coverage before revisiting services. Inputs are historical roles and paid records."""

from math import log
from uuid import UUID

from .adaptive import Role
from .contracts import DistributionSummary, EvidenceRecord, Feature
from .tabular import Matrix


def leaves(order: tuple[UUID, ...], roles: dict[UUID, Role], limit: int) -> tuple[UUID, ...]:
    """Prefer the least busy regular hub callees omitted by the initial CPU set."""
    if (
        len(order) < 5
        or len(order) != len(roles)
        or set(order) != roles.keys()
        or not 1 <= limit <= 2
    ):
        raise ValueError("invalid coverage inventory")
    regular = roles[order[0]].regular
    candidates = [n for n in order[5:] if n in regular and roles[n].outgoing == 0]
    return tuple(sorted(candidates, key=lambda n: roles[n].load)[:limit])


def burst(record: EvidenceRecord, minimum: int, after: int, floor: float, ratio: float) -> float:
    """Return the excess ratio for a qualifying peak and zero for inadequate support."""
    s = record.summary
    if record.query.feature != "call-gap" or not isinstance(s, DistributionSummary):
        raise ValueError("expected gap summary")
    if record.availability != "observed" or s.before_count < minimum or s.after_count < after:
        return 0.0
    assert s.before is not None and s.peak is not None
    relative = s.peak / max(1.0, s.before)
    return relative if s.peak > floor and relative >= ratio else 0.0


def next_query(
    order: tuple[UUID, ...],
    added: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    *,
    minimum: int,
    after: int,
    floor: float,
    ratio: float,
) -> tuple[UUID, Feature]:
    cpu = order[:5] + added
    if not added or len(added) > 2 or len(set(cpu)) != len(cpu) or not set(added) <= set(order):
        raise ValueError("invalid extra leaves")
    if len(paid) < len(cpu):
        return cpu[len(paid)], "re1_cpu"
    probes = paid[len(cpu) :]
    if not probes:
        return added[0], "call-gap"
    if burst(probes[0], minimum, after, floor, ratio):
        if len(probes) == 1:
            return order[0], "call-gap"
        if burst(probes[1], minimum, after, floor, ratio) and len(probes) == 2:
            return order[0], "span-p90"
    seen = {r.query.service_id for r in probes}
    for node in order[3:5]:
        if node not in seen:
            return node, "call-gap"
    # With one added leaf a fourth probe fits at ten credits.
    return order[0], "span-p90"


def bonus(
    nodes: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    original: Matrix,
    *,
    minimum: int,
    after: int,
    floor: float,
    ratio: float,
    scale: float,
) -> Matrix:
    result = original.copy()
    peaks = {
        r.query.service_id: burst(r, minimum, after, floor, ratio)
        for r in paid
        if r.query.feature == "call-gap"
    }
    if not peaks:
        return result
    hub = paid[0].query.service_id
    quiet = next(iter(peaks))
    for node, value in peaks.items():
        if value and not (node == quiet and hub != quiet and peaks.get(hub)):
            i = nodes.index(node)
            result[i] = max(result[i], log(value / scale))
    return result
