"""Reconstruct coverage decisions, paid scores and root coverage on both training systems."""

import json
from math import log
from pathlib import Path

import duckdb
import numpy as np
import pytest

from faultlens import coverage_eval, graph_data, transfer
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha

from .test_network_public import raw_gap
from .test_tt_adaptive_public import reconstruct
from .test_tt_multimodal_public import rebuild


def spike(r: Row) -> float:
    s = r["summary"]
    if s["before_count"] < 4 or s["after_count"] < 3 or s["peak"] <= 100:
        return 0.0
    multiple = s["peak"] / max(s["before"], 1)
    return log(multiple / 8) if multiple >= 32 else 0.0


def audit_scores(records: list[Row], decisions: list[Row], nodes: list[str]) -> None:
    ordinary = [v for v in records if v["query"]["feature"] != "call-gap"]
    base = rebuild(ordinary, nodes)[:, :3].sum(axis=1)
    gaps = [v for v in records if v["query"]["feature"] == "call-gap"]
    hub = records[0]["query"]["service_id"]
    for d in decisions:
        expected = base.copy()
        for i, r in enumerate(gaps):
            node = r["query"]["service_id"]
            s = r["summary"]
            bonus = 0.0
            if (
                min(s["before_count"], s["after_count"]) >= 4
                and s["after"] >= 1.5 * max(1, s["before"])
                and s["peak"] > 100
            ):
                bonus = log(s["peak"] / 100)
            shared = i == 0 and any(v["query"]["service_id"] == hub and spike(v) for v in gaps[1:])
            if d["model_version"] == "with-burst" and not shared:
                bonus = max(bonus, spike(r))
            expected[nodes.index(node)] += bonus
        scores = {v["service_id"]: v["logit"] for v in d["ranking"]}
        np.testing.assert_allclose([scores[n] for n in nodes], expected, atol=1e-12)


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_coverage_public(tmp_path: Path) -> None:
    result = coverage_eval.run_coverage(tmp_path)
    assert result == json.loads(Path("docs/examples/coverage.json").read_bytes())
    assert (tmp_path / "coverage.svg").read_bytes() == Path(
        "docs/examples/coverage.svg"
    ).read_bytes()
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    ticket = transfer.settings()
    truth = {}
    plans = {}
    raw = {}
    with duckdb.connect(config={"threads": 2}) as db:
        for system, cfg in [
            (transfer.ticket(ticket), ticket),
            (graph_data.BOUTIQUE, graph_data.settings()),
        ]:
            _, cases = graph_data.inventory(db, cfg, system)
            nodes = list(map(str, system.nodes))
            roots = sorted({c.root for c in cases}, key=system.nodes.index)
            history = {
                t["spec"]["incident_id"]: t
                for t in map(
                    json.loads, (tmp_path / system.name / "traces.jsonl").read_bytes().splitlines()
                )
            }
            selected = [f for f in fits if f["system"] == system.name]
            assert [f["fold"] for f in selected] == list(range(5))
            for f, held in zip(selected, roots, strict=True):
                assert len(f["fit_incidents"]) == 36 and set(f["fit_incidents"]) == {
                    str(c.incident) for c in cases if c.root != held
                }
                order = reconstruct(f, nodes, history, nodes)
                hub = f["roles"][nodes.index(order[0])]
                leaves = [
                    n
                    for n in order[5:]
                    if n in hub["regular"] and not f["roles"][nodes.index(n)]["outgoing"]
                ]
                added = sorted(leaves, key=lambda n: f["median_cpu"][nodes.index(n)])[:2]
                plans[system.name, f["fold"]] = order[:5] + added
            for c in cases:
                ident = str(c.incident)
                truth[ident] = (str(c.root), roots.index(c.root))
                if (
                    system.services[system.nodes.index(c.root)] == "emailservice"
                    and "_loss_" in c.name
                ):
                    raw[ident] = raw_gap(db, c, "emailservice")
    assert len(raw) == 3 and len(truth) == 90
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {(r["audit_hash"], r["method"]): r for r in rows}
    assert len(index) == len(rows) == 810
    checked = set()
    prefixes: dict[tuple[str, str], list[str]] = {}
    controls = {}
    total = 0
    with (
        (tmp_path / "traces.jsonl").open("rb") as traces,
        (tmp_path / "predictions.jsonl").open("rb") as decisions,
    ):
        for line, decision in zip(traces, decisions, strict=True):
            t = json.loads(line)
            d = json.loads(decision)
            ident = t["spec"]["incident_id"]
            system_id = t["spec"]["system_id"]
            root, fold = truth[ident]
            assert d["schedule"] == t["schedule"] and d["fold"] == fold
            budget = t["schedule"]["budget"]
            policy = t["schedule"]["policy"]
            paid = t["evidence"]
            ids = [v["evidence_id"] for v in paid]
            assert budget == len(paid) == len(set(ids)) == len(t["ledger"])
            previous = prefixes.get((ident, policy), [])
            assert ids[: len(previous)] == previous
            prefixes[ident, policy] = ids
            for i, entry in enumerate(t["ledger"]):
                assert entry["outcome"] == "accepted" and entry["evidence_id"] == ids[i]
                assert entry["cost"]["credits"] == entry["cost"]["queries"] == 1
                assert entry["credits_left"] == entry["queries_left"] == budget - i - 1
            plan = plans[system_id, fold]
            if policy == "network":
                controls[ident, budget] = ids
            elif len(plan) == 5:
                assert ids == controls[ident, budget]
            else:
                assert len(plan) == 7
                expected = [(n, "re1_cpu") for n in plan] + [(plan[5], "call-gap")]
                if budget >= 9:
                    expected.append((plan[0 if spike(paid[7]) else 3], "call-gap"))
                if budget == 10:
                    if spike(paid[7]) and spike(paid[8]):
                        expected.append((plan[0], "span-p90"))
                    else:
                        expected.append((plan[3 if spike(paid[7]) else 4], "call-gap"))
                assert expected == [(v["query"]["service_id"], v["query"]["feature"]) for v in paid]
                if ident in raw:
                    s = paid[7]["summary"]
                    assert plan[5] == root and raw[ident] == (s["before"], s["after"], s["peak"])
                    checked.add(ident)
            audit_scores(paid, d["decisions"], t["spec"]["allowed_service_ids"])
            trace_hash = digest(t)
            for choice in d["decisions"]:
                r = index.pop((trace_hash, choice["model_version"]))
                assert choice["audit_hash"] == trace_hash and choice["incident_id"] == ident
                assert r["root_queried"] == any(v["query"]["service_id"] == root for v in paid)
                assert r["top1"] == (choice["ranking"][0]["service_id"] == root)
            total += budget
    assert not index and checked == set(raw) and total == result["queries"] == 4860
    assert len(controls) == 270 and result["trajectories"] == 540
    for check in result["stress"]:
        assert len(check["runs"]) == 20
        assert all(r["network"] <= r["coverage"] <= 45 for r in check["runs"])
