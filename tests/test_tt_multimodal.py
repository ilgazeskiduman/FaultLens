from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID

import duckdb
import numpy as np
import pytest

from faultlens import adaptive, multimodal, tt_adaptive, tt_multimodal
from faultlens.comparison import Schedule
from faultlens.contracts import Budget, IncidentSpec, Sample
from faultlens.replay import TT_MULTI, EvidenceBroker, ReplayProvider

NODES = tuple(UUID(int=i) for i in range(1, 7))
ALERT = datetime.fromtimestamp(100, UTC)


def broker(budget: int, *, traces: bool = True) -> EvidenceBroker:
    spec = IncidentSpec(
        incident_id=UUID(int=20),
        system_id="RE2-TT",
        split_id="train",
        alert_time_utc=ALERT,
        history_start=ALERT - timedelta(seconds=32),
        horizon_end=ALERT + timedelta(seconds=32),
        allowed_service_ids=NODES,
        permitted_modality_mask=("metrics", "traces") if traces else ("metrics",),
        topology_source="unknown",
        budget_vector=Budget(queries=budget, credits=budget),
    )
    samples = []
    for i, node in enumerate(NODES):
        for tick in range(-4, 4):
            at = ALERT + timedelta(seconds=tick)
            for f in TT_MULTI:
                if f == "latency-90" and i == 3:
                    continue
                is_span = f == "span-p90"
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=node,
                        unit="ms" if is_span else "source",
                        feature=f,
                        event_time=at,
                        available_at=at + timedelta(seconds=int(is_span)),
                        value=1.0 if tick < 0 else (4.0 if is_span else float(7 - i)),
                    )
                )
    return EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=TT_MULTI))


@pytest.mark.parametrize("policy", ["adaptive", "roles"])
def test_adaptive_plans_spend_once_and_preserve_prefixes(policy: str) -> None:
    prefix: tuple[str, ...] = ()
    for budget in (5, 8, 10, 12):
        b = broker(budget)
        e = tt_adaptive.acquire(
            b,
            UUID(int=23),
            0,
            Schedule.model_validate({"policy": policy, "budget": budget, "seed": 7}),
            NODES,
            BytesIO(),
            tt_adaptive.protocol(),
        )
        ids = tuple(r.evidence_id for r in e.evidence)
        assert len(set(ids)) == e.cost.credits == e.cost.queries == budget
        assert ids[: len(prefix)] == prefix
        assert all(entry.outcome == "accepted" for entry in b.ledger)
        prefix = ids
        if policy == "adaptive":
            assert e.evidence[3].query.feature == "span-p90"
            if budget >= 8:
                assert e.evidence[6].query.feature == "latency-90"
                assert e.evidence[6].query.service_id == NODES[2]
        else:
            assert all(r.query.feature == "re1_cpu" for r in e.evidence[:5])


def test_relay_check_reserves_seventh_and_reacts_to_its_answer() -> None:
    cfg = {**tt_adaptive.protocol(), "arms": ["relay"]}
    e = tt_adaptive.acquire(
        broker(8),
        UUID(int=23),
        0,
        Schedule(policy="relay", budget=8, seed=7),
        NODES,
        BytesIO(),
        cfg,
    )
    assert [(r.query.service_id, r.query.feature) for r in e.evidence[6:]] == [
        (NODES[1], "span-p90"),
        (NODES[1], "latency-90"),
    ]
    assert e.cost.queries == 8 and e.cost.credits == 8


def test_response_controls_probe_timing_and_fallback() -> None:
    b = broker(6)
    b.advance(b.spec.horizon_end)
    actions = b.available_actions()
    for q in actions[:3]:
        b.request(q)
    assert adaptive.next_query(NODES, b.evidence, adaptive=True, ratio=1.01, minimum=4) == (
        NODES[3],
        "re1_cpu",
    )
    for q in actions[3:5]:
        b.request(q)
    b.request(next(q for q in actions if q.feature == "span-p90" and q.service_id == NODES[2]))
    assert adaptive.next_query(NODES, b.evidence, adaptive=True, ratio=5, minimum=4) == (
        NODES[0],
        "span-p90",
    )
    assert adaptive.next_query(NODES, b.evidence, adaptive=True, ratio=5, minimum=5) == (
        NODES[2],
        "latency-90",
    )


