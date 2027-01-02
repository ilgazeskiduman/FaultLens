"""Reconstruct acquisition costs, backup sensitivity and target outcomes from paid replays."""

import json
from pathlib import Path

import pytest

from checks.test_recovery_public import audit_traces
from faultlens import packet_eval as study
from faultlens.contracts import BACKUPS
from faultlens.report import sha


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_packet_public(tmp_path: Path) -> None:
    result = study.run_packet(tmp_path)
    assert result == json.loads(Path("docs/examples/packet.json").read_bytes())
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    traces = audit_traces(tmp_path, study.protocol(), candidate="packet")
    assert len(traces) == 2 * result["pairs"] == 2880
    for policy, field in (("guard", "queries"), ("packet", "new_queries")):
        assert (
            sum(len(t["ledger"]) for t in traces.values() if t["schedule"]["policy"] == policy)
            == result[field]
        )
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    predictions = map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines())
    assert len(rows) == result["matched_views"] == 3420
    for p, r in zip(predictions, rows, strict=True):
        assert all(
            r[k] == p[k] for k in ("incident_id", "scenario", "seed", "budget", "split", "system")
        )
        assert not {"service", "fault", "root"} & p.keys()
        for arm, prefix in (("control", ""), ("packet", "new_")):
            v = p[arm]
            assert not {"service", "fault", "root"} & v.keys()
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
            assert all(e["query"]["feature"] not in BACKUPS for e in t["evidence"][:9])
            if arm == "control":
                assert all(e["query"]["feature"] not in BACKUPS for e in t["evidence"])
                continue
            last = t["evidence"][-1]
            feature = last["query"]["feature"]
            assert r["backup"] == (feature if feature in BACKUPS else None)
            if r["backup"]:
                assert len(t["ledger"]) == 10 and last["query"]["modality"] == "metrics"
                assert any(x["availability"] == "unavailable" for x in t["evidence"][:9])
                assert r["without_backup"] == r["acquisition_top1"]
            else:
                assert r["without_backup"] == r["new_stable_top1"]
        acq = p["acquisition"]
        assert r["acquisition_top1"] == (acq["ranking"][0] == r["root"] and not acq["tie"])
        if not r["supported"]:
            assert p["packet"] == dict(acq, audit_hash=r["new_audit_hash"])
    targets = [
        r
        for r in rows
        if r["scenario"] == "channel-loss" and r["budget"] == 10 and r["fault"] == "loss"
    ]
    assert len(targets) == 30 and len({r["incident_id"] for r in targets}) == 6
    assert sum(1 - r["stable_top1"] for r in targets) == 12
    for change in result["changes"]:
        part = [r for r in rows if all(r[k] == change[k] for k in ("scenario", "budget", "split"))]
        for service, m in change["packet_loss"].items():
            group = [r for r in part if r["service"] == service and r["fault"] == "loss"]
            assert m["packet"] == sum(r["new_stable_top1"] for r in group)
            assert m["expected_hits"] == pytest.approx(
                sum(0.8 * r["new_stable_top1"] + 0.2 * r["without_backup"] for r in group)
            )
