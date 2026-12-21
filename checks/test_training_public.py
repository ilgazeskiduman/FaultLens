"""End-to-end guard and an independent raw CSV check of the CPU-only BARO adaptation."""

import csv
import io
import json
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

import duckdb
import pytest

from faultlens.benchmark import benchmark_training
from faultlens.contracts import Diagnosis, EvidenceRecord, digest
from faultlens.re1 import assignments, opaque
from faultlens.report import sha
from faultlens.training import SERVICES


def reference_cpu(metrics: bytes, onset: int) -> list[UUID]:
    # Deliberately independent of the replay adapter, quantile helper and scorer.
    reader = csv.reader(io.StringIO(metrics.decode()))
    header = next(reader)
    values = {
        int(float(row[0])): row
        for row in reader
        if row[0] and onset - 32 <= float(row[0]) < onset + 32
    }
    assert len(values) == 64
    scores: dict[str, float] = {}
    for service in SERVICES:
        col = header.index(service + "_cpu")
        pre = sorted(float(values[t][col]) for t in range(onset - 32, onset))
        post = [float(values[t][col]) for t in range(onset, onset + 32)]
        if min(pre) == max(pre) or min(post) == max(post):
            continue
        center = (pre[15] + pre[16]) / 2
        q1 = pre[7] * 0.25 + pre[8] * 0.75
        q3 = pre[23] * 0.75 + pre[24] * 0.25
        scale = q3 - q1 if q3 - q1 > 2.22e-15 else 1.0
        scores[service] = max((v - center) / scale for v in post)
    return [
        opaque("service", s) for s in sorted(SERVICES, key=lambda s: -scores.get(s, float("-inf")))
    ]


def test_training_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with ZipFile("data/raw/RE1-OB.zip") as z:
        cases = assignments(
            z.namelist(), json.loads(Path("configs/re1-ob.json").read_bytes())["rotations"]
        )
    training = [c for c in cases if c.split == "train"]
    allowed = {c.folder + suffix for c in training for suffix in ("inject_time.txt", "data.csv")}
    seen = []
    read = ZipFile.read

    def guard(z: ZipFile, name: str) -> bytes:
        assert name in allowed
        seen.append(name)
        return read(z, name)

    monkeypatch.setattr(ZipFile, "read", guard)
    result = benchmark_training(tmp_path)
    assert set(seen) == allowed and len(seen) == 150
    assert result["split"] == "train" and result["episodes"] == 450 and result["predictions"] == 900
    expected = json.loads(Path("docs/examples/re1-training.json").read_bytes())
    assert result == expected
    assert (tmp_path / "paired.svg").read_bytes() == Path("docs/examples/paired.svg").read_bytes()
    with ZipFile("data/raw/RE1-OB.zip") as z:
        reference = {
            c.incident: reference_cpu(
                z.read(c.folder + "data.csv"), int(z.read(c.folder + "inject_time.txt"))
            )
            for c in training
        }
    checked = set()
    with (tmp_path / "traces.jsonl").open("rb") as stream:
        for line in stream:
            item = json.loads(line)
            trace = item["trace"]
            decisions = [Diagnosis.model_validate_json(json.dumps(d)) for d in item["decisions"]]
            assert len(decisions) == 2
            assert decisions[0].audit_hash == decisions[1].audit_hash == digest(trace)
            assert decisions[0].cost == decisions[1].cost
            assert (
                decisions[0].cost.credits
                == decisions[0].cost.queries
                == trace["schedule"]["budget"]
            )
            assert all(
                e["outcome"] == "accepted" and e["credits_left"] >= 0 for e in trace["ledger"]
            )
            records = {
                e.evidence_id: e
                for e in (
                    EvidenceRecord.model_validate_json(json.dumps(r)) for r in trace["evidence"]
                )
            }
            assert len(records) == len(trace["ledger"])
            for d in decisions:
                for obs in d.observations:
                    record = records[obs.evidence_id]
                    assert record.query.incident_id == d.incident_id
                    assert (
                        obs.value == record.summary.after
                        and obs.service_id == record.query.service_id
                    )
            if trace["schedule"]["budget"] == 10:
                baro = next(d for d in decisions if d.model_version == "baro-score")
                assert [r.service_id for r in baro.ranking] == reference[baro.incident_id]
                checked.add(baro.incident_id)
    assert checked == set(reference)
    with duckdb.connect() as db:
        cases_table = db.read_parquet(str(tmp_path / "per_case.parquet"))
        assert cases_table.aggregate(
            "count(*),count(distinct incident_id),count(distinct audit_hash)"
        ).fetchall() == [(900, 75, 450)]
        assert db.read_parquet(str(tmp_path / "metrics.parquet")).count("*").fetchone() == (8,)
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
