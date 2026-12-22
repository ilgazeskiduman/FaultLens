"""Re-run all 13 schedules and audit the nested purchases, folds and outcomes."""

import json
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import fmean

import duckdb
import pytest

from faultlens import graph_data, transfer
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha
from faultlens.tt_budgets import protocol, run_budgets


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_budgets_public(tmp_path: Path) -> None:
    cfg = protocol()
    target = transfer.settings()
    system = transfer.ticket(target)
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    result = run_budgets(tmp_path)
    assert result == json.loads(Path("docs/examples/tt-budgets.json").read_bytes())
    assert (tmp_path / "accuracy-cost.svg").read_text(encoding="utf8") == Path(
        "docs/examples/tt-budgets.svg"
    ).read_text(encoding="utf8")
    reference = json.loads(Path("docs/examples/tt-baselines.json").read_bytes())
    for previous, point in zip(reference["metrics"], result["metrics"][-5:], strict=True):
        assert all(point[k] == v for k, v in previous.items())
    assert sha(tmp_path / "traces.jsonl") == cfg["target_trace_sha256"]
    assert result["predictions"] == 2925 and result["queries"] == 10620
    groups = [{str(c.group) for c in cases if c.fold == k} for k in range(5)]
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    expected = {
        (b, s, k)
        for b in cfg["budgets"]
        for s in (cfg["random_seeds"] if b < 41 else [None])
        for k in range(5)
    }
    assert len(fits) == len(expected) == 65
    for fit in fits:
        k = fit["fold"]
        expected.remove((fit["budget"], fit["seed"], k))
        assert set(fit["held_groups"]) == groups[k]
        assert set(fit["graph_stop_groups"]) == groups[(k + 1) % 5]
        assert set(fit["fit_groups"]) == set.union(*groups) - groups[k]
        assert (tmp_path / fit["artifact"]).is_file()
    assert not expected

    streams = {s: Random(s) for s in cfg["random_seeds"]}
    audits: dict[str, Row] = {}
    with (
        (tmp_path / "traces.jsonl").open("rb") as full,
        (tmp_path / "partial.jsonl").open("rb") as partial,
    ):
        for case, line in zip(cases, full, strict=True):
            trace = json.loads(line)
            assert trace["spec"]["incident_id"] == str(case.incident)
            assert trace["spec"]["split_id"] == "train"
            assert [r["query"]["service_id"] for r in trace["evidence"]] == list(
                map(str, system.nodes)
            )
            audits[digest(trace)] = trace
            permutations = {
                seed: rng.sample(trace["evidence"], 41) for seed, rng in streams.items()
            }
            for b in [5, 10, 20, 30]:
                for seed, order in permutations.items():
                    sample = json.loads(next(partial))
                    assert sample["schedule"] == {"budget": b, "seed": seed, "policy": "random"}
                    assert sample["graph"] == trace["graph"]
                    assert sample["spec"]["incident_id"] == str(case.incident)
                    cap = sample["spec"]["budget_vector"]
                    assert cap["queries"] == cap["credits"] == b
                    assert sample["evidence"] == order[:b]
                    for i, (r, entry) in enumerate(
                        zip(sample["evidence"], sample["ledger"], strict=True), 1
                    ):
                        assert (
                            entry["outcome"] == "accepted"
                            and entry["evidence_id"] == r["evidence_id"]
                        )
                        assert entry["queries_left"] == entry["credits_left"] == b - i
                    audits[digest(sample)] = sample
        assert not partial.read()
    assert len(audits) == 585
    lookup = {str(c.incident): c for c in cases}
    outcomes: dict[tuple[int, str], list[tuple[int, int, float, bool]]] = defaultdict(list)
    with (tmp_path / "predictions.jsonl").open("rb") as predictions:
        for line in predictions:
            item = json.loads(line)
            audit = item["decisions"][0]["audit_hash"]
            sample = audits.pop(audit)
            assert sample["schedule"] == item["schedule"]
            b = item["schedule"]["budget"]
            case = lookup[sample["spec"]["incident_id"]]
            assert item["fold"] == case.fold
            root = str(case.root)
            queried = {r["query"]["service_id"] for r in sample["evidence"]}
            for name, decision in zip(cfg["methods"], item["decisions"], strict=True):
                assert decision["audit_hash"] == audit and decision["model_version"] == name
                assert decision["cost"]["queries"] == decision["cost"]["credits"] == b
                assert {o["service_id"] for o in decision["observations"]} <= queried
                ranking = [r["service_id"] for r in decision["ranking"]]
                assert not ranking or set(ranking) == set(map(str, system.nodes))
                outcomes[b, name].append(
                    (
                        int(root in ranking[:1]),
                        int(root in ranking[:3]),
                        1 / (1 + ranking.index(root)) if ranking else 0.0,
                        root in queried,
                    )
                )
    assert not audits
    for m in result["metrics"]:
        values = outcomes[m["budget"], m["method"]]
        assert len(values) == 45 * m["seeds"]
        for k, column in zip(
            ("top1", "top_k", "reciprocal_rank", "root_queried"),
            zip(*values, strict=True),
            strict=True,
        ):
            assert m[k] == pytest.approx(fmean(column))
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    assert sha(tmp_path / "timing.json") == manifest["timing_sha256"]
