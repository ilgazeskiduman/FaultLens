"""Verify out-of-fold predictions and evidence parity against the pinned archive."""

import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import duckdb
import pytest

from faultlens.benchmark import benchmark_training
from faultlens.crossfit import ALL_METHODS, run_tabular
from faultlens.folds import REPLAY, configuration, training_index
from faultlens.report import sha


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_training_only_crossfit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if not (REPLAY / "traces.jsonl").exists():
        benchmark_training(REPLAY)

    def forbid(*args: object, **kwargs: object) -> None:
        raise AssertionError("tabular training must not read raw archive members")

    monkeypatch.setattr(ZipFile, "open", forbid)
    cfg = configuration()
    index, _ = training_index(cfg)
    result = run_tabular(tmp_path)
    assert result == json.loads(Path("docs/examples/tabular.json").read_bytes())
    assert (tmp_path / "paired.svg").read_bytes() == Path("docs/examples/tabular.svg").read_bytes()
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    assert len(rows) == 1800 and Counter(r["method"] for r in rows) == dict.fromkeys(
        ALL_METHODS, 450
    )
    assert len({r["audit_hash"] for r in rows}) == 450
    expected = {str(k): (str(g), f) for k, (g, f) in index.items()}
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    assert len(fits) == 20
    for item in fits:
        assert item["fit_cases"] == 60 and item["held_cases"] == 15
        assert item["effective_rows"] == pytest.approx(600)
        assert len(item["fit_groups"]) == 12
        assert item["held_groups"] == cfg["held_out_groups"][item["fold"]]
        assert not set(item["fit_groups"]) & set(item["held_groups"])
    for row in rows:
        assert expected[row["incident_id"]] == (row["group"], row["fold"])
        assert row["credits"] == row["queries"] == row["budget"]
    previous = json.loads(Path("docs/examples/re1-training.json").read_bytes())
    metrics = json.loads((tmp_path / "metrics.json").read_bytes())
    assert [r for r in metrics if r["method"] in ("median-mad", "baro-score")] == previous[
        "metrics"
    ]
    with duckdb.connect() as db:
        table = db.read_parquet(str(tmp_path / "per_case.parquet"))
        assert table.aggregate(
            "count(*),count(distinct incident_id),count(distinct audit_hash)"
        ).fetchone() == (1800, 75, 450)
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
