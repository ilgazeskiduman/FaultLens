from datetime import UTC, datetime, timedelta
from io import BytesIO
from math import log
from pathlib import Path
from uuid import UUID

import duckdb
import pytest

from faultlens import network, network_eval
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, TRACE_FEATURES, UNITS, Budget, IncidentSpec, Sample
from faultlens.replay import EvidenceBroker, ReplayProvider

ALERT = datetime.fromtimestamp(100, UTC)
NODES = tuple(UUID(int=i + 1) for i in range(6))


def test_call_gap_uses_single_remote_child_and_parent_completion(tmp_path: Path) -> None:
    path = tmp_path / "traces.parquet"
    with duckdb.connect() as db:
        db.execute(
            "CREATE TABLE spans(traceID VARCHAR, spanID VARCHAR, parentSpanID VARCHAR, serviceName VARCHAR, startTime BIGINT, duration BIGINT)"
        )
        for index in range(10):
            start = 99_900_000 if index == 2 else 100_900_000
            if index == 0:
                start = 98_900_000
            if index == 8:
                start = 131_800_000
            key = str(index)
            parent = (key, "p", "", "a", start, 200_000)
            child = (key, "c", "p", "b", start + 10_000, 50_000)
            rows = [parent, child]
            if index == 3:
                rows.append(child)
            if index == 4:
                rows.append((key, "d", "p", "c", start + 20_000, 20_000))
            if index == 5:
                rows[1] = (key, "c", "p", "a", start, 1)
            if index == 6:
                rows[1] = (key, "c", "p", "b", start - 1, 1)
            if index == 7:
                rows[1] = ("foreign", "c", "p", "b", start, 1)
            if index == 9:
                rows[1] = (key, "c", "p", "b", start, 100_000)
            db.executemany("INSERT INTO spans VALUES (?,?,?,?,?,?)", rows)
        db.execute(
            "COPY (SELECT *,startTime//1000 AS startTimeMillis FROM spans) TO ? (FORMAT parquet)",
            [str(path)],
        )
        assert network.buckets(db, path, 100) == [("b", 99, 150.0), ("b", 101, 150.0)]


def broker(system: str, budget: int, strong: bool = False) -> EvidenceBroker:
    spec = IncidentSpec(
        incident_id=UUID(int=21),
        system_id=system,
        split_id="train",
        alert_time_utc=ALERT,
        history_start=ALERT - timedelta(seconds=32),
        horizon_end=ALERT + timedelta(seconds=32),
        allowed_service_ids=NODES,
        permitted_modality_mask=("metrics", "traces"),
        topology_source="unknown",
        budget_vector=Budget(credits=budget, queries=budget),
    )
    samples = []
    for i, node in enumerate(NODES):
        for f in RE2_FEATURES:
            if f == "call-gap" and i != 3:
                continue
            for t in range(-4, 4):
                at = ALERT + timedelta(seconds=t)
                value = 1.0
                if t >= 0:
                    if f == "call-gap":
                        value = 200 if t == 3 else 2
                    if f == "re1_cpu" and strong and i == 0:
                        value = 5
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=node,
                        feature=f,
                        unit=UNITS[f],
                        event_time=at,
                        available_at=at + timedelta(seconds=int(f in TRACE_FEATURES)),
                        value=value,
                    )
                )
    return EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES))


@pytest.mark.parametrize("system", ["RE2-TT", "RE2-OB"])
@pytest.mark.parametrize("strong", [True, False])
def test_network_uses_paid_prefix_and_charges_missing(system: str, strong: bool) -> None:
    prefix: tuple[str, ...] = ()
    for budget in (8, 9, 10):
        b = broker(system, budget, strong)
        e = network_eval.acquire(
            b,
            UUID(int=22),
            0,
            Schedule(policy="network", budget=budget, seed=7),
            NODES,
            BytesIO(),
            network_eval.protocol(),
        )
        ids = tuple(r.evidence_id for r in e.evidence)
        assert ids[: len(prefix)] == prefix
        prefix = ids
        assert len(set(ids)) == b.total.queries == b.total.credits == budget
        assert [i for i, r in enumerate(e.evidence, 1) if r.query.feature == "call-gap"] == [
            i for i in ([9, 10] if strong else [7, 8]) if i <= budget
        ]
    assert sum(r.availability == "unavailable" for r in e.evidence) == 1
    assert network.bonus(NODES, e.evidence, 4, 1.5, 100).tolist() == [0, 0, 0, log(2), 0, 0]
    for minimum, ratio, floor in [(5, 1.5, 100), (4, 3, 100), (4, 1.5, 200)]:
        assert not network.bonus(NODES, e.evidence, minimum, ratio, floor).any()
    with pytest.raises(ValueError, match="duplicate"):
        network.bonus(NODES, e.evidence * 2, 4, 1.5, 100)


def test_trace_mask_release_and_cache() -> None:
    b = broker("RE2-OB", 1)
    b.advance(ALERT + timedelta(seconds=3.5))
    q = next(
        a for a in b.available_actions() if a.feature == "call-gap" and a.service_id == NODES[3]
    )
    assert (
        q.modality == "traces" and b.request(q.model_copy(update={"modality": "metrics"})) is None
    )
    r = b.request(q)
    assert r and r.summary.after_count == 3 and r.unit == "ms"
    b.advance(b.spec.horizon_end)
    assert b.request(q) == r and b.total.credits == 1
    assert (
        b.request(q.model_copy(update={"end": b.cursor})) is None
        and b.ledger[-1].reason == "budget"
    )


def test_reference_cannot_be_overwritten(tmp_path: Path) -> None:
    prior = tmp_path / "traces.jsonl"
    prior.write_bytes(b"previous")
    with pytest.raises(ValueError, match="separate"):
        network_eval.run_network(tmp_path)
    assert prior.read_bytes() == b"previous"


def test_scope_fails_closed() -> None:
    with pytest.raises(ValueError, match="scope"):
        network_eval.acquire(
            broker("RE2-TT", 8),
            UUID(int=22),
            0,
            Schedule(policy="network", budget=8),
            NODES[:-1],
            BytesIO(),
            network_eval.protocol(),
        )
