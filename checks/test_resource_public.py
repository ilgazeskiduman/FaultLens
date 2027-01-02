"""Repeat both arms and reconcile every paid resource probe with its decision."""

import json
from pathlib import Path

import pytest

from checks.test_recovery_public import audit_traces
from faultlens import resource_eval
from faultlens.report import sha


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_resource_public(tmp_path: Path) -> None:
    report = resource_eval.run_resource(tmp_path)
    assert report == json.loads(Path("docs/examples/resource.json").read_bytes())
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    traces = audit_traces(tmp_path, resource_eval.protocol(), candidate="resource")
    assert len(traces) == 2 * report["pairs"] == 2880
    for policy, field in (("leaf", "queries"), ("resource", "new_queries")):
        assert (
            sum(len(t["ledger"]) for t in traces.values() if t["schedule"]["policy"] == policy)
            == report[field]
        )
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    predictions = map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines())
    assert len(rows) == report["matched_views"] == 3420
    for r, p in zip(rows, predictions, strict=True):
        assert all(
            r[k] == p[k] for k in ("incident_id", "split", "scenario", "budget", "seed", "system")
        )
        for v in (p, p["control"], p["acquisition"], p["resource"]):
            assert not {"service", "root", "fault", "group"} & v.keys()
        for arm, prefix in (("control", ""), ("resource", "new_")):
            view = p[arm]
            assert view["audit_hash"] == r[prefix + "audit_hash"]
            t = traces[r["source"], view["audit_hash"]]
            assert t["spec"]["incident_id"] == r["incident_id"]
            assert len(t["ledger"]) == r[prefix + "queries"] == r[prefix + "credits"]
            assert r[prefix + "unavailable"] == sum(
                x["availability"] == "unavailable" for x in t["evidence"]
            )
            assert set(view["ranking"]) == set(t["spec"]["allowed_service_ids"])
            assert r[prefix + "stable_top1"] == (
                view["ranking"][0] == r["root"] and view["logits"][0] > view["logits"][1]
            )
            assert view["decision"] == (
                None if view["tie"] or view["conflict"] else view["ranking"][0]
            )
        acq = p["acquisition"]
        assert r["acquisition_top1"] == (acq["ranking"][0] == r["root"] and not acq["tie"])
        old = traces[r["source"], r["audit_hash"]]["evidence"]
        paid = traces[r["source"], r["new_audit_hash"]]["evidence"]
        assert all(x["query"]["feature"] != "memory" for x in old + paid[:9])
        assert r["changed"] == (old != paid)
        if r["changed"]:
            assert len(paid) == 10 and paid[:9] == old[:9]
            last = paid[-1]
            node = last["query"]["service_id"]
            assert last["query"]["feature"] == r["probe"] and r["probe"] in ("memory", "span-p90")
            assert r["redirect_available"] == (last["availability"] == "observed")
            missing = {
                x["query"]["feature"]
                for x in paid[:9]
                if x["query"]["service_id"] == node and x["availability"] == "unavailable"
            }
            assert "re1_cpu" in missing
            if r["probe"] == "memory":
                assert "span-p90" in missing
                assert last["query"]["modality"] == "metrics"
                if r["supported"] == "memory":
                    s = last["summary"]
                    assert s["after"] >= 2 * s["before"] > 0
        else:
            assert r["probe"] is None
            assert p["control"] == dict(acq, audit_hash=r["audit_hash"])
        if r["supported"] not in ("cpu-gap", "memory", "sparse-duration"):
            assert p["resource"] == dict(acq, audit_hash=r["new_audit_hash"])
    for change in report["changes"]:
        if (
            change["scenario"] != "channel-loss"
            or change["split"] != "calibration"
            or change["budget"] != 10
        ):
            continue
        for name, key in resource_eval.TARGETS.items():
            part = [
                r
                for r in rows
                if (r["service"], r["fault"]) == key
                and r["scenario"] == "channel-loss"
                and r["budget"] == 10
            ]
            assert len(part) == 15 and len({r["incident_id"] for r in part}) == 3
            assert sum(r["stable_top1"] for r in part) == 11
            assert change["targets"][name]["resource"] == sum(r["new_stable_top1"] for r in part)
            assert change["targets"][name]["losses"] == sum(
                r["stable_top1"] > r["new_stable_top1"] for r in part
            )
