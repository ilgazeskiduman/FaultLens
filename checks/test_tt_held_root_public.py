"""Verify held-service evaluation from the public training inventory and ledgers."""

import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean

import duckdb
import numpy as np
import pytest

from faultlens import graph_data, transfer
from faultlens.benchmark import Row, paired_interval
from faultlens.tt_held_root import REFERENCE, protocol, run_held_root

from .test_tt_utility_public import audit_replay


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_held_root_public(tmp_path: Path) -> None:
    cfg = protocol()
    result = run_held_root(tmp_path)
    audit_held_root(tmp_path, cfg, result)


def audit_held_root(tmp_path: Path, cfg: Row, result: Row) -> None:
    assert result == json.loads(Path("docs/examples/tt-held-root.json").read_bytes())
    for name, example in (("held-root", "tt-held-root"), ("curves", "tt-held-root-curves")):
        assert (tmp_path / f"{name}.svg").read_bytes() == Path(
            f"docs/examples/{example}.svg"
        ).read_bytes()
    audit_replay(tmp_path, cfg, result)

    # Recover names and folds independently using the original training inventory.
    target = transfer.settings()
    system = transfer.ticket(target)
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    lookup = {str(c.incident): system.services[system.nodes.index(c.root)] for c in cases}
    names = sorted(set(lookup.values()), key=system.services.index)
    assert len(names) == 5
    for name in names:
        held = [c for c in cases if lookup[str(c.incident)] == name]
        assert len(held) == 9 and len({c.group for c in held}) == 3
        assert len({c.fold for c in held}) == 3

    assert len(result["services"]) == 100 and len(result["changes"]) == 80
    for path, prefix in ((REFERENCE, "previous_"), (tmp_path, "")):
        grouped: dict[tuple[str, str, str, int], list[Row]] = defaultdict(list)
        for row in json.loads((path / "per_case.json").read_bytes()):
            service = lookup[row["incident_id"]]
            if not prefix:
                assert names[row["fold"]] == service
            grouped[service, row["policy"], row["method"], row["budget"]].append(row)
        for item in result["services"]:
            method = item["method"]
            service = item["service"]
            assert service == names[item["fold"]]
            points = []
            for b in cfg["budgets"]:
                policy = "fixed" if b == 41 else item["policy"]
                block = grouped[service, policy, method, b]
                assert len(block) == (9 if b == 41 else 27)
                points.append(fmean(r["top1"] for r in block))
                if b == 8:
                    assert item[prefix + "coverage_at_8"] == fmean(r["root_queried"] for r in block)
                    assert item[prefix + "top1_at_8"] == points[-1]
            assert item[prefix + "full_top1"] == points[-1]
            assert item[prefix + "normalized_area"] == pytest.approx(
                np.trapezoid(points, cfg["budgets"]) / 36
            )
    for row in result["changes"]:
        values = [
            s
            for s in result["services"]
            if s["policy"] == row["policy"] and s["method"] == row["method"]
        ]
        assert [s["service"] for s in values] == names
        endpoint = row["endpoint"]
        gains = [s[endpoint] - s["previous_" + endpoint] for s in values]
        ci = paired_interval(gains, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "delta")
        assert row["held_root"] - row["previous"] == pytest.approx(fmean(gains))
        assert all(row[key] == value for key, value in ci.items())
