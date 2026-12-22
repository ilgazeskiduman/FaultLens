from io import BytesIO
from random import Random
from uuid import UUID
from xml.etree import ElementTree

import numpy as np
import pytest

from faultlens.benchmark import Row
from faultlens.comparison import Schedule
from faultlens.replay import EvidenceBroker
from faultlens.temporal import signals
from faultlens.temporal_eval import acquire_series
from faultlens.training import INVENTORY, window
from faultlens.tt_budgets import chart, orders, protocol, summarize


def test_permutations_repeat_without_consulting_case_data() -> None:
    seeds = protocol()["random_seeds"]
    streams = {s: Random(s) for s in seeds}
    repeat = {s: Random(s) for s in seeds}
    seen = set()
    for _ in range(45):
        batch = orders(41, streams)
        assert batch == orders(41, repeat)
        for permutation in batch.values():
            assert sorted(permutation) == list(range(41))
            seen.add(permutation)
    assert len(seen) == 135


def fixture(hidden: int = 1) -> EvidenceBroker:
    return window(
        UUID(int=100),
        1685220134,
        (
            f"time,adservice_cpu,cartservice_cpu\n1685220133,1,{hidden}\n1685220134,2,{hidden}\n1685220135,4,{hidden}"
        ).encode(),
    ).broker(1, series=True)


def test_hidden_samples_cannot_change_acquired_features() -> None:
    results = []
    for hidden in (1, 1_000_000):
        b = fixture(hidden)
        e = acquire_series(
            b,
            UUID(int=42),
            0,
            BytesIO(),
            Schedule(policy="random", budget=1, seed=7),
            tuple(range(20)),
        )
        assert b.total.credits == b.total.queries == len(e.evidence) == 1
        assert not b.available_actions()
        assert not e.matrix[1:].any()
        series = signals(INVENTORY, e.evidence)
        assert not series[1:, :, 1].any()
        results.append((e.audit, e.matrix, series))
    assert results[0][0] == results[1][0]
    for i in (1, 2):
        np.testing.assert_array_equal(results[0][i], results[1][i])


@pytest.mark.parametrize("permutation", [None, (0,) * 20, tuple(range(19)), tuple(range(1, 21))])
def test_invalid_order_fails_before_payment(permutation: tuple[int, ...] | None) -> None:
    b = fixture()
    with pytest.raises(ValueError, match="random action order"):
        acquire_series(
            b, UUID(int=42), 0, BytesIO(), Schedule(policy="random", budget=1, seed=7), permutation
        )
    assert not b.ledger


def test_cannot_override_fixed_order_or_budget() -> None:
    for budget in (1, 2):
        b = fixture()
        with pytest.raises(ValueError, match="override|limits"):
            acquire_series(
                b,
                UUID(int=42),
                0,
                BytesIO(),
                Schedule(policy="fixed", budget=budget),
                tuple(range(20)),
            )
        assert not b.ledger


def example() -> tuple[list[Row], Row]:
    cfg = {**protocol(), "cases": 2, "groups": 2, "bootstrap_draws": 100}
    rows = []
    for b in cfg["budgets"]:
        for i in (0, 1):
            for seed in [None] if b == 41 else cfg["random_seeds"]:
                for m in cfg["methods"]:
                    hit = int(seed in (None, 7))
                    rows.append(
                        dict(
                            method=m,
                            incident_id=str(i),
                            group=str(i),
                            fold=i,
                            seed=seed,
                            budget=b,
                            queries=b,
                            credits=b,
                            policy="fixed" if seed is None else "random",
                            top1=hit,
                            top_k=hit,
                            reciprocal_rank=hit,
                            raw_bytes=10 * b,
                            returned_bytes=3 * b,
                            unavailable=0,
                            abstained=False,
                            failed=False,
                            audit_hash=f"{i}-{b}-{seed}",
                            first_place_size=1,
                            uniform_top1=hit,
                            root_queried=bool(hit),
                        )
                    )
    return rows, cfg


def test_same_cases_and_paired_deltas() -> None:
    rows, cfg = example()
    metrics = summarize(rows, cfg)
    assert len(metrics) == 25
    for m in metrics:
        assert m["cases"] == 2
        if m["budget"] == 41:
            assert m["top1"] == 1 and m["delta_vs_full"] == 0
        else:
            assert m["top1"] == m["root_queried"] == pytest.approx(1 / 3)
            assert m["low"] == m["high"] == m["delta_vs_full"] == pytest.approx(-2 / 3)
    svg = ElementTree.fromstring(chart(metrics))
    assert len(svg.findall(".//{*}polyline")) == 5
    dots = svg.findall(".//{*}circle")
    assert len(dots) == 25
    x = [float(d.attrib["cx"]) for d in dots[:5]]
    assert (x[1] - x[0]) / (x[-1] - x[0]) == pytest.approx(5 / 36, abs=1e-4)
    assert float(dots[4].attrib["cy"]) < float(dots[0].attrib["cy"])
    with pytest.raises(ValueError, match="series"):
        chart(metrics[:-1])


@pytest.mark.parametrize("key", ["queries", "fold", "seed", "audit_hash", "budget"])
def test_mismatched_cost_fold_seed_or_trace_fails(key: str) -> None:
    rows, cfg = example()
    rows[0][key] = 999
    with pytest.raises(ValueError):
        summarize(rows, cfg)
