"""Recompute paid RE2 comparisons, cross-check fit membership and audit each prediction."""

import json
from math import exp, log
from pathlib import Path

import pytest

from faultlens import corroboration_eval as study
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha


def check_probability(p: Row, r: Row) -> None:
    weights = [exp(x / p["temperature"]) for x in p["logits"]]
    raw = [x / sum(weights) for x in weights]
    assert p["scaled"] == pytest.approx(raw)
    assert p["smoothed"] == pytest.approx([x * 0.95 + 0.05 / len(raw) for x in raw])
    i = p["ranking"].index(r["root"])
    for k in ("scaled", "smoothed"):
        probs = p[k]
        assert sum(probs) == pytest.approx(1)
        assert probs == sorted(probs, reverse=True)
        assert r[k + "_confidence"] == probs[0]
        assert r[k + "_nll"] == pytest.approx(-log(probs[i]), abs=1e-11)
        assert r[k + "_brier"] == pytest.approx(
            sum((x - (j == i)) ** 2 for j, x in enumerate(probs))
        )


def check_fit(fit: Row, rows: list[Row], predictions: dict[str, Row]) -> None:
    part = [r for r in rows if all(r[k] == fit[k] for k in ("system", "budget", "policy"))]
    val = [r for r in part if r["split"] == "validation"]
    assert set(fit["temperature_ids"]) == {r["incident_id"] for r in val}
    assert len(val) == 15 and len(fit["groups"]) == 5
    assert set(fit["groups"]) == {r["group"] for r in val}
    assert not set(fit["groups"]) & {r["group"] for r in part if r["split"] != "validation"}

    def objective(t: float) -> float:
        total = 0.0
        for r in val:
            p = predictions[r["audit_hash"]]
            target = p["logits"][p["ranking"].index(r["root"])]
            total += log(sum(exp((x - target) / t) for x in p["logits"]))
        return total

    assert fit["temperature"] == min(
        study.protocol()["temperature_grid"], key=lambda t: (objective(t), abs(log(t)))
    )
    for r in part:
        if r["split"] == "calibration":
            assert predictions[r["audit_hash"]]["temperature"] == fit["temperature"]


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_corroboration_public(tmp_path: Path) -> None:
    result = study.run_corroboration(tmp_path)
    expected = json.loads(Path("docs/examples/corroboration.json").read_bytes())
    assert result["metrics"] == expected["metrics"]
    assert result["affected_groups"] == expected["affected_groups"]
    for a, b in zip(result["reliability"], expected["reliability"], strict=True):
        for k in ("nll", "confidence", "ece", "brier"):
            assert a[k] == pytest.approx(b[k], abs=1e-10)
        assert a["selective"] == b["selective"]
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {r["audit_hash"]: r for r in rows}
    predictions = {
        p["audit_hash"]: p
        for p in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines())
    }
    assert len(rows) == len(index) == len(predictions) == 900
    fits = [f for f in json.loads((tmp_path / "fits.json").read_bytes()) if "temperature" in f]
    assert len(fits) == 12
    for f in fits:
        check_fit(f, rows, predictions)
    controls = {}
    for split in ("validation", "calibration", "train"):
        folder = tmp_path / split
        path = (
            folder / "traces.jsonl" if split == "train" else folder / "as-recorded" / "traces.jsonl"
        )
        for t in map(json.loads, path.read_bytes().splitlines()):
            h = digest(t)
            r = index.pop(h)
            p = predictions.pop(h)
            assert p["incident_id"] == r["incident_id"] == t["spec"]["incident_id"]
            assert p["split"] == r["split"] == split == t["spec"]["split_id"]
            assert "root" not in p and "fault" not in p and "service" not in p
            assert p["policy"] == r["policy"] == t["schedule"]["policy"]
            assert set(p["ranking"]) == set(t["spec"]["allowed_service_ids"])
            assert r["top1"] == (p["ranking"][0] == r["root"])
            assert r["position"] == p["ranking"].index(r["root"]) + 1
            assert r["queries"] == r["credits"] == len(t["ledger"]) <= p["budget"]
            assert r["returned_bytes"] == sum(x["cost"]["returned_bytes"] for x in t["ledger"])
            paid = t["evidence"]
            assert len(paid) == len({v["action_id"] for v in paid}) == r["queries"]
            assert len(t["checks"]) == len(paid)
            pair = (p["incident_id"], p["budget"])
            if r["policy"] == "loss":
                controls[pair] = paid
            else:
                before = controls.pop(pair)
                assert before[:7] == paid[:7]
                assert r["changed"] == (paid != before)
                assert len(paid) == len(before)
            if split == "calibration":
                check_probability(p, r)
            else:
                assert "scaled" not in p
    assert not controls and not predictions and not index
