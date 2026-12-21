from datetime import UTC, datetime
from pathlib import Path

import duckdb
import numpy as np
import pytest

from faultlens import graph_data
from faultlens.contracts import DependencyEdge
from faultlens.graph_data import settings, topology
from faultlens.graphsage import (
    GraphBatch,
    adjacency,
    combine,
    objective,
    parameters,
    predict,
    train,
)
from faultlens.temporal import Batch, causal_windows
from faultlens.training import INVENTORY


def edge(i: int, j: int, n: int) -> DependencyEdge:
    at = datetime(2020, 1, 1, tzinfo=UTC)
    return DependencyEdge(
        caller=INVENTORY[i], callee=INVENTORY[j], start=at, end=at, observed=True, count=n
    )


def test_count_weighted_directions_and_missing_nodes() -> None:
    a = adjacency(INVENTORY[:4], (edge(0, 1, 3), edge(0, 2, 1), edge(2, 1, 1)))
    x = np.array([[[2.0], [4.0], [8.0], [16.0]]])
    combined = combine(x, a[None])
    expected = np.array([[2, 0, 5], [4, 3.5, 0], [8, 2, 4], [16, 0, 0]])
    np.testing.assert_allclose(combined[0], expected)
    np.testing.assert_array_equal(adjacency(INVENTORY, ()), 0)


@pytest.mark.parametrize(
    "edges", [(edge(0, 1, 0),), (edge(1, 1, 1),), (edge(0, 1, 2), edge(0, 1, 3)), (edge(3, 0, 1),)]
)
def test_bad_edge_rejected(edges: tuple[DependencyEdge, ...]) -> None:
    with pytest.raises(ValueError):
        adjacency(INVENTORY[:3], edges)


def test_span_join_is_scoped_to_trace_and_completion(tmp_path: Path) -> None:
    path = tmp_path / "traces.parquet"
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE spans(traceID VARCHAR,spanID VARCHAR,parentSpanID VARCHAR,
                    serviceName VARCHAR, startTime BIGINT,duration BIGINT)""")
        db.execute("""INSERT INTO spans VALUES
          ('a','p','','frontendservice',99000000,900000),
          ('a','c','p','emailservice',99100000,3000),
          ('b','c','p','paymentservice',99100000,3000),
          ('a','d','p','paymentservice',99100000,950000),
          ('a','e','p','emailservice',98999999,200000),
          ('a','f','p','frontendservice',99100000,1000),
          ('a','g','p','unknown',99100000,1000),
          ('a','h','p','currencyservice',99100000,1000),
          ('a','h','p','currencyservice',99100000,1000),
          ('a','late','','checkoutservice',99000000,2000000),
          ('a','k','late','paymentservice',99500000,100),
          ('a','old','','checkoutservice',67000000,2000000),
          ('a','m','old','paymentservice',68100000,100)""")
        db.sql("SELECT *, startTime // 1000 AS startTimeMillis FROM spans").to_parquet(str(path))
        graph = topology(db, path, 100)
        assert len(graph) == 1
        e = graph[0]
        assert (e.caller, e.callee, e.count, e.latency_p95_ms) == (
            INVENTORY[5],
            INVENTORY[4],
            1,
            3.0,
        )
        # The span at second 67 sits exactly at the inclusive start for onset 99.
        earlier = topology(db, path, 99)
        assert len(earlier) == 1 and earlier[0].caller == INVENTORY[2]
        assert topology(db, path, 68) == ()


def tiny() -> GraphBatch:
    rng = np.random.default_rng(51)
    node = Batch(rng.normal(size=(3, 3, 2)), causal_windows(rng.normal(size=(3, 3, 64, 2)), 2))
    a = adjacency(INVENTORY[:3], (edge(0, 1, 3), edge(0, 2, 1), edge(2, 1, 4)))
    return GraphBatch(node, np.stack([a, a, np.zeros_like(a)]))


def test_graph_gradient_finite_difference() -> None:
    b = tiny()
    p = parameters(b, {**settings(), "hidden": 2, "filters": 2}, 7)
    y = np.eye(3)
    _, grad = objective(b, y, p, 0.02)
    for key, w in p.items():
        for i in np.ndindex(w.shape):
            original = w[i]
            w[i] = original + 1e-6
            plus = objective(b, y, p, 0.02)[0]
            w[i] = original - 1e-6
            minus = objective(b, y, p, 0.02)[0]
            w[i] = original
            assert grad[key][i] == pytest.approx((plus - minus) / 2e-6, abs=2e-8)


@pytest.mark.parametrize("seed", [7, 17, 27])
def test_permutation_and_fallback(seed: int) -> None:
    b = tiny()
    cfg = settings()
    p = parameters(b, cfg, seed)
    z = predict(b, p)[0]
    control = predict(GraphBatch(b.temporal, np.zeros_like(b.edges)), p)[0]
    np.testing.assert_allclose(z[2], control[2])
    assert not np.allclose(z[:2], control[:2])
    x = b.temporal
    assert x.windows is not None
    reverse = GraphBatch(Batch(x.summary[:, ::-1], x.windows[:, ::-1]), b.edges[:, :, ::-1, ::-1])
    np.testing.assert_allclose(predict(reverse, p)[0], z[:, ::-1], atol=1e-12)
    y = np.eye(3)
    weights, _ = train(b, y, cfg, seed, 8)
    assert objective(b, y, weights, 0)[0] < objective(b, y, p, 0)[0]


def test_pins_before_parsing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph_data, "ROOT", tmp_path)
    cfg = settings()
    assert len(cfg["files"]) == 91
    with pytest.raises(FileNotFoundError):
        graph_data.verified("cases.parquet", cfg, False)
    (tmp_path / "cases.parquet").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        graph_data.verified("cases.parquet", cfg, False)
    with pytest.raises(KeyError):
        graph_data.verified("not-in-training/metrics.parquet", cfg, False)
