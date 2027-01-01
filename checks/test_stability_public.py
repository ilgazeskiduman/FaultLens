"""Rebuild Sprint 26 purchases, verify limited increments and trace useful changes."""

import json
from math import exp, log
from pathlib import Path

import duckdb
import pytest

from faultlens import graph_data, transfer, validation
from faultlens import stability_eval as study
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha


def audit_decision(t: Row, p: Row, r: Row) -> None:
    assert p["audit_hash"] == r["audit_hash"] == digest(t)
    assert p["incident_id"] == t["spec"]["incident_id"] == r["incident_id"]
    assert p["budget"] == r["budget"] == t["schedule"]["budget"]
    assert p["split"] == r["split"] == t["spec"]["split_id"]
    assert "root" not in p and "service" not in p and "fault" not in p
    assert len(t["evidence"]) == len(t["ledger"]) == r["queries"] == r["credits"] <= p["budget"]
    assert sum(a["cost"]["returned_bytes"] for a in t["ledger"]) == r["returned_bytes"]
    assert t["schedule"]["policy"] == "corroborate"
    original = p["original"]
    expected = dict(zip(original["ranking"], original["logits"], strict=True))
    for limit in p["limits"]:
        step = limit["step"]
        span = t["evidence"][step - 1]
        gap = next(v for v in t["evidence"][: step - 1] if v["evidence_id"] == limit["gap_id"])
        assert span["query"]["feature"] == "span-p90" and span["evidence_id"] == limit["span_id"]
        assert gap["query"]["feature"] == "call-gap" and gap["summary"]["after"] > 100
        assert gap["query"]["service_id"] == limit["callee"]
        assert span["query"]["service_id"] == limit["caller"]
        assert any(
            e["observed"]
            and e["caller"] == limit["caller"]
            and e["callee"] == limit["callee"]
            and e["count"] > 0
            for e in t["graph"]
        )
        expected[limit["caller"]] -= limit["removed"]
    assert dict(zip(p["stable"]["ranking"], p["stable"]["logits"], strict=True)) == pytest.approx(
        expected
    )
    for name, prefix in (("original", ""), ("stable", "stable_")):
        arm = p[name]
        assert set(arm["ranking"]) == set(t["spec"]["allowed_service_ids"])
        assert arm["logits"] == sorted(arm["logits"], reverse=True)
        i = arm["ranking"].index(r["root"])
        assert r[prefix + "position"] == i + 1 and r[prefix + "top1"] == (i == 0)
        if p["split"] == "calibration":
            weights = [exp(x / arm["temperature"]) for x in arm["logits"]]
            probs = [0.95 * w / sum(weights) + 0.05 / len(weights) for w in weights]
            assert arm["probabilities"] == pytest.approx(probs)
            assert r[name + "_nll"] == pytest.approx(-log(probs[i]))
            assert r[name + "_brier"] == pytest.approx(
                sum((x - (j == i)) ** 2 for j, x in enumerate(probs))
            )
        else:
            assert "probabilities" not in arm


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_stability_public(tmp_path: Path) -> None:
    result = study.run_stability(tmp_path)
    expected = json.loads(Path("docs/examples/stability.json").read_bytes())
    for key in ("pairs", "metrics", "transitions", "train_delay"):
        assert result[key] == expected[key]
    for arm, ref in zip(result["reliability"], expected["reliability"], strict=True):
        for name in study.METHODS:
            for k in ("nll", "brier", "ece", "temperature"):
                assert arm[name][k] == pytest.approx(ref[name][k], abs=1e-10)
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / n) == h for n, h in manifest["files"].items()
    )
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {r["audit_hash"]: r for r in rows}
    pred = {
        p["audit_hash"]: p
        for p in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines())
    }
    assert len(pred) == len(rows) == len(index) == 450
    cfg = study.protocol()
    tt = transfer.settings()
    truth = {}
    with duckdb.connect() as db:
        for system, train in [
            (graph_data.BOUTIQUE, graph_data.settings()),
            (transfer.ticket(tt), tt),
        ]:
            _, train_cases = graph_data.inventory(db, train, system)
            _, val = graph_data.inventory(
                db, validation.partition(train, cfg, system), system, split="validation"
            )
            cal = validation.partition(train, {**cfg, "files": cfg["calibration_files"]}, system)
            _, held = graph_data.inventory(db, cal, system, split="calibration")
            truth.update(
                {str(c.incident): (c.split, str(c.root)) for c in train_cases + val + held}
            )
    assert len(truth) == 150
    fits = [f for f in json.loads((tmp_path / "fits.json").read_bytes()) if "temperature" in f]
    assert len(fits) == 12
    for fit in fits:
        part = [r for r in rows if r["system"] == fit["system"] and r["budget"] == fit["budget"]]
        assert set(fit["ids"]) == {r["incident_id"] for r in part if r["split"] == "validation"}
        assert not set(fit["groups"]) & {r["group"] for r in part if r["split"] != "validation"}
    seen: dict[tuple[str, int], tuple[list[Row], Row]] = {}
    for split in ("train", "validation", "calibration"):
        folder = tmp_path / split
        path = (
            folder / "traces.jsonl" if split == "train" else folder / "as-recorded" / "traces.jsonl"
        )
        for t in map(json.loads, path.read_bytes().splitlines()):
            h = digest(t)
            p, r = pred.pop(h), index.pop(h)
            assert truth[r["incident_id"]] == (split, r["root"])
            audit_decision(t, p, r)
            pair = r["incident_id"], r["budget"]
            if r["budget"] > 8:
                prev, prior = seen[r["incident_id"], r["budget"] - 1]
                assert t["evidence"][: len(prev)] == prev
                if len(prev) == len(t["evidence"]):
                    assert p["stable"]["logits"] == prior["stable"]["logits"]
                for event in p["limits"]:
                    if event["step"] == r["budget"]:
                        arm = prior["original"]
                        old = dict(zip(arm["ranking"], arm["logits"], strict=True))
                        assert arm["ranking"][0] == event["callee"]
                        assert event["deficit"] == pytest.approx(
                            old[event["callee"]] - old[event["caller"]]
                        )
                        stable = p["stable"]
                        new = dict(zip(stable["ranking"], stable["logits"], strict=True))
                        assert new[event["callee"]] - new[event["caller"]] == pytest.approx(
                            event["deficit"] / 2
                        )
            seen[pair] = t["evidence"], p
    assert not pred and not index
    assert result["train_delay"] == dict(before=2, after=3, cases=3)
    assert sum(r["regressions"] for r in result["metrics"]) == 0
    assert sum(t["stable"]["losses"] for t in result["transitions"]) == 0
    assert sum(t["stable"]["gains"] for t in result["transitions"]) == 8
