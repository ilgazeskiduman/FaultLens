"""Audit the paired public replay, including an independent span join for the target cases."""

import json
from collections import Counter, defaultdict
from math import log
from pathlib import Path
from statistics import median

import duckdb
import numpy as np
import pytest

from faultlens import graph_data, network_eval, transfer
from faultlens.contracts import digest
from faultlens.report import sha

from .test_tt_multimodal_public import rebuild


def raw_gap(
    db: duckdb.DuckDBPyConnection, c: graph_data.Case, name: str
) -> tuple[float, float, float]:
    path = graph_data.ROOT / c.name / "traces.parquet"
    a = c.onset * 1000000
    rows = db.execute(
        """SELECT traceID,spanID,parentSpanID,serviceName,startTime,startTimeMillis,duration
    FROM read_parquet(?) WHERE startTime>=? AND startTime+duration<?""",
        [str(path), a - 32000000, a + 32000000],
    ).fetchall()
    valid = [r for r in rows if r[0] and r[1] and r[4] // 1000 == r[5] and r[6] > 0]
    counts = Counter(r[:2] for r in valid)
    spans = {r[:2]: r for r in valid if counts[r[:2]] == 1}
    children = defaultdict(list)
    for child in spans.values():
        parent = spans.get((child[0], child[2]))
        if (
            parent
            and parent[3] != child[3]
            and parent[4] <= child[4]
            and child[4] + child[6] <= parent[4] + parent[6]
        ):
            children[parent[:2]].append(child)
    gaps: dict[int, float] = {}
    for key, links in children.items():
        p = spans[key]
        finish = p[4] + p[6]
        if len(links) == 1 and links[0][3] == name and not p[4] < a <= finish:
            tick = finish // 1000000
            gaps[tick] = max(gaps.get(tick, 0), (p[6] - links[0][6]) / 1000)
    before = [v for t, v in gaps.items() if t < c.onset]
    after = [v for t, v in gaps.items() if t >= c.onset]
    return median(before), median(after), max(after)


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_network_public(tmp_path: Path) -> None:
    result = network_eval.run_network(tmp_path)
    assert result == json.loads(Path("docs/examples/network.json").read_bytes())
    assert (tmp_path / "network.svg").read_bytes() == Path("docs/examples/network.svg").read_bytes()
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    ticket = transfer.settings()
    truth = {}
    raw = {}
    with duckdb.connect(config={"threads": 2}) as db:
        for system, cfg in [
            (transfer.ticket(ticket), ticket),
            (graph_data.BOUTIQUE, graph_data.settings()),
        ]:
            _, cases = graph_data.inventory(db, cfg, system)
            roots = sorted({c.root for c in cases}, key=system.nodes.index)
            selected = [f for f in fits if f["system"] == system.name]
            assert [f["fold"] for f in selected] == list(range(5))
            for f, held in zip(selected, roots, strict=True):
                assert len(f["fit_incidents"]) == 36 and set(f["fit_incidents"]) == {
                    str(c.incident) for c in cases if c.root != held
                }
            for c in cases:
                ident = str(c.incident)
                truth[ident] = (str(c.root), roots.index(c.root))
                name = system.services[system.nodes.index(c.root)]
                if name in ("ts-route-service", "ts-train-service") and "_loss_" in c.name:
                    raw[ident] = raw_gap(db, c, name)

    assert len(raw) == 6 and len(truth) == 90
    checked = set()
    controls = {}
    prefixes: dict[tuple[str, str], list[str]] = {}
    total = predictions = 0
    with (
        (tmp_path / "traces.jsonl").open("rb") as traces,
        (tmp_path / "predictions.jsonl").open("rb") as decisions,
    ):
        for line, decision in zip(traces, decisions, strict=True):
            t = json.loads(line)
            d = json.loads(decision)
            ident = t["spec"]["incident_id"]
            root, fold = truth[ident]
            assert d["schedule"] == t["schedule"] and d["fold"] == fold
            nodes = t["spec"]["allowed_service_ids"]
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
            ordinary = [r for r in paid if r["query"]["feature"] != "call-gap"]
            bonus = np.zeros(len(nodes))
            if policy == "relay":
                assert ordinary == paid
                controls[ident, budget] = ids
            else:
                assert [v["evidence_id"] for v in ordinary] == controls[ident, budget][
                    : len(ordinary)
                ]
                cpu = [
                    v["query"]["service_id"] for v in paid[:6] if v["query"]["feature"] == "re1_cpu"
                ]
                assert len(cpu) == 5
                x = rebuild(paid[:6], nodes)
                early = x[:, 0].max() < log(3) and x[:, 2].max() < log(2)
                first = 6 if early else 8
                gaps = [(i, r) for i, r in enumerate(paid) if r["query"]["feature"] == "call-gap"]
                assert [i for i, _ in gaps] == list(range(first, min(first + 2, budget)))
                for j, (_, r) in enumerate(gaps):
                    node = r["query"]["service_id"]
                    assert (
                        node == cpu[3 + j]
                        and r["query"]["modality"] == "traces"
                        and r["unit"] == "ms"
                    )
                    s = r["summary"]
                    if ident in raw and node == root:
                        assert raw[ident] == (s["before"], s["after"], s["peak"])
                        checked.add(ident)
                    if (
                        min(s["before_count"], s["after_count"]) >= 4
                        and s["peak"] > 100
                        and s["after"] >= 1.5 * max(1, s["before"])
                    ):
                        bonus[nodes.index(node)] = log(s["peak"] / 100)
            base = rebuild(ordinary, nodes)[:, :3].sum(axis=1)
            for choice in d["decisions"]:
                assert choice["audit_hash"] == digest(t) and choice["incident_id"] == ident
                scores = {v["service_id"]: v["logit"] for v in choice["ranking"]}
                expected = base + bonus if choice["model_version"] == "with-gap" else base
                np.testing.assert_allclose([scores[n] for n in nodes], expected, atol=1e-12)
                predictions += 1
            total += budget
    assert checked == set(raw)
    assert total == result["queries"] == 4860 and predictions == result["predictions"] == 810
    assert len(controls) == 270 and result["trajectories"] == 540
    assert result["primary_result"]["gains"] == 4 and result["primary_result"]["losses"] == 0