def test_span_query_is_gated_and_cached() -> None:
    b = broker(1)
    b.advance(ALERT + timedelta(seconds=3, microseconds=500000))
    q = next(q for q in b.available_actions() if q.feature == "span-p90")
    assert q.modality == "traces"
    assert b.request(q.model_copy(update={"modality": "metrics"})) is None
    assert b.ledger[-1].reason == "modality"
    r = b.request(q)
    assert r and r.summary.after_count == 3 and r.unit == "ms"
    assert not multimodal.features(NODES, (r,), 4).any()
    b.advance(b.spec.horizon_end)
    assert b.request(q) == r and b.total.queries == 1 and b.ledger[-1].outcome == "cached"
    assert b.request(q.model_copy(update={"end": b.cursor})) is None
    assert b.ledger[-1].reason == "budget"


def test_metrics_mask_cannot_request_spans() -> None:
    b = broker(3, traces=False)
    b.advance(b.spec.horizon_end)
    assert all(q.feature != "span-p90" for q in b.available_actions())
    q = b.available_actions()[0].model_copy(update={"modality": "traces", "feature": "span-p90"})
    assert b.request(q) is None and b.total.credits == 0


@pytest.mark.parametrize("budget", range(6, 19))
def test_prefix_and_paid_followups(budget: int) -> None:
    b = broker(budget)
    e = tt_multimodal.acquire(b, UUID(int=23), 0, 7, NODES, BytesIO(), 4)
    assert e.cost.queries == e.cost.credits == budget
    assert [r.query.service_id for r in e.evidence[:6]] == list(NODES)
    expected = [(NODES[i], f) for i in (3, 0, 1, 2, 4, 5) for f in ("span-p90", "latency-90")]
    assert [(r.query.service_id, r.query.feature) for r in e.evidence[6:]] == expected[: budget - 6]
    if budget >= 7:
        assert e.matrix[3, 2] == pytest.approx(np.log(4))
        assert e.matrix[3, 6] == 1 and e.matrix[3, 5] == 0
    if budget >= 8:
        assert e.evidence[7].availability == "unavailable" and e.evidence[7].cost.credits == 1
    with pytest.raises(ValueError, match="duplicate"):
        multimodal.features(NODES, e.evidence + e.evidence, 4)


def test_span_completion_bounds_and_duplicates(tmp_path: Path) -> None:
    path = tmp_path / "spans.parquet"
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE spans AS SELECT 's' serviceName,'t' traceID,id spanID,
            t startTime,t//1000 startTimeMillis,d duration
            FROM (VALUES ('a',99000000,1000),('b',99002000,4000),
            ('c',99999000,2000),('d',100000000,5000),('e',131990000,10000),
            ('f',100000000,6000),('f',100000000,6000),('g',67999999,1000),
            ('h',100000000,0)) AS v(id,t,d)""")
        db.table("spans").to_parquet(str(path))
        assert multimodal.span_buckets(db, path, 100) == [("s", 99, 4.0), ("s", 100, 5.0)]


def test_no_fit_on_partial_or_foreign_labels() -> None:
    e = tt_multimodal.acquire(broker(8), UUID(int=23), 0, 7, NODES, BytesIO(), 4)
    with pytest.raises(ValueError, match="training fold"):
        tt_multimodal.fit([e] * 36, {e.incident: NODES[0]}, NODES, tt_multimodal.protocol())


def test_protect_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "fusion"
    monkeypatch.setattr(tt_multimodal, "REFERENCE", folder)
    for out in (folder, folder / "nested", tmp_path):
        with pytest.raises(ValueError, match="separate"):
            tt_multimodal.run_multimodal(out)
