"""Explicit local integration check. Requires the pinned RE1-OB archive."""

import csv
import json
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

import pytest

from faultlens.evaluation import GroundTruth
from faultlens.re1 import SPLIT_HASH, assignments, pilot
from faultlens.report import sha


def test_pinned_pilot(monkeypatch: pytest.MonkeyPatch) -> None:
    rotations = json.loads(Path("configs/re1-ob.json").read_bytes())["rotations"]
    with ZipFile("data/raw/RE1-OB.zip") as z:
        cases = assignments(z.namelist(), rotations)
    allowed = {
        c.folder + name
        for c in cases
        if c.pilot and c.split == "train"
        for name in ("inject_time.txt", "data.csv")
    }
    seen = []
    read = ZipFile.read

    def guarded(archive: ZipFile, name: str) -> bytes:
        assert name in allowed
        seen.append(name)
        return read(archive, name)

    monkeypatch.setattr(ZipFile, "read", guarded)
    assert pilot()["split_sha256"] == SPLIT_HASH
    assert len(seen) == 20 and set(seen) == allowed
    audit = json.loads(Path("artifacts/re1/audit.json").read_bytes())["audit"]
    assert len(audit) == 10
    assert sum(r["rows"] for r in audit) == 21130
    assert sum(r["metric_cells"] for r in audit) == 1074304
    assert sum(r["missing_cells"] for r in audit) == 0
    assert sum(r["time_columns"] == 2 for r in audit) == 4
    truth = {
        v["incident_id"]: GroundTruth.model_validate_json(json.dumps(v))
        for v in json.loads(Path("data/evaluator/re1/truth.json").read_bytes())
    }
    assert set(truth) == {str(c.incident) for c in cases if c.pilot}
    for entry in audit:
        key = entry["incident_id"]
        path = Path("data/staging/re1") / f"{UUID(key)}.csv"
        assert sha(path) == entry["sha256"]
        with path.open(encoding="utf8", newline="") as stream:
            reader = csv.reader(stream)
            header = next(reader)
            assert header[0] == "event_time_utc"
            assert len(header) == entry["metric_columns"] + 1
            assert truth[key].service_id in {UUID(k.split("_")[0]) for k in header[1:]}
            assert sum(1 for _ in reader) == entry["rows"]
