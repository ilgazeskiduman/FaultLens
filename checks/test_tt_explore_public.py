"""Audit the frozen control and reconstruct all three schedules from paid prefixes."""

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
from faultlens.tt_explore import REFERENCE, protocol, run_explore
from faultlens.utility import descriptors


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_explore_public(tmp_path: Path) -> None:
    result = run_explore(tmp_path)
    audit_exploration(tmp_path, result)


def audit_exploration(out: Path, result: Row) -> None:
    assert result == json.loads(Path("docs/examples/tt-explore.json").read_bytes())
    assert (out / "exploration.svg").read_bytes() == Path(
        "docs/examples/tt-explore.svg"
    ).read_bytes()
    assert result["predictions"] == 10125 and result["shared_full_predictions"] == 225
    assert result["costs"] == {
        "queries": {"utility": 9855, "explore": 9855, "hybrid": 9855},
        "forced": {"utility": 0, "explore": 2295, "hybrid": 2295},
        "degree": {"utility": 0, "explore": 0, "hybrid": 1350},
    }
    audit_schedules(out, result, protocol(), REFERENCE)


def audit_schedules(
    out: Path,
    result: Row,
    cfg: Row,
    previous: Path,
    histories: dict[int, list[float]] | None = None,
) -> None:
    control = cfg["arms"][0]
    target = transfer.settings()
    system = transfer.ticket(target)
    nodes = system.nodes
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    roots = sorted({c.root for c in cases}, key=nodes.index)
    models = {}
    for k in range(5):
        model = XGBRegressor(n_jobs=1)
        model.load_model(REFERENCE / f"teacher/{k}.json")
        models[k] = model.get_booster()
    fits = json.loads((out / "fits.json").read_bytes())
    assert len(fits) == len({(f["fold"], f["seed"], f["budget"]) for f in fits}) == 75
    for f in fits:
        k = f["fold"]
        assert f["sha256"] == sha(REFERENCE / f["artifact"])
        assert f["selector_sha256"] == sha(REFERENCE / f"teacher/{k}.json")
        assert set(f["held_groups"]) == {str(c.group) for c in cases if c.root == roots[k]}
        assert set(f["fit_groups"]) == {str(c.group) for c in cases if c.root != roots[k]}

    orders = {s: Random(s) for s in cfg["random_seeds"]}
    extra = {s: Random(s + 1000) for s in orders}
    outcomes: dict[str, tuple[Row, graph_data.Case, set[str]]] = {}
    with (
        (out / "traces.jsonl").open("rb") as records,
        (REFERENCE / "traces.jsonl").open("rb") as full,
    ):
        for case, line in zip(cases, full, strict=True):
            reference = json.loads(line)
            originals = {r["query"]["service_id"]: r for r in reference["evidence"]}
            counts = call_counts(
                nodes,
                tuple(DependencyEdge.model_validate_json(encoded(e)) for e in reference["graph"]),
            )
            degree = np.count_nonzero(counts + counts.T, axis=1)
            ties = {s: r.sample(range(41), 41) for s, r in orders.items()}
            draws = {s: r.sample(range(41), 41) for s, r in extra.items()}
            prefixes: dict[tuple[int, str], list[int]] = {}
            for budget in (5, 8, 10, 20, 30):
                for seed, order in ties.items():
                    for arm in cfg["arms"]:
                        trace = json.loads(next(records))
                        assert trace["spec"]["incident_id"] == str(case.incident)
                        assert trace["schedule"] == dict(policy=arm, budget=budget, seed=seed)
                        assert trace["graph"] == reference["graph"]
                        paid: list[SeriesRecord] = []
                        picks: list[int] = []
                        for i, (r, entry) in enumerate(
                            zip(trace["evidence"], trace["ledger"], strict=True), 1
                        ):
                            if arm in ("lottery", "sparse") and i % 8 == 4:
                                options = [j for j in draws[seed] if j not in picks]
                                low = [j for j in options if degree[j] <= 1]
                                if low and arm == "sparse":
                                    assert histories is not None
                                    load = histories[roots.index(case.root)]
                                    pick = max(low, key=load.__getitem__)
                                else:
                                    pick = (low or options)[0]
                            elif (arm == "hybrid" and i % 8 == 4) or (
                                arm in ("lottery", "sparse") and i % 8 == 0
                            ):
                                pick = max(
                                    (j for j in order if j not in picks),
                                    key=lambda j: int(degree[j]),
                                )
                            elif arm != "utility" and i % 4 == 0:
                                pick = next(j for j in draws[seed] if j not in picks)
                            else:
                                x = descriptors(counts, features(nodes, tuple(paid)))
                                scores = models[roots.index(case.root)].inplace_predict(x)
                                pick = max(
                                    (j for j in order if j not in picks),
                                    key=lambda j: float(scores[j]),
                                )
                            assert r == originals[str(nodes[pick])]
                            assert (
                                entry["outcome"] == "accepted"
                                and entry["evidence_id"] == r["evidence_id"]
                            )
                            assert entry["queries_left"] == entry["credits_left"] == budget - i
                            picks.append(pick)
                            paid.append(SeriesRecord.model_validate_json(encoded(r)))
                        assert len(set(picks)) == len(picks) == budget
                        prior = prefixes.get((seed, arm), [])
                        assert picks[: len(prior)] == prior
                        prefixes[seed, arm] = picks
                        outcomes[digest(trace)] = (
                            trace["schedule"],
                            case,
                            {str(nodes[i]) for i in picks},
                        )
        assert not records.read()
    assert len(outcomes) == 2025
    hits: dict[tuple[str, int, str, str], dict[tuple[str, int], int]] = defaultdict(dict)
    with (out / "predictions.jsonl").open("rb") as predictions:
        for line in predictions:
            item = json.loads(line)
            audit = item["decisions"][0]["audit_hash"]
            s, c, queried = outcomes.pop(audit)
            assert item["schedule"] == s and item["fold"] == roots.index(c.root)
            for method, d in zip(cfg["methods"], item["decisions"], strict=True):
                assert d["model_version"] == method and d["incident_id"] == str(c.incident)
                assert (
                    d["audit_hash"] == audit
                    and d["cost"]["queries"] == d["cost"]["credits"] == s["budget"]
                )
                assert {v["service_id"] for v in d["observations"]} <= queried
                key = (str(c.incident), s["seed"])
                hits[s["policy"], s["budget"], method, "top1"][key] = int(
                    d["ranking"][0]["service_id"] == str(c.root)
                )
                hits[s["policy"], s["budget"], method, "root_queried"][key] = int(
                    str(c.root) in queried
                )
    assert not outcomes
    for effect in result["effects"]:
        field = effect["endpoint"]
        old = hits[control, effect["budget"], effect["method"], field]
        new = hits[effect["policy"], effect["budget"], effect["method"], field]
        assert old.keys() == new.keys() and len(old) == 135
        diffs = [new[k] - old[k] for k in old]
        assert effect[f"delta_vs_{control}"] == pytest.approx(fmean(diffs))
        assert effect["gains"] == diffs.count(1) and effect["losses"] == diffs.count(-1)
    prior = json.loads((previous / "per_case.json").read_bytes())
    fresh = json.loads((out / "per_case.json").read_bytes())
    assert [r for r in fresh if r["policy"] == control] == [
        r for r in prior if r["policy"] == control
    ]
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert manifest["complete"] and all(sha(out / k) == v for k, v in manifest["files"].items())
