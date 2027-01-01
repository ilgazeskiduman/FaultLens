"""Audit every public mask, score view and acquisition charge independently."""

import json
from math import exp
from pathlib import Path
from random import Random

import pytest

from faultlens import resilience as study
from faultlens.benchmark import Row
from faultlens.contracts import RE2_FEATURES, digest
from faultlens.report import sha


def audit_masks(out: Path, cfg: Row) -> dict[tuple[str, str], Row]:
    traces = {}
    fits = json.loads((out / "fits.json").read_bytes())
    ids = set()
    for fit in fits:
        split = fit["split"]
        assert len(fit["fit_incidents"]) == 45 and len(fit["masks"]) == 15
        assert set(fit["fit_incidents"]).isdisjoint(m["incident_id"] for m in fit["masks"])
        for m in fit["masks"]:
            ids.add(m["incident_id"])
        for i, seed in enumerate(cfg["mask_seeds"]):
            rng = Random(seed + (10000 if split == "calibration" else 0))
            source = f"channels-{i}"
            path = out / split / source / "traces.jsonl"
            drawn = [
                t
                for t in map(json.loads, path.read_bytes().splitlines())
                if t["spec"]["system_id"] == fit["system"] and t["schedule"]["budget"] == 8
            ]
            for t, m in zip(drawn, fit["masks"], strict=True):
                assert t["spec"]["incident_id"] == m["incident_id"]
                expected = sorted(
                    [n, f]
                    for n in t["spec"]["allowed_service_ids"]
                    for f in RE2_FEATURES
                    if rng.random() < 0.2
                )
                assert m["missing"][source] == expected
    assert len(ids) == 60
    masks = {m["incident_id"]: m["missing"] for f in fits for m in f["masks"]}
    for split in ("validation", "calibration"):
        for source in cfg["scenarios"]:
            previous: dict[str, Row] = {}
            path = out / split / source / "traces.jsonl"
            for t in map(json.loads, path.read_bytes().splitlines()):
                ident = t["spec"]["incident_id"]
                assert t["spec"]["split_id"] == split
                records = t["evidence"]
                assert len(t["ledger"]) == len(records) <= t["schedule"]["budget"]
                assert all(
                    v["outcome"] == "accepted" and v["cost"]["credits"] == v["cost"]["queries"] == 1
                    for v in t["ledger"]
                )
                for v in records:
                    query = v["query"]
                    if [query["service_id"], query["feature"]] in masks[ident][source]:
                        assert v["availability"] == "unavailable"
                        assert v["summary"]["before_count"] == v["summary"]["after_count"] == 0
                if source == "no-traces":
                    assert not t["graph"]
                    assert all(
                        v["availability"] == "unavailable"
                        for v in records
                        if v["query"]["modality"] == "traces"
                    )
                if source == "hub-cpu-missing":
                    assert (
                        records[0]["availability"] == "unavailable"
                        and len(records) == t["schedule"]["budget"]
                    )
                if ident in previous:
                    prior = previous[ident]["evidence"]
                    assert records[: len(prior)] == prior
                previous[ident] = t
                traces[source, digest(t)] = t
    return traces


def audit_view(t: Row, p: Row, r: Row) -> None:
    assert t["spec"]["incident_id"] == p["incident_id"] == r["incident_id"]
    assert p["budget"] == t["schedule"]["budget"] == r["budget"]
    assert p["scenario"] == r["scenario"] and p["seed"] == r["seed"]
    assert "root" not in p and "fault" not in p
    assert r["queries"] == r["credits"] == len(t["ledger"])
    assert r["unavailable"] == sum(v["availability"] == "unavailable" for v in t["evidence"])
    graph = [(e["caller"], e["callee"]) for e in t["graph"]]
    if p["scenario"] == "no-graph":
        graph = []
    elif p["scenario"] in ("edge-loss", "joint-loss"):
        graph = [
            (a, b)
            for a, b in graph
            if int(digest([p["seed"], p["incident_id"], a, b])[:16], 16) >= 2**63
        ]
    assert list(map(tuple, p["visible_edges"])) == graph
    assert all((m["caller"], m["callee"]) in graph for m in p["limits"])
    if not graph:
        assert p["original"]["logits"] == p["stable"]["logits"]
    for name, prefix in (("original", ""), ("stable", "stable_")):
        v = p[name]
        assert set(v["ranking"]) == set(t["spec"]["allowed_service_ids"])
        assert r[prefix + "position"] == v["ranking"].index(r["root"]) + 1
        assert r[prefix + "top1"] == (
            v["ranking"][0] == r["root"] and v["logits"][0] > v["logits"][1]
        )
        if r["split"] == "calibration":
            weights = [exp(x / v["temperature"]) for x in v["logits"]]
            assert v["probabilities"] == pytest.approx(
                [0.95 * x / sum(weights) + 0.05 / len(weights) for x in weights]
            )
        else:
            assert "probabilities" not in v


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_resilience_public(tmp_path: Path) -> None:
    result = study.run_resilience(tmp_path)
    expected = json.loads(Path("docs/examples/resilience.json").read_bytes())
    for a, b in zip(result["metrics"], expected["metrics"], strict=True):
        assert a == pytest.approx(b, abs=1e-10)
    assert result["changes"] == expected["changes"]
    assert result["synthetic"] == expected["synthetic"]
    assert result["recorded_controls"] == 180
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / n) == h for n, h in manifest["files"].items()
    )
    traces = audit_masks(tmp_path, study.protocol())
    assert len(traces) == result["acquisitions"] == 1440
    assert sum(len(t["ledger"]) for t in traces.values()) == result["queries"]
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    predictions = map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines())
    assert len(rows) == result["scored_views"] == 3420
    for p, r in zip(predictions, rows, strict=True):
        assert p["audit_hash"] == r["audit_hash"]
        audit_view(traces[p["source"], p["audit_hash"]], p, r)
    synthetic = list(map(json.loads, (tmp_path / "synthetic.jsonl").read_bytes().splitlines()))
    assert len(synthetic) == 90 and all(x["synthetic"] and len(x["ledger"]) == 6 for x in synthetic)
