from random import Random

from .baseline import Policy, Signal, choose, rank
from .contracts import (
    Contract,
    Diagnosis,
    DiagnosisState,
    EvidenceRecord,
    IncidentSpec,
    Observation,
    digest,
)
from .replay import Entry, EvidenceBroker


class Trace(Contract):
    spec: IncidentSpec
    seed: int
    policy: Policy
    states: tuple[DiagnosisState, ...]
    ledger: tuple[Entry, ...]
    evidence: tuple[EvidenceRecord, ...]


def snapshot(b: EvidenceBroker) -> DiagnosisState:
    records = b.evidence
    signals = tuple(
        Signal(e.query.service_id, e.unit, e.summary.before, e.summary.after, e.summary.mad)
        for e in records
        if e.availability == "observed"
        and e.summary.before is not None
        and e.summary.after is not None
        and e.summary.mad is not None
    )
    scores = rank(b.spec.allowed_service_ids, signals)
    return DiagnosisState(
        evidence_ids=tuple(e.evidence_id for e in records),
        observed=tuple(
            (e.query.service_id, e.query.feature) for e in records if e.availability == "observed"
        ),
        unavailable=tuple(
            (e.query.service_id, e.query.feature)
            for e in records
            if e.availability == "unavailable"
        ),
        cursor=b.cursor,
        graph=b.graph,
        scores=scores,
        budget_remaining=b.remaining,
        previous_action_ids=tuple(x.action_id for x in b.ledger if x.action_id),
        tool_errors=tuple(x.reason for x in b.ledger if x.reason),
        hypotheses=tuple(s.service_id for s in scores[:3] if s.logit > 0),
    )


def investigate(b: EvidenceBroker, policy: Policy, seed: int) -> tuple[Diagnosis, Trace]:
    rng = Random(seed)
    b.advance(b.spec.horizon_end)
    states = [snapshot(b)]
    while actions := b.available_actions():
        q = actions[choose(tuple(a.feature for a in actions), policy, rng)]
        b.request(q)
        states.append(snapshot(b))
        if b.ledger[-1].outcome == "rejected":
            break
    trace = Trace(
        spec=b.spec,
        seed=seed,
        policy=policy,
        states=tuple(states),
        ledger=b.ledger,
        evidence=b.evidence,
    )
    state = states[-1]
    observed = tuple(
        Observation(
            evidence_id=e.evidence_id,
            service_id=e.query.service_id,
            feature=e.query.feature,
            value=e.summary.after,
            unit=e.unit,
        )
        for e in b.evidence
        if e.availability == "observed" and e.summary.after is not None
    )
    limits = ["Uncalibrated ranking. Call edges give no causal proof."]
    if state.unavailable:
        limits.append("At least one requested summary lacks a reference or current window.")
    if len(b.evidence) < 2 * len(b.spec.allowed_service_ids):
        limits.append("Incomplete acquisition.")
    if state.tool_errors:
        limits.append("Query errors occurred.")
    if not state.scores:
        limits.append("No usable nonzero shift.")
    decision = Diagnosis(
        incident_id=b.spec.incident_id,
        status="candidate_set" if state.scores else "abstain",
        ranking=state.scores,
        prediction_set=state.hypotheses,
        observations=observed,
        inferences=("Candidates ordered by robust median shift.",) if state.scores else (),
        limitations=tuple(limits),
        cost=b.total,
        model_version="median-mad-v1",
        policy_version=policy + "-v1",
        audit_hash=digest(trace.wire()),
    )
    verify_observations(decision, trace)
    return decision, trace


def verify_observations(d: Diagnosis, t: Trace) -> None:
    records = {e.evidence_id: e for e in t.evidence}
    if (
        d.incident_id != t.spec.incident_id
        or digest(t.wire()) != d.audit_hash
        or len(records) != len(t.evidence)
    ):
        raise ValueError("trace mismatch")
    for obs in d.observations:
        e = records.get(obs.evidence_id)
        if (
            not e
            or e.query.incident_id != d.incident_id
            or e.query.service_id != obs.service_id
            or obs.service_id not in t.spec.allowed_service_ids
            or e.query.feature != obs.feature
            or e.unit != obs.unit
            or e.availability != "observed"
            or e.summary.after != obs.value
            or e.eligible_horizon > t.spec.horizon_end
        ):
            raise ValueError("unsupported observation")
