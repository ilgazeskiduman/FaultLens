"""Audit held groups, outage masks, purchase prefixes and scores independently."""

import json
from pathlib import Path
from random import Random
from statistics import median

import duckdb
import pytest

from faultlens import graph_data, transfer, validation
from faultlens.benchmark import Row
from faultlens.contracts import RE2_FEATURES, TRACE_FEATURES, digest
from faultlens.report import sha

from .test_coverage_public import audit_scores
from .test_stopping_public import audit_checks


def verify_inputs(out: Path) -> tuple[dict[str, str], dict[str, Row]]:
    cfg = validation.protocol()
    fits = json.loads((out / "fits.json").read_bytes())
    truth = {}
    masks = {}
    ticket = transfer.settings()
    with duckdb.connect() as db:
        for system, training in [
            (graph_data.BOUTIQUE, graph_data.settings()),
            (transfer.ticket(ticket), ticket),
        ]:
            _, train = graph_data.inventory(db, training, system)
            _, held = graph_data.inventory(
                db, validation.partition(training, cfg, system), system, split="validation"
            )
            (fit,) = [f for f in fits if f["system"] == system.name]
            assert set(fit["fit_incidents"]) == {str(c.incident) for c in train}
            assert not {c.group for c in train} & {c.group for c in held}
            assert not {c.incident for c in train} & {c.incident for c in held}
            assert len(held) == 15 and len({c.group for c in held}) == 5
            history = list(
                map(json.loads, (out / system.name / "traces.jsonl").read_bytes().splitlines())
            )
            assert all(t["spec"]["split_id"] == "train" for t in history)
            assert [t["spec"]["incident_id"] for t in history] == fit["fit_incidents"]
            for i, node in enumerate(system.nodes):
                values = [
                    r["summary"]["before"]
                    for t in history
                    for r in t["evidence"]
                    if r["query"]["service_id"] == str(node)
                ]
                assert len(values) == 45 and median(values) == fit["median_cpu"][i]
            rng = Random(2207)
            for case, plan in zip(held, fit["masks"], strict=True):
                ident = str(case.incident)
                assert plan["incident_id"] == ident and case.split == "validation"
                # Derive the validation column independently from sorted service and fault ranks.
                prefix = system.name.lower().replace("-", "") + "_"
                services = sorted({c.name.split("_")[1] for c in train})
                faults = sorted({c.name.split("_")[2] for c in train})
                _, service, fault, _ = case.name.split("_")
                assert (
                    case.name.startswith(prefix)
                    and (faults.index(fault) - services.index(service)) % 6 == 3
                )
                truth[ident] = str(case.root)
                masks[ident] = plan
                missing = plan["missing"]
                assert not missing["as-recorded"]
                assert missing["no-traces"] == sorted(
                    [str(n), f] for n in system.nodes for f in TRACE_FEATURES
                )
                assert missing["channel-loss"] == sorted(
                    [str(n), f] for n in system.nodes for f in RE2_FEATURES if rng.random() < 0.2
                )
    assert len(truth) == 30
    return truth, masks


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_validation_public(tmp_path: Path) -> None:
    result = validation.run_validation(tmp_path)
    assert result == json.loads(Path("docs/examples/validation.json").read_bytes())
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert manifest["complete"] and all(
        sha(tmp_path / k) == v for k, v in manifest["files"].items()
    )
    truth, masks = verify_inputs(tmp_path)
    rows = json.loads((tmp_path / "per_case.json").read_bytes())
    by_hash = {(r["scenario"], r["audit_hash"]): r for r in rows}
    assert len(rows) == len(by_hash) == 720
    total = 0
    for scenario in validation.protocol()["scenarios"]:
        folder = tmp_path / scenario
        traces = {}
        with (
            (folder / "traces.jsonl").open("rb") as stream,
            (folder / "predictions.jsonl").open("rb") as decisions,
        ):
            for line, d in zip(stream, decisions, strict=True):
                t = json.loads(line)
                pred = json.loads(d)
                key = digest(t)
                r = by_hash.pop((scenario, key))
                ident = t["spec"]["incident_id"]
                cap, arm = r["budget"], r["policy"]
                traces[ident, cap, arm] = t
                assert t["spec"]["split_id"] == "validation" and r["incident_id"] == ident
                assert (
                    t["schedule"] == pred["schedule"]
                    and t["schedule"]["policy"] == arm
                    and t["schedule"]["budget"] == cap
                )
                records = t["evidence"]
                assert len(records) == r["credits"] == r["queries"] <= cap
                total += len(records)
                if scenario == "no-traces":
                    assert not t["graph"] and t["spec"]["topology_source"] == "unknown"
                missing = masks[ident]["missing"][scenario]
                if scenario == "hub-cpu-missing":
                    assert (
                        missing == [[records[0]["query"]["service_id"], "re1_cpu"]]
                        and len(records) == cap
                    )
                for rec, entry in zip(records, t["ledger"], strict=True):
                    assert (
                        entry["outcome"] == "accepted"
                        and entry["cost"]["credits"] == entry["cost"]["queries"] == 1
                    )
                    q = rec["query"]
                    if [q["service_id"], q["feature"]] in missing:
                        assert rec["availability"] == "unavailable" and rec[
                            "provenance_hash"
                        ] == digest([])
                        assert rec["summary"]["before_count"] == rec["summary"]["after_count"] == 0
                (choice,) = pred["decisions"]
                assert choice["audit_hash"] == key
                assert (choice["ranking"][0]["service_id"] == truth[ident]) == r["top1"]
                audit_scores(records, pred["decisions"], t["spec"]["allowed_service_ids"])
        assert len(traces) == 180
        for ident in truth:
            for cap in (8, 9, 10):
                fixed = traces[ident, cap, "coverage"]["evidence"]
                stopped = traces[ident, cap, "stop"]
                assert (
                    len(fixed) == cap and fixed[: len(stopped["evidence"])] == stopped["evidence"]
                )
                required = {
                    r["query"]["service_id"] for r in fixed if r["query"]["feature"] == "re1_cpu"
                }
                assert required == set(masks[ident]["required"])
                audit_checks(stopped, required)
    assert not by_hash and total == result["queries"]
