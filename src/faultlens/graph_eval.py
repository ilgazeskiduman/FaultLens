"""Grouped training-only ablation with and without observed call messages."""

import platform
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from uuid import UUID

import duckdb
import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from .benchmark import Row, aggregate
from .contracts import digest, encoded
from .crossfit import write_tables
from .folds import Episode, partitions
from .graph_data import CONFIG_HASH, broker, inventory, settings, verified, verify_all
from .graphsage import GraphBatch, adjacency, predict, train
from .report import sha, write_json
from .tabular import FIELDS, Matrix
from .temporal import Batch, causal_windows, signals
from .temporal_eval import acquire_fixed, record_predictions
from .training import INVENTORY

METHODS = ("graphsage", "no-edge")


def cpu_inputs(episodes: list[Episode], nodes: tuple[UUID, ...], width: int) -> Batch:
    summaries = np.stack([e.matrix[:, : len(FIELDS)] for e in episodes])
    windows = causal_windows(
        np.stack([signals(nodes, e.evidence)[:, :, :3] for e in episodes]), width
    )
    return Batch(summaries, windows)


def fit_fold(
    training: list[Episode],
    held: list[Episode],
    graphs: dict[UUID, Matrix],
    labels: dict[UUID, UUID],
    cfg: Row,
    nodes: tuple[UUID, ...] = INVENTORY,
    *,
    include_control: bool = True,
    inputs_fn: Callable[[list[Episode], tuple[UUID, ...], int], Batch] = cpu_inputs,
) -> tuple[dict[str, Matrix], Row]:
    if set(labels) != {e.incident for e in training} or set(labels) & {e.incident for e in held}:
        raise ValueError("label scope mismatch")
    if not set(labels.values()) <= set(nodes):
        raise ValueError("root outside training inventory")
    if (
        not held
        or len({e.fold for e in held}) != 1
        or {e.group for e in training} & {e.group for e in held}
        or held[0].fold in {e.fold for e in training}
    ):
        raise ValueError("overlapping or invalid held fold")
    stop_fold = (held[0].fold + 1) % 5
    inner = [i for i, e in enumerate(training) if e.fold != stop_fold]
    stopping = [i for i, e in enumerate(training) if e.fold == stop_fold]
    y = np.array([[sid == labels[e.incident] for sid in nodes] for e in training], dtype=np.float64)
    episodes = training + held
    inputs = inputs_fn(episodes, nodes, cfg["width"])
    assert inputs.windows is not None
    summaries, windows = inputs.summary, inputs.windows
    edges = np.stack([graphs[e.incident] for e in episodes])
    n = len(training)
    scores: dict[str, Matrix] = {}
    models: Row = {}
    for method in METHODS if include_control else ("graphsage",):
        graph = edges if method == "graphsage" else np.zeros_like(edges)
        x = GraphBatch(Batch(summaries[:n], windows[:n]), graph[:n])
        test = GraphBatch(Batch(summaries[n:], windows[n:]), graph[n:])
        learned = x.select(inner)
        stop = (x.select(stopping), y[stopping])
        logits = []
        models[method] = []
        for seed in cfg["seeds"]:
            _, epochs = train(learned, y[inner], cfg, seed, cfg["epochs"], stop)
            p, _ = train(x, y, cfg, seed, epochs)
            logits.append(predict(test, p)[0])
            models[method].append(
                {"seed": seed, "epochs": epochs, "weights": {k: v.tolist() for k, v in p.items()}}
            )
        scores[method] = np.mean(logits, axis=0)
    return scores, models


def run_graph(out: Path, fetch: bool = False, index_only: bool = False) -> Row:
    start = perf_counter()
    cfg = settings()
    verified("cases.parquet", cfg, fetch)
    out.mkdir(exist_ok=True, parents=True)
    episodes = []
    graphs = {}
    profiles = []
    with duckdb.connect(config={"threads": 2}) as db:
        summary, cases = inventory(db, cfg)
        index = {"revision": cfg["revision"], "datasets": summary}
        write_json(out / "inventory.json", index)
        if index_only:
            return index
        write_json(out / "manifest.json", {"complete": False})
        verify_all(cfg, fetch)
        with (out / "traces.jsonl").open("wb") as stream:
            for case in cases:
                b = broker(db, case, cfg["budget"])
                episode = acquire_fixed(b, case.group, case.fold, stream)
                episodes.append(episode)
                graphs[case.incident] = adjacency(INVENTORY, b.graph)
                profiles.append(
                    {
                        "edges": len(b.graph),
                        "nodes": len({s for e in b.graph for s in (e.caller, e.callee)}),
                        "calls": sum(e.count or 0 for e in b.graph),
                        "bytes": len(encoded([e.wire() for e in b.graph])),
                        "samples": sum(
                            e.summary.before_count + e.summary.after_count for e in b.evidence
                        ),
                    }
                )
    replay_s = perf_counter() - start
    held_groups = [sorted({str(c.group) for c in cases if c.fold == k}) for k in range(5)]
    protocol = {**cfg, "fixed_budgets": [cfg["budget"]], "cases": 45, "groups": 15}
    targets = {c.incident: c.root for c in cases}
    files = ["inventory.json", "traces.jsonl", "predictions.jsonl", "eval.json", "fits.json"]
    rows: list[Row] = []
    fits = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for k, training, held in partitions(episodes, {"held_out_groups": held_groups}, protocol):
            scores, models = fit_fold(
                training, held, graphs, {e.incident: targets[e.incident] for e in training}, cfg
            )
            name = f"models/{k}.json"
            write_json(out / name, models)
            files.append(name)
            fits.append(
                {
                    "fold": k,
                    "artifact": name,
                    "fit_groups": sorted({str(e.group) for e in training}),
                    "stop_groups": held_groups[(k + 1) % 5],
                    "held_groups": held_groups[k],
                }
            )
            rows.extend(record_predictions(stream, held, scores, targets, METHODS))
    metrics, paired = aggregate(rows, protocol, methods=METHODS, contrast="graphsage_minus_no_edge")
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "split": "train",
        "cases": len(cases),
        "groups": 15,
        "folds": 5,
        "predictions": len(rows),
        "model_seeds": cfg["seeds"],
        "topology": {
            "cases_with_edges": sum(p["edges"] > 0 for p in profiles),
            "edge_histogram": {
                str(n): sum(p["edges"] == n for p in profiles)
                for n in sorted({p["edges"] for p in profiles})
            },
            "node_histogram": {
                str(n): sum(p["nodes"] == n for p in profiles)
                for n in sorted({p["nodes"] for p in profiles})
            },
            "calls": sum(p["calls"] for p in profiles),
            "snapshot_bytes": sum(p["bytes"] for p in profiles),
        },
        "cpu_samples": sum(p["samples"] for p in profiles),
        "metrics": metrics,
        "paired_top1": paired,
    }
    write_json(out / "eval.json", result)
    write_json(out / "fits.json", fits)
    files.extend(write_tables(out, metrics, rows))
    write_json(
        out / "timing.json",
        {"inventory_verify_replay_s": replay_s, "total_s": perf_counter() - start},
    )
    write_json(
        out / "manifest.json",
        {
            "complete": True,
            "config": CONFIG_HASH,
            "python": platform.python_version(),
            "versions": {p: version(p) for p in ("faultlens", "numpy", "duckdb", "pydantic")},
            "lock": sha(Path("requirements.lock")),
            "source": digest({p.name: sha(p) for p in Path(__file__).parent.glob("*.py")}),
            "files": {f: sha(out / f) for f in files},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
    return result
