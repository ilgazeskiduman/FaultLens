from datetime import UTC, datetime, timedelta
from io import BytesIO
from math import log, log1p
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

from faultlens import adaptive, loss, loss_eval, network_eval
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, UNITS, Budget, IncidentSpec, Sample
from faultlens.replay import EvidenceBroker, ReplayProvider


def replay(
    cap: int,
    *,
    drop: bool = False,
    relay_peak: float = 16,
    gap: float | None = 300,
    span_peak: float = 1500,
    span_after: float = 200,
    missing_cpu: bool = False,
    offset: int = 0,
    shared: bool = True,
) -> EvidenceBroker:
    at = datetime.fromtimestamp(200, UTC)
    nodes = tuple(UUID(int=offset + i + 1) for i in range(7))
    spec = IncidentSpec(
        incident_id=UUID(int=offset + 100),
        system_id="RE2-OB",
        split_id="validation",
        allowed_service_ids=nodes,
        alert_time_utc=at,
        history_start=at - timedelta(seconds=32),
        horizon_end=at + timedelta(seconds=32),
        permitted_modality_mask=("metrics", "traces"),
        topology_source="unknown",
        budget_vector=Budget(credits=cap, queries=cap),
    )
    samples = []
    for i, n in enumerate(nodes):
        for feature in RE2_FEATURES:
            for j in range(-4, 4):
                value = 1.0
                if feature == "re1_cpu":
                    if missing_cpu and i == 1:
                        continue
                    if drop and i == 3:
                        value = 5 if j < 0 else 2
                if feature == "latency-90" and i == 1 and j >= 0:
                    value = relay_peak if j == 3 else 3
                if feature == "span-p90" and i == 1:
                    value = 150 if j < 0 else span_peak if j == 3 else span_after
                if feature == "call-gap" and i == 4 and j >= 0:
                    if gap is None:
                        continue
                    value = gap
                tick = at + timedelta(seconds=j)
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=n,
                        feature=feature,
                        unit=UNITS[feature],
                        value=value,
                        event_time=tick,
                        available_at=tick,
                    )
                )
    b = EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES))
    network_eval.acquire(
        b,
        UUID(int=200),
        0,
        Schedule(policy="loss", budget=cap, seed=7),
        nodes,
        BytesIO(),
        loss_eval.protocol(),
        nodes[5:],
        nodes[4] if shared else None,
    )
    assert b.total.queries == b.total.credits == len(b.ledger) == cap
    return b


def test_unique_regular_terminal_only() -> None:
    nodes = tuple(UUID(int=i + 1) for i in range(7))
    loads = dict.fromkeys(nodes, 1.0)
    edges = {(nodes[i], nodes[4]) for i in (0, 1)}
    assert loss.shared_terminal(nodes, adaptive.profile(loads, [edges])) == nodes[4]
    for other in [
        set(),
        edges | {(nodes[4], nodes[6])},
        edges | {(nodes[i], nodes[3]) for i in (0, 1)},
    ]:
        assert loss.shared_terminal(nodes, adaptive.profile(loads, [other])) is None


@pytest.mark.parametrize("drop", [True, False])
@pytest.mark.parametrize("gap", [None, 1.0, 300.0])
def test_probe_prefix_cost_and_fallback(drop: bool, gap: float | None) -> None:
    b = replay(10, drop=drop, gap=gap)
    records = b.evidence
    assert records[7].query.feature == "call-gap" and records[7].query.service_id.int == 5
    assert len({v.action_id for v in records}) == 10
    if gap is None:
        assert records[7].availability == "unavailable"
    if drop:
        assert records[8].query.service_id.int == 6 and records[9].query.service_id.int == 4
    else:
        assert records[8].query.feature == ("re1_cpu" if gap == 300 else "span-p90")
    for cap in [8, 9]:
        assert replay(cap, drop=drop, gap=gap).evidence == records[:cap]
    renamed = replay(10, drop=drop, gap=gap, offset=40)
    assert [(r.query.service_id.int - 40, r.query.feature) for r in renamed.evidence] == [
        (r.query.service_id.int, r.query.feature) for r in records
    ]


def test_require_spike_and_observed_cpu() -> None:
    assert replay(8, relay_peak=12).evidence[7].query.feature == "span-p90"
    assert replay(8, shared=False).evidence[7].query.feature == "span-p90"
    assert replay(8, missing_cpu=True).evidence[7].query.service_id.int == 6


@pytest.mark.parametrize(
    ("peak", "after", "bonus"),
    [(1000, 200, 0), (1500, 150, 0), (1500, 375, 0), (1500, 200, log(1.5)), (9000, 200, log(2))],
)
def test_tail_is_bounded_and_only_supplements_weak_scores(
    peak: float, after: float, bonus: float
) -> None:
    b = replay(8, shared=False, span_peak=peak, span_after=after)
    nodes = b.spec.allowed_service_ids
    tail = network_eval.tail_rule(loss_eval.protocol())
    scores = np.zeros(len(nodes))
    revised = loss.adjust(nodes, b.evidence, scores, tail)
    assert revised[1] == pytest.approx(bonus) and revised.sum() == pytest.approx(bonus)
    assert not scores.any()
    assert not loss.adjust(nodes, b.evidence[2:], scores, tail).any()
    scores[0] = log1p(2)
    np.testing.assert_array_equal(loss.adjust(nodes, b.evidence, scores, tail), scores)


def test_no_overwrite_or_empty_reference(tmp_path: Path) -> None:
    (tmp_path / "existing").touch()
    with pytest.raises(ValueError, match="separate"):
        loss_eval.run_loss(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        loss_eval.summarize([], loss_eval.protocol())
