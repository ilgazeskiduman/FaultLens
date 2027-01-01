"""Regenerate paid packet-loss probes, check historical links and both terminal scores."""

import json
from math import log
from pathlib import Path
from statistics import median

import duckdb
import pytest

from faultlens import graph_data, loss_eval, transfer, validation
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha

from .test_coverage_public import audit_scores
from .test_stopping_public import audit_checks


def audit_peak(records: list[Row], base: Row, tail: Row) -> None:
    expected = {r["service_id"]: r["logit"] for r in base["ranking"]}
    cpu = {
        v["query"]["service_id"]
        for v in records
        if v["query"]["feature"] == "re1_cpu" and v["availability"] == "observed"
    }
    if max(expected.values()) < log(3):
        for v in records:
            n = v["query"]["service_id"]
            s = v["summary"]
            if (
                n not in cpu
                or v["query"]["feature"] != "span-p90"
                or min(s["after_count"], s["before_count"]) < 4
            ):
                continue
            if s["after"] > s["before"] and s["peak"] > 1000 and s["peak"] > 4 * s["after"]:
                expected[n] += min(log(2), log(s["peak"]) - log(max(1000, 4 * s["after"])))
    assert {r["service_id"]: r["logit"] for r in tail["ranking"]} == pytest.approx(expected)


def audit_change(records: list[Row], snapshots: list[set[tuple[str, str]]]) -> None:
    hub, relay = [r["query"]["service_id"] for r in records[:2]]
    child = records[7]["query"]["service_id"]
    assert records[7]["query"]["feature"] == "call-gap"
    assert all(r["availability"] == "observed" for r in records[:7])
    common = []
    for r in records[2:5]:
        n = r["query"]["service_id"]
        regular = all(
            sum((caller, n) in edges for edges in snapshots) > len(snapshots) / 2
            for caller in [hub, relay]
        )
        if regular and median(sum(a == n for a, _ in edges) for edges in snapshots) == 0:
            common.append(n)
    assert common == [child]
    last = records[6]
    if last["query"]["feature"] == "latency-90":
        s = last["summary"]
        assert (
            last["query"]["service_id"] == relay
            and s["after"] >= 2 * max(1e-6, s["before"])
            and s["peak"] > 4 * s["after"]
        )
    else:
        assert all(r["query"]["feature"] == "re1_cpu" for r in records[:7])
        assert max(r["summary"]["before"] - r["summary"]["after"] for r in records[3:7]) >= 2


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_loss_public(tmp_path: Path) -> None:
    result = loss_eval.run_loss(tmp_path)
    assert result == json.loads(Path("docs/examples/loss.json").read_bytes())
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / n) == h for n, h in manifest["files"].items()
    )
    cfg = loss_eval.protocol()
    ticket = transfer.settings()
    truth = {}
    with duckdb.connect() as db:
        for system, training in [
            (graph_data.BOUTIQUE, graph_data.settings()),
            (transfer.ticket(ticket), ticket),
        ]:
            _, train = graph_data.inventory(db, training, system)
            _, held = graph_data.inventory(
                db, validation.partition(training, cfg, system), system, split="validation"
            )
            truth.update({str(c.incident): str(c.root) for c in train + held})
    assert len(truth) == 120
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {(r["split"], r["scenario"], r["audit_hash"], r["method"]): r for r in rows}
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    assert len(index) == len(rows) == 2520
    total = 0
    for split in ("train", "validation"):
        histories = {}
        for system_id in ("RE2-OB", "RE2-TT"):
            path = tmp_path / split / system_id / "traces.jsonl"
            for t in map(json.loads, path.read_bytes().splitlines()):
                histories[t["spec"]["incident_id"]] = {
                    (e["caller"], e["callee"]) for e in t["graph"]
                }
        for scenario in ["as-recorded"] if split == "train" else cfg["scenarios"]:
            folder = tmp_path / split if split == "train" else tmp_path / split / scenario
            traces = {}
            with (
                (folder / "traces.jsonl").open("rb") as stream,
                (folder / "predictions.jsonl").open("rb") as decisions,
            ):
                for line, d in zip(stream, decisions, strict=True):
                    t = json.loads(line)
                    h = digest(t)
                    pred = json.loads(d)
                    assert pred["schedule"] == t["schedule"] and t["spec"]["split_id"] == split
                    ident = t["spec"]["incident_id"]
                    cap, arm = t["schedule"]["budget"], t["schedule"]["policy"]
                    traces[ident, cap, arm] = t
                    records = t["evidence"]
                    total += len(records)
                    assert len(records) == len(t["ledger"]) <= cap
                    assert len({r["action_id"] for r in records}) == len(records)
                    assert all(
                        e["outcome"] == "accepted"
                        and e["cost"]["credits"] == e["cost"]["queries"] == 1
                        for e in t["ledger"]
                    )
                    base, tail = pred["decisions"]
                    audit_scores(records, [base], t["spec"]["allowed_service_ids"])
                    audit_peak(records, base, tail)
                    for choice in (base, tail):
                        row = index.pop((split, scenario, h, choice["model_version"]))
                        assert row["incident_id"] == ident and row["credits"] == row[
                            "queries"
                        ] == len(records)
                        assert row["returned_bytes"] == sum(
                            e["cost"]["returned_bytes"] for e in t["ledger"]
                        )
                        assert (
                            choice["audit_hash"] == h
                            and choice["policy_version"] == f"{arm}-{split}-v1"
                        )
                        assert row["top1"] == (choice["ranking"][0]["service_id"] == truth[ident])
            assert len(traces) == (540 if split == "train" else 180)
            for (ident, cap, arm), t in traces.items():
                prior = traces[ident, cap, "latency"]["evidence"]
                records = t["evidence"]
                assert (
                    records[:7] == prior[:7] and records == traces[ident, 10, arm]["evidence"][:cap]
                )
                required = {
                    r["query"]["service_id"]
                    for r in traces[ident, 10, "latency"]["evidence"]
                    if r["query"]["feature"] == "re1_cpu"
                }
                audit_checks(t, required)
                if records != prior:
                    assert arm == "loss"
                    h = digest(t)
                    row = next(
                        r for r in rows if r["audit_hash"] == h and r["scenario"] == scenario
                    )
                    (fit,) = [
                        f
                        for f in fits
                        if f["system"] == row["system"]
                        and f["split"] == split
                        and (split == "validation" or f["fold"] == row["fold"])
                    ]
                    assert ident not in fit["fit_incidents"]
                    audit_change(records, [histories[i] for i in fit["fit_incidents"]])
    assert not index and total == result["queries"]
