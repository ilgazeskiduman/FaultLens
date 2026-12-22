"""Independently reconstruct every graph-guided purchase from the paid prefix."""

import json
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import fmean

import duckdb
import numpy as np
import pytest

from faultlens import graph_data, transfer
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha
from faultlens.tt_policies import protocol, run_policies


def check_choices(sample: Row, full: Row, order: list[str]) -> None:
    assert sample["graph"] == full["graph"]
    assert sample["spec"]["incident_id"] == full["spec"]["incident_id"]
    assert sample["spec"]["split_id"] == "train"
    schedule = sample["schedule"]
    cap = sample["spec"]["budget_vector"]
    b = schedule["budget"]
    assert cap["queries"] == cap["credits"] == len(sample["evidence"]) == b
    links: dict[str, set[str]] = {node: set() for node in order}
    if schedule["policy"] != "random":
        for edge in sample["graph"]:
            a, c = edge["caller"], edge["callee"]
            links[a].add(c)
            links[c].add(a)
    available = sorted(order, key=lambda n: -len(links[n]))
    paid: dict[str, float] = {}
    originals = {r["query"]["service_id"]: r for r in full["evidence"]}
    for i, (r, entry) in enumerate(zip(sample["evidence"], sample["ledger"], strict=True), 1):
        wanted = available[0]
        if schedule["policy"] == "neighborhood":
            for node in sorted(paid, key=lambda n: -paid[n]):
                candidates = [n for n in available if n in links[node]]
                if candidates and paid[node] > 0:
                    wanted = candidates[0]
                    break
        assert r == originals[wanted]
        assert entry["outcome"] == "accepted" and entry["evidence_id"] == r["evidence_id"]
        assert entry["queries_left"] == entry["credits_left"] == b - i
        available.remove(wanted)
        s = r["summary"]
        if r["availability"] == "observed":
            scale = max(1.4826 * s["mad"], 0.01 * abs(s["before"]), 1e-12)
            paid[wanted] = abs(s["after"] - s["before"]) / scale


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_policies_public(tmp_path: Path) -> None:
    cfg = protocol()
    target = transfer.settings()
    system = transfer.ticket(target)
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    result = run_policies(tmp_path)
    assert result == json.loads(Path("docs/examples/tt-policies.json").read_bytes())
    assert (tmp_path / "policies.svg").read_text(encoding="utf8") == Path(
        "docs/examples/tt-policies.svg"
    ).read_text(encoding="utf8")
    assert result["queries"] == 28170 and result["predictions"] == 8325
    assert sha(tmp_path / "traces.jsonl") == cfg["target_trace_sha256"]
    assert sha(tmp_path / "partial.jsonl") == cfg["random_trace_sha256"]
    prev = json.loads(Path("docs/examples/tt-budgets.json").read_bytes())
    random = [m for m in result["metrics"] if m["policy"] == "random"]
    for m, ref in zip(random, prev["metrics"], strict=True):
        assert all(
            m[key] == ref[key]
            for key in (
                "method",
                "budget",
                "top1",
                "top_k",
                "reciprocal_rank",
                "uniform_top1",
                "root_queried",
                "queries",
                "raw_bytes",
                "returned_bytes",
            )
        )
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    groups = [{str(c.group) for c in cases if c.fold == k} for k in range(5)]
    assert len(fits) == len({(f["budget"], f["seed"], f["fold"]) for f in fits}) == 65
    for fit in fits:
        k = fit["fold"]
        assert fit["policy"] == ("fixed" if fit["budget"] == 41 else "random")
        assert set(fit["held_groups"]) == groups[k]
        assert set(fit["fit_groups"]) == set.union(*groups) - groups[k]
        assert set(fit["graph_stop_groups"]) == groups[(k + 1) % 5]
    streams = {s: Random(s) for s in cfg["random_seeds"]}
    audits: dict[str, tuple[Row, set[str]]] = {}
    nodes = list(map(str, system.nodes))
    with (
        (tmp_path / "traces.jsonl").open("rb") as full,
        (tmp_path / "partial.jsonl").open("rb") as partial,
        (tmp_path / "guided.jsonl").open("rb") as guided,
    ):
        for case, line in zip(cases, full, strict=True):
            trace = json.loads(line)
            assert trace["spec"]["incident_id"] == str(case.incident)
            audits[digest(trace)] = (trace["schedule"], set(nodes))
            orders = {s: r.sample(nodes, 41) for s, r in streams.items()}
            for b in [5, 10, 20, 30]:
                for seed, order in orders.items():
                    for p in cfg["policies"]:
                        sample = json.loads(next(partial if p == "random" else guided))
                        assert sample["schedule"] == {"seed": seed, "policy": p, "budget": b}
                        check_choices(sample, trace, order)
                        audits[digest(sample)] = (
                            sample["schedule"],
                            {r["query"]["service_id"] for r in sample["evidence"]},
                        )
        assert not partial.read() and not guided.read()
    assert len(audits) == 1665
    lookup = {str(c.incident): c for c in cases}
    outcomes: dict[tuple[str, int, str], list[tuple[bool, bool]]] = defaultdict(list)
    with (tmp_path / "predictions.jsonl").open("rb") as stream:
        for line in stream:
            item = json.loads(line)
            audit = item["decisions"][0]["audit_hash"]
            schedule, queried = audits.pop(audit)
            b = schedule["budget"]
            assert item["schedule"] == schedule and len(queried) == b
            for name, d in zip(cfg["methods"], item["decisions"], strict=True):
                case = lookup[d["incident_id"]]
                assert (
                    case.fold == item["fold"]
                    and d["audit_hash"] == audit
                    and d["model_version"] == name
                )
                assert d["cost"]["credits"] == d["cost"]["queries"] == b
                assert {o["service_id"] for o in d["observations"]} <= queried
                root = str(case.root)
                hit = any(s["service_id"] == root for s in d["ranking"][:1])
                outcomes[schedule["policy"], b, name].append((hit, root in queried))
    assert not audits
    for m in result["metrics"]:
        b = m["budget"]
        pairs = outcomes["fixed" if b == 41 else m["policy"], b, m["method"]]
        assert len(pairs) == 45 * m["seeds"]
        assert m["top1"] == pytest.approx(fmean(x for x, _ in pairs))
        assert m["root_queried"] == pytest.approx(fmean(x for _, x in pairs))
    for a in result["areas"]:
        points = sorted(
            (m["budget"], m["top1"])
            for m in result["metrics"]
            if m["method"] == a["method"] and m["policy"] == a["policy"]
        )
        x, y = zip(*points, strict=True)
        assert a["normalized_area"] == pytest.approx(np.trapezoid(y, x) / 36)
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    assert sha(tmp_path / "timing.json") == manifest["timing_sha256"]
