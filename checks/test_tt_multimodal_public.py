"""Audit the paid channels, matched CPU prefix, held-service fits and predictions."""

import json
from collections import defaultdict
from math import ceil, log, log1p
from pathlib import Path
from statistics import median

import duckdb
import numpy as np
import pytest

from faultlens import graph_data, transfer, tt_fusion, tt_multimodal
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha
from faultlens.tabular import Matrix

from . import test_tt_fusion_public as fusion_check


def audit_history() -> None:
    fusion_check.audit_history()
    root = tt_multimodal.REFERENCE
    check = fusion_check.audit_fusion(root, json.loads((root / "eval.json").read_bytes()))
    assert check == json.loads(Path("docs/examples/tt-direct.json").read_bytes())


def raw_auth(
    db: duckdb.DuckDBPyConnection, case: graph_data.Case
) -> dict[str, tuple[float, float]]:
    """Independent order statistic on the three Auth delay incidents."""
    folder = graph_data.ROOT / case.name
    lo, mid, hi = (case.onset - 32) * 1000000, case.onset * 1000000, (case.onset + 32) * 1000000
    spans = db.execute(
        """SELECT traceID,spanID,startTime,startTimeMillis,duration
        FROM read_parquet(?) WHERE serviceName='ts-auth-service'
        AND startTime>=? AND startTime<?""",
        [str(folder / "traces.parquet"), lo, hi],
    ).fetchall()
    buckets: dict[int, list[int]] = defaultdict(list)
    ids = set()
    for trace, span, start, ms, duration in spans:
        assert (trace, span) not in ids and trace and span and start // 1000 == ms and duration > 0
        ids.add((trace, span))
        finish = start + duration
        if finish < hi and not start < mid <= finish:
            buckets[finish // 1000000].append(duration)
    series = {tick: sorted(v)[ceil(0.9 * len(v)) - 1] / 1000 for tick, v in buckets.items()}
    latency = dict(
        db.execute(
            """SELECT time,"ts-auth-service_latency-90" FROM read_parquet(?)
        WHERE time>=? AND time<?""",
            [str(folder / "metrics.parquet"), case.onset - 32, case.onset + 32],
        ).fetchall()
    )
    return {
        key: (
            median(v for t, v in data.items() if t < case.onset),
            median(v for t, v in data.items() if t >= case.onset),
        )
        for key, data in (("latency-90", latency), ("span-p90", series))
    }


def rebuild(records: list[Row], nodes: list[str]) -> Matrix:
    x = np.zeros((len(nodes), 7))
    for r in records:
        if r["availability"] != "observed":
            continue
        i = nodes.index(r["query"]["service_id"])
        f = r["query"]["feature"]
        s = r["summary"]
        before, after = s["before"], s["after"]
        if f == "re1_cpu":
            x[i, 0] = log1p(max(s["peak"] - before, abs(after - before)))
        else:
            if f == "span-p90" and min(s["before_count"], s["after_count"]) < 4:
                continue
            j, floor = (1, 1e-6) if f == "latency-90" else (2, 1.0)
            x[i, j] = max(0, log(max(floor, after) / max(floor, before)))
            x[i, j + 2] = log1p(max(0, after - before))
            x[i, j + 4] = 1
    return x


def audit(out: Path, result: Row) -> None:
    assert result == json.loads(Path("docs/examples/tt-multimodal.json").read_bytes())
    assert (out / "multimodal.svg").read_bytes() == Path(
        "docs/examples/tt-multimodal.svg"
    ).read_bytes()
    mf = json.loads((out / "manifest.json").read_bytes())
    assert mf["complete"] and all(sha(out / k) == v for k, v in mf["files"].items())
    cfg = tt_multimodal.protocol()
    target = transfer.settings()
    system = transfer.ticket(target)
    nodes = list(map(str, system.nodes))
    with duckdb.connect() as db:
        _, original = graph_data.inventory(db, target, system)
        cases = graph_data.root_folds(original, system)
        auth = {
            str(c.incident): raw_auth(db, c) for c in cases if "ts-auth-service_delay_" in c.name
        }
    assert len(auth) == 3
    truth = {str(c.incident): str(c.root) for c in cases}
    folds = {str(c.incident): c.fold for c in cases}
    fits = json.loads((out / "fits.json").read_bytes())
    assert [f["fold"] for f in fits] == list(range(5))
    for k, f in enumerate(fits):
        assert len(f["training"]) == 36 and set(f["training"]) == {
            i for i in truth if folds[i] != k
        }
        assert len(f["held"]) == 9 and set(f["held"]) == {i for i in truth if folds[i] == k}
    orders = {}
    with (tt_fusion.REFERENCE / "traces.jsonl").open("rb") as stream:
        for line in stream:
            t = json.loads(line)
            if t["schedule"]["policy"] == "sparse" and t["schedule"]["budget"] == 30:
                orders[t["spec"]["incident_id"], t["schedule"]["seed"]] = t["evidence"]
    traces = {}
    queries = 0
    with (out / "traces.jsonl").open("rb") as stream:
        for line in stream:
            t = json.loads(line)
            s = t["schedule"]
            budget = s["budget"]
            incident = t["spec"]["incident_id"]
            records = t["evidence"]
            assert len(records) == budget and t["spec"]["split_id"] == "train"
            queries += budget
            for i, (r, entry) in enumerate(zip(records, t["ledger"], strict=True), 1):
                q = r["query"]
                assert q["incident_id"] == incident and q["service_id"] in nodes
                assert q["modality"] == ("traces" if q["feature"] == "span-p90" else "metrics")
                assert entry["outcome"] == "accepted" and entry["evidence_id"] == r["evidence_id"]
                assert entry["credits_left"] == entry["queries_left"] == budget - i
                assert (
                    r["cost"] == entry["cost"] and r["cost"]["credits"] == r["cost"]["queries"] == 1
                )
                if (
                    incident in auth
                    and q["service_id"] == truth[incident]
                    and q["feature"] != "re1_cpu"
                ):
                    assert (r["summary"]["before"], r["summary"]["after"]) == pytest.approx(
                        auth[incident][q["feature"]]
                    )
            n = dict(cfg["plans"])[budget]
            cpu = records[:n]
            assert all(r["query"]["feature"] == "re1_cpu" for r in cpu)
            if budget == 123:
                assert [r["query"]["service_id"] for r in cpu] == nodes
            else:
                for r, prior in zip(cpu, orders[incident, s["seed"]][:n], strict=True):
                    assert r["query"] == prior["query"] and r["summary"] == prior["summary"]
            x = rebuild(records, nodes)
            services = [r["query"]["service_id"] for r in cpu]
            probe = [
                services[3],
                *sorted(services[:3] + services[4:], key=lambda node: -x[nodes.index(node), 0]),
            ]
            assert [(r["query"]["service_id"], r["query"]["feature"]) for r in records[n:]] == [
                (service, feature) for service in probe for feature in ("span-p90", "latency-90")
            ][: budget - n]
            traces[digest(t)] = (incident, x, budget)
    assert len(traces) == result["trajectories"] == 990 and queries == result["queries"] == 24165
    rows: list[Row] = json.loads((out / "per_case.json").read_bytes())
    index = {(r["audit_hash"], r["method"]): r for r in rows}
    assert len(index) == result["predictions"] == 4950
    with (out / "predictions.jsonl").open("rb") as stream:
        for line in stream:
            p = json.loads(line)
            key = p["decisions"][0]["audit_hash"]
            incident, x, budget = traces.pop(key)
            assert p["fold"] == folds[incident]
            f = fits[p["fold"]]
            expected = {
                "direct": x[:, 0],
                "cpu-latency": x[:, 0] + x[:, 1],
                "cpu-trace": x[:, 0] + x[:, 2],
                "multimodal": x[:, :3].sum(axis=1),
                "logistic-multi": x @ f["weights"] + f["intercept"],
            }
            for d in p["decisions"]:
                m = d["model_version"]
                row = index.pop((key, m))
                assert d["incident_id"] == incident and d["audit_hash"] == key
                assert row["credits"] == row["queries"] == budget
                assert row["top1"] == (d["ranking"][0]["service_id"] == truth[incident])
                scores = {r["service_id"]: r["logit"] for r in d["ranking"]}
                np.testing.assert_allclose(
                    [scores[node] for node in nodes], expected[m], atol=1e-12
                )
    assert not index and not traces
    for point in result["metrics"]:
        sample = [
            r for r in rows if r["method"] == point["method"] and r["budget"] == point["budget"]
        ]
        assert sum(r["top1"] for r in sample) == point["hits"]
        assert (
            sum(r["top1"] for r in sample if r["incident_id"] in auth) == point["auth_delay_hits"]
        )


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_multimodal_public(tmp_path: Path) -> None:
    audit(tmp_path, tt_multimodal.run_multimodal(tmp_path))
