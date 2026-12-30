from datetime import UTC, datetime, timedelta
from io import BytesIO
from random import Random
from typing import Literal
from uuid import UUID
from xml.etree import ElementTree

import numpy as np
import pytest

from faultlens import tt_baselines
from faultlens.benchmark import Row
from faultlens.comparison import Schedule
from faultlens.contracts import Budget, DependencyEdge, EvidenceRecord, IncidentSpec, Sample
from faultlens.folds import Episode
from faultlens.graph_policy import neighbors
from faultlens.replay import RE2_CPU, EvidenceBroker, ReplayProvider
from faultlens.tabular import Matrix
from faultlens.temporal_eval import Selector, acquire_series
from faultlens.tt_policies import area, chart, protocol, summarize

NODES = tuple(UUID(int=i + 1) for i in range(7))
AT = datetime(2020, 1, 1, tzinfo=UTC)


def edge(i: int, j: int) -> DependencyEdge:
    return DependencyEdge(
        caller=NODES[i],
        callee=NODES[j],
        count=1,
        observed=True,
        start=AT - timedelta(seconds=1),
        end=AT,
    )


EDGES = (edge(0, 1), edge(1, 0), edge(0, 2), edge(3, 4), edge(3, 5))


def episode(
    policy: Literal[
        "centrality", "neighborhood", "utility", "explore", "hybrid", "lottery", "sparse"
    ],
    order: tuple[int, ...],
    budget: int = 2,
    edges: tuple[DependencyEdge, ...] = EDGES,
    anchor: int = 3,
    hidden: int = 4,
    selector: Selector | None = None,
) -> Episode:
    spec = IncidentSpec(
        incident_id=UUID(int=111),
        system_id="RE2-TT",
        split_id="train",
        history_start=AT - timedelta(seconds=32),
        alert_time_utc=AT,
        horizon_end=AT + timedelta(seconds=32),
        permitted_modality_mask=("metrics",),
        allowed_service_ids=NODES,
        topology_source="observed" if edges else "unknown",
        budget_vector=Budget(credits=budget, queries=budget),
    )
    samples = tuple(
        Sample(
            incident_id=spec.incident_id,
            service_id=n,
            feature="re1_cpu",
            unit="source",
            event_time=t,
            available_at=t,
            value=float(value),
        )
        for i, n in enumerate(NODES)
        for t, value in [
            (AT - timedelta(seconds=1), 1),
            (AT, anchor if i == 0 else hidden if i == 6 else 2),
        ]
    )
    b = EvidenceBroker(spec, ReplayProvider(spec, samples, catalogue=RE2_CPU), edges, series=True)
    return acquire_series(
        b,
        UUID(int=222),
        0,
        BytesIO(),
        Schedule(policy=policy, budget=budget, seed=7),
        order,
        selector,
    )


def services(e: Episode) -> list[int]:
    return [NODES.index(r.query.service_id) for r in e.evidence]


def test_sparse_schedule_filters_hubs_and_keeps_degree_one() -> None:
    from faultlens.tt_explore import Explorer

    def greedy(
        order: tuple[UUID, ...], edges: tuple[DependencyEdge, ...], paid: tuple[EvidenceRecord, ...]
    ) -> UUID:
        return next(n for n in order if n not in {r.query.service_id for r in paid})

    loads = dict(zip(NODES, [100.0, 0.0, 0.0, 200.0, 40.0, 80.0, 50.0], strict=True))
    order = (1, 2, 4, 0, 3, 5, 6)
    sparse = Explorer(greedy, "sparse", 4, NODES[::-1], loads)
    lottery = Explorer(greedy, "lottery", 4, NODES[::-1])
    # 0 and 3 are hubs, 5 is a leaf and 6 has no links.
    assert services(episode("sparse", order, 4, selector=sparse)) == [1, 2, 4, 5]
    assert services(episode("lottery", order, 4, selector=lottery)) == [1, 2, 4, 6]
    for value in [0, 1, 9999]:
        assert services(episode("sparse", order, 4, hidden=value, selector=sparse)) == [1, 2, 4, 5]
    loads[NODES[6]] = 80
    assert services(episode("sparse", order, 4, selector=sparse)) == [1, 2, 4, 6]
    loads.pop(NODES[6])
    with pytest.raises(ValueError, match="profile"):
        episode("sparse", order, 4, selector=sparse)


