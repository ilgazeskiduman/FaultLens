"""Replay the shared Train Ticket trace and independently check every exported score."""

import json
from math import copysign, log1p
from pathlib import Path
from statistics import median, quantiles
from uuid import UUID

import duckdb
import numpy as np
import pytest
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]
from xgboost import Booster, DMatrix

from faultlens import graph_data, transfer
from faultlens.contracts import DependencyEdge, IncidentSpec, SeriesRecord, digest, encoded
from faultlens.graphsage import GraphBatch, adjacency, predict
from faultlens.report import sha
from faultlens.tabular import FIELDS, features
from faultlens.temporal import Batch, causal_windows, signals
from faultlens.tt_baselines import protocol, run_baselines


def statistics_from_points(records: tuple[SeriesRecord, ...]) -> dict[str, list[float]]:
    mad_scores = []
    baro: dict[UUID, float] = {}
    for record in records:
        pre = [v for t, v in record.points if t < 32]
        post = [v for t, v in record.points if t >= 32]
        center = median(pre)
        mad = median(abs(v - center) for v in pre)
        scale = max(1.4826 * mad, 0.01 * abs(center), 1e-12)
        mad_scores.append(log1p(abs(median(post) - center) / scale))
        if len(set(pre)) > 1 and len(set(post)) > 1:
            q1, _, q3 = quantiles(pre, n=4, method="inclusive")
            iqr = q3 - q1
            peak = (max(post) - center) / (iqr if iqr >= 10 * np.finfo(float).eps else 1)
            baro[record.query.service_id] = copysign(log1p(abs(peak)), peak)
    missing = min(baro.values()) - 1
    return {
        "median-mad": mad_scores,
        "baro-score": [baro.get(r.query.service_id, missing) for r in records],
    }


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_baselines_public(tmp_path: Path) -> None:
    cfg = protocol()
    result = run_baselines(tmp_path)
    assert result == json.loads(Path("docs/examples/tt-baselines.json").read_bytes())
    assert (tmp_path / "paired.svg").read_text(encoding="utf8") == Path(
        "docs/examples/tt-baselines.svg"
    ).read_text(encoding="utf8")
    previous = json.loads(Path("docs/examples/in-domain.json").read_bytes())
    graph = next(m for m in previous["metrics"] if m["method"] == "local-graphsage")
    assert all(result["metrics"][0][k] == v for k, v in graph.items() if k != "method")
    assert sha(tmp_path / "traces.jsonl") == cfg["target_trace_sha256"]
    target = transfer.settings()
    system = transfer.ticket(target)
    nodes = system.nodes
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    groups = [{str(c.group) for c in cases if c.fold == k} for k in range(5)]
    expected = {c.incident: c.fold for c in cases}
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    assert len(fits) == 5 and len(set.union(*groups)) == 15
    models = []
    boosters = []
    for k, fold in enumerate(fits):
        assert fold["fold"] == k
        assert (fold["training_cases"], fold["held_cases"]) == (36, 9)
        assert set(fold["fit_groups"]) == set.union(*groups) - groups[k]
        assert set(fold["held_groups"]) == groups[k]
        assert set(fold["graph_stop_groups"]) == groups[(k + 1) % 5]
        model = json.loads((tmp_path / fold["artifact"]).read_bytes())
        assert [r["seed"] for r in model["graphsage"]] == cfg["seeds"]
        models.append(model)
        booster = Booster(params={"nthread": 1})
        booster.load_model(bytearray(json.dumps(model["tabular"]["xgboost"]).encode()))
        boosters.append(booster)
    traces = {
        digest(t): t for t in map(json.loads, (tmp_path / "traces.jsonl").read_bytes().splitlines())
    }
    assert len(traces) == len(expected) == 45
    with threadpool_limits(limits=1):
        for entry in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines()):
            k = entry["fold"]
            audit = entry["decisions"][0]["audit_hash"]
            trace = traces.pop(audit)
            spec = IncidentSpec.model_validate_json(encoded(trace["spec"]))
            assert expected.pop(spec.incident_id) == k and spec.split_id == "train"
            assert spec.allowed_service_ids == nodes
            records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
            assert tuple(r.query.service_id for r in records) == nodes
            edges = tuple(DependencyEdge.model_validate_json(encoded(e)) for e in trace["graph"])
            x = features(nodes, records)
            inputs = Batch(
                x[None, :, : len(FIELDS)],
                causal_windows(signals(nodes, records)[None, :, :, :3], cfg["width"]),
            )
            batch = GraphBatch(inputs, adjacency(nodes, edges)[None])
            weights = [
                {name: np.asarray(v) for name, v in run["weights"].items()}
                for run in models[k]["graphsage"]
            ]
            lr = models[k]["tabular"]["logistic"]
            scores = {
                "graphsage": np.mean([predict(batch, w)[0] for w in weights], axis=0)[0],
                "logistic": (x - lr["mean"]) / lr["scale"] @ lr["weights"] + lr["intercept"],
                "xgboost": boosters[k].predict(DMatrix(x, nthread=1), output_margin=True),
                **statistics_from_points(records),
            }
            for name, decision in zip(cfg["methods"], entry["decisions"], strict=True):
                assert decision["model_version"] == name and decision["audit_hash"] == audit
                assert decision["cost"]["queries"] == decision["cost"]["credits"] == 41
                saved = {r["service_id"]: r["logit"] for r in decision["ranking"]}
                np.testing.assert_allclose(scores[name], [saved[str(n)] for n in nodes], atol=1e-10)
    assert not traces and not expected
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    assert manifest["timing_sha256"] == sha(tmp_path / "timing.json")
