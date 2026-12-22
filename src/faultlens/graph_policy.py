"""Select one CPU query from pre-alert calls and paid summaries only."""

from uuid import UUID

from .comparison import project
from .contracts import DependencyEdge, EvidenceRecord
from .scorers import channel_score


def neighbors(nodes: tuple[UUID, ...], edges: tuple[DependencyEdge, ...]) -> dict[UUID, set[UUID]]:
    links: dict[UUID, set[UUID]] = {n: set() for n in nodes}
    for edge in edges:
        a, b = edge.caller, edge.callee
        if a not in links or b not in links or a == b or not edge.observed or not edge.count:
            raise ValueError("invalid policy edge")
        links[a].add(b)
        links[b].add(a)
    return links


def choose(
    policy: str,
    order: tuple[UUID, ...],
    links: dict[UUID, set[UUID]],
    paid: tuple[EvidenceRecord, ...],
) -> UUID:
    """Stable max uses the shared permutation for ties and purchase order for anchors."""
    remaining = set(order) - {r.query.service_id for r in paid}
    if not remaining:
        raise ValueError("exhausted catalogue")
    if policy == "neighborhood":
        best = 0.0
        candidates = remaining
        for reading in project(paid):
            score = channel_score(reading, "median-mad")
            options = links[reading.service] & remaining
            if options and score is not None and score > best:
                best, candidates = score, options
    elif policy == "centrality":
        candidates = remaining
    else:
        raise ValueError("unknown graph policy")
    return max((n for n in order if n in candidates), key=lambda n: len(links[n]))
