"""Rebuild the held-group predictions and audit them against purchases and split manifests."""

import json
from math import exp, log
from pathlib import Path
from xml.etree import ElementTree

import duckdb
import pytest

from faultlens import confidence_eval, graph_data, transfer, validation
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha


def check_outcomes(pred: Row, row: Row, trace: Row, q: float) -> None:
    grouped = pred["decisions"]["grouped"]
    other = pred["decisions"]["incident"]
    ranking = grouped["ranking"]
    ids = [r["service_id"] for r in ranking]
    assert set(ids) == set(trace["spec"]["allowed_service_ids"])
    assert grouped["prediction_set"] == ids and grouped["status"] == "candidate_set"
    assert other["ranking"] == ranking
    assert grouped["audit_hash"] == other["audit_hash"] == row["audit_hash"] == digest(trace)
    assert trace["schedule"]["budget"] == row["budget"] == pred["budget"]
    assert len(trace["ledger"]) == row["credits"] == row["queries"] <= pred["budget"]
    assert row["returned_bytes"] == sum(e["cost"]["returned_bytes"] for e in trace["ledger"])
    assert row["top1"] == (ids[0] == row["root"])
    assert "root" not in pred and "fault" not in pred
    for method, t in [("raw", 1.0), ("scaled", pred["temperature"])]:
        weights = [exp(x["logit"] / t) for x in ranking]
        p = [x / sum(weights) for x in weights]
        assert row[method + "_nll"] == pytest.approx(-log(p[ids.index(row["root"])]))
        assert row[method + "_brier"] == pytest.approx(
            sum((v - (n == row["root"])) ** 2 for n, v in zip(ids, p, strict=True))
        )
    assert [x["probability"] for x in ranking] == pytest.approx(p)
    selected = [r["service_id"] for r in ranking if 1 - r["probability"] <= q]
    assert other["prediction_set"] == selected and len(selected) == row["incident_size"]
    assert other["status"] == ("candidate_set" if selected else "abstain")
    assert row["incident_hit"] == (row["root"] in selected)


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_confidence_public(tmp_path: Path) -> None:
    result = confidence_eval.run_confidence(tmp_path)
    expected = json.loads(Path("docs/examples/confidence.json").read_bytes())
    assert result.keys() == expected.keys()
    for actual, reference in zip(result["metrics"], expected["metrics"], strict=True):
        assert actual == pytest.approx(reference, abs=1e-10)
    assert result["calibration_trajectories"] == result["validation_controls"] == 90
    assert ElementTree.parse(tmp_path / "reliability.svg").getroot().tag.endswith("svg")
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / name) == h for name, h in manifest["files"].items()
    )
    cfg = confidence_eval.protocol()
    tt = transfer.settings()
    truth = {}
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    bundle = json.loads((tmp_path / "bundle.json").read_bytes())
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {r["audit_hash"]: r for r in rows}
    cutoffs = {}
    with duckdb.connect() as db:
        for system, training in [
            (graph_data.BOUTIQUE, graph_data.settings()),
            (transfer.ticket(tt), tt),
        ]:
            _, train = graph_data.inventory(db, training, system)
            _, val = graph_data.inventory(
                db, validation.partition(training, cfg, system), system, split="validation"
            )
            files = validation.partition(
                training, {**cfg, "files": cfg["calibration_files"]}, system
            )
            _, cal = graph_data.inventory(db, files, system, split="calibration")
            assert len({c.group for c in train + val + cal}) == 25
            assert len({c.incident for c in train + val + cal}) == 75
            truth.update({str(c.incident): (str(c.root), str(c.group)) for c in cal})
            for fit in (f for f in fits if f["system"] == system.name):
                if "split" in fit:
                    assert set(fit["fit_incidents"]) == {str(c.incident) for c in train}
                    continue
                assert set(fit["temperature_ids"]) == {str(c.incident) for c in val}
                part = [
                    r for r in rows if r["system"] == system.name and r["budget"] == fit["budget"]
                ]
                assert {r["incident_id"] for r in part} == {str(c.incident) for c in cal}
                for fold in fit["folds"]:
                    assert set(fold["fit"]) == {str(c.group) for c in cal} - {fold["held"]}
                    q = max(r["scaled_score"] for r in part if r["group"] != fold["held"])
                    assert fold["thresholds"]["incident"] == dict(count=12, rank=12, q=q)
                    assert fold["thresholds"]["grouped"] == dict(count=4, rank=5, q=None)
                    cutoffs[fold["held"], fit["budget"]] = q
    assert len(bundle["terminal"]) == 6 and len(cutoffs) == 30
    for entry in bundle["terminal"]:
        final = entry["thresholds"]
        assert final["grouped"] == dict(count=5, rank=6, q=None, all_candidates=True)
        assert final["incident"]["q"] == max(
            r["scaled_score"]
            for r in rows
            if r["budget"] == entry["budget"] and r["system"] == entry["system"]
        )
    traces = {
        digest(t): t
        for t in map(
            json.loads,
            (tmp_path / "calibration/as-recorded/traces.jsonl").read_bytes().splitlines(),
        )
    }
    assert len(index) == len(traces) == 90
    for pred in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines()):
        h = pred["decisions"]["grouped"]["audit_hash"]
        trace = traces.pop(h)
        row = index.pop(h)
        assert trace["spec"]["split_id"] == "calibration"
        assert truth[trace["spec"]["incident_id"]] == (row["root"], pred["group"])
        check_outcomes(pred, row, trace, cutoffs[pred["group"], pred["budget"]])
    assert not traces and not index
