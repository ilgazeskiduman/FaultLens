import json
from datetime import timedelta
from io import BytesIO
from math import log
from pathlib import Path
from typing import Literal
from uuid import UUID

import pytest

from faultlens import delay_stress, network_eval, packet, packet_eval, recovery
from faultlens.benchmark import Row
from faultlens.comparison import Schedule
from faultlens.contracts import (
    BACKUPS,
    PACKET_FEATURES,
    RE2_FEATURES,
    RESOURCE_FEATURES,
    UNITS,
    Budget,
    Feature,
    Sample,
    digest,
)
from faultlens.folds import Episode
from faultlens.replay import EvidenceBroker, ReplayProvider

type Channel = tuple[int, Feature]


def run(
    values: dict[Channel, float | None],
    *,
    hub: bool,
    cap: int = 10,
    offset: int = 0,
    policy: Literal["packet", "leaf", "resource"] = "packet",
    peaks: dict[Channel, float] | None = None,
) -> Episode:
    cfg = packet_eval.protocol()
    template, _ = delay_stress.fixture("local-work", 150, 8, False)
    nodes = tuple(UUID(int=i + offset + 1) for i in range(7))
    spec = template.spec.model_copy(
        update={"allowed_service_ids": nodes, "budget_vector": Budget(queries=cap, credits=cap)}
    )
    catalogue = RESOURCE_FEATURES if policy == "resource" else PACKET_FEATURES
    samples = []
    for i, n in enumerate(nodes):
        for f in catalogue:
            value = values.get((i, f), 1.0)
            if value is None:
                continue
            for tick in range(-6, 6):
                at = spec.alert_time_utc + timedelta(seconds=tick)
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=n,
                        feature=f,
                        unit=UNITS[f],
                        value=(peaks or {}).get((i, f), value)
                        if tick == 5
                        else value
                        if tick >= 0
                        else 1,
                        event_time=at,
                        available_at=at,
                    )
                )
    b = EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=catalogue), ())
    stream = BytesIO()
    e = recovery.acquire(
        b,
        UUID(int=2),
        0,
        Schedule(policy=policy, budget=cap),
        nodes,
        stream,
        cfg,
        nodes[5:] if hub else (),
        nodes[4] if hub else None,
    )
    assert e.audit == digest(json.loads(stream.getvalue()))
    assert len(e.evidence) == len(b.ledger) == b.total.credits == b.total.queries <= cap
    assert all(r.query.feature not in (*BACKUPS, "memory") for r in e.evidence[:9])
    return e


@pytest.mark.parametrize("hub", [True, False])
@pytest.mark.parametrize("offset", [0, 301])
@pytest.mark.parametrize("value", [None, 1.0, 2.0])
def test_backup_charges_and_prefixes(hub: bool, offset: int, value: float | None) -> None:
    values: dict[Channel, float | None]
    if hub:
        values = {(5, "call-gap"): None, (0, "call-gap"): None, (0, "workload"): value}
    else:
        values = {(2, "span-p90"): None, (2, "re1_cpu"): None, (2, "socket"): value}
    a, b, c = [run(values, hub=hub, cap=cap, offset=offset) for cap in (8, 9, 10)]
    assert c.evidence[:9] == b.evidence and b.evidence[:8] == a.evidence
    q = c.evidence[-1]
    assert q.query.feature == ("workload" if hub else "socket")
    assert q.query.service_id.int == offset + (1 if hub else 3)
    assert (q.availability == "observed") == (value is not None)
    cfg = packet_eval.protocol()
    result = packet.support(
        c.evidence, network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg), 0
    )
    if value == 2:
        assert result and result[0] == q.query.service_id and result[1] == pytest.approx(log(2))
    else:
        assert result is None


@pytest.mark.parametrize("value,trigger", [(1, False), (2.99, False), (3, True), (5, True)])
def test_sparse_span_floor(value: float, trigger: bool) -> None:
    cfg = packet_eval.protocol()
    e = run({(2, "re1_cpu"): None, (2, "span-p90"): value}, hub=False, cap=8)
    rule, tail = network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg)
    assert bool(packet.support(e.evidence, rule, tail, 0)) == trigger
    assert packet.support(e.evidence, rule, tail, log(3)) is None
    assert packet.support(e.evidence[:7], rule, tail, 0) is None


@pytest.mark.parametrize("burst", [101, 200, 800])
def test_gap_and_hub_evidence(burst: int) -> None:
    cfg = packet_eval.protocol()
    e = run({(5, "call-gap"): burst, (0, "call-gap"): None, (0, "span-p90"): 10}, hub=True)
    assert e.evidence[-1].query.feature == "span-p90"
    assert packet.support(
        e.evidence, network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg), 0
    ) == (UUID(int=1), log(10), "hub-span")
    protected = run({(3, "call-gap"): burst, (2, "span-p90"): None}, hub=False)
    assert not any(r.query.feature in BACKUPS for r in protected.evidence)


@pytest.mark.parametrize("hub", [True, False])
def test_no_outage_or_strong_cpu(hub: bool) -> None:
    for e in (run({}, hub=hub), run({(1, "re1_cpu"): 10, (2, "re1_cpu"): None}, hub=hub)):
        assert all(r.query.feature not in BACKUPS for r in e.evidence)
        assert not packet.weak(e.evidence, network_eval.tail_rule(packet_eval.protocol()))


@pytest.mark.parametrize("feature", BACKUPS)
def test_catalogue_is_explicit(feature: Feature) -> None:
    b, _ = delay_stress.fixture("local-work", 150, 8, False)
    b = EvidenceBroker(b.spec, ReplayProvider(b.spec, (), catalogue=RE2_FEATURES), ())
    b.advance(b.spec.horizon_end)
    a = next(x for x in b.available_actions() if x.feature == "re1_cpu").model_copy(
        update={"feature": feature}
    )
    assert b.request(a) is None and b.ledger[-1].reason == "catalogue"
    assert feature not in RE2_FEATURES


@pytest.mark.parametrize("probability", [0, 0.2, 1])
def test_sensitivity(probability: float) -> None:
    rows: list[Row] = [dict(stable_top1=0, new_stable_top1=1, acquisition_top1=0, without_backup=0)]
    result = packet_eval.outcomes(rows, probability)
    assert result["expected_hits"] == pytest.approx(1 - probability)
    assert result["gains"] == 1 and result["losses"] == 0


def test_binding_and_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "unrelated"
    p.touch()
    with pytest.raises(ValueError, match="probability"):
        packet_eval.outcomes([], 1.01)
    with pytest.raises(ValueError, match="separate"):
        packet_eval.run_packet(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        packet_eval.summarize([], packet_eval.protocol())
    monkeypatch.setattr(packet_eval, "REFERENCE", p)
    with pytest.raises(ValueError, match="reference"):
        packet_eval.protocol()
