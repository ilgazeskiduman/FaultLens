"""Rebuild the Sprint 32 audit from paid records, model outputs and evaluation labels."""

import json
from pathlib import Path

import pytest

from checks.test_recovery_public import audit_traces
from faultlens import leaf_eval
from faultlens.report import sha


@pytest.mark.filterwarnings("error::RuntimeWarning")
@pytest.mark.parametrize("relative", [False, True], ids=["locked", "relative"])
def test_leaf_public(tmp_path: Path, relative: bool) -> None:
    result = leaf_eval.run_leaf(tmp_path, relative=relative)
    name = "leaf-relative" if relative else "leaf"
    assert result == json.loads(Path("docs/examples", name + ".json").read_bytes())
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    traces = audit_traces(tmp_path, leaf_eval.protocol(), candidate="leaf")
    assert len(traces) == 2 * result["pairs"] == 2880
    for policy, field in (("packet", "queries"), ("leaf", "new_queries")):
        assert (
            sum(len(t["ledger"]) for t in traces.values() if t["schedule"]["policy"] == policy)
            == result[field]
        )
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    predictions = map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines())
    assert len(rows) == result["matched_views"] == 3420
    for p, r in zip(predictions, rows, strict=True):
        assert all(
            r[k] == p[k] for k in ("incident_id", "split", "scenario", "budget", "seed", "system")
        )
        for view in (p, p["control"], p["acquisition"], p["leaf"]):
            assert not {"root", "service", "fault", "group"} & view.keys()
        for arm, prefix in (("control", ""), ("leaf", "new_")):
            v = p[arm]
            assert v["audit_hash"] == r[prefix + "audit_hash"]
            t = traces[r["source"], v["audit_hash"]]
            assert t["spec"]["incident_id"] == r["incident_id"]
            assert len(t["ledger"]) == r[prefix + "queries"] == r[prefix + "credits"]
            assert r[prefix + "unavailable"] == sum(
                x["availability"] == "unavailable" for x in t["evidence"]
            )
            assert set(v["ranking"]) == set(t["spec"]["allowed_service_ids"])
            assert r[prefix + "stable_top1"] == (
                v["ranking"][0] == r["root"] and v["logits"][0] > v["logits"][1]
            )
            assert v["decision"] == (None if v["tie"] or v["conflict"] else v["ranking"][0])
        paid = traces[r["source"], r["new_audit_hash"]]["evidence"]
        old = traces[r["source"], r["audit_hash"]]["evidence"]
        assert r["changed"] == (old != paid)
        if r["changed"]:
            assert len(paid) == 10 and paid[:9] == old[:9]
            assert paid[5]["availability"] == "unavailable"
            assert paid[-1]["query"]["feature"] == "span-p90"
            assert paid[-1]["query"]["service_id"] == paid[5]["query"]["service_id"]
            assert r["redirect_available"] == (paid[-1]["availability"] == "observed")
        acq = p["acquisition"]
        assert r["acquisition_top1"] == (acq["ranking"][0] == r["root"] and not acq["tie"])
        if not r["changed"]:
            assert p["control"] == dict(acq, audit_hash=r["audit_hash"])
        if r["supported"] not in ("leaf-gap", "leaf-span", "relative-gap"):
            assert p["leaf"] == dict(acq, audit_hash=r["new_audit_hash"])
        else:
            if r["supported"] == "relative-gap":
                assert relative
                for cpu in paid[:6]:
                    if cpu["availability"] == "observed":
                        sample = cpu["summary"]
                        assert sample["before"] > 0 and sample["peak"] < 3 * sample["before"]
            f = "span-p90" if r["supported"] == "leaf-span" else "call-gap"
            z = next(
                x
                for x in paid
                if x["query"]["service_id"] == paid[5]["query"]["service_id"]
                and x["query"]["feature"] == f
            )
            s = z["summary"]
            assert z["availability"] == "observed" and min(s["before_count"], s["after_count"]) >= 4
            assert s["before"] > 0 and s["after"] > s["before"]
            if f == "call-gap":
                assert s["after"] >= 4 * s["before"]
            else:
                assert s["peak"] >= 32 * s["before"]
    targets = [
        r
        for r in rows
        if r["service"] == "emailservice" and r["scenario"] == "channel-loss" and r["budget"] == 10
    ]
    for fault, misses in (("cpu", 5), ("socket", 3)):
        group = [r for r in targets if r["fault"] == fault]
        assert len(group) == 15 and len({r["incident_id"] for r in group}) == 3
        assert sum(1 - r["stable_top1"] for r in group) == misses
        change = next(
            c
            for c in result["changes"]
            if c["scenario"] == "channel-loss" and c["budget"] == 10 and fault in c["email"]
        )
        assert change["email"][fault]["leaf"] == sum(r["new_stable_top1"] for r in group)
        assert change["email"][fault]["losses"] == sum(
            r["stable_top1"] > r["new_stable_top1"] for r in group
        )
