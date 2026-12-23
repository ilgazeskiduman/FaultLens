"""Reproduce all guided refits and check the training rows against the original ledgers."""

import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from uuid import UUID

import duckdb
import numpy as np
import pytest

from faultlens import graph_data, transfer, tt_retrain
from faultlens.benchmark import Row
from faultlens.contracts import SeriesRecord, digest, encoded
from faultlens.report import sha
from faultlens.tabular import Matrix, features


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_retrain_public(tmp_path: Path) -> None:
    cfg = tt_retrain.protocol()
    target = transfer.settings()
    system = transfer.ticket(target)
    result = tt_retrain.run_retrain(tmp_path)
    assert result == json.loads(Path("docs/examples/tt-retrain.json").read_bytes())
    assert (tmp_path / "retraining.svg").read_text(encoding="utf8") == Path(
        "docs/examples/tt-retrain.svg"
    ).read_text(encoding="utf8")
    assert result["fit_bundles"] == 120 and result["predictions"] == 5400
    assert result["replayed_queries"] == 17550
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    groups = [{str(c.group) for c in cases if c.fold == k} for k in range(5)]
    lookup = {c.incident: c for c in cases}
    audits = {}
    matrices: dict[tuple[str, int, int], dict[UUID, Matrix]] = defaultdict(dict)
    with (tt_retrain.REFERENCE / "guided.jsonl").open("rb") as stream:
        for line in stream:
            trace = json.loads(line)
            s = trace["schedule"]
            incident = UUID(trace["spec"]["incident_id"])
            records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
            assert len(records) == s["budget"] and all(
                r.query.incident_id == incident for r in records
            )
            key = s["policy"], s["budget"], s["seed"]
            matrices[key][incident] = features(system.nodes, records)
            audits[digest(trace)] = (incident, s)
    assert len(audits) == 1080 and len(matrices) == 24
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    seen = set()
    for f in fits:
        k = f["fold"]
        schedule = f["policy"], f["budget"], f["seed"]
        assert (schedule, k) not in seen
        seen.add((schedule, k))
        assert set(f["fit_groups"]) == set.union(*groups) - groups[k]
        assert set(f["graph_stop_groups"]) == groups[(k + 1) % 5]
        assert set(f["held_groups"]) == groups[k]
        assert (f["training_cases"], f["held_cases"]) == (36, 9)
        model = json.loads((tmp_path / f["artifact"]).read_bytes())
        assert [r["seed"] for r in model["graphsage"]] == cfg["seeds"]
        training = np.concatenate([matrices[schedule][c.incident] for c in cases if c.fold != k])
        assert training.shape == (1476, 42)
        assert training[:, 0].sum() == 36 * f["budget"]
        lr = model["tabular"]["logistic"]
        np.testing.assert_allclose(lr["mean"], training.mean(axis=0), atol=1e-12)
        np.testing.assert_allclose(
            lr["scale"], np.where(training.std(axis=0) > 0, training.std(axis=0), 1), atol=1e-12
        )
    assert len(seen) == 120
    old = json.loads((tt_retrain.REFERENCE / "per_case.json").read_bytes())
    reference = {
        (r["audit_hash"], r["method"]): r for r in old if r["policy"] in cfg["refit_policies"]
    }
    outcomes: dict[tuple[str, int, str], list[tuple[int, int]]] = defaultdict(list)
    with (tmp_path / "predictions.jsonl").open("rb") as stream:
        for line in stream:
            item = json.loads(line)
            audit = item["decisions"][0]["audit_hash"]
            incident, s = audits.pop(audit)
            case = lookup[incident]
            assert item["schedule"] == s and item["fold"] == case.fold
            for method, d in zip(cfg["methods"], item["decisions"], strict=True):
                assert d["incident_id"] == str(incident) and d["audit_hash"] == audit
                assert d["model_version"] == method
                prior = reference.pop((audit, method))
                assert d["cost"]["credits"] == d["cost"]["queries"] == s["budget"]
                assert d["cost"]["returned_bytes"] == prior["returned_bytes"]
                order = [r["service_id"] for r in d["ranking"]]
                assert len(set(order)) == 41
                rank = order.index(str(case.root)) + 1
                if method not in cfg["learned"]:
                    assert 1 / rank == prior["reciprocal_rank"]
                outcomes[s["policy"], s["budget"], method].append((int(rank == 1), prior["top1"]))
    assert not reference and not audits
    previous = json.loads(Path("docs/examples/tt-policies.json").read_bytes())
    baseline = {(m["policy"], m["budget"], m["method"]): m for m in previous["metrics"]}
    for m in result["metrics"]:
        key = m["policy"], m["budget"], m["method"]
        assert m["previous_top1"] == pytest.approx(baseline[key]["top1"])
        if m["budget"] == 41:
            assert m["shared_endpoint"] and m["delta_vs_previous"] == 0
            assert m["top1"] == baseline[key]["top1"]
        else:
            pairs = outcomes[key]
            assert len(pairs) == 135
            assert m["top1"] == pytest.approx(fmean(v for v, _ in pairs))
            assert m["delta_vs_previous"] == pytest.approx(fmean(v - w for v, w in pairs))
    for a in result["areas"]:
        pts = [
            m
            for m in result["metrics"]
            if m["method"] == a["method"] and m["policy"] == a["policy"]
        ]
        expected = (
            np.trapezoid([m["top1"] - m["previous_top1"] for m in pts], [5, 10, 20, 30, 41]) / 36
        )
        assert a["delta_vs_previous"] == pytest.approx(expected)
    manifest: Row = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    assert sha(tmp_path / "timing.json") == manifest["timing_sha256"]
