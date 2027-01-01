from datetime import UTC, datetime, timedelta
from math import log
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

from faultlens import network_eval, stability
from faultlens import stability_eval as study
from faultlens.contracts import (
    RE2_FEATURES,
    UNITS,
    Budget,
    DependencyEdge,
    Feature,
    IncidentSpec,
    Sample,
)
from faultlens.replay import EvidenceBroker, ReplayProvider


def replay(
    *,
    offset: int = 0,
    link: str = "forward",
    gap: float = 200,
    span: float = 500,
    caller_cpu: float | None = 1,
    other: float = 1,
    support: int = 5,
    repeat: bool = True,
) -> EvidenceBroker:
    t = datetime.fromtimestamp(200, UTC)
    nodes = tuple(UUID(int=i + offset + 1) for i in range(3))
    spec = IncidentSpec(
        incident_id=UUID(int=offset + 9),
        system_id="RE2-TT",
        split_id="validation",
        history_start=t - timedelta(seconds=32),
        alert_time_utc=t,
        horizon_end=t + timedelta(seconds=32),
        allowed_service_ids=nodes,
        topology_source="observed",
        permitted_modality_mask=("metrics", "traces"),
        budget_vector=Budget(credits=6, queries=6),
    )
    edge = DependencyEdge(
        caller=nodes[int(link == "reverse")],
        callee=nodes[int(link != "reverse")],
        start=t - timedelta(seconds=4),
        end=t,
        count=2 if link != "unknown" else None,
        observed=link != "unknown",
    )
    plan: list[tuple[int, Feature, float | None]] = [
        (0, "re1_cpu", caller_cpu),
        (1, "re1_cpu", 1),
        (1, "call-gap", gap),
    ]
    if repeat:
        plan.append((0, "latency-90", other))
    plan.append((0, "span-p90", span))
    samples = []
    for i, f, v in plan:
        if v is None:
            continue
        for j in range(-5, support if f == "call-gap" else 5):
            ts = t + timedelta(seconds=j)
            samples.append(
                Sample(
                    incident_id=spec.incident_id,
                    service_id=nodes[i],
                    feature=f,
                    unit=UNITS[f],
                    event_time=ts,
                    available_at=ts,
                    value=1.0 if j < 0 else v,
                )
            )
    b = EvidenceBroker(
        spec,
        ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES),
        () if link == "missing" else (edge,),
    )
    b.advance(spec.horizon_end)
    actions = {(a.service_id, a.feature): a for a in b.available_actions()}
    for i, f, _ in plan:
        assert b.request(actions[nodes[i], f]) is not None
    return b


@pytest.mark.parametrize("offset", [0, 181])
@pytest.mark.parametrize("fraction", [0.25, 0.5, 0.75])
@pytest.mark.parametrize("span", [500, 50000])
def test_bounded_span_on_paid_prefix(offset: int, fraction: float, span: float) -> None:
    b = replay(offset=offset, span=span)
    cfg = study.protocol()
    nodes = b.spec.allowed_service_ids
    rule = network_eval.stopping_rule(cfg)
    tail = network_eval.tail_rule(cfg)
    before, _, events = stability.compare(nodes, b.evidence[:-1], b.graph, rule, tail, fraction)
    assert not events and before.argmax() == 1
    raw, revised, events = stability.compare(nodes, b.evidence, b.graph, rule, tail, fraction)
    assert raw.argmax() == 0 and revised.argmax() == 1
    assert revised[1] - revised[0] == pytest.approx(fraction * (before[1] - before[0]))
    assert raw[0] == pytest.approx(log(span))
    np.testing.assert_array_equal(raw[1:], revised[1:])
    assert len(events) == 1 and events[0].span_id == b.evidence[-1].evidence_id
    assert events[0].gap_id == b.evidence[2].evidence_id
    assert b.total.queries == b.total.credits == len(b.evidence) == 5


@pytest.mark.parametrize(
    "scenario",
    [
        "missing",
        "reverse",
        "unknown",
        "cpu",
        "unavailable",
        "timing",
        "weak",
        "short",
        "unstable",
        "small",
    ],
)
def test_fall_back_to_original_ranking(scenario: str) -> None:
    b = replay(
        link=scenario,
        caller_cpu=None if scenario == "unavailable" else 1.6 if scenario == "cpu" else 1.0,
        other=2 if scenario == "timing" else 1,
        gap=100 if scenario == "weak" else 200,
        support=3 if scenario == "short" else 5,
        repeat=scenario != "unstable",
        span=2 if scenario == "small" else 500,
    )
    cfg = study.protocol()
    raw, revised, events = stability.compare(
        b.spec.allowed_service_ids,
        b.evidence,
        b.graph,
        network_eval.stopping_rule(cfg),
        network_eval.tail_rule(cfg),
        0.5,
    )
    assert not events
    np.testing.assert_array_equal(raw, revised)
    if scenario != "small":
        assert revised.argmax() == 0


@pytest.mark.parametrize("fraction", [0, 1, -0.1, float("nan")])
def test_bad_retention(fraction: float) -> None:
    b = replay()
    cfg = study.protocol()
    with pytest.raises(ValueError, match="scope"):
        stability.compare(
            b.spec.allowed_service_ids,
            b.evidence,
            b.graph,
            network_eval.stopping_rule(cfg),
            network_eval.tail_rule(cfg),
            fraction,
        )


def test_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "existing"
    p.touch()
    with pytest.raises(ValueError, match="separate"):
        study.run_stability(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        study.summarize([], study.protocol(), {})
    with pytest.raises(ValueError, match="unpaired"):
        study.transitions([], 10)
    monkeypatch.setattr(study, "REFERENCE", p)
    with pytest.raises(ValueError, match="reference"):
        study.protocol()
