"""Reproduce the temporal comparison and re-score the saved ensemble."""

import json
from pathlib import Path
from zipfile import ZipFile

import duckdb
import numpy as np
import pytest

from faultlens.contracts import SeriesRecord, digest, encoded
from faultlens.folds import configuration
from faultlens.re1 import assignments
from faultlens.report import sha
from faultlens.tabular import FIELDS, features
from faultlens.temporal import Batch, causal_windows, forward, signals
from faultlens.temporal_eval import run_temporal, settings
from faultlens.training import INVENTORY


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_temporal_reproduction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with ZipFile("data/raw/RE1-OB.zip") as z:
        cases = assignments(
            z.namelist(), json.loads(Path("configs/re1-ob.json").read_bytes())["rotations"]
        )
    allowed = {
        c.folder + suffix
        for c in cases
        if c.split == "train"
        for suffix in ("inject_time.txt", "data.csv")
    }
    read = ZipFile.read
    seen = []

    def guard(z: ZipFile, name: str) -> bytes:
        assert name in allowed
        seen.append(name)
        return read(z, name)

    monkeypatch.setattr(ZipFile, "read", guard)
    result = run_temporal(tmp_path)
    assert len(seen) == 150 and set(seen) == allowed
    assert result == json.loads(Path("docs/examples/temporal.json").read_bytes())
    previous = json.loads(Path("docs/examples/tabular.json").read_bytes())["metrics"]
    for row in result["metrics"]:
        if row["method"] in ("xgboost", "logistic"):
            base = next(
                r
                for r in previous
                if r["method"] == row["method"]
                and r["budget"] == row["budget"]
                and r["policy"] == "fixed"
            )
            assert row["returned_bytes"] > base["returned_bytes"]
            assert row == {**base, "returned_bytes": row["returned_bytes"]}
    cfg = settings()
    folds = configuration()["held_out_groups"]
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    assert len(fits) == 10
    for item in fits:
        k = item["fold"]
        assert item["held_groups"] == folds[k]
        assert item["stop_groups"] == folds[(k + 1) % 5]
        assert set(item["stop_groups"]) < set(item["fit_groups"])
        assert len(item["fit_groups"]) == 12
        assert not set(item["fit_groups"]) & set(item["held_groups"])
    traces = {
        digest(t): t for t in map(json.loads, (tmp_path / "traces.jsonl").read_bytes().splitlines())
    }
    assert len(traces) == 150
    for entry in map(json.loads, (tmp_path / "predictions.jsonl").read_bytes().splitlines()):
        d = entry["decisions"][0]
        assert {p["audit_hash"] for p in entry["decisions"]} == {d["audit_hash"]}
        trace = traces.pop(d["audit_hash"])
        budget = entry["schedule"]["budget"]
        assert trace["schedule"] == entry["schedule"]
        records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
        assert len(records) == budget
        assert [r.evidence_id for r in records] == [
            r["evidence_id"] for r in trace["ledger"] if r["outcome"] == "accepted"
        ]
        assert all(len(r.points) == 64 for r in records)
        path = tmp_path / "models" / f"{budget}-{entry['fold']}.json"
        runs = json.loads(path.read_bytes())["temporal"]
        assert [run["seed"] for run in runs] == cfg["seeds"]
        batch = Batch(
            features(INVENTORY, records)[None, :, : 2 * len(FIELDS)],
            causal_windows(signals(INVENTORY, records)[None], cfg["width"]),
        )
        logits = np.mean(
            [
                forward(batch, {k: np.asarray(v) for k, v in run["weights"].items()})[0]
                for run in runs
            ],
            axis=0,
        )[0]
        saved = {r["service_id"]: r["logit"] for r in d["ranking"]}
        np.testing.assert_allclose(logits, [saved[str(s)] for s in INVENTORY], atol=1e-10)
    assert not traces
    with duckdb.connect() as db:
        assert db.read_parquet(str(tmp_path / "per_case.parquet")).aggregate(
            "count(*),count(distinct incident_id),count(distinct audit_hash)"
        ).fetchone() == (600, 75, 150)
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
