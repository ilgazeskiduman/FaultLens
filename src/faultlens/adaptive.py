"""Select one service and channel from historical roles and paid evidence."""

from dataclasses import dataclass
from math import log
from statistics import median
from uuid import UUID

from .contracts import EvidenceRecord, Feature
from .multimodal import cpu_change


@dataclass(frozen=True)
class Role:
    load: float
    degree: float
    outgoing: float
    surplus: float
    regular: frozenset[UUID]


def profile(loads: dict[UUID, float], graphs: list[set[tuple[UUID, UUID]]]) -> dict[UUID, Role]:
    """Fit only on pre-alert snapshots from the outer training partition."""
    if not graphs or any(a == b or a not in loads or b not in loads for g in graphs for a, b in g):
        raise ValueError("invalid historical graph")
    result = {}
    for node, load in loads.items():
        incoming = [{a for a, b in graph if b == node} for graph in graphs]
        outgoing = [{b for a, b in graph if a == node} for graph in graphs]
        result[node] = Role(
            load,
            median(len(i | o) for i, o in zip(incoming, outgoing, strict=True)),
            median(map(len, outgoing)),
            median(len(i) - len(o) for i, o in zip(incoming, outgoing, strict=True)),
            frozenset(
                n for n in loads if sum(n in targets for targets in outgoing) * 2 > len(graphs)
            ),
        )
    return result


def role_order(roles: dict[UUID, Role], ties: tuple[UUID, ...]) -> tuple[UUID, ...]:
    if len(ties) != len(roles) or set(ties) != roles.keys() or len(ties) < 5:
        raise ValueError("invalid role inventory")
    remaining = sorted(ties, key=lambda n: -roles[n].load)
    hub = max(remaining, key=lambda n: roles[n].degree)
    remaining.remove(hub)
    relay = max(
        (n for n in remaining if roles[n].outgoing > 0),
        key=lambda n: roles[n].surplus,
        default=remaining[0],
    )
    remaining.remove(relay)
    sparse = next((n for n in remaining if roles[n].degree <= 1), remaining[0])
    remaining.remove(sparse)
    remaining.sort(key=lambda n: not (n in roles[hub].regular and not roles[n].outgoing))
    return (hub, relay, sparse, *remaining)


def next_query(
    order: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    *,
    adaptive: bool,
    ratio: float,
    minimum: int,
    reserve_relay: bool = False,
) -> tuple[UUID, Feature]:
    """No budget, label, case metadata or telemetry provider enters the policy."""
    cpu = [r for r in paid if r.query.feature == "re1_cpu"]
    count = len(cpu)
    step = len(paid) + 1
    spans = {r.query.service_id for r in paid if r.query.feature == "span-p90"}
    if count < 3:
        return order[count], "re1_cpu"
    if adaptive and count < 5 and not spans:
        changes = sorted(map(cpu_change, cpu), reverse=True)
        if changes[0] - changes[1] < log(ratio):
            return order[2], "span-p90"
    if count < 5 or (step > 10 and step % 2 == 1 and count < len(order)):
        return order[count], "re1_cpu"
    if adaptive:
        if not spans:
            return order[2], "span-p90"
        if reserve_relay and step == 7:
            return order[1], "span-p90"
        last = next(r for r in reversed(paid) if r.query.feature != "re1_cpu")
        if last.query.feature == "span-p90":
            s = last.summary
            if (
                min(s.before_count, s.after_count) < minimum
                or s.before is None
                or s.after is None
                or s.after >= ratio * max(1.0, s.before)
            ):
                return last.query.service_id, "latency-90"
    unprobed = [r for r in cpu if r.query.service_id not in spans]
    if not unprobed:
        raise ValueError("no remaining CPU or trace candidates")
    choice = max(unprobed, key=cpu_change) if adaptive else unprobed[0]
    return choice.query.service_id, "span-p90"
