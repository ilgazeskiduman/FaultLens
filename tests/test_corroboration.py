from datetime import UTC, datetime, timedelta
from io import BytesIO
from math import log, nan
from pathlib import Path
from random import Random
from uuid import UUID

import numpy as np
import pytest

from faultlens import confidence, corroboration, network_eval
from faultlens import corroboration_eval as study
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, UNITS, Budget, IncidentSpec, Sample
from faultlens.replay import EvidenceBroker, ReplayProvider


def simulate(
    cap: int,
    *,
    leaves: bool = True,
    peak: float | None = 20,
    relay: float = 6,
    offset: int = 0,
    hub: float = 2.1,
    burst: float = 1,
) -> EvidenceBroker:
    t = datetime.fromtimestamp(300, UTC)
    nodes = tuple(UUID(int=i + offset + 1) for i in range(7))
    spec = IncidentSpec(
        incident_id=UUID(int=1000 + offset),
        system_id="RE2-OB",
        split_id="validation",
        history_start=t - timedelta(seconds=32),
        alert_time_utc=t,
        horizon_end=t + timedelta(seconds=32),
        allowed_service_ids=nodes,
        topology_source="unknown",
        permitted_modality_mask=("metrics", "traces"),
        budget_vector=Budget(queries=cap, credits=cap),
    )
    samples = []
    for i, n in enumerate(nodes):
        for f in RE2_FEATURES:
            for j in range(-5, 5):
                value = 1.0
                if j >= 0:
                    if f == "latency-90" and i == 1:
                        value = relay if j == 4 else 2.0
                    if f == "latency-90" and i == 4:
                        if peak is None:
                            continue
                        value = peak if j == 4 else 1.5
                    if f == "re1_cpu" and not leaves and i == 0:
                        value = hub if j == 4 else 1.5
                    if f == "call-gap" and i == 3:
                        value = burst
                ts = t + timedelta(seconds=j)
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=n,
                        feature=f,
                        unit=UNITS[f],
                        value=value,
                        event_time=ts,
                        available_at=ts,
                    )
                )
    b = EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES))
    network_eval.acquire(
        b,
        UUID(int=300),
        0,
        Schedule(policy="corroborate", budget=cap, seed=7),
        nodes,
        BytesIO(),
        study.protocol(),
        nodes[5:] if leaves else (),
        nodes[4] if leaves else None,
    )
    assert b.total.credits == b.total.queries == len({r.action_id for r in b.evidence}) == cap
    return b


@pytest.mark.parametrize("leaves", [True, False])
@pytest.mark.parametrize("offset", [0, 20, 100])
def test_paid_nested_trajectories(leaves: bool, offset: int) -> None:
    b = simulate(10, leaves=leaves, offset=offset)
    for cap in (8, 9):
        assert simulate(cap, leaves=leaves, offset=offset).evidence == b.evidence[:cap]
    suffix = [(r.query.service_id.int - offset, r.query.feature) for r in b.evidence[7:]]
    assert suffix == (
        [(5, "latency-90"), (5, "call-gap"), (7, "re1_cpu")]
        if leaves
        else [(1, "span-p90"), (5, "call-gap"), (2, "span-p90")]
    )


@pytest.mark.parametrize("peak", [None, 2.0, 4.0, 20.0])
def test_child_support(peak: float | None) -> None:
    b = simulate(9, peak=peak)
    supported = peak is not None and peak >= 4
    assert b.evidence[8].query.feature == ("call-gap" if supported else "span-p90")
    if peak is None:
        assert b.evidence[7].availability == "unavailable"
    s = np.zeros(7)
    revised = corroboration.adjust(
        b.spec.allowed_service_ids, b.evidence, s, network_eval.tail_rule(study.protocol())
    )
    assert revised[4] == pytest.approx(log(peak / 1.5) if peak is not None and peak >= 4 else 0)
    assert not s.any() and revised.sum() == revised[4]
    assert corroboration.rise(b.evidence[7], 6) == (0, 0)


def test_existing_paths_win_and_weak_hub_falls_back() -> None:
    assert simulate(8, relay=12).evidence[7].query.feature == "call-gap"
    assert simulate(8, relay=3).evidence[7].query.feature == "span-p90"
    assert simulate(8, leaves=False, hub=1.9).evidence[7].query.feature == "call-gap"
    assert simulate(8, leaves=False, burst=300).evidence[7].query.feature == "call-gap"


@pytest.mark.parametrize("count", [2, 10, 41])
def test_smoothing_probability_floor_and_order(count: int) -> None:
    rng = Random(count)
    for _ in range(20):
        logits = sorted([rng.uniform(-15, 15) for _ in range(count)], reverse=True)
        logs = confidence.log_probabilities(logits, 0.25)
        p = corroboration.smooth(logs, 0.05)
        assert sum(p) == pytest.approx(1)
        assert p == tuple(sorted(p, reverse=True))
        assert min(p) >= 0.05 / count and max(p) <= 0.95 + 0.05 / count
    assert corroboration.smooth((0, -1e6), 0.05) == pytest.approx((0.975, 0.025))


@pytest.mark.parametrize("mass", [nan, -1, 1])
def test_bad_reserve(mass: float) -> None:
    with pytest.raises(ValueError):
        corroboration.smooth((0.0,), mass)


def test_reference_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "existing"
    p.touch()
    with pytest.raises(ValueError, match="separate"):
        study.run_corroboration(tmp_path)
    monkeypatch.setattr(study, "REFERENCE", p)
    with pytest.raises(ValueError, match="reference"):
        study.protocol()
