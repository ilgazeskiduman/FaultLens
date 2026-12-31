"""Verify paid acquisition, stopping, scoring and the separate inspection budget."""

import hashlib
import json
from pathlib import Path
from random import Random

import duckdb
import pytest

from faultlens import (
    adaptive,
    coverage,
    graph_data,
    latency_eval,
    multimodal,
    network,
    transfer,
    tt_fusion,
    validation,
)
from faultlens.benchmark import Row
from faultlens.contracts import Feature, digest, encoded
from faultlens.report import sha

from .test_coverage_public import audit_scores, spike
from .test_stopping_public import audit_checks


def pilot(out: Path, cfg: Row) -> dict[str, str]:
    """Rebuild pilot hashes independently from the comparison's training histories."""
    target = transfer.settings()
    truth = {}
    hashes = {split: hashlib.sha256() for split in ("train", "validation")}
    with duckdb.connect(config={"threads": 2}) as db:
        for system, settings in [
            (graph_data.BOUTIQUE, graph_data.settings()),
            (transfer.ticket(target), target),
        ]:
            _, train = graph_data.inventory(db, settings, system)
            held_settings = validation.partition(settings, cfg, system)
            _, held = graph_data.inventory(db, held_settings, system, split="validation")
            key = "ob_history_sha256" if system.name == "RE2-OB" else "target_trace_sha256"
            raw = tt_fusion.pinned(out / "validation" / system.name / "traces.jsonl", cfg[key])
            roles, _ = validation.history(raw, train, held, system)
            order = adaptive.role_order(
                roles, tuple(Random(7).sample(system.nodes, len(system.nodes)))
            )
            cpu = order[:5] + coverage.leaves(order, roles, 2)
            extra_features: tuple[Feature, ...] = ("span-p90", "latency-90", "call-gap")
            for c in train + held:
                truth[str(c.incident)] = str(c.root)
                extra = multimodal.samples(db, c, system) + network.samples(db, c, system)
                b = graph_data.broker_factory(db, c, system, extra=extra, network=True)(
                    len(cpu) + 6
                )
                b.advance(b.spec.horizon_end)
                actions = {(q.service_id, q.feature): q for q in b.available_actions()}
                for n in cpu:
                    assert b.request(actions[n, "re1_cpu"]) is not None
                for n in order[:2]:
                    for f in extra_features:
                        assert b.request(actions[n, f]) is not None
                assert b.total.credits == b.total.queries == len(cpu) + 6
                hashes[c.split].update(
                    encoded(
                        dict(
                            incident=str(c.incident),
                            ledger=[e.wire() for e in b.ledger],
                            records=[v.wire() for v in b.evidence],
                        )
                    )
                    + b"\n"
                )
    for split, h in hashes.items():
        assert h.hexdigest() == cfg[f"pilot_{split}_sha256"]
    return truth


def check_order(prior: Row, now: Row) -> None:
    control = prior["evidence"]
    paid = now["evidence"]
    assert control[:6] == paid[:6]
    cpu = [v for v in paid[:6] if v["query"]["feature"] == "re1_cpu"]
    required = {v["query"]["service_id"] for v in control if v["query"]["feature"] == "re1_cpu"}
    audit_checks(now, required)
    if paid == control:
        return
    assert all(v["availability"] == "observed" for v in cpu)
    for v in cpu:
        s = v["summary"]
        assert max(s["peak"] - s["before"], abs(s["after"] - s["before"])) < 2
    queries = [(v["query"]["service_id"], v["query"]["feature"]) for v in paid]
    hub, relay = queries[0][0], queries[1][0]
    if len(cpu) == 6:
        assert queries[6] == (relay, "latency-90")
        metric = paid[6]
        s = metric["summary"]
        confirm = metric["availability"] != "observed" or s["after"] >= 2 * max(1e-6, s["before"])
        assert queries[7] == ((relay, "span-p90") if confirm else (queries[5][0], "call-gap"))
        if len(paid) > 8 and confirm:
            assert queries[8][1] == "re1_cpu"
        if len(paid) > 9:
            assert required == {n for n, f in queries if f == "re1_cpu"}
    else:
        assert paid[6] == control[6] and spike(paid[6]) and paid[6]["summary"]["after"] > 100
        assert queries[7] == (hub, "call-gap")
        if spike(paid[7]):
            assert queries[8:] == [(hub, "latency-90"), (hub, "span-p90")][: len(paid) - 8]


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_latency_public(tmp_path: Path) -> None:
    result = latency_eval.run_latency(tmp_path)
    assert result == json.loads(Path("docs/examples/latency.json").read_bytes())
    mf = json.loads((tmp_path / "manifest.json").read_bytes())
    assert mf["complete"] and all(sha(tmp_path / k) == v for k, v in mf["files"].items())
    cfg = latency_eval.protocol()
    truth = pilot(tmp_path, cfg)
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    index = {(r["split"], r["scenario"], r["audit_hash"]): r for r in rows}
    assert len(index) == len(rows) == 1260 and len(truth) == 120
    total = 0
    for split in ("train", "validation"):
        for scenario in ["as-recorded"] if split == "train" else cfg["scenarios"]:
            folder = tmp_path / split if split == "train" else tmp_path / split / scenario
            trajectories = {}
            with (
                (folder / "traces.jsonl").open("rb") as stream,
                (folder / "predictions.jsonl").open("rb") as decisions,
            ):
                for line, d in zip(stream, decisions, strict=True):
                    t = json.loads(line)
                    pred = json.loads(d)
                    h = digest(t)
                    row = index.pop((split, scenario, h))
                    ident = t["spec"]["incident_id"]
                    assert ident == row["incident_id"] and t["spec"]["split_id"] == split
                    assert t["schedule"] == pred["schedule"]
                    records = t["evidence"]
                    assert (
                        row["queries"]
                        == row["credits"]
                        == len(records)
                        == len(t["ledger"])
                        <= row["budget"]
                    )
                    assert all(
                        e["cost"]["credits"] == 1 and e["outcome"] == "accepted"
                        for e in t["ledger"]
                    )
                    assert (
                        sum(e["cost"]["returned_bytes"] for e in t["ledger"])
                        == row["returned_bytes"]
                    )
                    assert len({v["action_id"] for v in records}) == len(records)
                    total += len(records)
                    (decision,) = pred["decisions"]
                    assert (
                        decision["audit_hash"] == h
                        and (decision["ranking"][0]["service_id"] == truth[ident]) == row["top1"]
                    )
                    audit_scores(records, pred["decisions"], t["spec"]["allowed_service_ids"])
                    trajectories[ident, row["budget"], row["policy"]] = t
            assert len(trajectories) == (540 if split == "train" else 180)
            for (ident, cap, arm), t in trajectories.items():
                assert t["evidence"] == trajectories[ident, 10, arm]["evidence"][:cap]
                if arm == "latency":
                    check_order(trajectories[ident, cap, "stop"], t)
    assert not index and total == result["queries"]
