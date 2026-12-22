"""Compare local Train Ticket training with transfer on paired held-out incidents."""

import hashlib
import json
from pathlib import Path
from time import perf_counter
from uuid import UUID

import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from . import graph_data, transfer
from .benchmark import Row, aggregate
from .crossfit import write_tables
from .folds import Episode, partitions
from .graph_eval import METHODS, cpu_inputs, fit_fold, run_graph
from .graphsage import normalize
from .report import sha, write_json
from .tabular import Matrix
from .temporal import Weights
from .temporal_eval import record_predictions

CONFIG_HASH = "e78763096a5484dd48111ec5683cdf612a8df484dc0771720fe79dd3ea620e39"
ARMS = tuple(f"{origin}-{method}" for origin in ("local", "matched", "full") for method in METHODS)


def protocol() -> Row:
    raw = Path("configs/in-domain.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("in-domain protocol drift")
    cfg: Row = json.loads(raw)
    if cfg["transfer_config_sha256"] != transfer.TRANSFER_HASH:
        raise ValueError("target protocol drift")
    return {**graph_data.settings(), **cfg}


def source_scores(
    held: list[Episode],
    nodes: tuple[UUID, ...],
    graphs: dict[UUID, Matrix],
    models: dict[str, list[Weights]],
    cfg: Row,
) -> dict[str, Matrix]:
    """The source checkpoint list is fold-major, then seed-major."""
    if not held or len({e.fold for e in held}) != 1 or not 0 <= held[0].fold < cfg["folds"]:
        raise ValueError("expected a single target fold")
    size = len(cfg["seeds"])
    start = held[0].fold * size
    batch = cpu_inputs(held, nodes, cfg["width"])
    edges = np.stack([graphs[e.incident] for e in held])
    result = {}
    for method in METHODS:
        weights = models[method]
        if len(weights) != size * cfg["folds"]:
            raise ValueError("incomplete source ensemble")
        messages = edges if method == "graphsage" else np.zeros_like(edges)
        result["matched-" + method] = transfer.mean_logits(
            batch, messages, weights[start : start + size]
        )
        result["full-" + method] = transfer.mean_logits(batch, messages, weights)
    return result


def summarize(
    rows: list[Row], cfg: Row, methods: tuple[str, ...] = ARMS
) -> tuple[list[Row], list[Row]]:
    metrics, _ = aggregate(rows, cfg, methods=methods)
    cases: dict[str, dict[str, int]] = {}
    for row in rows:
        cases.setdefault(row["incident_id"], {})[row["method"]] = row["top1"]
    contrasts = []
    for left, right in cfg["contrasts"]:
        pair = (left, right)
        _, intervals = aggregate(
            [r for r in rows if r["method"] in pair], cfg, methods=pair, contrast="delta"
        )
        differences = [r[left] - r[right] for r in cases.values()]
        contrasts.append(
            {
                "left": left,
                "right": right,
                "wins": differences.count(1),
                "losses": differences.count(-1),
                "ties": differences.count(0),
                **intervals[0],
            }
        )
    return metrics, contrasts


def run_in_domain(out: Path, fetch: bool = False) -> Row:
    start = perf_counter()
    cfg = protocol()
    target_cfg = transfer.settings()
    system = transfer.ticket(target_cfg)
    write_json(out / "manifest.json", {"complete": False})
    source = out / "source"
    run_graph(source, fetch)
    models = transfer.frozen_models(source)
    source_s = perf_counter() - start
    cases, episodes, counts, samples, graph_bytes = transfer.acquire_target(
        out, target_cfg, system, fetch
    )
    if sha(out / "traces.jsonl") != cfg["target_trace_sha256"]:
        raise ValueError("Train Ticket evidence differs from Sprint 06")
    graphs = {e.incident: normalize(c) for e, c in zip(episodes, counts, strict=True)}
    targets = {c.incident: c.root for c in cases}
    groups = [sorted({str(c.group) for c in cases if c.fold == k}) for k in range(cfg["folds"])]
    replay_s = perf_counter() - start - source_s
    files = ["source/manifest.json", "eval.json", "fits.json", "predictions.jsonl", "traces.jsonl"]
    rows: list[Row] = []
    fits = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for fold, training, held in partitions(episodes, {"held_out_groups": groups}, cfg):
            scores = source_scores(held, system.nodes, graphs, models, cfg)
            labels = {e.incident: targets[e.incident] for e in training}
            local, weights = fit_fold(training, held, graphs, labels, cfg, system.nodes)
            scores.update({"local-" + method: values for method, values in local.items()})
            path = f"models/{fold}.json"
            write_json(out / path, weights)
            files.append(path)
            fits.append(
                {
                    "fold": fold,
                    "artifact": path,
                    "fit_groups": sorted({str(e.group) for e in training}),
                    "stop_groups": groups[(fold + 1) % cfg["folds"]],
                    "held_groups": groups[fold],
                    "matched_source": f"source/models/{fold}.json",
                }
            )
            rows.extend(record_predictions(stream, held, scores, targets, ARMS, system.nodes))
    metrics, contrasts = summarize(rows, cfg)
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "split": "train",
        "target": "RE2-TT",
        "source": "RE2-OB",
        "cases": len(cases),
        "groups": cfg["groups"],
        "folds": len(fits),
        "model_seeds": cfg["seeds"],
        "candidates": len(system.nodes),
        "predictions": len(rows),
        "cpu_samples": samples,
        "snapshot_bytes": graph_bytes,
        "target_trace_sha256": cfg["target_trace_sha256"],
        "metrics": metrics,
        "paired_top1": contrasts,
    }
    write_json(out / "eval.json", result)
    write_json(out / "fits.json", fits)
    files.extend(write_tables(out, metrics, rows))
    write_json(
        out / "timing.json",
        {"source_s": source_s, "target_replay_s": replay_s, "total_s": perf_counter() - start},
    )
    write_json(
        out / "manifest.json",
        {
            "complete": True,
            "config": CONFIG_HASH,
            "target_config": transfer.TRANSFER_HASH,
            "files": {name: sha(out / name) for name in files},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
    return result
