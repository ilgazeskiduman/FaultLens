"""Compare five local service rankers on the locked Train Ticket CPU replay."""

import hashlib
import json
import platform
from importlib.metadata import version
from itertools import groupby
from pathlib import Path
from statistics import fmean
from time import perf_counter
from typing import BinaryIO
from uuid import UUID

import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from . import folds, graph_data, in_domain, transfer
from .benchmark import Row
from .contracts import digest
from .crossfit import write_tables
from .graph_eval import fit_fold
from .graphsage import normalize
from .plot import interval_chart
from .report import sha, write_json
from .tabular import Matrix, fit
from .temporal_eval import record_predictions

CONFIG_HASH = "8922e1337a597e9d1e527768ebd63711b884f6021e9e3d80cd7a5254a2bbefba"
LABELS = {
    "xgboost": "XGBoost",
    "logistic": "Logistic regression",
    "baro-score": "BARO score",
    "median-mad": "Median-MAD",
}


def protocol() -> Row:
    raw = Path("configs/tt-baselines.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("Train Ticket baseline protocol drift")
    cfg: Row = json.loads(raw)
    if (
        cfg["in_domain_config_sha256"] != in_domain.CONFIG_HASH
        or cfg["tabular_config_sha256"] != folds.CONFIG_HASH
    ):
        raise ValueError("reference settings changed")
    previous = in_domain.protocol()
    tabular = folds.configuration()
    return {**previous, **cfg, "logistic": tabular["logistic"], "xgboost": tabular["xgboost"]}


def fit_rankers(
    training: list[folds.Episode],
    held: list[folds.Episode],
    graphs: dict[UUID, Matrix],
    labels: dict[UUID, UUID],
    cfg: Row,
    nodes: tuple[UUID, ...],
) -> tuple[dict[str, Matrix], Row]:
    scores, models = fit_fold(training, held, graphs, labels, cfg, nodes, include_control=False)
    x, y, weights = folds.fit_batch(training, labels, nodes)
    fitted = fit(x, y, weights, cfg)
    # Keep the original fold batch size for every policy. Changing BLAS batch
    # boundaries can perturb exact ties between identical unqueried rows.
    batches = [
        fitted.margins(np.concatenate([e.matrix for e in batch]))
        for _, batch in groupby(held, key=lambda e: e.schedule)
    ]
    for name in batches[0]:
        scores[name] = np.concatenate([b[name] for b in batches]).reshape(len(held), len(nodes))
    models["tabular"] = fitted.export()
    return scores, models


def chart(contrasts: list[Row]) -> str:
    return interval_chart(
        contrasts,
        "delta",
        "GraphSAGE minus each baseline",
        "RE2-TT training only · 45 incidents · 15 configuration groups · 41 CPU queries · oracle onset",
        "Baseline",
        [LABELS[r["right"]] for r in contrasts],
        "Positive values favor GraphSAGE. Intervals resample entire configuration groups.",
    )


def evaluate_schedule(
    out: Path,
    stream: BinaryIO,
    episodes: list[folds.Episode],
    groups: list[list[str]],
    graphs: dict[UUID, Matrix],
    targets: dict[UUID, UUID],
    cfg: Row,
    nodes: tuple[UUID, ...],
    *,
    prefix: str = "",
    alternatives: tuple[list[folds.Episode], ...] = (),
) -> tuple[list[Row], list[Row]]:
    schedule = episodes[0].schedule
    if any(e.schedule != schedule for e in episodes):
        raise ValueError("mixed acquisition schedules")
    # Alternative acquisitions are inference inputs only. Join by the same case and fold.
    for batch in alternatives:
        if (
            schedule.policy != "random"
            or len(batch) != len(episodes)
            or any(
                (a.incident, a.group, a.fold, a.schedule.budget, a.schedule.seed)
                != (b.incident, b.group, b.fold, b.schedule.budget, b.schedule.seed)
                for a, b in zip(episodes, batch, strict=True)
            )
        ):
            raise ValueError("unpaired policy inputs")
    methods = tuple(cfg["methods"])
    fits: list[Row] = []
    rows: list[Row] = []
    replay = {**cfg, "random_seeds": [schedule.seed]}
    for fold, training, held in folds.partitions(episodes, {"held_out_groups": groups}, replay):
        labels = {e.incident: targets[e.incident] for e in training}
        scoring = held + [e for batch in alternatives for e in batch if e.fold == fold]
        scores, models = fit_rankers(training, scoring, graphs, labels, cfg, nodes)
        name = f"models/{prefix}{fold}.json"
        write_json(out / name, models)
        fits.append(
            {
                **(schedule.wire() if prefix else {}),
                "fold": fold,
                "artifact": name,
                "fit_groups": sorted({str(e.group) for e in training}),
                "graph_stop_groups": groups[(fold + 1) % cfg["folds"]],
                "held_groups": groups[fold],
                "training_cases": len(training),
                "held_cases": len(held),
            }
        )
        rows.extend(
            record_predictions(stream, scoring, scores, targets, methods, nodes, audit_ties=True)
        )
    return fits, rows


def run_baselines(out: Path, fetch: bool = False) -> Row:
    start = perf_counter()
    cfg = protocol()
    methods = tuple(cfg["methods"])
    target = transfer.settings()
    system = transfer.ticket(target)
    write_json(out / "manifest.json", {"complete": False})
    graph_data.verified("cases.parquet", target, fetch)
    cases, episodes, counts, samples, graph_bytes = transfer.acquire_target(
        out, target, system, fetch
    )
    if sha(out / "traces.jsonl") != cfg["target_trace_sha256"]:
        raise ValueError("Train Ticket evidence differs from Sprint 07")
    graphs = {e.incident: normalize(c) for e, c in zip(episodes, counts, strict=True)}
    groups = [sorted({str(c.group) for c in cases if c.fold == k}) for k in range(cfg["folds"])]
    targets = {c.incident: c.root for c in cases}
    replay_s = perf_counter() - start
    files = ["eval.json", "fits.json", "paired.svg", "predictions.jsonl", "traces.jsonl"]
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        fits, rows = evaluate_schedule(
            out, stream, episodes, groups, graphs, targets, cfg, system.nodes
        )
    files.extend(f["artifact"] for f in fits)
    metrics, contrasts = in_domain.summarize(rows, cfg, methods)
    for m in metrics:
        subset = [r for r in rows if r["method"] == m["method"]]
        m["first_place_ties"] = sum(r["first_place_size"] > 1 for r in subset)
        m["uniform_top1"] = fmean(r["uniform_top1"] for r in subset)
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "target_trace_sha256": cfg["target_trace_sha256"],
        "system": system.name,
        "split": "train",
        "cases": len(cases),
        "groups": cfg["groups"],
        "folds": len(fits),
        "candidates": len(system.nodes),
        "predictions": len(rows),
        "cpu_samples": samples,
        "snapshot_bytes": graph_bytes,
        "metrics": metrics,
        "paired_top1": contrasts,
    }
    write_json(out / "eval.json", result)
    (out / "paired.svg").write_bytes(chart(contrasts).encode())
    finish(out, files, fits, metrics, rows, start, replay_s, CONFIG_HASH)
    return result


def finish(
    out: Path,
    files: list[str],
    fits: list[Row],
    metrics: list[Row],
    rows: list[Row],
    start: float,
    replay_s: float,
    config: str,
) -> None:
    write_json(out / "fits.json", fits)
    files.extend(write_tables(out, metrics, rows))
    write_json(out / "timing.json", {"replay_s": replay_s, "total_s": perf_counter() - start})
    write_json(
        out / "manifest.json",
        {
            "complete": True,
            "config": config,
            "target_config": transfer.TRANSFER_HASH,
            "tabular_config": folds.CONFIG_HASH,
            "python": platform.python_version(),
            "versions": {
                p: version(p)
                for p in ("faultlens", "numpy", "scikit-learn", "xgboost-cpu", "duckdb", "pydantic")
            },
            "lock": sha(Path("requirements.lock")),
            "source": digest({p.name: sha(p) for p in Path(__file__).parent.glob("*.py")}),
            "files": {name: sha(out / name) for name in files},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
