"""End-to-end reproduction and independent scoring of both unperturbed target arms."""

import json
from pathlib import Path

import duckdb
import numpy as np
import pytest

from faultlens.contracts import DependencyEdge, IncidentSpec, SeriesRecord, digest, encoded
from faultlens.graph_data import inventory
from faultlens.graph_data import settings as graph_settings
from faultlens.graphsage import GraphBatch, adjacency, predict
from faultlens.report import sha
from faultlens.tabular import FIELDS, features
from faultlens.temporal import Batch, causal_windows, signals
from faultlens.transfer import ALL_METHODS, frozen_models, run_transfer, settings, ticket


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_transfer_reproduction(tmp_path: Path) -> None:
    cfg = settings()
    target = ticket(cfg)
    result = run_transfer(tmp_path)
    assert result == json.loads(Path("docs/examples/transfer.json").read_bytes())
    source = tmp_path / "source"
    assert json.loads((source / "eval.json").read_bytes()) == json.loads(
        Path("docs/examples/graph.json").read_bytes()
    )
    models = frozen_models(source)
    assert all(len(runs) == 15 for runs in models.values())
    assert all(not v.flags.writeable for runs in models.values() for w in runs for v in w.values())
    with duckdb.connect() as db:
        _, train = inventory(db, graph_settings())
        _, held = inventory(db, cfg, target)
    assert not {c.group for c in train} & {c.group for c in held}
    assert not {c.incident for c in train} & {c.incident for c in held}
    expected = {c.incident: c for c in held}
    traces = {
        digest(t): t for t in map(json.loads, (tmp_path / "traces.jsonl").read_bytes().splitlines())
    }
    assert len(traces) == len(expected) == 45
    for entry in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines()):
        decisions = entry["decisions"]
        audit = decisions[0]["audit_hash"]
        trace = traces.pop(audit)
        spec = IncidentSpec.model_validate_json(encoded(trace["spec"]))
        assert spec.system_id == "RE2-TT" and spec.split_id == "train"
        assert spec.allowed_service_ids == target.nodes and spec.budget_vector.credits == 41
        assert expected.pop(spec.incident_id).fold == entry["fold"]
        graph = tuple(DependencyEdge.model_validate_json(encoded(e)) for e in trace["graph"])
        assert bool(graph) == (spec.topology_source == "observed")
        assert all(spec.history_start <= e.start <= e.end <= spec.alert_time_utc for e in graph)
        records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
        assert all(r.source == "re2-tt-v1" and r.query.feature == "re1_cpu" for r in records)
        assert [r.query.service_id for r in records] == list(target.nodes)
        assert [r.evidence_id for r in records] == [
            item["evidence_id"] for item in trace["ledger"] if item["outcome"] == "accepted"
        ]
        x = Batch(
            features(target.nodes, records)[None, :, : len(FIELDS)],
            causal_windows(signals(target.nodes, records)[None, :, :, :3], 5),
        )
        for method, d in zip(ALL_METHODS, decisions, strict=True):
            assert d["audit_hash"] == audit and d["model_version"] == method
            assert d["cost"]["queries"] == d["cost"]["credits"] == 41
            assert {r["service_id"] for r in d["ranking"]} == set(map(str, target.nodes))
            if method == "rewired":
                continue
            batch = GraphBatch(
                x, adjacency(target.nodes, graph if method == "graphsage" else ())[None]
            )
            logits = np.mean([predict(batch, w)[0] for w in models[method]], axis=0)[0]
            saved = {r["service_id"]: r["logit"] for r in d["ranking"]}
            np.testing.assert_allclose(logits, [saved[str(s)] for s in target.nodes], atol=1e-10)
        if not graph:
            np.testing.assert_allclose(
                [r["logit"] for r in decisions[0]["ranking"]],
                [r["logit"] for r in decisions[2]["ranking"]],
            )
    assert not traces and not expected
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
