"""Rebuild the pilot and audit fold isolation, paid prefixes and held predictions."""

import json
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import fmean

import duckdb
import numpy as np
import pytest
from xgboost import XGBRegressor

from faultlens import graph_data, transfer
from faultlens.benchmark import Row
from faultlens.contracts import DependencyEdge, SeriesRecord, digest, encoded
from faultlens.graphsage import call_counts
from faultlens.report import sha
from faultlens.tabular import features
from faultlens.tt_utility import protocol, run_utility
from faultlens.utility import descriptors


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_utility_public(tmp_path: Path) -> None:
    cfg = protocol()
    result = run_utility(tmp_path)
    assert result == json.loads(Path("docs/examples/tt-utility.json").read_bytes())
    assert (tmp_path / "utility.svg").read_bytes() == Path(
        "docs/examples/tt-utility.svg"
    ).read_bytes()
    previous = json.loads(Path("docs/examples/tt-policies.json").read_bytes())
    assert previous["metrics"] == [
        m for m in result["metrics"] if m["policy"] != "utility" and m["budget"] != 8
    ]
    audit_replay(tmp_path, cfg, result)


def audit_replay(tmp_path: Path, cfg: Row, result: Row) -> None:
    assert result["queries"] == 41265 and result["predictions"] == 13725
    assert result["decisions"] == 9855 and result["training_queries"] == 1845
    assert (
        sha(tmp_path / "teacher/traces.jsonl")
        == sha(tmp_path / "traces.jsonl")
        == cfg["target_trace_sha256"]
    )
    target = transfer.settings()
    system = transfer.ticket(target)
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    if cfg.get("split_unit") == "root":
        from dataclasses import replace

        # Derive assignments directly from the original manifest, independent of root_folds.
        roots = sorted({c.root for c in cases}, key=system.nodes.index)
        assert len(roots) == 5
        cases = [replace(c, fold=roots.index(c.root)) for c in cases]
    groups = [{str(c.group) for c in cases if c.fold == k} for k in range(5)]
    audit = json.loads((tmp_path / "teacher/audit.json").read_bytes())
    assert len(audit) == 5
    models = {}
    for k, item in enumerate(audit):
        model = XGBRegressor(n_jobs=1)
        model.load_model(tmp_path / f"teacher/{k}.json")
        models[k] = model.get_booster()
        assert item["fold"] == k and item["states"] == 36 * 3 * 9
        assert item["actions"] == 36 * 3 * sum(41 - d for d in cfg["depths"])
        assert 0 < item["negative_targets"] < item["actions"]
        assert [t["target_fold"] for t in item["teachers"]] == [j for j in range(5) if j != k]
        for t in item["teachers"]:
            held = groups[t["target_fold"]]
            assert set(t["target_groups"]) == held
            assert set(t["fit_groups"]) == set.union(*groups) - groups[k] - held
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    assert len(fits) == len({(f["fold"], f["budget"], f["seed"]) for f in fits}) == 80
    for f in fits:
        assert f["policy"] == ("random" if f["budget"] < 41 else "fixed")
        assert set(f["fit_groups"]) == set.union(*groups) - groups[f["fold"]]
        assert set(f["held_groups"]) == groups[f["fold"]]
        assert set(f["graph_stop_groups"]) == groups[(f["fold"] + 1) % 5]
    nodes = system.nodes
    streams = {s: Random(s) for s in cfg["random_seeds"]}
    traces: dict[str, tuple[Row, set[str], str]] = {}
    negatives = 0
    with (
        (tmp_path / "guided.jsonl").open("rb") as guided,
        (tmp_path / "traces.jsonl").open("rb") as full,
        (tmp_path / "partial.jsonl").open("rb") as random,
    ):
        for case, line in zip(cases, full, strict=True):
            reference = json.loads(line)
            originals = {r["query"]["service_id"]: r for r in reference["evidence"]}
            traces[digest(reference)] = (reference["schedule"], set(originals), str(case.incident))
            edges = tuple(
                DependencyEdge.model_validate_json(encoded(e)) for e in reference["graph"]
            )
            graph = call_counts(nodes, edges)
            orders = {s: rng.sample(range(41), 41) for s, rng in streams.items()}
            prefixes: dict[tuple[int, str], list[str]] = {}
            for b in cfg["budgets"][:-1]:
                for seed, order in orders.items():
                    for p in cfg["policies"]:
                        row = json.loads(next(random if p == "random" else guided))
                        assert row["spec"]["incident_id"] == str(case.incident)
                        assert row["schedule"] == dict(policy=p, budget=b, seed=seed)
                        assert row["graph"] == reference["graph"]
                        purchases = []
                        paid: list[SeriesRecord] = []
                        for i, (record, entry) in enumerate(
                            zip(row["evidence"], row["ledger"], strict=True)
                        ):
                            service = record["query"]["service_id"]
                            assert record == originals[service] and entry["outcome"] == "accepted"
                            assert entry["queries_left"] == entry["credits_left"] == b - i - 1
                            if p == "utility":
                                # Score in canonical node order and apply tie order separately.
                                x = features(nodes, tuple(paid))
                                scores = models[case.fold].inplace_predict(descriptors(graph, x))
                                pick = max(
                                    (j for j in order if x[j, 0] == 0),
                                    key=lambda j: float(scores[j]),
                                )
                                assert service == str(nodes[pick])
                                negatives += int(scores[pick] < 0)
                                paid.append(SeriesRecord.model_validate_json(encoded(record)))
                            elif p == "random":
                                assert service == str(nodes[order[i]])
                            purchases.append(service)
                        previous_prefix = prefixes.get((seed, p), [])
                        assert purchases[: len(previous_prefix)] == previous_prefix
                        prefixes[seed, p] = purchases
                        assert len(set(purchases)) == len(purchases) == b
                        traces[digest(row)] = (row["schedule"], set(purchases), str(case.incident))
        assert not random.read() and not guided.read()
    assert len(traces) == 2745 and negatives == result["negative_choices"]
    lookup = {str(c.incident): c for c in cases}
    hits: dict[tuple[str, int, str], list[bool]] = defaultdict(list)
    with (tmp_path / "predictions.jsonl").open("rb") as stream:
        for line in stream:
            item = json.loads(line)
            key = item["decisions"][0]["audit_hash"]
            schedule, queried, incident = traces.pop(key)
            case = lookup[incident]
            assert schedule == item["schedule"] and item["fold"] == case.fold
            for name, d in zip(cfg["methods"], item["decisions"], strict=True):
                assert (
                    d["incident_id"] == incident
                    and d["model_version"] == name
                    and d["audit_hash"] == key
                )
                assert d["cost"]["credits"] == d["cost"]["queries"] == len(queried)
                assert {o["service_id"] for o in d["observations"]} <= queried
                hits[schedule["policy"], len(queried), name].append(
                    any(s["service_id"] == str(case.root) for s in d["ranking"][:1])
                )
    assert not traces
    for m in result["metrics"]:
        b = m["budget"]
        assert m["top1"] == pytest.approx(
            fmean(hits["fixed" if b == 41 else m["policy"], b, m["method"]])
        )
    for effect in result["contrasts"]:
        changes = [
            fmean(hits["utility", b, "graphsage"]) - fmean(hits[effect["control"], b, "graphsage"])
            for b in cfg["budgets"][:-1]
        ] + [0.0]
        value = (
            changes[1]
            if effect["endpoint"] == "top1_at_8"
            else np.trapezoid(changes, cfg["budgets"]) / 36
        )
        assert effect["utility_minus_control"] == pytest.approx(value)
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
