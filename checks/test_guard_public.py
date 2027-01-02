"""Audit paired recovery controls, selective answers and retained prefix rankings."""

import json
from pathlib import Path

import pytest

from checks.test_recovery_public import audit_traces
from faultlens import guard_eval as study
from faultlens.report import sha


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_guard_public(tmp_path: Path) -> None:
    result = study.run_guard(tmp_path)
    assert result == json.loads(Path("docs/examples/guard.json").read_bytes())
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    traces = audit_traces(tmp_path, study.protocol(), candidate="guard")
    assert len(traces) == 2 * result["pairs"] == 2880
    for policy, field in (("recovery", "queries"), ("guard", "new_queries")):
        assert (
            sum(len(t["ledger"]) for t in traces.values() if t["schedule"]["policy"] == policy)
            == result[field]
        )
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    predictions = list(map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines()))
    assert len(rows) == len(predictions) == result["matched_views"] == 3420
    index = {(p["incident_id"], p["scenario"], p["seed"], p["budget"]): p for p in predictions}
    assert len(index) == len(rows)
    for p, r in zip(predictions, rows, strict=True):
        assert not {"root", "service", "fault"} & p.keys()
        assert all(
            r[k] == p[k] for k in ("incident_id", "scenario", "seed", "budget", "split", "system")
        )
        for name, prefix in (("control", ""), ("guard", "new_")):
            v = p[name]
            assert v["audit_hash"] == r[prefix + "audit_hash"]
            t = traces[r["source"], v["audit_hash"]]
            assert t["spec"]["incident_id"] == r["incident_id"]
            assert len(t["ledger"]) == r[prefix + "queries"] == r[prefix + "credits"]
            assert r[prefix + "unavailable"] == sum(
                e["availability"] == "unavailable" for e in t["evidence"]
            )
            assert set(v["ranking"]) == set(t["spec"]["allowed_service_ids"])
            assert r[prefix + "stable_top1"] == (
                v["ranking"][0] == r["root"] and v["logits"][0] > v["logits"][1]
            )
            assert v["decision"] == (None if v["tie"] or v["conflict"] else v["ranking"][0])
            assert r[prefix + "correct"] == (v["decision"] == r["root"])
        raw = p["unguarded"]
        final = p["guard"]
        assert r["acquisition_top1"] == (raw["ranking"][0] == r["root"] and not raw["tie"])
        assert r["retained"] == final.get("retained")
        if r["retained"]:
            assert r["new_queries"] == r["budget"] == 10
            earlier = index[p["incident_id"], p["scenario"], p["seed"], 9]["guard"]
            assert earlier["ranking"] == final["ranking"] and earlier["logits"] == final["logits"]
            assert final["ranking"][0] != raw["ranking"][0]
        else:
            assert final == dict(raw, audit_hash=r["new_audit_hash"])
    for m, change in zip(result["metrics"], result["changes"], strict=True):
        if m["budget"] != 10:
            continue
        pairs = [
            (r, index[r["incident_id"], r["scenario"], r["seed"], 9]["guard"])
            for r in rows
            if r["split"] == m["split"] and r["scenario"] == m["scenario"] and r["budget"] == 10
        ]
        assert change["transitions"]["guard"]["losses"] == sum(
            not prev["tie"] and prev["ranking"][0] == r["root"] and not r["new_stable_top1"]
            for r, prev in pairs
        )
