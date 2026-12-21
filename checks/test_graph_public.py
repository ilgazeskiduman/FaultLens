"""Reproduce GraphSAGE from the pinned RE2-OB training files, including saved scores."""

import json
from pathlib import Path

import duckdb
import numpy as np
import pytest

from faultlens.contracts import DependencyEdge, IncidentSpec, SeriesRecord, digest, encoded
from faultlens.graph_data import inventory, settings
from faultlens.graph_eval import METHODS, run_graph
from faultlens.graphsage import GraphBatch, adjacency, predict
from faultlens.report import sha
from faultlens.tabular import FIELDS, features
from faultlens.temporal import Batch, causal_windows, signals
from faultlens.training import INVENTORY


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_graph_reproduction(tmp_path: Path) -> None:
    cfg = settings()
    result = run_graph(tmp_path)
    assert result == json.loads(Path("docs/examples/graph.json").read_bytes())
    assert (tmp_path / "inventory.json").read_bytes() == Path(
        "docs/examples/graph-inventory.json"
    ).read_bytes()
    with duckdb.connect() as db:
        summary, cases = inventory(db, cfg)
    assert sum(r["cases"] for r in summary) == 735
    assert sum(r["traced"] for r in summary) == 240
    assert len(cases) == 45
    expected = {c.incident: c for c in cases}
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    assert len(fits) == 5
    models = []
    for k, item in enumerate(fits):
        assert item["fold"] == k
        assert set(item["held_groups"]) == {str(c.group) for c in cases if c.fold == k}
        assert set(item["stop_groups"]) == {str(c.group) for c in cases if c.fold == (k + 1) % 5}
        assert set(item["stop_groups"]) < set(item["fit_groups"])
        assert len(item["fit_groups"]) == 12 and not set(item["fit_groups"]) & set(
            item["held_groups"]
        )
        models.append(json.loads((tmp_path / item["artifact"]).read_bytes()))
    traces = {
        digest(t): t for t in map(json.loads, (tmp_path / "traces.jsonl").read_bytes().splitlines())
    }
    assert len(traces) == 45
    for entry in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines()):
        decisions = entry["decisions"]
        audit = decisions[0]["audit_hash"]
        trace = traces.pop(audit)
        spec = IncidentSpec.model_validate_json(encoded(trace["spec"]))
        assert spec.split_id == "train" and spec.system_id == "RE2-OB"
        assert expected.pop(spec.incident_id).fold == entry["fold"]
        graph = tuple(DependencyEdge.model_validate_json(encoded(e)) for e in trace["graph"])
        assert all(spec.history_start <= e.start <= e.end <= spec.alert_time_utc for e in graph)
        records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
        assert all(r.source == "re2-ob-v1" and r.query.feature == "re1_cpu" for r in records)
        assert len(records) == 10
        assert [r.evidence_id for r in records] == [
            item["evidence_id"] for item in trace["ledger"] if item["outcome"] == "accepted"
        ]
        nodes = Batch(
            features(INVENTORY, records)[None, :, : len(FIELDS)],
            causal_windows(signals(INVENTORY, records)[None, :, :, :3], cfg["width"]),
        )
        for method, d in zip(METHODS, decisions, strict=True):
            assert d["audit_hash"] == audit and d["model_version"] == method
            assert d["cost"]["credits"] == d["cost"]["queries"] == 10
            batch = GraphBatch(
                nodes, adjacency(INVENTORY, graph if method == "graphsage" else ())[None]
            )
            runs = models[entry["fold"]][method]
            assert [r["seed"] for r in runs] == cfg["seeds"]
            logits = np.mean(
                [
                    predict(batch, {k: np.array(v) for k, v in r["weights"].items()})[0]
                    for r in runs
                ],
                axis=0,
            )[0]
            saved = {r["service_id"]: r["logit"] for r in d["ranking"]}
            np.testing.assert_allclose(logits, [saved[str(s)] for s in INVENTORY], atol=1e-10)
    assert not traces and not expected
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
