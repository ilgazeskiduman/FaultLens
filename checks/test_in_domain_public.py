"""Verify the paired Train Ticket runs, including model provenance and every ranking."""

import json
from pathlib import Path

import duckdb
import numpy as np
import pytest
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from faultlens import graph_data, transfer
from faultlens.contracts import DependencyEdge, IncidentSpec, SeriesRecord, digest, encoded
from faultlens.graphsage import GraphBatch, adjacency, predict
from faultlens.in_domain import ARMS, protocol, run_in_domain
from faultlens.report import sha
from faultlens.tabular import FIELDS, features
from faultlens.temporal import Batch, causal_windows, signals


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_paired_in_domain(tmp_path: Path) -> None:
    cfg = protocol()
    target_cfg = transfer.settings()
    system = transfer.ticket(target_cfg)
    result = run_in_domain(tmp_path)
    assert result == json.loads(Path("docs/examples/in-domain.json").read_bytes())
    previous = json.loads(Path("docs/examples/transfer.json").read_bytes())
    for metric in previous["metrics"][:2]:
        assert {**metric, "method": "full-" + metric["method"]} in result["metrics"]
    assert sha(tmp_path / "traces.jsonl") == cfg["target_trace_sha256"]
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target_cfg, system)
    groups = [{str(c.group) for c in cases if c.fold == k} for k in range(5)]
    source = transfer.frozen_models(tmp_path / "source")
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    local = []
    assert len(fits) == 5
    for k, item in enumerate(fits):
        assert item["fold"] == k
        assert set(item["held_groups"]) == groups[k]
        assert set(item["stop_groups"]) == groups[(k + 1) % 5]
        assert set(item["fit_groups"]) == set.union(*groups) - groups[k]
        assert item["matched_source"] == f"source/models/{k}.json"
        local.append(json.loads((tmp_path / item["artifact"]).read_bytes()))
    expected = {c.incident: c for c in cases}
    traces = {
        digest(t): t for t in map(json.loads, (tmp_path / "traces.jsonl").read_bytes().splitlines())
    }
    with threadpool_limits(limits=1):
        for entry in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines()):
            k = entry["fold"]
            audit = entry["decisions"][0]["audit_hash"]
            trace = traces.pop(audit)
            spec = IncidentSpec.model_validate_json(encoded(trace["spec"]))
            assert expected.pop(spec.incident_id).fold == k
            assert spec.allowed_service_ids == system.nodes and spec.split_id == "train"
            records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
            graph = tuple(DependencyEdge.model_validate_json(encoded(e)) for e in trace["graph"])
            inputs = Batch(
                features(system.nodes, records)[None, :, : len(FIELDS)],
                causal_windows(signals(system.nodes, records)[None, :, :, :3], cfg["width"]),
            )
            for name, d in zip(ARMS, entry["decisions"], strict=True):
                assert d["audit_hash"] == audit and d["model_version"] == name
                assert d["cost"]["queries"] == d["cost"]["credits"] == 41
                origin, method = name.split("-", 1)
                batch = GraphBatch(
                    inputs, adjacency(system.nodes, graph if method == "graphsage" else ())[None]
                )
                if origin == "local":
                    runs = local[k][method]
                    assert [r["seed"] for r in runs] == cfg["seeds"]
                    assert all(1 <= r["epochs"] <= cfg["epochs"] for r in runs)
                    weights = [
                        {key: np.asarray(v) for key, v in r["weights"].items()} for r in runs
                    ]
                else:
                    weights = (
                        source[method] if origin == "full" else source[method][3 * k : 3 * k + 3]
                    )
                logits = np.mean([predict(batch, w)[0] for w in weights], axis=0)[0]
                saved = {r["service_id"]: r["logit"] for r in d["ranking"]}
                np.testing.assert_allclose(
                    logits, [saved[str(n)] for n in system.nodes], atol=1e-10
                )
    assert not expected and not traces
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
