"""Synthetic fixed-purchase probes of ambiguous caller and dependency delays."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from . import network_eval, stability
from .benchmark import Row
from .contracts import (
    RE2_FEATURES,
    UNITS,
    Budget,
    DependencyEdge,
    Feature,
    IncidentSpec,
    Sample,
    encoded,
)
from .replay import EvidenceBroker, ReplayProvider

MODES = ("local-work", "remote-queue", "local-stall", "local-cpu", "local-latency")


def fixture(mode: str, delay: int, baseline: int, visible: bool) -> tuple[EvidenceBroker, UUID]:
    """Generate the source of delay first. All modes use the same observation plan."""
    if mode not in MODES or delay <= 0 or baseline <= 3:
        raise ValueError("invalid delay fixture")
    t = datetime.fromtimestamp(100, UTC)
    caller, child, peer = UUID(int=1), UUID(int=2), UUID(int=3)
    truth = child if mode == "remote-queue" else caller
    # Keep loopback synthetic records separate from the public RE2 system inventory.
    nodes = (caller, child, peer)
    plan: list[tuple[UUID, Feature, float, float]] = [
        (caller, "re1_cpu", 1, 1.75 if mode == "local-cpu" else 1),
        (child, "re1_cpu", 1, 1),
        (peer, "re1_cpu", 1, 1),
        (child, "call-gap", 3, 3 if mode == "local-work" else 3 + delay),
        (caller, "latency-90", 1, 2 if mode == "local-latency" else 1),
        (caller, "span-p90", baseline, baseline + delay),
    ]
    spec = IncidentSpec(
        incident_id=UUID(int=10000 * baseline + delay),
        system_id="RE2-TT",
        split_id="validation",
        history_start=t - timedelta(seconds=32),
        alert_time_utc=t,
        horizon_end=t + timedelta(seconds=32),
        permitted_modality_mask=("metrics", "traces"),
        allowed_service_ids=nodes,
        topology_source="observed" if visible else "unknown",
        budget_vector=Budget(credits=len(plan), queries=len(plan)),
    )
    edge = DependencyEdge(
        caller=caller, callee=child, count=10, start=t - timedelta(seconds=20), end=t, observed=True
    )
    samples = []
    for node, feature, before, after in plan:
        for tick in range(-10, 10):
            at = t + timedelta(seconds=tick)
            samples.append(
                Sample(
                    incident_id=spec.incident_id,
                    service_id=node,
                    feature=feature,
                    unit=UNITS[feature],
                    event_time=at,
                    available_at=at + timedelta(seconds=1),
                    value=before if tick < 0 else after,
                )
            )
    provider = ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES)
    broker = EvidenceBroker(spec, provider, (edge,) if visible else ())
    broker.advance(spec.horizon_end)
    actions = {(a.service_id, a.feature): a for a in broker.available_actions()}
    for node, feature, _, _ in plan:
        if broker.request(actions[node, feature]) is None:
            raise ValueError("synthetic probe failed")
    return broker, truth


def run(out: Path, cfg: Row) -> list[Row]:
    metrics = []
    rule = network_eval.stopping_rule(cfg)
    tail = network_eval.tail_rule(cfg)
    with (out / "synthetic.jsonl").open("wb") as stream:
        for visible in (True, False):
            for mode in MODES:
                rows = []
                for delay in cfg["delay_ms"]:
                    for baseline in cfg["span_baselines_ms"]:
                        b, truth = fixture(mode, delay, baseline, visible)
                        raw, revised, limits = stability.compare(
                            b.spec.allowed_service_ids,
                            b.evidence,
                            b.graph,
                            rule,
                            tail,
                            cfg["retained_margin"],
                        )
                        i = b.spec.allowed_service_ids.index(truth)
                        row = dict(
                            sprint26=int(raw.argmax() == i),
                            sprint27=int(revised.argmax() == i),
                            limited=len(limits),
                            queries=b.total.queries,
                        )
                        rows.append(row)
                        stream.write(
                            encoded(
                                dict(
                                    synthetic=True,
                                    mode=mode,
                                    visible=visible,
                                    delay_ms=delay,
                                    baseline_ms=baseline,
                                    spec=b.spec.wire(),
                                    graph=[e.wire() for e in b.graph],
                                    ledger=[e.wire() for e in b.ledger],
                                    evidence=[e.wire() for e in b.evidence],
                                    original=raw.tolist(),
                                    stable=revised.tolist(),
                                    **row,
                                )
                            )
                            + b"\n"
                        )
                metrics.append(
                    dict(
                        mode=mode,
                        visible=visible,
                        cases=len(rows),
                        **{k: sum(r[k] for r in rows) for k in rows[0]},
                    )
                )
    return metrics
