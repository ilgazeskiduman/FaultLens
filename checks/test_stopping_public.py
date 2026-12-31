"""Independently replay each stopping check on the paid prefix and audit actual costs."""

import json
from math import log
from pathlib import Path

import duckdb
import pytest

from faultlens import graph_data, stopping_eval, transfer
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha

from .test_coverage_public import audit_scores, spike
from .test_tt_multimodal_public import rebuild


def audit_checks(t: Row, required: set[str]) -> None:
    nodes = t["spec"]["allowed_service_ids"]
    records = t["evidence"]
    last = None
    streak = 0
    assert t["unspent"] == t["schedule"]["budget"] - len(records)
    for step, check in enumerate(t["checks"], 1):
        prefix = records[:step]
        observed = {
            v["query"]["service_id"]
            for v in prefix
            if v["query"]["feature"] == "re1_cpu" and v["availability"] == "observed"
        }
        leader = None
        margin = 0.0
        if step < 6 or not required <= observed:
            reason = "incomplete"
        elif prefix[-1]["availability"] != "observed":
            reason = "missing"
        else:
            x = rebuild([r for r in prefix if r["query"]["feature"] != "call-gap"], nodes)
            y = x[:, :3].sum(axis=1)
            gaps = [r for r in prefix if r["query"]["feature"] == "call-gap"]
            for j, r in enumerate(gaps):
                s = r["summary"]
                at = nodes.index(r["query"]["service_id"])
                shared = j == 0 and any(
                    g["query"]["service_id"] == prefix[0]["query"]["service_id"] and spike(g)
                    for g in gaps[1:]
                )
                extra = 0.0 if shared else spike(r)
                if (
                    min(s["before_count"], s["after_count"]) >= 4
                    and s["peak"] > 100
                    and s["after"] >= 1.5 * max(s["before"], 1)
                ):
                    extra = max(extra, log(s["peak"] / 100))
                y[at] += extra
            a, b = sorted(range(len(nodes)), key=lambda i: -y[i])[:2]
            margin = y[a] - y[b]
            if not margin:
                reason = "tie"
            else:
                leader = nodes[a]
                if x[a, 0] < log(6):
                    reason = "weak"
                else:
                    streak = streak + 1 if leader == last else 1
                    reason = (
                        "margin"
                        if margin >= log(2)
                        else "persistent"
                        if streak >= 3
                        else "continue"
                    )
        if reason in ("weak", "tie", "missing", "incomplete"):
            streak = 0
        last = leader
        assert check["step"] == step and check["leader"] == leader
        assert check["margin"] == pytest.approx(margin) and check["streak"] == streak
        assert check["reason"] == reason
        if reason in ("persistent", "margin"):
            assert step == len(records)
    assert len(t["checks"]) == len(records)
    if t["unspent"]:
        assert t["termination"] == t["checks"][-1]["reason"] and t["termination"] in (
            "margin",
            "persistent",
        )
    else:
        assert t["termination"] == "cap"


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_stopping_public(tmp_path: Path) -> None:
    result = stopping_eval.run_stopping(tmp_path)
    assert result == json.loads(Path("docs/examples/stopping.json").read_bytes())
    assert (tmp_path / "stopping.svg").read_bytes() == Path(
        "docs/examples/stopping.svg"
    ).read_bytes()
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    ticket = transfer.settings()
    truth = {}
    with duckdb.connect() as db:
        for system, cfg in [
            (graph_data.BOUTIQUE, graph_data.settings()),
            (transfer.ticket(ticket), ticket),
        ]:
            _, cases = graph_data.inventory(db, cfg, system)
            truth.update({str(c.incident): str(c.root) for c in cases})
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {r["audit_hash"]: r for r in rows}
    assert len(index) == len(rows) == 540
    traces = {}
    total = 0
    with (
        (tmp_path / "traces.jsonl").open("rb") as stream,
        (tmp_path / "predictions.jsonl").open("rb") as decisions,
    ):
        for line, d in zip(stream, decisions, strict=True):
            t = json.loads(line)
            pred = json.loads(d)
            h = digest(t)
            r = index.pop(h)
            ident = t["spec"]["incident_id"]
            cap = t["schedule"]["budget"]
            arm = t["schedule"]["policy"]
            records = t["evidence"]
            assert (
                t["schedule"] == pred["schedule"] and cap == t["spec"]["budget_vector"]["credits"]
            )
            assert len(records) == len(t["ledger"]) == r["queries"] == r["credits"] <= cap
            assert len({v["evidence_id"] for v in records}) == len(records)
            for step, (v, entry) in enumerate(zip(records, t["ledger"], strict=True), 1):
                assert v["evidence_id"] == entry["evidence_id"] and entry["outcome"] == "accepted"
                assert entry["cost"]["credits"] == entry["cost"]["queries"] == 1
                assert entry["queries_left"] == entry["credits_left"] == cap - step
            assert sum(e["cost"]["returned_bytes"] for e in t["ledger"]) == r["returned_bytes"]
            assert len(pred["decisions"]) == 1
            choice = pred["decisions"][0]
            assert choice["audit_hash"] == h and r["incident_id"] == choice["incident_id"] == ident
            assert (choice["ranking"][0]["service_id"] == truth[ident]) == r["top1"]
            audit_scores(records, pred["decisions"], t["spec"]["allowed_service_ids"])
            traces[ident, cap, arm] = t
            total += len(records)
    assert not index and len(traces) == 540 and total == result["queries"]
    for ident in truth:
        for cap in (8, 9, 10):
            fixed = traces[ident, cap, "coverage"]["evidence"]
            run = traces[ident, cap, "stop"]
            assert len(fixed) == cap and fixed[: len(run["evidence"])] == run["evidence"]
            required = {
                v["query"]["service_id"] for v in fixed if v["query"]["feature"] == "re1_cpu"
            }
            audit_checks(run, required)
            longest = traces[ident, 10, "stop"]["evidence"]
            assert run["evidence"] == longest[:cap]
