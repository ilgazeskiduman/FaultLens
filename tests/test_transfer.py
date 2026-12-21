from pathlib import Path
from random import Random

import numpy as np
import pytest

from faultlens import graph_data
from faultlens.graphsage import GraphBatch, parameters
from faultlens.report import write_json
from faultlens.temporal import Batch, causal_windows
from faultlens.transfer import frozen_models, rewire, score_frozen, settings, ticket


def test_target_inventory_and_source_isolation() -> None:
    cfg = settings()
    tt = ticket(cfg)
    assert len(tt.nodes) == len(tt.services) == 41
    assert not set(tt.nodes) & set(graph_data.BOUTIQUE.nodes)
    assert len(cfg["files"]) == 91
    assert all(k == "cases.parquet" or k.startswith("re2tt_") for k in cfg["files"])
    assert all("mongo" not in name and "mysql" not in name for name in tt.services)
    with pytest.raises(ValueError, match="invalid target"):
        ticket({**cfg, "services": [tt.services[0]] * 41})


@pytest.mark.parametrize("seed", [101, 211, 307])
@pytest.mark.parametrize("size", [2, 10, 41])
def test_degree_control_preserves_roles_and_weights(size: int, seed: int) -> None:
    rng = np.random.default_rng(seed)
    counts = rng.integers(1, 100, size=(size, size)).astype(np.float64)
    counts[rng.random((size, size)) < 0.75] = 0
    np.fill_diagonal(counts, 0)
    original = counts.copy()
    other = rewire(counts, Random(seed), 10)
    np.testing.assert_array_equal(original, counts)
    np.testing.assert_array_equal(other, rewire(counts, Random(seed), 10))
    np.testing.assert_array_equal(np.sort(counts, axis=1), np.sort(other, axis=1))
    for axis in (0, 1):
        np.testing.assert_array_equal(
            np.count_nonzero(counts, axis=axis), np.count_nonzero(other, axis=axis)
        )
    assert not np.any(np.diag(other))
    if size == 41:
        assert not np.array_equal(counts, other)


def test_frozen_transfer_has_variable_inventory_and_unknown_graph_fallback() -> None:
    rng = np.random.default_rng(77)

    def batch(n: int) -> Batch:
        return Batch(rng.normal(size=(2, n, 6)), causal_windows(rng.normal(size=(2, n, 64, 3)), 5))

    source = GraphBatch(batch(10), np.zeros((2, 2, 10, 10)))
    p = parameters(source, graph_data.settings(), 7)
    for m in p.values():
        m.setflags(write=False)
    target = batch(41)
    scores, replaced = score_frozen(
        target, [np.zeros((41, 41))] * 2, {"graphsage": [p], "no-edge": [p]}, settings()
    )
    assert replaced == 0 and scores["graphsage"].shape == (2, 41)
    np.testing.assert_allclose(scores["graphsage"], scores["no-edge"])
    np.testing.assert_allclose(scores["graphsage"], scores["rewired"])


def test_modified_source_bundle_rejected(tmp_path: Path) -> None:
    write_json(
        tmp_path / "manifest.json",
        {"complete": True, "config": graph_data.CONFIG_HASH, "files": {"models/0.json": "0" * 64}},
    )
    write_json(tmp_path / "models" / "0.json", {})
    with pytest.raises(ValueError, match="weights changed"):
        frozen_models(tmp_path)


def test_source_revision_drift_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    source = graph_data.settings()
    monkeypatch.setattr(graph_data, "settings", lambda: {**source, "revision": "changed"})
    with pytest.raises(ValueError, match="pin mismatch"):
        settings()
