import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest

from faultlens import network_eval, stopping, stopping_eval, tt_multimodal
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, Budget, IncidentSpec, Sample
from faultlens.replay import EvidenceBroker, ReplayProvider

NODES = tuple(UUID(int=i + 1) for i in range(7))
ALERT = datetime.fromtimestamp(100, UTC)


def replay(
    cap: int,
    first: float,
    second: float,
    *,
    gap: float = 1,
    missing: int = -1,
    empty_gap: bool = False,
) -> EvidenceBroker:
    spec = IncidentSpec(
        incident_id=UUID(int=81),
        system_id="RE2-OB",
        split_id="train",
        alert_time_utc=ALERT,
        history_start=ALERT - timedelta(seconds=32),
        horizon_end=ALERT + timedelta(seconds=32),
        allowed_service_ids=NODES,
        permitted_modality_mask=("metrics", "traces"),
        topology_source="unknown",
        budget_vector=Budget(credits=cap, queries=cap),
    )
    data = []
    for i, n in enumerate(NODES):
        for tick in range(-4, 4):
            at = ALERT + timedelta(seconds=tick)
            if i != missing:
                data.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=n,
                        feature="re1_cpu",
                        unit="source",
                        event_time=at,
                        available_at=at,
                        value=(first if i == 0 else second if i == 1 else 1) if tick >= 0 else 1,
                    )
                )
            if i != 5 or not empty_gap:
                data.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=n,
                        feature="call-gap",
                        unit="ms",
                        event_time=at,
                        available_at=at + timedelta(seconds=1),
                        value=gap if i == 5 and tick == 0 else 1,
                    )
                )
    return EvidenceBroker(spec, ReplayProvider(spec, tuple(data), catalogue=RE2_FEATURES))


def purchase(b: EvidenceBroker, *, fixed: bool = False) -> bytes:
    stream = BytesIO()
    schedule = Schedule(policy="coverage" if fixed else "stop", budget=b.remaining.credits, seed=7)
    network_eval.acquire(
        b, UUID(int=98), 0, schedule, NODES, stream, stopping_eval.protocol(), NODES[5:]
    )
    return stream.getvalue()


@pytest.mark.parametrize("cap", [8, 9, 10])
@pytest.mark.parametrize("future", [1.0, 1000.0])
def test_clear_lead_stops_before_unseen_gap(cap: int, future: float) -> None:
    b = replay(cap, 8, 2, gap=future)
    trace = purchase(b)
    assert trace == purchase(replay(cap, 8, 2, gap=1))
    assert len(b.ledger) == b.total.queries == b.total.credits == 7
    assert all(r.query.feature == "re1_cpu" for r in b.evidence)
    assert b.remaining.queries == b.remaining.credits == cap - 7
    result = json.loads(trace)
    assert result["termination"] == "margin" and result["unspent"] == cap - 7
    baseline = replay(cap, 8, 2, gap=future)
    purchase(baseline, fixed=True)
    assert b.evidence == baseline.evidence[:7] and baseline.total.queries == cap


def test_close_lead_requires_three_observed_steps() -> None:
    b = replay(10, 7, 6)
    trace = json.loads(purchase(b))
    assert [c["streak"] for c in trace["checks"]][-3:] == [1, 2, 3]
    assert trace["termination"] == "persistent" and b.total.queries == 9
    reset = json.loads(purchase(replay(10, 7, 6, empty_gap=True)))
    assert reset["termination"] == "cap"
    assert [c["streak"] for c in reset["checks"]][-4:] == [1, 0, 1, 2]


@pytest.mark.parametrize(
    ("first", "second", "missing", "gap", "reason"),
    [
        (7.0, 7.0, -1, 1.0, "tie"),
        (5.0, 1.0, -1, 1.0, "weak"),
        (8.0, 1.0, 4, 1.0, "incomplete"),
        (7.0, 6.0, -1, 1000.0, "weak"),
    ],
)
def test_insufficient_evidence_uses_cap(
    first: float, second: float, missing: int, gap: float, reason: str
) -> None:
    b = replay(10, first, second, missing=missing, gap=gap)
    trace = json.loads(purchase(b))
    assert trace["termination"] == "cap" and b.total.queries == 10
    assert trace["checks"][-1]["reason"] == reason


def test_no_reentry_or_silent_truncation() -> None:
    b = replay(10, 8, 1)
    purchase(b)
    cfg = network_eval.stopping_rule(stopping_eval.protocol())
    with pytest.raises(ValueError, match="sequence"):
        stopping.check(NODES, NODES, b.evidence, stopping.Check(6, reason="margin"), cfg)
    for policy in ("coverage", "stop"):
        with pytest.raises(ValueError, match="incomplete|missing stop"):
            tt_multimodal.finish_acquisition(
                b,
                UUID(int=98),
                0,
                Schedule.model_validate(dict(policy=policy, budget=10)),
                BytesIO(),
                4,
            )


def test_rule_receives_only_numeric_settings() -> None:
    cfg = stopping_eval.protocol()
    rule = network_eval.stopping_rule(cfg)
    assert rule == network_eval.stopping_rule({**cfg, "files": {"other": 99}, "budgets": []})
    assert not hasattr(rule, "files") and not hasattr(rule, "budgets")


def test_preserve_previous_run_and_reject_missing_controls(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text('{"config":"other"}')
    with pytest.raises(ValueError, match="separate"):
        stopping_eval.run_stopping(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        stopping_eval.summarize([], stopping_eval.protocol())
