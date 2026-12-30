"""Paired diagnosis experiments on pinned Train Ticket broker outputs."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from time import perf_counter
from uuid import UUID

import duckdb
import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from . import (
    fusion,
    graph_data,
    graph_eval,
    transfer,
    tt_baselines,
    tt_explore,
    tt_held_root,
    tt_policies,
    tt_sparse,
)
from .benchmark import Row, aggregate, paired_interval
from .comparison import Schedule
from .contracts import Cost, DependencyEdge, IncidentSpec, SeriesRecord, digest, encoded
from .folds import Episode
from .graphsage import adjacency
from .plot import interval_chart
from .report import write_json
from .tabular import Matrix, features
from .temporal_eval import record_predictions

CONFIG_HASH = "8d17164d46787a28363a5a9ba20b81ee3afe503f27e5afee245ff65046a1465e"
REFERENCE = Path("artifacts/tt-sparse")


def protocol() -> Row:
    raw = Path("configs/tt-fusion.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("fusion protocol drift")
    cfg: Row = json.loads(raw)
    if (
        cfg["sparse_config_sha256"] != tt_sparse.CONFIG_HASH
        or tuple(cfg["features"]) != fusion.FIELDS
    ):
        raise ValueError("fusion inputs changed")
    return {**tt_sparse.protocol(), **cfg}


def pinned(path: Path, expected: str) -> bytes:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"changed replay input: {path.name}")
    return raw


def restore(trace: Row, case: graph_data.Case, nodes: tuple[UUID, ...]) -> Episode:
    spec = IncidentSpec.model_validate_json(encoded(trace["spec"]))
    s = Schedule.model_validate_json(encoded(trace["schedule"]))
    ledger = trace["ledger"]
    records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
    if (
        spec.incident_id != case.incident
        or spec.split_id != "train"
        or spec.system_id != "RE2-TT"
        or spec.allowed_service_ids != nodes
        or spec.budget_vector.queries != s.budget
        or spec.budget_vector.credits != s.budget
        or len(records) != s.budget
        or len(ledger) != s.budget
        or any(
            r.query.incident_id != case.incident
            or r.query.feature != "re1_cpu"
            or r.source != "re2-tt-v1"
            or r.eligible_horizon > spec.horizon_end
            or entry["outcome"] != "accepted"
            or entry["evidence_id"] != r.evidence_id
            or entry["cost"] != r.cost.wire()
            or r.cost.queries != 1
            or r.cost.credits != 1
            for r, entry in zip(records, ledger, strict=True)
        )
    ):
        raise ValueError("invalid paid trajectory")
    cost = Cost(
        queries=s.budget,
        credits=s.budget,
        raw_bytes=sum(r.cost.raw_bytes for r in records),
        returned_bytes=sum(r.cost.returned_bytes for r in records),
    )
    return Episode(
        case.incident,
        case.group,
        case.fold,
        s,
        digest(trace),
        records,
        features(nodes, records),
        cost,
        False,
    )


def inputs(
    cfg: Row, cases: list[graph_data.Case], nodes: tuple[UUID, ...]
) -> tuple[dict[Schedule, list[Episode]], dict[UUID, Matrix]]:
    prior = tt_explore.REFERENCE
    sources = [
        (prior / "traces.jsonl", cfg["target_trace_sha256"], "fixed"),
        (prior / "partial.jsonl", cfg["training_trace_sha256"], "random"),
        (REFERENCE / "traces.jsonl", cfg["sparse_trace_sha256"], "sparse"),
    ]
    batches: dict[Schedule, list[Episode]] = defaultdict(list)
    index = {c.incident: c for c in cases}
    graphs = {}
    graph_hashes = {}
    for path, checksum, arm in sources:
        for line in pinned(path, checksum).splitlines():
            trace = json.loads(line)
            if trace["schedule"]["policy"] != arm:
                continue
            incident = UUID(trace["spec"]["incident_id"])
            episode = restore(trace, index[incident], nodes)
            batches[episode.schedule].append(episode)
            key = digest(trace["graph"])
            if arm == "fixed":
                edges = tuple(
                    DependencyEdge.model_validate_json(encoded(e)) for e in trace["graph"]
                )
                graphs[incident] = adjacency(nodes, edges)
                graph_hashes[incident] = key
            elif graph_hashes[incident] != key:
                raise ValueError("pre-alert graph drift")
    expected = {Schedule(policy="fixed", budget=cfg["reference"])}
    for b in cfg["budgets"][:-1]:
        for seed in cfg["random_seeds"]:
            expected.update(
                [
                    Schedule(policy="random", budget=b, seed=seed),
                    Schedule(policy="sparse", budget=b, seed=seed),
                ]
            )
    if batches.keys() != expected or any(
        [e.incident for e in batch] != list(index) for batch in batches.values()
    ):
        raise ValueError("incomplete replay grid")
    return batches, graphs


def score(
    out: Path,
    cfg: Row,
    cases: list[graph_data.Case],
    nodes: tuple[UUID, ...],
    batches: dict[Schedule, list[Episode]],
    graphs: dict[UUID, Matrix],
    manifest: Row,
) -> tuple[list[Row], list[Row]]:
    registry = json.loads(tt_explore.verified("fits.json", cfg["held_fits_sha256"]))
    targets = {c.incident: c.root for c in cases}
    rows: list[Row] = []
    fits = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for fit in registry:
            schedule = Schedule(policy=fit["policy"], budget=fit["budget"], seed=fit["seed"])
            test = (
                schedule
                if schedule.policy == "fixed"
                else schedule.model_copy(update={"policy": "sparse"})
            )
            k = fit["fold"]
            training = [e for e in batches[schedule] if e.fold != k]
            held = [e for e in batches[test] if e.fold == k]
            if (
                len(training) != 36
                or len(held) != 9
                or {str(e.group) for e in training} != set(fit["fit_groups"])
                or {str(e.group) for e in held} != set(fit["held_groups"])
                or {str(e.group) for e in training if e.fold == (k + 1) % 5}
                != set(fit["graph_stop_groups"])
            ):
                raise ValueError("invalid held-root split")
            name = fit["artifact"]
            baseline = json.loads(tt_explore.verified(name, manifest["files"][name]))
            original = tt_explore.frozen_scores(held, graphs, baseline, nodes, cfg)["graphsage"]
            scores, model = graph_eval.fit_fold(
                training,
                held,
                graphs,
                {e.incident: targets[e.incident] for e in training},
                cfg,
                nodes,
                include_control=False,
                inputs_fn=fusion.node_inputs,
            )
            enhanced = scores["graphsage"]
            blends = [
                fusion.blend(nodes, e.evidence, x, cfg["graph_weight"])
                for e, x in zip(held, enhanced, strict=True)
            ]
            margins = {
                "graphsage": original,
                "node-sage": enhanced,
                "local-sage": np.stack([v[0] for v in blends]),
                "fusion": np.stack([v[1] for v in blends]),
            }
            write_json(out / name, model)
            fits.append(
                {
                    **fit,
                    "evaluation": test.policy,
                    "features": cfg["features"],
                    "control_sha256": manifest["files"][name],
                }
            )
            results = record_predictions(
                stream, held, margins, targets, tuple(cfg["methods"]), nodes, audit_ties=True
            )
            acquired = {
                e.audit: targets[e.incident] in {r.query.service_id for r in e.evidence}
                for e in held
            }
            for r in results:
                r["root_queried"] = acquired[r["audit_hash"]]
            rows.extend(results)
    return rows, fits


def check_controls(rows: list[Row], cfg: Row) -> None:
    sparse = json.loads(pinned(REFERENCE / "per_case.json", cfg["sparse_rows_sha256"]))
    full = json.loads(tt_explore.verified("per_case.json", cfg["held_rows_sha256"]))

    def controls(data: list[Row]) -> list[Row]:
        return [r for r in data if r["method"] in ("graphsage", "baro-score")]

    for arm, prior in (("sparse", sparse), ("fixed", full)):
        tt_explore.check_greedy(controls(rows), controls(prior), arm)


def summarize(rows: list[Row], cfg: Row, names: list[str]) -> Row:
    metrics, effects, services, strata = [], [], [], []
    for b in cfg["budgets"]:
        full = b == cfg["reference"]
        subset = [r for r in rows if r["budget"] == b]
        spec = {
            **cfg,
            "groups": cfg["folds"],
            "fixed_budgets": [b] if full else [],
            "random_budget": None if full else b,
        }
        points, _ = aggregate(
            [{**r, "group": str(r["fold"])} for r in subset],
            spec,
            methods=tuple(cfg["methods"]),
            seeded_policy="sparse",
        )
        for point in points:
            method = point["method"]
            batch = [r for r in subset if r["method"] == method]
            metrics.append(
                {
                    **point,
                    "root_queried": fmean(r["root_queried"] for r in batch),
                    "uniform_top1": fmean(r["uniform_top1"] for r in batch),
                    "first_place_ties": sum(r["first_place_size"] > 1 for r in batch),
                }
            )

            def counts(part: list[Row], b: int = b, method: str = method) -> Row:
                return {
                    "budget": b,
                    "method": method,
                    "hits": sum(r["top1"] for r in part),
                    "replays": len(part),
                    "reached": sum(r["root_queried"] for r in part),
                }

            for k, name in enumerate(names):
                services.append({"service": name, **counts([r for r in batch if r["fold"] == k])})
            for isolated in (True, False):
                strata.append(
                    {
                        "isolated": isolated,
                        **counts([r for r in batch if r["isolated"] == isolated]),
                    }
                )
            for baseline in ("graphsage", "baro-score"):
                if method == baseline:
                    continue
                control = {r["audit_hash"]: r for r in subset if r["method"] == baseline}
                diff = [r["top1"] - control[r["audit_hash"]]["top1"] for r in batch]
                groups = [
                    fmean(d for d, r in zip(diff, batch, strict=True) if r["fold"] == k)
                    for k in range(len(names))
                ]
                effects.append(
                    {
                        "budget": b,
                        "method": method,
                        "baseline": baseline,
                        "gains": diff.count(1),
                        "losses": diff.count(-1),
                        **paired_interval(
                            groups, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "delta"
                        ),
                    }
                )
    areas = {
        method: tt_policies.area({m["budget"]: m["top1"] for m in metrics if m["method"] == method})
        for method in cfg["methods"]
    }
    primary = {
        m["method"]: m for m in strata if m["isolated"] and m["budget"] == cfg["primary_budget"]
    }
    result = {**primary["fusion"], "control_hits": primary["graphsage"]["hits"]}
    result["delta"] = (result["hits"] - result["control_hits"]) / result["replays"]
    return {
        "metrics": metrics,
        "services": services,
        "strata": strata,
        "effects": effects,
        "areas": areas,
        "primary_result": result,
    }


def run_fusion(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    for folder in (REFERENCE, tt_sparse.REFERENCE, tt_explore.REFERENCE, tt_held_root.REFERENCE):
        if out.resolve().is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(
            out.resolve()
        ):
            raise ValueError("use a separate output directory")
    if not REFERENCE.exists():
        tt_sparse.run_sparse(REFERENCE, fetch)
    tt_sparse.reference_manifest(REFERENCE, tt_sparse.CONFIG_HASH)
    manifest = tt_sparse.reference_manifest(tt_explore.REFERENCE, tt_held_root.CONFIG_HASH)
    start = perf_counter()
    write_json(out / "manifest.json", {"complete": False})
    target = transfer.settings()
    system = transfer.ticket(target)
    graph_data.verify_all(target, fetch)
    with duckdb.connect() as db:
        _, original = graph_data.inventory(db, target, system)
    cases = graph_data.root_folds(original, system)
    batches, graphs = inputs(cfg, cases, system.nodes)
    replay_s = perf_counter() - start
    rows, fits = score(out, cfg, cases, system.nodes, batches, graphs, manifest)
    check_controls(rows, cfg)
    isolated = {
        str(c.incident): not graphs[c.incident][:, system.nodes.index(c.root)].any() for c in cases
    }
    for r in rows:
        r["isolated"] = isolated[r["incident_id"]]
    names = [
        s
        for n, s in zip(system.nodes, system.services, strict=True)
        if n in {c.root for c in cases}
    ]
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "split": "train",
        "bootstrap_unit": "root",
        "primary": cfg["primary"],
        "predictions": len(rows),
        "fits": len(fits),
        "cases": len(cases),
        "evaluated_queries": sum(
            e.cost.queries for s, batch in batches.items() if s.policy != "random" for e in batch
        ),
        "isolated_cases": sum(isolated.values()),
        "graph_weight": cfg["graph_weight"],
        **summarize(rows, cfg, names),
    }
    write_json(out / "eval.json", result)
    comparisons = [
        r
        for r in result["effects"]
        if r["baseline"] == "graphsage" and r["budget"] == cfg["primary_budget"]
    ]
    labels = {
        "node-sage": "Node-SAGE",
        "local-sage": "Local-SAGE",
        "fusion": "Fusion",
        "baro-score": "BARO score",
    }
    chart = interval_chart(
        comparisons,
        "delta",
        "Compared with Sprint 15 GraphSAGE",
        "RE2-TT training split · Sparse at 8 CPU queries · 45 incidents · 5 held services · known onset",
        "Ranker",
        [labels[r["method"]] for r in comparisons],
        "Positive values favor the listed ranker. Paired intervals resample the five held services.",
    )
    (out / "fusion.svg").write_bytes(chart.encode())
    files = ["predictions.jsonl", "eval.json", "fusion.svg", *(f["artifact"] for f in fits)]
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