@pytest.mark.parametrize("policy", ["lottery", "sparse"])
def test_sparse_fallback_and_alternation(policy: Literal["lottery", "sparse"]) -> None:
    from faultlens.tt_explore import Explorer

    def greedy(
        order: tuple[UUID, ...], edges: tuple[DependencyEdge, ...], paid: tuple[EvidenceRecord, ...]
    ) -> UUID:
        return next(n for n in order if n not in {r.query.service_id for r in paid})

    ring = tuple(edge(i, (i + 1) % 7) for i in range(7))
    order = tuple(range(7))
    rule = Explorer(greedy, policy, 2, NODES[::-1], dict.fromkeys(NODES, 1.0))
    expected = [0, 6, 1, 2, 3, 5, 4]
    for b in range(1, 8):
        result = episode(policy, order, b, edges=ring, selector=rule)
        assert services(result) == expected[:b]
        assert result.cost.credits == result.cost.queries == b


def test_only_learned_policies_can_supply_a_selector() -> None:
    order = tuple(range(7))
    with pytest.raises(ValueError, match="selector"):
        episode("utility", order)
    with pytest.raises(ValueError, match="selector"):
        episode("explore", order)
    with pytest.raises(ValueError, match="selector"):
        episode("hybrid", order)
    with pytest.raises(ValueError, match="selector"):
        episode("centrality", order, selector=lambda *args: NODES[0])
    for invalid in (NODES[0], UUID(int=999)):
        with pytest.raises(ValueError, match="ineligible"):
            episode("utility", order, selector=lambda *args, node=invalid: node)


@pytest.mark.parametrize("arm", ["explore", "hybrid"])
def test_exploration_keeps_budget_and_paid_prefix(arm: Literal["explore", "hybrid"]) -> None:
    from faultlens.tt_explore import Explorer

    seen = []

    def greedy(
        order: tuple[UUID, ...], edges: tuple[DependencyEdge, ...], paid: tuple[EvidenceRecord, ...]
    ) -> UUID:
        seen.append(len(paid))
        return next(n for n in order if n not in {r.query.service_id for r in paid})

    for seed in range(10):
        order = tuple(Random(seed).sample(range(7), 7))
        draws = tuple(Random(seed + 1000).sample(NODES, 7))
        selector = Explorer(greedy, arm, 2, draws)
        seen.clear()
        whole = episode(arm, order, 7, selector=selector)
        assert seen == [0, 2, 4, 6]
        picks = services(whole)
        assert sorted(picks) == list(range(7))
        assert picks[3] == next(NODES.index(n) for n in draws if NODES.index(n) not in picks[:3])
        for budget in (1, 2, 3, 5):
            part = episode(arm, order, budget, selector=selector)
            assert services(part) == picks[:budget]
            assert part.cost.credits == part.cost.queries == budget


def test_utility_sees_only_paid_prefix_and_ignores_hidden_changes() -> None:
    from xgboost import XGBRegressor

    from faultlens.utility import COLUMNS, Policy

    # A constant signed prediction forces the seeded tie break, even below zero.
    model = XGBRegressor(n_estimators=1, n_jobs=1).fit(np.zeros((10, len(COLUMNS))), -np.ones(10))
    choose = Policy(model)
    order = (0, 2, 3, 4, 5, 1, 6)
    for hidden in (0, 99, 10000):
        for budget in (1, 3, 6):
            e = episode("utility", order, budget, hidden=hidden, selector=choose)
            assert services(e) == list(order[:budget])
            assert e.cost.queries == e.cost.credits == budget
    assert choose.decisions == choose.negative == 30


def test_counterfactual_masks_match_projection_of_paid_records() -> None:
    from faultlens.tabular import features
    from faultlens.utility import masked

    full = episode("centrality", tuple(range(7)), 7)
    masks = np.asarray([[bool(i & (1 << j)) for j in range(7)] for i in range(128)])
    states = masked(full.matrix, masks)
    for selection, state in zip(masks, states, strict=True):
        paid = tuple(r for r in full.evidence if selection[NODES.index(r.query.service_id)])
        np.testing.assert_array_equal(state, features(NODES, paid)[:, :6])


def test_tabular_inference_keeps_policy_batch_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    class Stub:
        def margins(self, x: Matrix) -> dict[str, Matrix]:
            seen.append(len(x))
            return {"logistic": np.full(len(x), len(seen))}

        def export(self) -> Row:
            return {}

    monkeypatch.setattr(tt_baselines, "fit_fold", lambda *args, **kwargs: ({}, {}))
    monkeypatch.setattr(tt_baselines, "fit", lambda *args: Stub())
    order = tuple(range(7))
    a = episode("centrality", order)
    b = episode("neighborhood", order)
    scores, _ = tt_baselines.fit_rankers(
        [a], [a, a, b, b], {}, {a.incident: NODES[0]}, protocol(), NODES
    )
    assert seen == [14, 14]
    np.testing.assert_array_equal(scores["logistic"][:, 0], [1, 1, 2, 2])


