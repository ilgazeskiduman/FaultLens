from datetime import timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest

from faultlens import delay_stress, guard, guard_eval, network_eval, recovery, recovery_eval
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, UNITS, Budget, Feature, Sample
from faultlens.replay import EvidenceBroker, ReplayProvider

type Channel = tuple[int, Feature]


def broker(cap: int, values: dict[Channel, float | None], offset: int = 0) -> EvidenceBroker:
    fixture, _ = delay_stress.fixture("local-work", 150, 8, False)
    nodes = tuple(UUID(int=i + offset + 1) for i in range(5))
    spec = fixture.spec.model_copy(
        update={"allowed_service_ids": nodes, "budget_vector": Budget(queries=cap, credits=cap)}
    )
    samples = []
    for i, node in enumerate(nodes):
        for f in RE2_FEATURES:
            v = values.get((i, f), 1.0)
            if v is None:
                continue
            for j in range(-6, 6):
                at = spec.alert_time_utc + timedelta(seconds=j)
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=node,
                        feature=f,
                        unit=UNITS[f],
                        value=1 if j < 0 else v,
                        event_time=at,
                        available_at=at,
                    )
                )
    return EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES), ())


@pytest.mark.parametrize("offset", [0, 157])
@pytest.mark.parametrize(
    "span,follow", [(None, "call-gap"), (1, "span-p90"), (1.5, "latency-90"), (8, "latency-90")]
)
def test_relay_path(span: float | None, follow: str, offset: int) -> None:
    cfg = guard_eval.protocol()
    previous: guard.Paid = ()
    for cap in (8, 9, 10):
        b = broker(cap, {(1, "re1_cpu"): None, (1, "span-p90"): span, (1, "call-gap"): 200}, offset)
        nodes = b.spec.allowed_service_ids
        e = recovery.acquire(
            b, UUID(int=6), 0, Schedule(policy="guard", budget=cap), nodes, BytesIO(), cfg
        )
        assert e.evidence[: len(previous)] == previous
        assert len(e.evidence) == len(b.ledger) == b.total.credits == cap
        previous = e.evidence
    assert previous[8].query.service_id == nodes[1] and previous[8].query.feature == "span-p90"
    assert previous[9].query.feature == follow
    assert previous[9].query.service_id == nodes[0 if follow == "span-p90" else 1]


@pytest.mark.parametrize("cpu", [None, 1.0])
@pytest.mark.parametrize("gap", [1, 100, 101, 500])
def test_redirect_respects_gaps_and_coverage(cpu: float | None, gap: float) -> None:
    cfg = guard_eval.protocol()
    b = broker(8, {(1, "re1_cpu"): cpu, (4, "call-gap"): gap})
    nodes = b.spec.allowed_service_ids
    recovery.acquire(b, UUID(int=6), 0, Schedule(policy="guard", budget=8), nodes, BytesIO(), cfg)
    rule = network_eval.stopping_rule(cfg)
    planned: guard.Key = (nodes[0], "span-p90")
    assert guard.redirect(planned, nodes, b.evidence, rule) == (
        nodes[int(cpu is None and gap <= 100)],
        "span-p90",
    )
    assert guard.redirect(planned, nodes, b.evidence[:7], rule) == planned
    other: guard.Key = (nodes[0], "call-gap")
    assert guard.redirect(other, nodes, b.evidence, rule) == other


def records(
    values: dict[Channel, float | None], last: Feature
) -> tuple[tuple[UUID, ...], guard.Paid]:
    b = broker(10, values)
    nodes = b.spec.allowed_service_ids
    b.advance(b.spec.horizon_end)
    actions = {(a.service_id, a.feature): a for a in b.available_actions()}
    plan: list[Channel] = [(i, "re1_cpu") for i in range(5)]
    plan.extend([(1, "span-p90"), (1, "call-gap"), (0, "latency-90"), (2, "span-p90"), (0, last)])
    for i, f in plan:
        assert b.request(actions[nodes[i], f]) is not None
    return nodes, b.evidence


@pytest.mark.parametrize(
    "cpu,span,gap,keep",
    [
        (6, 1, 100, True),
        (5.9, 1, 100, False),
        (6, 1, 101, False),
        (1, 4, 90, True),
        (1, 3.99, 90, False),
        (6, 1, None, False),
    ],
)
def test_gap_boundaries(cpu: float, span: float, gap: float | None, keep: bool) -> None:
    cfg = guard_eval.protocol()
    rule = network_eval.stopping_rule(cfg)
    tail = network_eval.tail_rule(cfg)
    nodes, paid = records(
        {(1, "re1_cpu"): cpu, (1, "span-p90"): span, (0, "call-gap"): gap}, "call-gap"
    )
    assert guard.retain(nodes[1], nodes[0], paid, rule, tail) == ("isolated-gap" if keep else None)
    assert guard.retain(nodes[1], nodes[0], paid[:9], rule, tail) is None
    assert guard.retain(nodes[1], nodes[1], paid, rule, tail) is None


@pytest.mark.parametrize(
    "cpu,latency,expected", [(1, 1, "shared-wait"), (None, 1, None), (1, 1.5, None), (2, 1, None)]
)
def test_missing_is_not_quiet(cpu: float | None, latency: float, expected: str | None) -> None:
    cfg = guard_eval.protocol()
    nodes, paid = records(
        {
            (1, "call-gap"): 200,
            (0, "span-p90"): 500,
            (0, "re1_cpu"): cpu,
            (0, "latency-90"): latency,
        },
        "span-p90",
    )
    assert (
        guard.retain(
            nodes[1], nodes[0], paid, network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg)
        )
        == expected
    )


@pytest.mark.parametrize("span,reason", [(3, "weak-span"), (4, None), (10, None)])
def test_span_correction(span: float, reason: str | None) -> None:
    cfg = guard_eval.protocol()
    nodes, paid = records({(1, "span-p90"): 2, (0, "span-p90"): span}, "span-p90")
    full = recovery_eval.predict(nodes, paid, (), cfg)
    assert full["ranking"][0] == str(nodes[0])
    assert (
        guard.retain(
            nodes[1], nodes[0], paid, network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg)
        )
        == reason
    )


def test_protocol_and_matching(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "other"
    p.touch()
    with pytest.raises(ValueError, match="separate"):
        guard_eval.run_guard(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        guard_eval.summarize([], guard_eval.protocol())
    with pytest.raises(ValueError, match="unmatched"):
        guard_eval.transitions([dict(incident_id="x", seed=1)], [dict(incident_id="x", seed=2)])
    monkeypatch.setattr(guard_eval, "REFERENCE", p)
    with pytest.raises(ValueError, match="reference"):
        guard_eval.protocol()
