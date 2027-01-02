"""Compare multimodal and CPU-only service rankings under explicit query costs."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from time import perf_counter
from typing import BinaryIO
from uuid import UUID

import duckdb
import numpy as np
from sklearn.linear_model import LogisticRegression  # type: ignore[import-untyped]
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from . import (
    graph_data,
    multimodal,
    transfer,
    tt_baselines,
    tt_explore,
    tt_fusion,
    tt_held_root,
    tt_sparse,
)
from .benchmark import Row, paired_interval
from .comparison import Schedule
from .contracts import BACKUPS, digest, encoded
from .folds import Episode
from .plot import interval_chart
from .replay import EvidenceBroker
from .report import write_json
from .temporal_eval import record_predictions

CONFIG_HASH = "6011e5e5a2312a083aee2df91bc3c0e7a063859f06df644ca94cc8dd0e1e63d6"
REFERENCE = Path("artifacts/tt-fusion")


def protocol() -> Row:
    raw = Path("configs/tt-multimodal.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("multimodal configuration drift")
    cfg: Row = json.loads(raw)
    if cfg["fusion_config_sha256"] != tt_fusion.CONFIG_HASH:
        raise ValueError("fusion configuration drift")
    return {**tt_fusion.protocol(), **cfg}


def prefixes(cfg: Row) -> dict[tuple[UUID, int], tuple[UUID, ...]]:
    """Project only ordered action IDs from the pinned, prefix-consistent Sparse replay."""
    raw = tt_fusion.pinned(tt_fusion.REFERENCE / "traces.jsonl", cfg["sparse_trace_sha256"])
    orders = {}
    for line in raw.splitlines():
        trace = json.loads(line)
        s = trace["schedule"]
        if s["policy"] == "sparse" and s["budget"] == 30:
            key = UUID(trace["spec"]["incident_id"]), s["seed"]
            ids = tuple(UUID(r["query"]["service_id"]) for r in trace["evidence"])
            if len(set(ids)) != 30 or key in orders:
                raise ValueError("invalid Sparse order")
            orders[key] = ids
    if len(orders) != 135:
        raise ValueError("incomplete Sparse replay")
    return orders


def acquire(
    b: EvidenceBroker,
    group: UUID,
    fold: int,
    seed: int | None,
    cpu: tuple[UUID, ...],
    stream: BinaryIO,
    minimum: int,
) -> Episode:
    budget = b.spec.budget_vector.queries
    if not 4 <= len(cpu) <= budget <= 3 * len(cpu) or len(set(cpu)) != len(cpu):
        raise ValueError("invalid purchase plan")
    b.advance(b.spec.horizon_end)
    actions = {(q.service_id, q.feature): q for q in b.available_actions()}
    for node in cpu:
        if b.request(actions[node, "re1_cpu"]) is None:
            raise ValueError("CPU purchase failed")
    for node in multimodal.probe_order(b.evidence):
        for feature in ("span-p90", "latency-90"):
            if not b.remaining.queries:
                break
            if b.request(actions[node, feature]) is None:
                raise ValueError("secondary purchase failed")
        if not b.remaining.queries:
            break
    schedule = Schedule(policy="multimodal", budget=budget, seed=seed)
    return finish_acquisition(b, group, fold, schedule, stream, minimum)


def finish_acquisition(
    b: EvidenceBroker,
    group: UUID,
    fold: int,
    schedule: Schedule,
    stream: BinaryIO,
    minimum: int,
    *,
    checks: list[Row] | None = None,
) -> Episode:
    count = len(b.evidence)
    left = schedule.budget - count
    if (
        left < 0
        or b.total.credits != count
        or b.total.queries != count
        or b.remaining.credits != left
        or b.remaining.queries != left
    ):
        raise ValueError("incomplete acquisition")
    if schedule.policy in (
        "stop",
        "latency",
        "loss",
        "corroborate",
        "recovery",
        "guard",
        "packet",
        "leaf",
        "resource",
    ):
        if (
            not checks
            or len(checks) != count
            or (left and checks[-1]["reason"] not in ("margin", "persistent"))
        ):
            raise ValueError("missing stop decision")
    elif left or checks is not None:
        raise ValueError("incomplete acquisition")
    trace: Row = {
        "spec": b.spec.wire(),
        "schedule": schedule.wire(),
        "graph": [e.wire() for e in b.graph],
        "evidence": [r.wire() for r in b.evidence],
        "ledger": [e.wire() for e in b.ledger],
    }
    if checks is not None:
        trace.update(
            checks=checks, unspent=left, termination=checks[-1]["reason"] if left else "cap"
        )
    stream.write(encoded(trace) + b"\n")
    paid = tuple(r for r in b.evidence if r.query.feature not in ("call-gap", *BACKUPS, "memory"))
    x = multimodal.features(b.spec.allowed_service_ids, paid, minimum)
    return Episode(
        b.spec.incident_id,
        group,
        fold,
        schedule,
        digest(trace),
        b.evidence,
        x,
        b.total,
        False,
        tuple(b.graph),
    )


def replay(
    out: Path, cfg: Row, cases: list[graph_data.Case], system: graph_data.System
) -> list[Episode]:
    orders = prefixes(cfg)
    episodes = []
    with duckdb.connect(config={"threads": 2}) as db, (out / "traces.jsonl").open("wb") as stream:
        for c in cases:
            extra = multimodal.samples(db, c, system)
            create = graph_data.broker_factory(db, c, system, extra=extra)
            for budget, count in cfg["plans"]:
                for seed in [None] if budget == 123 else cfg["random_seeds"]:
                    cpu = system.nodes if seed is None else orders[c.incident, seed][:count]
                    episodes.append(
                        acquire(
                            create(budget),
                            c.group,
                            c.fold,
                            seed,
                            cpu,
                            stream,
                            cfg["min_trace_seconds"],
                        )
                    )
    return episodes


def fit(
    training: list[Episode], labels: dict[UUID, UUID], nodes: tuple[UUID, ...], cfg: Row
) -> Row:
    if (
        len(training) != 36
        or len(labels) != 36
        or set(labels) != {e.incident for e in training}
        or len({e.fold for e in training}) != 4
        or len(set(labels.values())) != 4
        or any(e.schedule.budget != 123 or e.schedule.seed is not None for e in training)
    ):
        raise ValueError("invalid full-data training fold")
    x = np.concatenate([e.matrix for e in training])
    y = np.array([n == labels[e.incident] for e in training for n in nodes])
    model = LogisticRegression(C=cfg["regularization_c"], max_iter=1000, solver="lbfgs", tol=1e-8)
    model.fit(x, y)
    return {
        "fields": multimodal.FIELDS,
        "weights": model.coef_[0].tolist(),
        "intercept": float(model.intercept_[0]),
    }


def evaluate(
    out: Path,
    cfg: Row,
    cases: list[graph_data.Case],
    episodes: list[Episode],
    system: graph_data.System,
) -> tuple[list[Row], list[Row]]:
    labels = {c.incident: c.root for c in cases}
    names = dict(zip(system.nodes, system.services, strict=True))
    families = {c.incident: c.name.split("_")[-2] for c in cases}
    rows = []
    fits = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for k in range(5):
            train = [e for e in episodes if e.fold != k and e.schedule.budget == 123]
            held = [e for e in episodes if e.fold == k]
            if {e.incident for e in train} & {e.incident for e in held} or {
                labels[e.incident] for e in train
            } & {labels[e.incident] for e in held}:
                raise ValueError("overlapping services")
            model = fit(train, {e.incident: labels[e.incident] for e in train}, system.nodes, cfg)
            fits.append(
                {
                    "fold": k,
                    "training": [str(e.incident) for e in train],
                    "held": sorted({str(e.incident) for e in held}),
                    **model,
                }
            )
            margins = multimodal.scores(
                np.stack([e.matrix for e in held]), np.array(model["weights"]), model["intercept"]
            )
            results = record_predictions(
                stream, held, margins, labels, tuple(cfg["methods"]), system.nodes, audit_ties=True
            )
            by_hash = {e.audit: e for e in held}
            for r in results:
                e = by_hash[r["audit_hash"]]
                root = labels[e.incident]
                i = system.nodes.index(root)
                r.update(
                    service=names[root],
                    fault=families[e.incident],
                    root_queried=any(rec.query.service_id == root for rec in e.evidence),
                    root_trace=bool(e.matrix[i, 6]),
                    root_latency=bool(e.matrix[i, 5]),
                    latency_support=int(e.matrix[:, 5].sum()),
                    trace_support=int(e.matrix[:, 6].sum()),
                )
            rows.extend(results)
    return rows, fits


def comparison(sample: list[Row], old: list[Row], baseline: str, reference: int, cfg: Row) -> Row:
    previous = {
        (r["incident_id"], r["seed"]): r
        for r in old
        if r["method"] == baseline and r["budget"] == reference
    }
    if len(previous) != (45 if reference == 41 else 135):
        raise ValueError("incomplete previous grid")
    changes: dict[int, list[int]] = defaultdict(list)
    primary = []
    for r in sample:
        seed = None if reference == 41 else r["seed"]
        prior = previous[r["incident_id"], seed]
        if (r["group"], r["fold"]) != (prior["group"], prior["fold"]):
            raise ValueError("changed reference population")
        changes[r["fold"]].append(r["top1"] - prior["top1"])
        if auth_delay(r):
            primary.append(prior["top1"])
    diffs = [d for values in changes.values() for d in values]
    return {
        "baseline": baseline,
        "reference_budget": reference,
        "auth_delay_control": sum(primary),
        "gains": diffs.count(1),
        "losses": diffs.count(-1),
        **paired_interval(
            [fmean(changes[k]) for k in range(5)],
            cfg["bootstrap_draws"],
            cfg["bootstrap_seed"],
            "delta",
        ),
    }


def auth_delay(r: Row) -> bool:
    return bool(r["service"] == "ts-auth-service" and r["fault"] == "delay")


def summarize(rows: list[Row], old: list[Row], cfg: Row) -> Row:
    metrics = []
    effects = []
    services = []
    for budget, cpu in cfg["plans"]:
        reference = {24: 8, 123: 41}.get(budget, budget)
        subset = [r for r in rows if r["budget"] == budget]
        seeds = [None] if budget == 123 else cfg["random_seeds"]
        traces: dict[tuple[str, int | None], str] = {}
        for method in cfg["methods"]:
            batch = [r for r in subset if r["method"] == method]
            keys = {(r["incident_id"], r["seed"]): r["audit_hash"] for r in batch}
            population = {r["incident_id"] for r in batch}
            if (
                len(population) != 45
                or len(batch) != len(keys)
                or keys.keys() != {(i, s) for i in population for s in seeds}
                or (traces and traces != keys)
                or any(r["credits"] != budget or r["queries"] != budget for r in batch)
            ):
                raise ValueError("unpaired acquisition")
            traces = keys
            meta = {"budget": budget, "method": method}
            delay = [r for r in batch if auth_delay(r)]
            if len(delay) != 3 * len(seeds):
                raise ValueError("unexpected Auth delay count")
            metrics.append(
                {
                    **meta,
                    "cpu_queries": cpu,
                    "replays": len(batch),
                    "hits": sum(r["top1"] for r in batch),
                    "auth_delay_hits": sum(r["top1"] for r in delay),
                    "auth_delay_replays": len(delay),
                    **{
                        key: fmean(r[key] for r in batch)
                        for key in (
                            "top1",
                            "top_k",
                            "reciprocal_rank",
                            "uniform_top1",
                            "root_queried",
                            "root_trace",
                            "root_latency",
                            "trace_support",
                            "latency_support",
                            "unavailable",
                            "raw_bytes",
                            "returned_bytes",
                            "failed",
                            "abstained",
                        )
                    },
                }
            )
            for service in sorted({r["service"] for r in batch}):
                group = [r for r in batch if r["service"] == service]
                services.append(
                    {
                        **meta,
                        "service": service,
                        "replays": len(group),
                        "hits": sum(r["top1"] for r in group),
                        "coverage": sum(r["root_queried"] for r in group),
                        "faults": {
                            f: sum(r["top1"] for r in group if r["fault"] == f)
                            for f in sorted({r["fault"] for r in group})
                        },
                    }
                )
            for baseline in ("local-sage", "fusion", "baro-score"):
                effects.append({**meta, **comparison(batch, old, baseline, reference, cfg)})
    outcome = next(m for m in metrics if m["budget"] == 8 and m["method"] == "multimodal")
    control = next(
        m["auth_delay_control"]
        for m in effects
        if m["budget"] == 8 and m["baseline"] == "local-sage"
    )
    return {
        "metrics": metrics,
        "services": services,
        "effects": effects,
        "primary_result": {
            "hits": outcome["auth_delay_hits"],
            "control_hits": control,
            "replays": outcome["auth_delay_replays"],
        },
    }


def run_multimodal(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    for folder in (
        REFERENCE,
        tt_fusion.REFERENCE,
        tt_sparse.REFERENCE,
        tt_explore.REFERENCE,
        tt_held_root.REFERENCE,
    ):
        if out.resolve().is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(
            out.resolve()
        ):
            raise ValueError("use a separate output directory")
    if not REFERENCE.exists():
        tt_fusion.run_fusion(REFERENCE, fetch)
    tt_sparse.reference_manifest(REFERENCE, tt_fusion.CONFIG_HASH)
    start = perf_counter()
    write_json(out / "manifest.json", {"complete": False})
    target = transfer.settings()
    system = transfer.ticket(target)
    graph_data.verify_all(target, fetch)
    with duckdb.connect() as db:
        _, original = graph_data.inventory(db, target, system)
    cases = graph_data.root_folds(original, system)
    episodes = replay(out, cfg, cases, system)
    replay_s = perf_counter() - start
    rows, fits = evaluate(out, cfg, cases, episodes, system)
    old = json.loads(tt_fusion.pinned(REFERENCE / "per_case.json", cfg["fusion_rows_sha256"]))
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "split": "train",
        "bootstrap_unit": "root",
        "cases": len(cases),
        "predictions": len(rows),
        "queries": sum(e.cost.queries for e in episodes),
        "trajectories": len(episodes),
        "primary": cfg["primary"],
        **summarize(rows, old, cfg),
    }
    write_json(out / "eval.json", result)
    comparisons = [
        r for r in result["effects"] if r["budget"] == 8 and r["baseline"] == "local-sage"
    ]
    chart = interval_chart(
        comparisons,
        "delta",
        "Compared with Sprint 16 Local-SAGE",
        "RE2-TT training split · 8 total queries · 45 incidents · 5 held services · known onset",
        "Ranker",
        ["CPU only", "CPU + latency", "CPU + spans", "Multimodal", "Logistic regression"],
        "All new rankers share six CPU purchases and two probes. Local-SAGE uses eight CPU purchases.",
    )
    (out / "multimodal.svg").write_bytes(chart.encode())
    files = ["traces.jsonl", "predictions.jsonl", "eval.json", "multimodal.svg"]
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
