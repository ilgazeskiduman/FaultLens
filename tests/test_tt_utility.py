from dataclasses import replace
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

from faultlens.comparison import Schedule
from faultlens.contracts import Cost
from faultlens.folds import Episode
from faultlens.tt_utility import contrasts, protocol, verify_controls
from faultlens.utility import COLUMNS, descriptors, fit_policy, gains, masked


def test_gain_is_signed_change_in_true_log_probability() -> None:
    states = np.array([[[0], [0]], [[1], [0]], [[0], [1]], [[0], [0]]], dtype=float)
    values = gains(states, np.array([np.log(3)]), 0)
    np.testing.assert_allclose(values, np.log([1.5, 0.5, 1]))
    np.testing.assert_allclose(gains(states + 100, np.array([np.log(3)]), 0), values)


def test_descriptors_hide_unpaid_values_and_ignore_ids() -> None:
    rng = np.random.default_rng(3)
    for n in (3, 7, 41):
        x = rng.random((n, 6))
        x[:, 0:2] = 1
        x[0, 1:] = 0
        counts = rng.integers(0, 4, (n, n)).astype(float)
        np.fill_diagonal(counts, 0)
        mask = rng.random((1, n)) < 0.5
        mask[0, 0] = True
        visible = masked(x, mask)[0]
        result = descriptors(counts, visible)
        assert result.shape == (n, len(COLUMNS))
        x[~mask[0], :] = np.nan
        x[:, 5] = np.nan
        np.testing.assert_array_equal(descriptors(counts, masked(x, mask)[0]), result)
        order = rng.permutation(n)
        np.testing.assert_allclose(
            descriptors(counts[order][:, order], visible[order]), result[order]
        )


@pytest.mark.parametrize("bad", ["outer", "labels", "graphs", "duplicate", "group", "incomplete"])
def test_bad_teacher_partition_fails_closed(bad: str) -> None:
    nodes = (UUID(int=9), UUID(int=10))
    episodes = [
        Episode(
            UUID(int=i),
            UUID(int=i + 20),
            i,
            Schedule(policy="fixed", budget=2),
            "",
            (),
            np.ones((2, 6)),
            Cost(),
            False,
        )
        for i in range(1, 5)
    ]
    labels = {e.incident: nodes[0] for e in episodes}
    graphs = {e.incident: np.zeros((2, 2)) for e in episodes}
    orders: dict[UUID, list[tuple[int, ...]]] = {e.incident: [(0, 1)] for e in episodes}
    if bad == "outer":
        episodes[0] = replace(episodes[0], fold=0)
    elif bad == "labels":
        labels[UUID(int=99)] = nodes[1]
    elif bad == "graphs":
        graphs.pop(episodes[0].incident)
    elif bad == "group":
        episodes[0] = replace(episodes[0], group=episodes[1].group)
    elif bad == "incomplete":
        episodes[0].matrix[0, 0] = 0
    else:
        episodes.append(episodes[0])
    with pytest.raises(ValueError, match="partition"):
        fit_policy(episodes, labels, graphs, orders, nodes, 0, protocol())


def test_paired_primary_estimate_is_distinct_from_area() -> None:
    cfg = {**protocol(), "bootstrap_draws": 100}
    rows = [
        dict(method="graphsage", group=g, budget=b, policy=p, top1=int(p == "utility" and b == 8))
        for g in ("a", "b")
        for b in cfg["budgets"][:-1]
        for p in cfg["policies"]
    ]
    effects = contrasts(rows, cfg)
    assert len(effects) == 6
    for r in effects:
        value = 1 if r["endpoint"] == "top1_at_8" else 2.5 / 36
        assert r["utility_minus_control"] == r["low"] == r["high"] == pytest.approx(value)


def test_control_trace_drift_is_fatal(tmp_path: Path) -> None:
    (tmp_path / "partial.jsonl").write_text('{"schedule":{"budget":5,"policy":"random"}}\n')
    with pytest.raises(ValueError, match="historical partial"):
        verify_controls(tmp_path, protocol())
