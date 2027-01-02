from math import log
from pathlib import Path
from uuid import UUID

import pytest

from faultlens import network_eval, resource_eval, resource_policy
from faultlens.benchmark import Row
from tests.test_packet import Channel, run

CFG = resource_eval.protocol()
RULE = network_eval.stopping_rule(CFG)
TAIL = network_eval.tail_rule(CFG)


@pytest.mark.parametrize("offset", [0, 3300])
@pytest.mark.parametrize("memory", [None, 0, 1, 1.99, 2, 3])
def test_sparse_memory(offset: int, memory: float | None) -> None:
    values: dict[Channel, float | None] = {
        (2, "re1_cpu"): None,
        (2, "span-p90"): None,
        (2, "memory"): memory,
    }
    peaks: dict[Channel, float] = {(3, "call-gap"): 150}
    old = run(values, hub=False, offset=offset, policy="leaf", peaks=peaks)
    a, b, c = [
        run(values, hub=False, cap=cap, offset=offset, policy="resource", peaks=peaks)
        for cap in (8, 9, 10)
    ]
    assert a.evidence == b.evidence[:8] and b.evidence == c.evidence[:9] == old.evidence[:9]
    assert resource_policy.support(b.evidence, RULE, TAIL) is None
    last = c.evidence[-1]
    assert last.query.feature == "memory" and last.query.service_id == UUID(int=offset + 3)
    assert last.cost.credits == 1 and (last.availability == "observed") == (memory is not None)
    floor = resource_policy.support(c.evidence, RULE, TAIL)
    if memory is not None and memory >= 2:
        assert (
            floor
            and floor[0] == last.query.service_id
            and floor[1] == pytest.approx(log(1 + 32 * (memory - 1)))
        )
        for change in ({"after_count": 3}, {"before": 0}, {"mad": None}):
            bad = last.model_copy(update={"summary": last.summary.model_copy(update=change)})
            assert resource_policy.memory_score(bad, TAIL, RULE) == 0
    else:
        assert floor is None


@pytest.mark.parametrize("level", [1, 2.99, 3, 4])
@pytest.mark.parametrize("gap", [1, 2])
def test_sparse_duration(level: float, gap: float) -> None:
    e = run(
        {(2, "re1_cpu"): None, (2, "span-p90"): level, (3, "call-gap"): gap},
        peaks={(3, "call-gap"): 150},
        hub=False,
        policy="resource",
        cap=8,
    )
    floor = resource_policy.support(e.evidence, RULE, TAIL)
    assert bool(floor) == (level >= 3 and gap < 2)
    if floor:
        assert floor == (UUID(int=3), 2 * log(level), "sparse-duration")


@pytest.mark.parametrize("offset", [0, 330])
@pytest.mark.parametrize("value", [None, 1, 12])
@pytest.mark.parametrize("blind", [False, True])
def test_downstream_probe(offset: int, value: float | None, blind: bool) -> None:
    values: dict[Channel, float | None] = {
        (3, "re1_cpu"): None,
        (0, "span-p90"): 3,
        (3, "span-p90"): value,
    }
    if blind:
        values.update({(3, "call-gap"): None, (4, "call-gap"): None})
    old = run(values, hub=False, offset=offset, policy="leaf")
    e = run(values, hub=False, offset=offset, policy="resource")
    assert old.evidence[:9] == e.evidence[:9]
    last = e.evidence[-1]
    assert last.query.feature == "span-p90" and last.query.service_id == UUID(int=offset + 4)
    assert last.cost.credits == 1 and (last.availability == "observed") == (value is not None)
    assert resource_policy.support(e.evidence, RULE, TAIL) is None


@pytest.mark.parametrize(
    "cpu,gap,other,trigger",
    [(7, 4, 1, True), (7, 3.9, 1, False), (7, 4, 4, False), (5, 12, 1, False)],
)
def test_corroborated_cpu(cpu: float, gap: float, other: float, trigger: bool) -> None:
    e = run(
        {(0, "re1_cpu"): None, (3, "re1_cpu"): cpu, (3, "call-gap"): gap, (4, "call-gap"): other},
        hub=False,
        policy="resource",
    )
    floor = resource_policy.support(e.evidence, RULE, TAIL)
    assert bool(floor) == trigger
    if floor:
        assert floor[0] == UUID(int=4) and floor[1] == pytest.approx(log(cpu * gap))


@pytest.mark.parametrize("hub", [False, True])
def test_keep_complete_or_strong_paths(hub: bool) -> None:
    cases: list[dict[Channel, float | None]] = [
        {},
        {(3, "re1_cpu"): None, (4, "re1_cpu"): 20},
        {(2, "re1_cpu"): None, (2, "span-p90"): None},
    ]
    for values in cases:
        old = run(values, hub=hub, policy="leaf")
        new = run(values, hub=hub, policy="resource")
        assert new.evidence == old.evidence
        assert resource_policy.support(new.evidence, RULE, TAIL) is None


def test_outages_and_protocol(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rows: list[Row] = [
        dict(probe=f, stable_top1=0, acquisition_top1=0, new_stable_top1=1, redirect_available=1)
        for f in ("memory", "span-p90")
    ]
    assert resource_eval.outcomes(rows)["without_memory"] == 1
    p = tmp_path / "other"
    p.touch()
    with pytest.raises(ValueError, match="separate"):
        resource_eval.run_resource(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        resource_eval.summarize([], CFG)
    monkeypatch.setattr(resource_eval, "REFERENCE", p)
    with pytest.raises(ValueError, match="reference"):
        resource_eval.protocol()
