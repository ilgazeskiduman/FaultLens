"""Matched, nested train-only evaluation for the temporal branch."""

import hashlib
import json
import platform
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import BinaryIO
from uuid import UUID

import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from .benchmark import Row, aggregate, protocol
from .comparison import Schedule
from .contracts import DependencyEdge, EvidenceRecord, digest, encoded
from .crossfit import predictions, write_tables
from .evaluation import score_service, top_tie
from .folds import CONFIG_HASH, Episode, configuration, fit_batch, partitions, training_index
from .graph_policy import choose, neighbors
from .re1 import SPLIT_HASH
from .replay import EvidenceBroker
from .report import sha, write_json
from .tabular import FIELDS, Matrix, features, fit
from .temporal import Batch, causal_windows, forward, signals, train
from .training import INVENTORY, Window, training_windows

TEMPORAL_HASH = "3a05781d8e5dbdefc3865d3196c6276ce32e4e8382b0449f6edee12a945d5895"
METHODS = ("temporal", "summary", "logistic", "xgboost")


def settings() -> Row:
    raw = Path("configs/temporal.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != TEMPORAL_HASH:
        raise ValueError("changed temporal protocol")
    cfg: Row = json.loads(raw)
    return cfg


def acquire(w: Window, group: UUID, fold: int, budget: int, stream: BinaryIO) -> Episode:
    b = w.broker(budget, series=True)
    return acquire_fixed(b, group, fold, stream)


def acquire_fixed(b: EvidenceBroker, group: UUID, fold: int, stream: BinaryIO) -> Episode:
    return acquire_series(
        b, group, fold, stream, Schedule(policy="fixed", budget=b.spec.budget_vector.credits)
    )


Selector = Callable[
    [tuple[UUID, ...], tuple[DependencyEdge, ...], tuple[EvidenceRecord, ...]], UUID
]


def acquire_series(
    b: EvidenceBroker,
    group: UUID,
    fold: int,
    stream: BinaryIO,
    schedule: Schedule,
    permutation: tuple[int, ...] | None = None,
    selector: Selector | None = None,
) -> Episode:
    if (schedule.policy in ("utility", "explore", "hybrid", "lottery", "sparse")) != (
        selector is not None
    ):
        raise ValueError("utility schedule requires exactly one selector")
    budget = b.spec.budget_vector.credits
    if schedule.budget != budget or b.spec.budget_vector.queries != budget:
        raise ValueError("schedule and broker limits differ")
    b.advance(b.spec.horizon_end)
    actions = b.available_actions()
    if schedule.policy != "fixed":
        if (
            schedule.seed is None
            or permutation is None
            or sorted(permutation) != list(range(len(actions)))
        ):
            raise ValueError("invalid random action order")
    elif permutation is not None or schedule.seed is not None:
        raise ValueError("unexpected fixed order override")
    order = permutation if permutation is not None else tuple(range(len(actions)))
    if selector is not None or schedule.policy in ("centrality", "neighborhood"):
        nodes = b.spec.allowed_service_ids
        if (
            b.spec.system_id != "RE2-TT"
            or tuple(q.service_id for q in actions) != nodes
            or any(q.feature != "re1_cpu" for q in actions)
        ):
            raise ValueError("unexpected graph policy catalogue")
        links = neighbors(nodes, b.graph)
        ties = tuple(nodes[i] for i in order)
        for _ in range(budget):
            node = (
                selector(ties, b.graph, b.evidence)
                if selector is not None
                else choose(schedule.policy, ties, links, b.evidence)
            )
            if node not in nodes or any(r.query.service_id == node for r in b.evidence):
                raise ValueError("ineligible service")
            if b.request(actions[nodes.index(node)]) is None:
                raise ValueError(f"graph acquisition failed: {b.ledger[-1].reason}")
    else:
        for index in order[:budget]:
            b.request(actions[index])
    trace = {
        "spec": b.spec.wire(),
        "schedule": schedule.wire(),
        "ledger": [r.wire() for r in b.ledger],
        "evidence": [r.wire() for r in b.evidence],
    }
    if b.spec.system_id in ("RE2-OB", "RE2-TT"):
        trace["graph"] = [edge.wire() for edge in b.graph]
    stream.write(encoded(trace) + b"\n")
    if len(b.evidence) != budget or b.total.credits != budget or b.total.queries != budget:
        raise ValueError("incomplete temporal acquisition")
    matrix = features(b.spec.allowed_service_ids, b.evidence)
    if not matrix[:, 1 :: len(FIELDS)].any():
        raise ValueError("no usable series in cohort")
    return Episode(
        b.spec.incident_id, group, fold, schedule, digest(trace), b.evidence, matrix, b.total, False
    )


def neural_scores(
    batch: Batch, y: Matrix, held: Batch, inner: list[int], stopping: list[int], cfg: Row
) -> tuple[Matrix, list[Row]]:
    if not inner or not stopping or sorted(inner + stopping) != list(range(len(y))):
        raise ValueError("invalid inner split")
    learn = batch.select(inner)
    stop = (batch.select(stopping), y[stopping])
    runs, scores = [], []
    for seed in cfg["seeds"]:
        _, epochs = train(learn, y[inner], cfg, seed, cfg["max_epochs"], stop)
        params, _ = train(batch, y, cfg, seed, epochs)
        scores.append(forward(held, params)[0])
        runs.append(
            {"seed": seed, "epochs": epochs, "weights": {k: v.tolist() for k, v in params.items()}}
        )
    return np.mean(scores, axis=0), runs


def fit_fold(
    train_set: list[Episode], held: list[Episode], labels: dict[UUID, UUID], cfg: Row, tabular: Row
) -> tuple[dict[str, Matrix], Row]:
    x, y, weights = fit_batch(train_set, labels)
    baseline = fit(x, y, weights, tabular)
    scores = {
        k: v.reshape(len(held), -1)
        for k, v in baseline.margins(np.concatenate([e.matrix for e in held])).items()
    }
    stop_fold = (held[0].fold + 1) % len(tabular["held_out_groups"])
    inner = [i for i, e in enumerate(train_set) if e.fold != stop_fold]
    stopping = [i for i, e in enumerate(train_set) if e.fold == stop_fold]
    models: Row = {"tabular": baseline.export(), "stop_fold": stop_fold}
    episodes = train_set + held
    summary = np.stack([e.matrix[:, : 2 * len(FIELDS)] for e in episodes])
    windows = causal_windows(
        np.stack([signals(INVENTORY, e.evidence) for e in episodes]), cfg["width"]
    )
    n = len(train_set)
    for method, series in (("temporal", windows), ("summary", None)):
        batch = Batch(summary[:n], None if series is None else series[:n])
        test = Batch(summary[n:], None if series is None else series[n:])
        scores[method], models[method] = neural_scores(
            batch, y.reshape(n, -1), test, inner, stopping, cfg
        )
    return scores, models


def record_predictions(
    stream: BinaryIO,
    held: list[Episode],
    scores: dict[str, Matrix],
    targets: dict[UUID, UUID],
    methods: tuple[str, ...],
    nodes: tuple[UUID, ...] = INVENTORY,
    *,
    audit_ties: bool = False,
    validation: bool = False,
) -> list[Row]:
    rows: list[Row] = []
    for i, e in enumerate(held):
        ds = predictions(e, {k: v[i] for k, v in scores.items()}, methods=methods, nodes=nodes)
        if validation:
            ds = [
                d.model_copy(
                    update={
                        "policy_version": e.schedule.policy + "-validation-v1",
                        "limitations": ("Uncalibrated oracle-onset validation comparison.",),
                    }
                )
                for d in ds
            ]
        stream.write(
            encoded(
                {
                    "fold": e.fold,
                    "schedule": e.schedule.wire(),
                    "decisions": [d.wire() for d in ds],
                }
            )
            + b"\n"
        )
        for d in ds:
            rows.append(
                {
                    **score_service(d, e.incident, targets[e.incident]),
                    **(top_tie(d.ranking, targets[e.incident]) if audit_ties else {}),
                    **e.schedule.wire(),
                    "group": str(e.group),
                    "fold": e.fold,
                    "audit_hash": e.audit,
                    "method": d.model_version,
                    "failed": e.failed,
                    "unavailable": sum(r.availability == "unavailable" for r in e.evidence),
                }
            )
    return rows


def run_temporal(out: Path) -> Row:
    cfg, tabular = settings(), configuration()
    replay = {**protocol(), "fixed_budgets": cfg["fixed_budgets"], "random_budget": None}
    index, targets = training_index(tabular)
    out.mkdir(exist_ok=True, parents=True)
    write_json(out / "manifest.json", {"complete": False})
    start = perf_counter()
    by_budget: dict[int, list[Episode]] = {b: [] for b in cfg["fixed_budgets"]}
    with (out / "traces.jsonl").open("wb") as stream:
        for case, w in training_windows():
            if (
                case.split != "train"
                or case.incident != w.incident
                or index[w.incident][0] != case.group
            ):
                raise ValueError("temporal case isolation")
            for budget, cohort in by_budget.items():
                cohort.append(acquire(w, *index[w.incident], budget, stream))
    replay_s = perf_counter() - start
    files = ["traces.jsonl", "predictions.jsonl", "eval.json", "fits.json"]
    rows: list[Row] = []
    fits = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for budget, cohort in by_budget.items():
            for fold, training, held in partitions(cohort, tabular, replay):
                scores, models = fit_fold(
                    training,
                    held,
                    {e.incident: targets[e.incident] for e in training},
                    cfg,
                    tabular,
                )
                filename = f"models/{budget}-{fold}.json"
                write_json(out / filename, models)
                files.append(filename)
                fits.append(
                    {
                        "budget": budget,
                        "fold": fold,
                        "artifact": filename,
                        "fit_groups": sorted({str(e.group) for e in training}),
                        "stop_groups": tabular["held_out_groups"][models["stop_fold"]],
                        "held_groups": tabular["held_out_groups"][fold],
                    }
                )
                rows.extend(record_predictions(stream, held, scores, targets, METHODS))
    metrics, paired = aggregate(rows, replay, methods=METHODS, contrast=cfg["primary_contrast"])
    pair = ("temporal", "logistic")
    _, exploratory = aggregate(
        [r for r in rows if r["method"] in pair],
        replay,
        methods=pair,
        contrast="temporal_minus_logistic",
    )
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": TEMPORAL_HASH,
        "split": "train",
        "cases": len(index),
        "groups": replay["groups"],
        "folds": len(tabular["held_out_groups"]),
        "model_seeds": cfg["seeds"],
        "predictions": len(rows),
        "primary_budget": cfg["primary_budget"],
        "metrics": metrics,
        "paired_top1": paired,
        "exploratory_top1": exploratory,
    }
    write_json(out / "eval.json", result)
    write_json(out / "fits.json", fits)
    files.extend(write_tables(out, metrics, rows))
    write_json(out / "timing.json", {"replay_s": replay_s, "total_s": perf_counter() - start})
    write_json(
        out / "manifest.json",
        {
            "complete": True,
            "python": platform.python_version(),
            "versions": {
                p: version(p)
                for p in ("faultlens", "numpy", "scikit-learn", "xgboost-cpu", "duckdb", "pydantic")
            },
            "config": TEMPORAL_HASH,
            "tabular": CONFIG_HASH,
            "split": SPLIT_HASH,
            "source": digest({p.name: sha(p) for p in Path(__file__).parent.glob("*.py")}),
            "lock": sha(Path("requirements.lock")),
            "files": {f: sha(out / f) for f in files},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
    return result
