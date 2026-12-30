"""Reconstruct each historical role and adaptive purchase on the public split."""

import json
from collections import Counter
from math import log, log1p
from pathlib import Path
from statistics import median

import duckdb
import numpy as np
import pytest

from faultlens import graph_data, transfer, tt_adaptive, tt_explore
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha

from . import test_tt_multimodal_public as prior


def audit_history() -> None:
    prior.audit_history()
    root = tt_adaptive.REFERENCE
    prior.audit(root, json.loads((root / "eval.json").read_bytes()))


def reconstruct(fit: Row, nodes: list[str], history: dict[str, Row], ties: list[str]) -> list[str]:
    snapshots = [history[i] for i in fit["fit_incidents"]]
    loads = {}
    stats: dict[str, Row] = {}
    for i, n in enumerate(nodes):
        loads[n] = median(
            next(r["summary"]["before"] for r in s["evidence"] if r["query"]["service_id"] == n)
            for s in snapshots
        )
        incoming = [{e["caller"] for e in s["graph"] if e["callee"] == n} for s in snapshots]
        outgoing = [{e["callee"] for e in s["graph"] if e["caller"] == n} for s in snapshots]
        stats[n] = dict(
            degree=median(len(a | b) for a, b in zip(incoming, outgoing, strict=True)),
            outgoing=median(map(len, outgoing)),
            surplus=median(len(a) - len(b) for a, b in zip(incoming, outgoing, strict=True)),
            regular=sorted(k for k, v in Counter(m for g in outgoing for m in g).items() if v > 18),
        )
        assert fit["roles"][i] == stats[n] and loads[n] == fit["median_cpu"][i]
    pool = sorted(ties, key=lambda n: -loads[n])
    hub = max(pool, key=lambda n: stats[n]["degree"])
    pool.remove(hub)
    relay = max((n for n in pool if stats[n]["outgoing"]), key=lambda n: stats[n]["surplus"])
    pool.remove(relay)
    sparse = next(n for n in pool if stats[n]["degree"] <= 1)
    pool.remove(sparse)
    leaves = [n for n in pool if n in stats[hub]["regular"] and not stats[n]["outgoing"]]
    return [hub, relay, sparse, *leaves, *(n for n in pool if n not in leaves)]


def expected(
    order: list[str], records: list[Row], dynamic: bool, reserve: bool = False
) -> list[tuple[str, str]]:
    plan = []
    cpu: dict[str, float] = {}
    spans: set[str] = set()
    confirm = None
    for step, r in enumerate(records, 1):
        if not dynamic:
            if step <= 5 or (step > 10 and step % 2):
                n, channel = order[len(cpu)], "re1_cpu"
            else:
                n, channel = order[len(spans)], "span-p90"
        elif step <= 3 or (step > 10 and step % 2):
            n, channel = order[len(cpu)], "re1_cpu"
        elif step <= 6:
            a, b = sorted(cpu.values(), reverse=True)[:2]
            if not spans and (a - b < log(2) or step == 6):
                n, channel = order[2], "span-p90"
            else:
                n, channel = order[len(cpu)], "re1_cpu"
        elif reserve and step == 7:
            n, channel = order[1], "span-p90"
            confirm = None
        elif confirm is not None:
            n, channel = confirm, "latency-90"
            confirm = None
        else:
            n, channel = max((n for n in cpu if n not in spans), key=cpu.__getitem__), "span-p90"
        plan.append((n, channel))
        s = r["summary"]
        if channel == "re1_cpu":
            cpu[n] = log1p(max(s["peak"] - s["before"], abs(s["after"] - s["before"])))
        elif channel == "span-p90":
            spans.add(n)
            if min(s["before_count"], s["after_count"]) < 4 or s["after"] >= 2 * max(
                1, s["before"]
            ):
                confirm = n
    return plan


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_adaptive_public(tmp_path: Path) -> None:
    result = tt_adaptive.run_adaptive(tmp_path)
    audit(tmp_path, result)


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_relay_public(tmp_path: Path) -> None:
    result = tt_adaptive.run_adaptive(tmp_path, relay_check=True)
    audit(tmp_path, result, relay=True)
    original = json.loads(Path("docs/examples/tt-adaptive.json").read_bytes())
    for key in ("metrics", "effects", "services"):
        assert [r for r in result[key] if r["policy"] != "relay"] == [
            r for r in original[key] if r["budget"] == 8
        ]


