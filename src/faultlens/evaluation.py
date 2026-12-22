"""Protected evaluator. Resolve the label only after the investigation ends."""

from uuid import UUID

from .contracts import Contract, Diagnosis, Score, Time


def top_tie(ranking: tuple[Score, ...], root: UUID) -> dict[str, float | int]:
    """Expected top-1 under uniform choice among exact maximum logits."""
    leaders = [s.service_id for s in ranking if s.logit == ranking[0].logit]
    return {
        "first_place_size": len(leaders),
        "uniform_top1": 1.0 / len(leaders) if root in leaders else 0.0,
    }


class GroundTruth(Contract):
    incident_id: UUID
    service_id: UUID
    fault_type: str
    injection_time: Time
    indicator: str | None = None


def score(decision: Diagnosis, truth: GroundTruth, k: int = 3) -> dict[str, object]:
    return score_service(decision, truth.incident_id, truth.service_id, k)


def score_service(decision: Diagnosis, incident: UUID, root: UUID, k: int = 3) -> dict[str, object]:
    if incident != decision.incident_id or k < 1:
        raise ValueError("wrong case or k")
    order = [s.service_id for s in decision.ranking]
    position = order.index(root) + 1 if root in order else None
    return {
        "incident_id": str(decision.incident_id),
        "status": decision.status,
        "top1": int(position == 1),
        "k": k,
        "top_k": int(position is not None and position <= k),
        "reciprocal_rank": 1 / position if position else 0.0,
        "strict_success": int(position == 1 and decision.status == "diagnosed"),
        "abstained": decision.status == "abstain",
        "credits": decision.cost.credits,
        "queries": decision.cost.queries,
        "raw_bytes": decision.cost.raw_bytes,
        "returned_bytes": decision.cost.returned_bytes,
    }
