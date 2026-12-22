from dataclasses import replace
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

from faultlens import in_domain, transfer
from faultlens.comparison import Schedule
from faultlens.contracts import Cost
from faultlens.folds import Episode
from faultlens.graph_eval import fit_fold
from faultlens.graphsage import GraphBatch, parameters
from faultlens.in_domain import ARMS, protocol, source_scores, summarize
from faultlens.temporal import Batch

NODES = (UUID(int=101), UUID(int=102))


def example(k: int) -> Episode:
    x = np.zeros((2, 42))
    x[0, 0] = 1
    return Episode(
        UUID(int=k + 1),
        UUID(int=k + 20),
        k,
        Schedule(policy="fixed", budget=2),
        "a" * 64,
        (),
        x,
        Cost(),
        False,
    )


@pytest.mark.parametrize("fold", range(5))
def test_source_pairing_uses_only_corresponding_fold(fold: int) -> None:
    e = example(fold)
    cfg = protocol()
    batch = GraphBatch(
        Batch(e.matrix[None, :, :6], np.zeros((1, 2, 64, 15))), np.zeros((1, 2, 2, 2))
    )
    weights = []
    for k in range(15):
        p = parameters(batch, cfg, k)
        p["out"][:] = 0
        p["head"][:] = k
        weights.append(p)
    models = {m: weights for m in ("graphsage", "no-edge")}
    scores = source_scores([e], NODES, {e.incident: batch.edges[0]}, models, cfg)
    for method in models:
        np.testing.assert_array_equal(scores["matched-" + method], [[3 * fold + 1, 0]])
        np.testing.assert_array_equal(scores["full-" + method], [[7, 0]])
    with pytest.raises(ValueError, match="incomplete source"):
        source_scores(
            [e], NODES, {e.incident: batch.edges[0]}, dict(models, graphsage=weights[:-1]), cfg
        )


def test_fold_isolation_before_fit() -> None:
    train, test = example(0), example(1)
    labels = {train.incident: NODES[0]}
    with pytest.raises(ValueError, match="label scope"):
        fit_fold([train], [test], {}, {**labels, test.incident: NODES[0]}, protocol(), NODES)
    with pytest.raises(ValueError, match="outside training"):
        fit_fold([train], [test], {}, {train.incident: UUID(int=666)}, protocol(), NODES)
    with pytest.raises(ValueError, match="held fold"):
        fit_fold([train], [replace(test, group=train.group)], {}, labels, protocol(), NODES)
    with pytest.raises(ValueError, match="single target fold"):
        source_scores([train, test], NODES, {}, {}, protocol())


def test_pairing_counts_and_evidence_guard() -> None:
    cfg = {**protocol(), "bootstrap_draws": 100}
    rows = [
        dict(
            incident_id=str(i),
            group=str(i // 3),
            budget=41,
            policy="fixed",
            seed=None,
            method=m,
            audit_hash=str(i),
            top1=int(m == "local-graphsage"),
            top_k=1,
            reciprocal_rank=1.0,
            raw_bytes=20,
            returned_bytes=10,
            credits=41,
            queries=41,
            unavailable=0,
            abstained=False,
            failed=False,
        )
        for i in range(45)
        for m in ARMS
    ]
    metrics, comparisons = summarize(rows, cfg)
    assert len(metrics) == 6 and len(comparisons) == 5
    assert comparisons[0]["wins"] == 45 and comparisons[0]["delta"] == 1.0
    assert comparisons[1]["ties"] == 45
    rows[0]["audit_hash"] = "foreign"
    with pytest.raises(ValueError, match="evidence mismatch"):
        summarize(rows, cfg)


def test_changed_acquisition_aborts_before_local_fit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(in_domain, "run_graph", lambda *_: None)
    monkeypatch.setattr(transfer, "frozen_models", lambda *_: {})
    monkeypatch.setattr(transfer, "acquire_target", lambda *_: ([], [], [], 0, 0))
    (tmp_path / "traces.jsonl").write_bytes(b"changed")
    with pytest.raises(ValueError, match="evidence differs"):
        in_domain.run_in_domain(tmp_path)
    assert b'"complete": false' in (tmp_path / "manifest.json").read_bytes()