def audit(out: Path, result: Row, *, relay: bool = False) -> None:
    example = Path("docs/examples") / ("tt-relay" if relay else "tt-adaptive")
    assert result == json.loads(example.with_suffix(".json").read_bytes())
    assert (out / "adaptive.svg").read_bytes() == example.with_suffix(".svg").read_bytes()
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert manifest["complete"] and all(sha(out / k) == v for k, v in manifest["files"].items())
    target = transfer.settings()
    system = transfer.ticket(target)
    nodes = list(map(str, system.nodes))
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    truth = {str(c.incident): str(c.root) for c in cases}
    roots = sorted(set(truth.values()), key=nodes.index)
    history = {
        s["spec"]["incident_id"]: s
        for s in map(json.loads, (tt_explore.REFERENCE / "traces.jsonl").read_bytes().splitlines())
    }
    fits = json.loads((out / "fits.json").read_bytes())
    assert len(fits) == 5
    orders = {}
    for k, f in enumerate(fits):
        assert f["fold"] == k and set(f["fit_incidents"]) == {
            i for i in truth if truth[i] != roots[k]
        }
        assert len(f["fit_incidents"]) == 36
        orders[k] = reconstruct(f, nodes, history, nodes)
        assert len(set(orders[k])) == 41
        assert len(set(f["median_cpu"])) == 41
    traces = {}
    prefixes: dict[tuple[str, int, str], list[str]] = {}
    total = 0
    with (out / "traces.jsonl").open("rb") as stream:
        for line in stream:
            t = json.loads(line)
            s = t["schedule"]
            ident = t["spec"]["incident_id"]
            fold = roots.index(truth[ident])
            key = ident, s["seed"], s["policy"]
            records = t["evidence"]
            assert s["budget"] == len(records) == t["spec"]["budget_vector"]["credits"]
            actions = [(r["query"]["service_id"], r["query"]["feature"]) for r in records]
            assert actions == expected(
                orders[fold], records, s["policy"] != "roles", s["policy"] == "relay"
            )
            assert len(set(actions)) == len(actions)
            ids = [r["evidence_id"] for r in records]
            prev = prefixes.get(key, [])
            assert ids[: len(prev)] == prev
            prefixes[key] = ids
            for i, (entry, r) in enumerate(zip(t["ledger"], records, strict=True), 1):
                assert entry["outcome"] == "accepted" and entry["evidence_id"] == r["evidence_id"]
                assert entry["cost"]["queries"] == entry["cost"]["credits"] == 1
                assert entry["credits_left"] == entry["queries_left"] == len(records) - i
            x = prior.rebuild(records, nodes)
            traces[digest(t)] = (
                ident,
                s,
                x[:, :3].sum(axis=1),
                truth[ident] in {a for a, _ in actions},
            )
            total += len(records)
    size = 405 if relay else 1890
    assert len(traces) == result["predictions"] == size and total == result["queries"] == (
        3240 if relay else 37260
    )
    rows: list[Row] = json.loads((out / "per_case.json").read_bytes())
    index = {r["audit_hash"]: r for r in rows}
    assert len(index) == len(rows) == size
    with (out / "predictions.jsonl").open("rb") as stream:
        for line in stream:
            d = json.loads(line)["decisions"][0]
            ident, s, logits, coverage = traces.pop(d["audit_hash"])
            r = index.pop(d["audit_hash"])
            assert d["incident_id"] == r["incident_id"] == ident and r["root_queried"] == coverage
            assert r["top1"] == (d["ranking"][0]["service_id"] == truth[ident])
            assert all(s[k] == r[k] for k in ("seed", "budget", "policy"))
            scores = {p["service_id"]: p["logit"] for p in d["ranking"]}
            np.testing.assert_allclose([scores[n] for n in nodes], logits, atol=1e-12)
    assert not traces and not index
    previous = json.loads((tt_adaptive.REFERENCE / "per_case.json").read_bytes())
    for effect in result["effects"]:
        sample, base = (
            {
                (r["incident_id"], r["seed"]): r
                for r in rows + previous
                if r["budget"] == effect["budget"]
                and r["policy"] == policy
                and r["method"] == "multimodal"
            }
            for policy in (effect["policy"], effect["baseline"])
        )
        assert sample.keys() == base.keys() and len(sample) == 135
        assert effect["gains"] == sum(sample[k]["top1"] > base[k]["top1"] for k in sample)
        assert effect["losses"] == sum(sample[k]["top1"] < base[k]["top1"] for k in sample)
        focused = [
            k for k in sample if sample[k]["service"] in ("ts-travel-service", "ts-order-service")
        ]
        assert len(focused) == 54 and effect["target"]["hits"] == sum(
            sample[k]["top1"] for k in focused
        )
