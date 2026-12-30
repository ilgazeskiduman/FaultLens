"""Reconstruct historical load from paid pre-alert samples, then audit every purchase."""

import json
from pathlib import Path
from statistics import median

import duckdb
import pytest

from faultlens import graph_data, transfer, tt_explore, tt_held_root, tt_sparse
from faultlens.benchmark import Row

from .test_tt_explore_public import audit_exploration, audit_schedules
from .test_tt_held_root_public import audit_held_root


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_sparse_public(tmp_path: Path) -> None:
    result = tt_sparse.run_sparse(tmp_path)
    audit_sparse(tmp_path, result)


def audit_sparse(tmp_path: Path, result: Row) -> None:
    assert result == json.loads(Path("docs/examples/tt-sparse.json").read_bytes())
    assert (tmp_path / "sparse.svg").read_bytes() == Path(
        "docs/examples/tt-sparse.svg"
    ).read_bytes()
    assert result["predictions"] == 10125 and result["shared_full_predictions"] == 225
    assert result["profile_source_queries"] == 1845
    assert result["costs"] == {
        "queries": {"hybrid": 9855, "lottery": 9855, "sparse": 9855},
        "forced": {"hybrid": 2295, "lottery": 2295, "sparse": 2295},
        "degree": {"hybrid": 1350, "lottery": 945, "sparse": 945},
    }
    target = transfer.settings()
    system = transfer.ticket(target)
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    roots = sorted({c.root for c in cases}, key=system.nodes.index)
    source = tt_explore.REFERENCE
    replay = [json.loads(line) for line in (source / "traces.jsonl").read_bytes().splitlines()]
    profiles = json.loads((tmp_path / "profiles.json").read_bytes())
    assert len(profiles) == 5
    histories = {}
    for k, root in enumerate(roots):
        training = [str(c.incident) for c in cases if c.root != root]
        assert len(training) == 36 and training == profiles[k]["fit_incidents"]
        by_node: dict[str, list[float]] = {str(n): [] for n in system.nodes}
        for trace in replay:
            if trace["spec"]["incident_id"] in training:
                for record in trace["evidence"]:
                    before = [v for t, v in record["points"] if t < 32]
                    by_node[record["query"]["service_id"]].append(median(before))
        assert all(len(values) == 36 for values in by_node.values())
        histories[k] = [median(v) for v in by_node.values()]
        assert histories[k] == pytest.approx(profiles[k]["median_cpu"])
    cfg = tt_sparse.protocol()
    audit_schedules(tmp_path, result, cfg, tt_sparse.REFERENCE, histories)
    rows: list[Row] = json.loads((tmp_path / "per_case.json").read_bytes())
    assert len(result["services"]) == 300
    for item in result["services"]:
        root = system.nodes[system.services.index(item["service"])]
        values = {
            p: [
                r[item["endpoint"]]
                for r in rows
                if r["method"] == item["method"]
                and r["policy"] == p
                and r["budget"] == item["budget"]
                and r["fold"] == roots.index(root)
            ]
            for p in ("hybrid", item["policy"])
        }
        assert item["replays"] == len(values["hybrid"]) == len(values[item["policy"]]) == 27
        assert item["control_hits"] == sum(values["hybrid"])
        assert item["hits"] == sum(values[item["policy"]])
    primary = result["primary_result"]
    assert primary in result["services"] and primary["service"] == "ts-auth-service"
    assert (
        primary["budget"] == 8
        and primary["policy"] == "sparse"
        and primary["endpoint"] == "root_queried"
    )


def audit_references() -> None:
    """Audit the references created on a clean CI runner without retraining twice."""
    held = tt_explore.REFERENCE
    explore = tt_sparse.REFERENCE
    audit_held_root(held, tt_held_root.protocol(), json.loads((held / "eval.json").read_bytes()))
    audit_exploration(explore, json.loads((explore / "eval.json").read_bytes()))
