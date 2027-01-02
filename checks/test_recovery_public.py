"""Repeat both policies and independently check paid prefixes and decisions."""

import json
from pathlib import Path

import pytest

from faultlens import recovery_eval as study
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha


def audit_traces(out: Path, cfg: Row, *, candidate: str = "recovery") -> dict[tuple[str, str], Row]:
    control, common = {
        "recovery": ("corroborate", 6),
        "guard": ("recovery", 8),
        "packet": ("guard", 8),
        "leaf": ("packet", 9),
        "resource": ("leaf", 9),
    }[candidate]
    fits = json.loads((out / "fits.json").read_bytes())
    masks = {m["incident_id"]: m for f in fits for m in f["masks"]}
    assert len(masks) == 60
    traces = {}
    for split in ("validation", "calibration"):
        for source in cfg["scenarios"]:
            path = out / split / source / "traces.jsonl"
            other = out / split / (candidate + "-" + source) / "traces.jsonl"
            previous: dict[str, Row] = {}
            for a, b in zip(
                map(json.loads, path.read_bytes().splitlines()),
                map(json.loads, other.read_bytes().splitlines()),
                strict=True,
            ):
                assert a["spec"] == b["spec"] and a["graph"] == b["graph"]
                assert a["schedule"]["policy"] == control and b["schedule"]["policy"] == candidate
                ident = b["spec"]["incident_id"]
                assert b["spec"]["split_id"] == split
                old, paid = a["evidence"], b["evidence"]
                miss = next(
                    (i for i, r in enumerate(old, 1) if r["availability"] == "unavailable"), None
                )
                assert old[:miss] == paid[:miss]
                assert old[:common] == paid[:common]
                if ident in previous:
                    earlier = previous[ident]["evidence"]
                    assert paid[: len(earlier)] == earlier
                previous[ident] = b
                keys = [(r["query"]["service_id"], r["query"]["feature"]) for r in paid]
                assert (
                    len(set(keys))
                    == len(paid)
                    == len(b["ledger"])
                    == len(b["checks"])
                    <= b["schedule"]["budget"]
                )
                assert all(
                    entry["outcome"] == "accepted"
                    and entry["cost"]["credits"] == entry["cost"]["queries"] == 1
                    for entry in b["ledger"]
                )
                coverage = set()
                for key, r in zip(keys, paid, strict=True):
                    if list(key) in masks[ident]["missing"][source]:
                        assert r["availability"] == "unavailable"
                        assert r["summary"]["before_count"] == r["summary"]["after_count"] == 0
                    if key[1] == "re1_cpu" and r["availability"] == "observed":
                        coverage.add(key[0])
                if b["unspent"]:
                    assert coverage.issuperset(masks[ident]["required"])
                    assert b["termination"] in ("margin", "persistent")
                for t in (a, b):
                    traces[source, digest(t)] = t
    return traces


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_recovery_public(tmp_path: Path) -> None:
    result = study.run_recovery(tmp_path)
    expected = json.loads(Path("docs/examples/recovery.json").read_bytes())
    assert result == expected
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    traces = audit_traces(tmp_path, study.protocol())
    assert len(traces) == 2 * result["pairs"] == 2880
    assert (
        sum(len(t["ledger"]) for t in traces.values()) == result["queries"] + result["new_queries"]
    )
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    predictions = map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines())
    assert len(rows) == result["matched_views"] == 3420
    for r, p in zip(rows, predictions, strict=True):
        assert "root" not in p and "fault" not in p and p["incident_id"] == r["incident_id"]
        for arm, prefix in (("control", ""), ("recovery", "new_")):
            v = p[arm]
            assert "root" not in v and "fault" not in v
            assert v["audit_hash"] == r[prefix + "audit_hash"]
            t = traces[p["source"], v["audit_hash"]]
            assert t["spec"]["incident_id"] == r["incident_id"]
            assert r[prefix + "queries"] == r[prefix + "credits"] == len(t["ledger"])
            assert r[prefix + "unavailable"] == sum(
                e["availability"] == "unavailable" for e in t["evidence"]
            )
            assert set(v["ranking"]) == set(t["spec"]["allowed_service_ids"])
            assert r[prefix + "stable_top1"] == (
                v["ranking"][0] == r["root"] and v["logits"][0] > v["logits"][1]
            )
            assert v["decision"] == (None if v["tie"] or v["conflict"] else v["ranking"][0])
            assert r[prefix + "correct"] == (v["decision"] == r["root"])
            assert r[prefix + "wrong"] == (v["decision"] not in (None, r["root"]))
    assert sum(r["cases"] for r in result["synthetic"]) == 90
