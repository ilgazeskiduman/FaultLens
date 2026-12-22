"""Policy-specific refits on the exact Train Ticket acquisitions from Sprint 10."""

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

from . import graph_data, transfer, tt_baselines, tt_policies
from .benchmark import Row, paired_interval
from .comparison import Schedule
from .contracts import Cost, DependencyEdge, IncidentSpec, SeriesRecord, digest, encoded
from .folds import Episode
from .graphsage import adjacency
from .plot import interval_chart
from .report import write_json
from .tabular import Matrix, features

CONFIG_HASH = "d09f9d4cc901bd2eed1fd5ec89fde4f4bff2261260ae8ecb088a18eee120d247"
REFERENCE = Path("artifacts/tt-policies")


def protocol() -> Row:
    raw = Path("configs/tt-retrain.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("retraining configuration drift")
    cfg: Row = json.loads(raw)
    if cfg["policy_config_sha256"] != tt_policies.CONFIG_HASH:
        raise ValueError("Sprint 10 configuration drift")
    return {**tt_policies.protocol(), **cfg}


def verified(name: str, cfg: Row) -> bytes:
    raw = (REFERENCE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != cfg["reference_files"][name]:
        raise ValueError(f"Sprint 10 reference mismatch: {name}")
    return raw


def load_guided(
    cfg: Row, nodes: tuple[UUID, ...], index: dict[UUID, tuple[UUID, int]]
) -> tuple[dict[Schedule, list[Episode]], dict[UUID, Matrix]]:
    """No labels or previous predictions enter the episode loader."""
    batches: dict[Schedule, list[Episode]] = {
        Schedule(policy=p, budget=b, seed=s): []
        for p in cfg["refit_policies"]
        for b in cfg["budgets"][:-1]
        for s in cfg["random_seeds"]
    }
    graphs: dict[UUID, Matrix] = {}
    for line in verified("guided.jsonl", cfg).splitlines():
        trace = json.loads(line)
        spec = IncidentSpec.model_validate_json(encoded(trace["spec"]))
        schedule = Schedule.model_validate_json(encoded(trace["schedule"]))
        incident = spec.incident_id
        cap = spec.budget_vector
        if (
            spec.split_id != "train"
            or spec.system_id != "RE2-TT"
            or spec.allowed_service_ids != nodes
            or incident not in index
            or schedule not in batches
            or not cap.queries == cap.credits == schedule.budget
        ):
            raise ValueError("wrong training acquisition")
        records = tuple(SeriesRecord.model_validate_json(encoded(r)) for r in trace["evidence"])
        ledger = trace["ledger"]
        if (
            len(records) != schedule.budget
            or len(ledger) != len(records)
            or any(
                r.source != "re2-tt-v1"
                or r.query.incident_id != incident
                or r.eligible_horizon > spec.horizon_end
                or entry["outcome"] != "accepted"
                or entry["evidence_id"] != r.evidence_id
                or entry["cost"] != r.cost.wire()
                for r, entry in zip(records, ledger, strict=True)
            )
        ):
            raise ValueError("unpaid or foreign evidence")
        cost = Cost(
            **{
                k: sum(entry["cost"][k] for entry in ledger)
                for k in ("queries", "credits", "raw_bytes", "returned_bytes")
            }
        )
        if not cost.queries == cost.credits == schedule.budget:
            raise ValueError("budget mismatch")
        edges = tuple(DependencyEdge.model_validate_json(encoded(e)) for e in trace["graph"])
        if any(e.start < spec.history_start or e.end > spec.alert_time_utc for e in edges):
            raise ValueError("graph outside pre-alert window")
        graph = adjacency(nodes, edges)
        if not np.array_equal(graphs.setdefault(incident, graph), graph):
            raise ValueError("graph drift")
        group, fold = index[incident]
        batches[schedule].append(
            Episode(
                incident,
                group,
                fold,
                schedule,
                digest(trace),
                records,
                features(nodes, records),
                cost,
                False,
            )
        )
    if any([e.incident for e in batch] != list(index) for batch in batches.values()):
        raise ValueError("incomplete or reordered acquisitions")
    return batches, graphs


def paired(rows: list[Row], previous: list[Row], cfg: Row) -> None:
    """Require equal held acquisitions and costs before comparing the two fits."""

    def key(row: Row) -> tuple[object, ...]:
        return tuple(row[k] for k in ("incident_id", "policy", "budget", "seed", "method"))

    reference = {key(r): r for r in previous if r["policy"] in cfg["refit_policies"]}
    for row in rows:
        old = reference.pop(key(row), None)
        if old is None or any(
            old[k] != row[k]
            for k in (
                "audit_hash",
                "fold",
                "group",
                "root_queried",
                "credits",
                "queries",
                "raw_bytes",
                "returned_bytes",
                "unavailable",
                "failed",
            )
        ):
            raise ValueError("unpaired policy prediction")
        if row["method"] not in cfg["learned"] and row != old:
            raise ValueError("statistical control changed")
        row["previous_top1"] = old["top1"]
        row["previous_top_k"] = old["top_k"]
        row["previous_reciprocal_rank"] = old["reciprocal_rank"]
        row["previous_uniform_top1"] = old["uniform_top1"]
    if reference:
        raise ValueError("missing policy predictions")


def summarize(rows: list[Row], previous: list[Row], cfg: Row) -> tuple[list[Row], list[Row]]:
    paired(rows, previous, cfg)
    shared = [r for r in previous if r["policy"] in ("fixed", "random")]
    points, areas = tt_policies.summarize(shared + rows, cfg)
    metrics = [m for m in points if m["policy"] in cfg["refit_policies"]]
    results = [m for m in areas if m["policy"] in cfg["refit_policies"]]
    groups = sorted({r["group"] for r in rows})
    changes: dict[tuple[str, str, str], dict[int, float]] = defaultdict(dict)

    def interval(values: list[float]) -> Row:
        return paired_interval(
            values, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "delta_vs_previous"
        )

    for m in metrics:
        policy, method, b = m["policy"], m["method"], m["budget"]
        full = m["shared_endpoint"]
        selected = [
            r for r in rows if (r["policy"], r["method"], r["budget"]) == (policy, method, b)
        ]
        for k in ("top1", "top_k", "reciprocal_rank", "uniform_top1"):
            m["previous_" + k] = m[k] if full else fmean(r["previous_" + k] for r in selected)
        for g in groups:
            changes[policy, method, g][b] = (
                0.0
                if full
                else fmean(r["top1"] - r["previous_top1"] for r in selected if r["group"] == g)
            )
        for k in ("low", "high", "delta_vs_random"):
            m.pop(k)
        m.update(interval([changes[policy, method, g][b] for g in groups]))
    for a in results:
        p, method = a["policy"], a["method"]
        a["previous_area"] = tt_policies.area(
            {
                m["budget"]: m["previous_top1"]
                for m in metrics
                if (m["policy"], m["method"]) == (p, method)
            }
        )
        a.pop("delta_vs_random")
        a.update(interval([tt_policies.area(changes[p, method, g]) for g in groups]))
    return metrics, results


def chart(areas: list[Row]) -> str:
    names = {"graphsage": "GraphSAGE", "xgboost": "XGBoost", "logistic": "Logistic"}
    rows = [r for r in areas if r["method"] in names]
    return interval_chart(
        rows,
        "delta_vs_previous",
        "Policy-specific training on Train Ticket",
        "RE2-TT training only · 45 incidents · 15 groups · 5–41 CPU queries · identical held evidence",
        "Ranker / policy",
        [f"{names[r['method']]} / {r['policy'].title()}" for r in rows],
        "Positive values favor retraining. The reference trained on random queries. Intervals resample configuration groups.",
        outcome="Normalized top-1 area change",
    )


def run_retrain(out: Path, fetch: bool = False) -> Row:
    start = perf_counter()
    cfg = protocol()
    if out.resolve() == REFERENCE.resolve() or out.resolve().is_relative_to(REFERENCE.resolve()):
        raise ValueError("use a separate output directory")
    write_json(out / "manifest.json", {"complete": False})
    if not REFERENCE.exists():
        tt_policies.run_policies(REFERENCE, fetch)
    manifest = json.loads((REFERENCE / "manifest.json").read_bytes())
    if not manifest["complete"] or manifest["config"] != tt_policies.CONFIG_HASH:
        raise ValueError("incomplete Sprint 10 reference")
    verified("eval.json", cfg)
    target = transfer.settings()
    system = transfer.ticket(target)
    graph_data.verified("cases.parquet", target, fetch)
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    index = {c.incident: (c.group, c.fold) for c in cases}
    batches, graphs = load_guided(cfg, system.nodes, index)
    groups = [sorted({str(c.group) for c in cases if c.fold == k}) for k in range(cfg["folds"])]
    targets = {c.incident: c.root for c in cases}
    replay_s = perf_counter() - start
    fits: list[Row] = []
    rows: list[Row] = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for s, batch in batches.items():
            models, predictions = tt_baselines.evaluate_schedule(
                out,
                stream,
                batch,
                groups,
                graphs,
                targets,
                cfg,
                system.nodes,
                prefix=f"{s.policy}/{s.budget}/{s.seed}/",
            )
            root_queried = {
                e.audit: targets[e.incident] in {r.query.service_id for r in e.evidence}
                for e in batch
            }
            for r in predictions:
                r["root_queried"] = root_queried[r["audit_hash"]]
            fits.extend(models)
            rows.extend(predictions)
    previous = json.loads(verified("per_case.json", cfg))
    metrics, areas = summarize(rows, previous, cfg)
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "reference_files": cfg["reference_files"],
        "system": system.name,
        "split": "train",
        "cases": len(cases),
        "groups": cfg["groups"],
        "folds": cfg["folds"],
        "candidates": len(system.nodes),
        "random_seeds": cfg["random_seeds"],
        "fit_bundles": len(fits),
        "predictions": len(rows),
        "replayed_queries": sum(e.cost.queries for batch in batches.values() for e in batch),
        "metrics": metrics,
        "areas": areas,
    }
    write_json(out / "eval.json", result)
    (out / "retraining.svg").write_bytes(chart(areas).encode())
    files = [
        "eval.json",
        "fits.json",
        "retraining.svg",
        "predictions.jsonl",
        *(f["artifact"] for f in fits),
    ]
    tt_baselines.finish(out, files, fits, metrics, rows, start, replay_s, CONFIG_HASH)
    return result
