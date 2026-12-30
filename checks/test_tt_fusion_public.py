"""Rebuild the paired rankings and audit group isolation on Train Ticket."""

import json
from pathlib import Path

import duckdb
import numpy as np
import pytest

from faultlens import graph_data, transfer, tt_fusion
from faultlens.benchmark import Row
from faultlens.contracts import digest
from faultlens.report import sha
from faultlens.tt_explore import REFERENCE as HELD

from .test_tt_sparse_public import audit_references, audit_sparse


def direct_scores(t: Row, nodes: list[str]) -> np.ndarray[tuple[int], np.dtype[np.float64]]:
    scores = np.zeros(len(nodes))
    for record in t["evidence"]:
        s = record["summary"]
        delta = max(s["peak"] - s["before"], abs(s["after"] - s["before"]))
        scores[nodes.index(record["query"]["service_id"])] = np.log1p(delta)
    return scores


def audit_history() -> None:
    audit_references()
    folder = tt_fusion.REFERENCE
    audit_sparse(folder, json.loads((folder / "eval.json").read_bytes()))


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_tt_fusion_public(tmp_path: Path) -> None:
    result = tt_fusion.run_fusion(tmp_path)
    sensitivity = audit_fusion(tmp_path, result)
    assert sensitivity == json.loads(Path("docs/examples/tt-direct.json").read_bytes())


def audit_fusion(tmp_path: Path, result: Row) -> list[Row]:
    assert result == json.loads(Path("docs/examples/tt-fusion.json").read_bytes())
    assert (tmp_path / "fusion.svg").read_bytes() == Path(
        "docs/examples/tt-fusion.svg"
    ).read_bytes()
    assert (
        result["fits"] == 80
        and result["predictions"] == 3600
        and result["evaluated_queries"] == 11700
    )
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / f) == h for f, h in manifest["files"].items()
    )
    target = transfer.settings()
    system = transfer.ticket(target)
    nodes = list(map(str, system.nodes))
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    roots = sorted({c.root for c in cases}, key=system.nodes.index)
    truth = {str(c.incident): str(c.root) for c in cases}
    auth = nodes[system.services.index("ts-auth-service")]
    family = {str(c.incident): c.name.split("_")[-2] for c in cases if str(c.root) == auth}
    fits = json.loads((tmp_path / "fits.json").read_bytes())
    assert len(fits) == len({(f["budget"], f["seed"], f["fold"]) for f in fits}) == 80
    for f in fits:
        k = f["fold"]
        assert f["policy"] == ("fixed" if f["budget"] == 41 else "random")
        assert set(f["fit_groups"]) == {str(c.group) for c in cases if c.root != roots[k]}
        assert set(f["held_groups"]) == {str(c.group) for c in cases if c.root == roots[k]}
        assert set(f["graph_stop_groups"]) == {
            str(c.group) for c in cases if c.root == roots[(k + 1) % 5]
        }
        model = json.loads((tmp_path / f["artifact"]).read_bytes())["graphsage"]
        assert [m["seed"] for m in model] == [7, 17, 27]
        assert all(len(m["weights"]["head"]) == 12 and 1 <= m["epochs"] <= 40 for m in model)
    traces = {}
    for folder, policy in ((tt_fusion.REFERENCE, "sparse"), (HELD, "fixed")):
        with (folder / "traces.jsonl").open("rb") as stream:
            for line in stream:
                t = json.loads(line)
                if t["schedule"]["policy"] != policy:
                    continue
                incident = t["spec"]["incident_id"]
                connected = {edge[k] for edge in t["graph"] for k in ("caller", "callee")}
                traces[digest(t)] = (
                    incident,
                    t["schedule"],
                    truth[incident] not in connected,
                    direct_scores(t, nodes),
                )
    assert len(traces) == 720
    rows: list[Row] = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {(r["audit_hash"], r["method"]): r for r in rows}
    assert len(index) == 3600
    sensitivity = []
    with (tmp_path / "predictions.jsonl").open("rb") as stream:
        for line in stream:
            group = json.loads(line)
            decisions = group["decisions"]
            key = decisions[0]["audit_hash"]
            incident, schedule, isolated, direct = traces.pop(key)
            assert group["schedule"] == schedule
            logits = {}
            for decision in decisions:
                method = decision["model_version"]
                row = index.pop((key, method))
                assert decision["audit_hash"] == key and decision["incident_id"] == incident
                assert row["isolated"] == isolated
                assert row["queries"] == row["credits"] == schedule["budget"]
                ranking = decision["ranking"]
                assert row["top1"] == (ranking[0]["service_id"] == truth[incident])
                scores = {p["service_id"]: p["logit"] for p in ranking}
                logits[method] = np.array([scores[node] for node in nodes])
            graph = logits["node-sage"]
            baro = logits["baro-score"]
            expected = (graph - graph.min()) / (np.ptp(graph) or 1) * 0.25 + (baro - baro.min()) / (
                np.ptp(baro) or 1
            ) * 0.75
            np.testing.assert_allclose(logits["fusion"], expected, atol=1e-12)
            local = (graph - graph.min()) / (np.ptp(graph) or 1) * 0.25 + (
                direct - direct.min()
            ) / (np.ptp(direct) or 1) * 0.75
            np.testing.assert_allclose(logits["local-sage"], local, atol=1e-12)
            # Post-hoc check on the local branch alone. Never used to fit or select a model.
            assert (direct == direct.max()).sum() == 1
            sensitivity.append(
                (
                    schedule["budget"],
                    isolated,
                    family.get(incident),
                    nodes[direct.argmax()] == truth[incident],
                    nodes[logits["local-sage"].argmax()] == truth[incident],
                )
            )
    assert not index and not traces
    for m in result["strata"]:
        subset = [r for r in rows if all(m[k] == r[k] for k in ("isolated", "method", "budget"))]
        assert len(subset) == m["replays"] and sum(r["top1"] for r in subset) == m["hits"]
    for effect in result["effects"]:
        paired = {
            m: {
                r["audit_hash"]: r["top1"]
                for r in rows
                if r["method"] == m and r["budget"] == effect["budget"]
            }
            for m in (effect["method"], effect["baseline"])
        }
        a, b = paired.values()
        assert a.keys() == b.keys()
        assert sum(a[k] > b[k] for k in a) == effect["gains"]
        assert sum(a[k] < b[k] for k in a) == effect["losses"]
    report = []
    for budget in sorted({r[0] for r in sensitivity}):
        sample = [r for r in sensitivity if r[0] == budget]
        report.append(
            {
                "budget": budget,
                "replays": len(sample),
                "direct_hits": sum(r[3] for r in sample),
                "direct_isolated_hits": sum(r[3] for r in sample if r[1]),
                "direct_auth_hits": sum(r[3] for r in sample if r[2]),
                "local_sage_gains": sum(r[4] and not r[3] for r in sample),
                "local_sage_losses": sum(r[3] and not r[4] for r in sample),
                "auth_top1_by_fault": {
                    method: {
                        fault: sum(
                            r["top1"]
                            for r in rows
                            if r["budget"] == budget
                            and r["method"] == method
                            and family.get(r["incident_id"]) == fault
                        )
                        for fault in sorted(set(family.values()))
                    }
                    for method in tt_fusion.protocol()["methods"]
                },
            }
        )
    return report


if __name__ == "__main__":
    output = Path("artifacts/tt-fusion")
    print(
        json.dumps(audit_fusion(output, json.loads((output / "eval.json").read_bytes())), indent=2)
    )
