from math import log
from pathlib import Path
from uuid import UUID

import pytest

from faultlens import leaf, leaf_eval, network_eval, recovery_eval
from faultlens.benchmark import Row
from tests.test_packet import Channel, run

CFG = leaf_eval.protocol()
RULE = network_eval.stopping_rule(CFG)
TAIL = network_eval.tail_rule(CFG)


@pytest.mark.parametrize("offset", [0, 3200])
@pytest.mark.parametrize("gap", [None, 1.2])
@pytest.mark.parametrize("span", [None, 1, 31.99, 32, 300])
def test_terminal_span(offset: int, gap: float | None, span: float | None) -> None:
    values: dict[Channel, float | None] = {
        (5, "re1_cpu"): None,
        (5, "call-gap"): gap,
        (5, "span-p90"): span,
    }
    old = run(values, hub=True, offset=offset)
    a, b, c = [run(values, hub=True, offset=offset, cap=cap, policy="leaf") for cap in (8, 9, 10)]
    assert c.evidence[:9] == b.evidence == old.evidence[:9]
    assert a.evidence == b.evidence[:8]
    last = c.evidence[-1]
    assert last.query.feature == "span-p90" and last.query.service_id == UUID(int=offset + 6)
    assert last.cost.credits == 1 and (last.availability == "unavailable") == (span is None)
    assert leaf.support(b.evidence, RULE, TAIL) is None
    floor = leaf.support(c.evidence, RULE, TAIL)
    if span is not None and span >= 32:
        assert floor == (last.query.service_id, log(span / 8), "leaf-span")
    else:
        assert floor is None


@pytest.mark.parametrize("ratio", [3.99, 4, 20])
@pytest.mark.parametrize("cap", [8, 9, 10])
def test_sustained_gap(ratio: float, cap: int) -> None:
    e = run({(5, "re1_cpu"): None, (5, "call-gap"): ratio}, hub=True, cap=cap, policy="leaf")
    floor = leaf.support(e.evidence, RULE, TAIL)
    if ratio < 4:
        assert floor is None
    else:
        assert floor == (UUID(int=6), log(ratio), "leaf-gap")
        assert not any(r.query.feature == "span-p90" for r in e.evidence)
        gap = e.evidence[7]
        short = gap.model_copy(
            update={"summary": gap.summary.model_copy(update={"after_count": 3})}
        )
        assert leaf.support((*e.evidence[:7], short), RULE, TAIL) is None


@pytest.mark.parametrize(
    "values",
    [
        {},
        {(1, "re1_cpu"): None, (5, "call-gap"): 20},
        {(0, "re1_cpu"): 5, (5, "re1_cpu"): None},
        {(5, "re1_cpu"): None, (1, "latency-90"): None},
        {(5, "re1_cpu"): None, (1, "latency-90"): 5},
        {(5, "re1_cpu"): None, (5, "call-gap"): None, (0, "call-gap"): 200},
    ],
)
def test_preserve_other_paths(values: dict[Channel, float | None]) -> None:
    for hub in (True, False):
        old = run(values, hub=hub)
        new = run(values, hub=hub, policy="leaf")
        assert new.evidence == old.evidence
        assert leaf.support(new.evidence, RULE, TAIL) is None


def test_only_raise_scores_and_abstain_on_ties() -> None:
    e = run({(5, "re1_cpu"): None, (5, "call-gap"): 4}, hub=True, cap=8, policy="leaf")
    base: Row = dict(ranking=[str(UUID(int=i)) for i in (1, 6)], logits=[log(4), 0.0])
    floor = leaf.support(e.evidence, RULE, TAIL)
    result = recovery_eval.apply_floor(base, e.evidence, CFG, floor)
    assert result["tie"] and result["decision"] is None
    assert recovery_eval.apply_floor(result, e.evidence, CFG, floor) is result
    assert base["logits"][1] == 0


@pytest.mark.parametrize("scale,accepted", [(1, False), (2, True), (30, True)])
def test_relative_gap(scale: int, accepted: bool) -> None:
    e = run(
        {(5, "re1_cpu"): None, (3, "re1_cpu"): 4, (5, "call-gap"): 20},
        hub=True,
        cap=8,
        policy="leaf",
    )
    cpu = e.evidence[3]
    # Rescale the starting level but keep the absolute CPU change at three units.
    record = cpu.model_copy(
        update={
            "summary": cpu.summary.model_copy(
                update={"before": scale, "after": scale + 3, "peak": scale + 3}
            )
        }
    )
    paid = (*e.evidence[:3], record, *e.evidence[4:])
    assert leaf.support(paid, RULE, TAIL) is None
    assert bool(leaf.relative_support(paid, RULE, TAIL)) == accepted
    assert leaf.relative_support(paid[:7], RULE, TAIL) is None
    short = record.model_copy(
        update={"summary": record.summary.model_copy(update={"before_count": 2})}
    )
    assert leaf.relative_support((*paid[:3], short, *paid[4:]), RULE, TAIL) is None


def test_relative_arm_binding() -> None:
    with pytest.raises(ValueError, match="purchases"):
        leaf_eval.summarize([], leaf_eval.relative_protocol())


def test_leaf_protocol(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "other"
    p.touch()
    with pytest.raises(ValueError, match="separate"):
        leaf_eval.run_leaf(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        leaf_eval.summarize([], CFG)
    monkeypatch.setattr(leaf_eval, "REFERENCE", p)
    with pytest.raises(ValueError, match="reference"):
        leaf_eval.protocol()
