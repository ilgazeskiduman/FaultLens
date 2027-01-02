"""One broker trajectory, two terminal predictions. No evaluation labels here."""

from random import Random
from typing import Literal

from .contracts import Contract, Diagnosis, DistributionSummary, EvidenceRecord, Observation, digest
from .replay import EvidenceBroker
from .scorers import Method, Reading, channel_score, service_scores

METHODS: tuple[Method, ...] = ("median-mad", "baro-score")


class Schedule(Contract):
    policy: Literal[
        "fixed",
        "random",
        "centrality",
        "neighborhood",
        "utility",
        "explore",
        "hybrid",
        "lottery",
        "sparse",
        "multimodal",
        "roles",
        "adaptive",
        "relay",
        "network",
        "coverage",
        "stop",
        "latency",
        "loss",
        "corroborate",
        "recovery",
        "guard",
        "packet",
        "leaf",
        "resource",
    ]
    budget: int
    seed: int | None = None


def order(count: int, initial: int, schedule: Schedule, rng: Random | None) -> list[int]:
    if not initial <= schedule.budget <= count:
        raise ValueError("invalid acquisition budget")
    if schedule.policy == "fixed":
        return list(range(schedule.budget))
    if schedule.policy != "random":
        raise ValueError("graph policies require a call snapshot")
    if rng is None:
        raise ValueError("missing random stream")
    return list(range(initial)) + rng.sample(range(initial, count), schedule.budget - initial)


def project(records: tuple[EvidenceRecord, ...]) -> tuple[Reading, ...]:
    signals = []
    for e in records:
        if e.availability != "observed":
            continue
        s = e.summary
        if (
            not isinstance(s, DistributionSummary)
            or s.before is None
            or s.after is None
            or s.mad is None
            or s.iqr is None
            or s.peak is None
        ):
            raise ValueError("missing distribution statistics")
        signals.append(
            Reading(
                e.query.service_id,
                s.before,
                s.after,
                s.mad,
                s.iqr,
                s.peak,
                s.before_varies,
                s.after_varies,
            )
        )
    return tuple(signals)


def compare(
    b: EvidenceBroker, schedule: Schedule, rng: Random | None
) -> tuple[dict[str, object], tuple[Diagnosis, ...]]:
    spec = b.spec
    if (
        spec.split_id != "train"
        or spec.system_id != "RE1-OB"
        or spec.budget_vector.credits != schedule.budget
    ):
        raise ValueError("wrong comparison scope")
    b.advance(spec.horizon_end)
    actions = b.available_actions()
    services = spec.allowed_service_ids
    if len(actions) != 5 * len(services):
        raise ValueError("incomplete comparison catalogue")
    for i in order(len(actions), len(services), schedule, rng):
        if b.request(actions[i]) is None and b.ledger[-1].outcome == "rejected":
            break
    trace: dict[str, object] = {
        "spec": spec.wire(),
        "schedule": schedule.wire(),
        "ledger": [x.wire() for x in b.ledger],
        "evidence": [x.wire() for x in b.evidence],
    }
    audit = digest(trace)
    readings = project(b.evidence)
    observations = tuple(
        Observation(
            service_id=e.query.service_id,
            evidence_id=e.evidence_id,
            feature=e.query.feature,
            unit=e.unit,
            value=e.summary.after,
        )
        for e in b.evidence
        if e.availability == "observed" and e.summary.after is not None
    )
    failed = any(x.outcome != "accepted" for x in b.ledger)
    decisions = []
    for method in METHODS:
        ranking = () if failed else service_scores(services, readings, method)
        known = {r.service for r in readings if channel_score(r, method) is not None}
        candidates = tuple(s.service_id for s in ranking if s.service_id in known)[:3]
        limits = ["Uncalibrated oracle-onset training replay."]
        if failed:
            limits.append("Acquisition failure.")
        if not ranking:
            limits.append("Abstained.")
        decisions.append(
            Diagnosis(
                incident_id=spec.incident_id,
                status="candidate_set" if candidates else "abstain",
                ranking=ranking,
                prediction_set=candidates,
                observations=observations,
                inferences=(),
                limitations=tuple(limits),
                cost=b.total,
                model_version=method,
                policy_version=schedule.policy + "-train-v1",
                audit_hash=audit,
            )
        )
    return trace, tuple(decisions)
