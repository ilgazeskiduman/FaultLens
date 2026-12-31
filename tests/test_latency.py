from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest

from faultlens import latency_eval, network_eval, stopping
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, UNITS, Budget, IncidentSpec, Sample
from faultlens.folds import Episode
from faultlens.replay import EvidenceBroker, ReplayProvider


def simulate(
    cap: int,
    leaves: int,
    *,
    shift: float = 3,
    hub: float = 220,
    downstream: float = 201,
    cpu: float = 1,
    missing: str = "",
    offset: int = 0,
) -> Episode:
    nodes = tuple(UUID(int=offset + i + 1) for i in range(7))
    at = datetime.fromtimestamp(100, UTC)
    spec = IncidentSpec(
        incident_id=UUID(int=100 + offset),
        system_id="RE2-OB",
        split_id="validation",
        allowed_service_ids=nodes,
        history_start=at - timedelta(seconds=32),
        alert_time_utc=at,
        horizon_end=at + timedelta(seconds=32),
        permitted_modality_mask=("metrics", "traces"),
        budget_vector=Budget(credits=cap, queries=cap),
        topology_source="unknown",
    )
    samples = []
    for i, node in enumerate(nodes):
        for feature in RE2_FEATURES:
            if missing == feature and i == 1:
                continue
            value = 1.0
            if feature == "re1_cpu" and i == 0:
                value = cpu
            if feature in ("latency-90", "span-p90") and i == 1:
                value = shift
            if feature == "call-gap":
                value = hub if i == 0 else downstream if i == 3 else 1
            for j in range(-4, 4):
                t = at + timedelta(seconds=j)
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=node,
                        unit=UNITS[feature],
                        feature=feature,
                        value=value if j >= 0 else 1,
                        event_time=t,
                        available_at=t,
                    )
                )
    b = EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES))
    schedule = Schedule(policy="latency", budget=cap, seed=7)
    e = network_eval.acquire(
        b,
        UUID(int=222),
        0,
        schedule,
        nodes,
        BytesIO(),
        latency_eval.protocol(),
        nodes[5 : 5 + leaves],
    )
    assert len(b.ledger) == len(e.evidence) == e.cost.credits == e.cost.queries <= cap
    return e


def actions(e: Episode, offset: int = 0) -> list[tuple[int, str]]:
    return [(r.query.service_id.int - 1 - offset, r.query.feature) for r in e.evidence]


@pytest.mark.parametrize("leaves", [0, 1, 2])
@pytest.mark.parametrize("shift", [1.0, 2.0])
def test_nested_actions_and_anonymous_nodes(leaves: int, shift: float) -> None:
    longest = simulate(10, leaves, shift=shift)
    path = actions(longest)
    assert len(path) == len(set(path)) == 10
    assert actions(simulate(10, leaves, shift=shift, offset=50), 50) == path
    for cap in (8, 9):
        assert simulate(cap, leaves, shift=shift).evidence == longest.evidence[:cap]


def test_relay_confirmation_and_deferred_cpu() -> None:
    e = simulate(10, 2)
    assert actions(e)[6:] == [(1, "latency-90"), (1, "span-p90"), (6, "re1_cpu"), (5, "call-gap")]
    absent = simulate(9, 2, missing="latency-90")
    assert absent.evidence[6].availability == "unavailable"
    assert actions(absent) == actions(e)[:9]
    quiet = simulate(10, 2, shift=1)
    assert actions(quiet)[6:] == [
        (1, "latency-90"),
        (5, "call-gap"),
        (3, "call-gap"),
        (6, "re1_cpu"),
    ]


def test_shared_gap_and_single_burst() -> None:
    e = simulate(10, 0)
    assert actions(e)[6:] == [(3, "call-gap"), (0, "call-gap"), (0, "latency-90"), (0, "span-p90")]
    nodes = tuple(UUID(int=i + 1) for i in range(7))
    rule = network_eval.stopping_rule(latency_eval.protocol())
    assert stopping.scores(nodes, e.evidence, rule)[1].argmax() == 0
    assert actions(simulate(10, 0, hub=1))[8:] == [(4, "call-gap"), (1, "span-p90")]
    assert actions(simulate(8, 0, downstream=100))[7] == (4, "call-gap")


@pytest.mark.parametrize("leaves", [0, 2])
def test_strong_cpu_and_missing_cpu(leaves: int) -> None:
    strong = simulate(10, leaves, cpu=10)
    assert len(strong.evidence) == (7 if leaves else 6)
    assert actions(simulate(10, leaves, cpu=3))[6][1] != "latency-90"
    if leaves:
        assert actions(simulate(10, leaves, cpu=2.999))[6][1] == "latency-90"
    missing = simulate(10, leaves, missing="re1_cpu")
    assert len(missing.evidence) == 10
    assert actions(missing)[6][1] != "latency-90"


def test_changed_controls_and_foreign_output(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="controls"):
        latency_eval.compare([], latency_eval.protocol(), "train")
    (tmp_path / "manifest.json").write_text('{"config":"other"}')
    with pytest.raises(ValueError, match="separate"):
        latency_eval.run_latency(tmp_path)