def test_neighborhood_responds_to_paid_shift_and_handles_zero() -> None:
    order = tuple(range(7))
    assert neighbors(NODES, EDGES)[NODES[0]] == {NODES[1], NODES[2]}
    assert services(episode("centrality", order)) == [0, 3]
    assert services(episode("neighborhood", order)) == [0, 1]
    assert services(episode("neighborhood", order, anchor=1)) == [0, 3]
    assert services(episode("neighborhood", order, anchor=0)) == [0, 1]
    assert services(episode("neighborhood", order, 4)) == [0, 1, 2, 3]


def test_anchors_compete_by_shift_then_purchase_order() -> None:
    edges = (edge(0, 1), edge(1, 2), edge(0, 3))
    order = tuple(range(7))
    assert services(episode("neighborhood", order, 3, edges, anchor=2)) == [0, 1, 3]
    assert services(episode("neighborhood", order, 3, edges, anchor=1)) == [0, 1, 2]


@pytest.mark.parametrize("policy", ["centrality", "neighborhood"])
def test_unseen_values_cannot_change_next_action(
    policy: Literal["centrality", "neighborhood"],
) -> None:
    order = tuple(range(7))
    assert episode(policy, order, hidden=99).audit == episode(policy, order, hidden=1).audit


@pytest.mark.parametrize("policy", ["centrality", "neighborhood"])
def test_nested_prefixes_no_duplicates_and_empty_graph_fallback(
    policy: Literal["centrality", "neighborhood"],
) -> None:
    for seed in range(5):
        order = tuple(Random(seed).sample(range(7), 7))
        assert services(episode(policy, order, 7, ())) == list(order)
        full = services(episode(policy, order, 7))
        assert sorted(full) == list(range(7))
        for b in (1, 3, 5):
            e = episode(policy, order, b)
            assert services(e) == full[:b]
            assert e.cost.credits == e.cost.queries == b


def test_no_unknown_edges_or_self_loops() -> None:
    for invalid in (edge(0, 0), edge(0, 6), edge(1, 2).model_copy(update={"observed": False})):
        with pytest.raises(ValueError, match="policy edge"):
            neighbors(NODES[:6], (invalid,))


def fixture() -> tuple[list[Row], Row]:
    cfg = {**protocol(), "cases": 2, "groups": 2, "bootstrap_draws": 60}
    rows = []
    for b in cfg["budgets"]:
        for p in cfg["policies"] if b < 41 else ["fixed"]:
            for seed in cfg["random_seeds"] if b < 41 else [None]:
                for i in range(2):
                    for m in cfg["methods"]:
                        hit = int(
                            p in ("fixed", "centrality") or (p == "neighborhood" and seed == 7)
                        )
                        rows.append(
                            dict(
                                policy=p,
                                seed=seed,
                                budget=b,
                                queries=b,
                                credits=b,
                                method=m,
                                incident_id=str(i),
                                fold=i,
                                group=str(i),
                                audit_hash=f"{i}/{p}/{b}/{seed}",
                                top1=hit,
                                top_k=hit,
                                reciprocal_rank=hit,
                                raw_bytes=10 * b,
                                returned_bytes=3 * b,
                                unavailable=0,
                                abstained=False,
                                failed=False,
                                first_place_size=1,
                                uniform_top1=hit,
                                root_queried=bool(hit),
                            )
                        )
    return rows, cfg


def test_paired_areas_use_actual_widths_and_one_full_endpoint() -> None:
    rows, cfg = fixture()
    metrics, areas = summarize(rows, cfg)
    assert len(metrics) == 75 and len(areas) == 15
    assert area({41: 1, 5: 0, 30: 0}) == pytest.approx(5.5 / 36)
    for m in metrics:
        expected = (
            1
            if m["budget"] == 41
            else {"random": 0, "centrality": 1, "neighborhood": 1 / 3}[m["policy"]]
        )
        assert m["top1"] == pytest.approx(expected)
    for a in areas:
        assert a["low"] == a["high"] == pytest.approx(a["delta_vs_random"])
        if a["policy"] == "centrality":
            assert a["normalized_area"] == 1 and a["delta_vs_random"] == pytest.approx(1 - 5.5 / 36)
    svg = ElementTree.fromstring(chart(metrics))
    assert len(svg.findall(".//{*}polyline")) == 18 and len(svg.findall(".//{*}circle")) == 90
    with pytest.raises(ValueError, match="chart"):
        chart(metrics[1:])


@pytest.mark.parametrize("key", ["policy", "seed", "queries", "fold", "audit_hash"])
def test_mismatched_comparison_rejected(key: str) -> None:
    rows, cfg = fixture()
    rows[0][key] = 999
    with pytest.raises(ValueError):
        summarize(rows, cfg)
