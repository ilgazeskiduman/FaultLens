from datetime import UTC, datetime, timedelta
from io import BytesIO
from math import log
from pathlib import Path
from random import Random
from uuid import UUID

import numpy as np
import pytest

from faultlens import adaptive, coverage, coverage_eval, network_eval
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, Budget, IncidentSpec, Sample
from faultlens.replay import EvidenceBroker, ReplayProvider

NODES = tuple(UUID(int=i + 1) for i in range(10))
ALERT = datetime.fromtimestamp(100, UTC)


@pytest.mark.parametrize("seed", range(6))
def test_leaf_selection_is_invariant_to_identifiers(seed: int) -> None:
    rng = Random(seed)
    ids = tuple(rng.sample(NODES, len(NODES)))
    graph = {(ids[0], n) for n in ids[3:9]} | {(ids[8], ids[2])}
    roles = adaptive.profile(
        dict(zip(ids, [4.0, 3.0, 5.0, 1.0, 1.0, 3.0, 2.0, 1.0, 0.0, 0.0], strict=True)),
        [graph, graph, {(ids[0], ids[9])}],
    )
    assert coverage.leaves(ids, roles, 2) == (ids[7], ids[6])
    assert coverage.leaves(ids, roles, 1) == (ids[7],)
    with pytest.raises(ValueError, match="inventory"):
        coverage.leaves(ids[:-1] + ids[:1], roles, 2)


def broker(budget: int, leaf: float, hub: float, seconds: int) -> EvidenceBroker:
    spec = IncidentSpec(
        incident_id=UUID(int=80),
        system_id="RE2-OB",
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
    for node, peak in [(NODES[5], leaf), (NODES[0], hub)]:
        for tick in range(-4, seconds):
            at = ALERT + timedelta(seconds=tick)
            samples.append(
                Sample(
                    incident_id=spec.incident_id,
                    service_id=node,
                    feature="call-gap",
                    unit="ms",
                    event_time=at,
                    available_at=at + timedelta(seconds=1),
                    value=peak if tick == 0 else 4.0,
                )
            )
    return EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES))


@pytest.mark.parametrize("count", [1, 2])
@pytest.mark.parametrize(
    ("leaf", "hub", "seconds", "active"),
    [
        (200, 200, 3, 0),
        (200, 4, 3, 5),
        (200, 200, 2, None),
        (127, 4, 4, None),
        (100, 4, 4, None),
        (128, 4, 4, 5),
        (200, 200, 0, None),
    ],
)
def test_nested_paid_probes_and_shared_spikes(
    count: int, leaf: float, hub: float, seconds: int, active: int | None
) -> None:
    prefix: tuple[str, ...] = ()
    for budget in (8, 9, 10):
        b = broker(budget, leaf, hub, seconds)
        e = network_eval.acquire(
            b,
            UUID(int=90),
            0,
            Schedule(policy="coverage", budget=budget, seed=7),
            NODES,
            BytesIO(),
            coverage_eval.protocol(),
            NODES[5 : 5 + count],
        )
        ids = tuple(r.evidence_id for r in e.evidence)
        assert ids[: len(prefix)] == prefix
        prefix = ids
        assert b.total.queries == b.total.credits == len(set(ids)) == budget
        assert all(x.outcome == "accepted" for x in b.ledger)
    probes = e.evidence[5 + count :]
    assert probes[0].query.service_id == NODES[5]
    assert probes[1].query.service_id == NODES[0 if active is not None else 3]
    if active == 0:
        assert probes[2].query.feature == "span-p90" and probes[2].query.service_id == NODES[0]
    base = np.zeros(len(NODES))
    scores = coverage.bonus(
        NODES, e.evidence, base, minimum=4, after=3, floor=100, ratio=32, scale=8
    )
    assert not base.any()
    if active is None:
        assert not scores.any()
    else:
        assert scores[active] == pytest.approx(log((leaf if active == 5 else hub) / 32))
        assert np.count_nonzero(scores) == 1


def test_no_extra_leaf_keeps_network_purchases() -> None:
    args = (UUID(int=90), 0)
    profiles = adaptive.profile(dict.fromkeys(NODES, 0.0), [set()])
    assert coverage.leaves(NODES, profiles, 2) == ()
    purchases = []
    for arm in ("network", "coverage"):
        schedule = Schedule.model_validate(dict(policy=arm, budget=10, seed=7))
        episode = network_eval.acquire(
            broker(10, 0, 0, 0), *args, schedule, NODES, BytesIO(), coverage_eval.protocol()
        )
        purchases.append(episode.evidence)
    assert purchases[0] == purchases[1]


def test_prior_results_and_control_grid_are_protected(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text('{"config":"prior"}')
    with pytest.raises(ValueError, match="separate"):
        coverage_eval.run_coverage(tmp_path)
    with pytest.raises(ValueError, match="Network mismatch"):
        coverage_eval.summarize([], coverage_eval.protocol())
