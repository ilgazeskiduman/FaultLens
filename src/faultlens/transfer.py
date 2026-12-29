"""Frozen Online Boutique ensembles on the Train Ticket training partition."""

import hashlib
import json
import re
from pathlib import Path
from random import Random
from time import perf_counter

import duckdb
import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from . import graph_data
from .benchmark import Row, aggregate
from .contracts import encoded
from .crossfit import write_tables
from .folds import Episode
from .graph_data import System, broker, inventory, verify_all
from .graph_eval import METHODS, cpu_inputs, run_graph
from .graphsage import GraphBatch, call_counts, normalize, predict
from .re1 import opaque
from .report import sha, write_json
from .tabular import Matrix
from .temporal import Batch, Weights
from .temporal_eval import acquire_fixed, record_predictions

TRANSFER_HASH = "58253881cc0b01501633e9b9e2c6d532ed44e7f6ae00fbbc234846348ff0cfe8"
ALL_METHODS = (*METHODS, "rewired")


def settings() -> Row:
    raw = Path("configs/transfer.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != TRANSFER_HASH:
        raise ValueError("transfer protocol drift")
    cfg: Row = json.loads(raw)
    source = graph_data.settings()
    if (
        cfg["source_config_sha256"] != graph_data.CONFIG_HASH
        or cfg["revision"] != source["revision"]
        or cfg["files"]["cases.parquet"] != source["files"]["cases.parquet"]
        or set(cfg["files"]) & set(source["files"]) != {"cases.parquet"}
    ):
        raise ValueError("source/target pin mismatch")
    return cfg


def ticket(cfg: Row) -> System:
    services = tuple(cfg["services"])
    if (
        len(set(services)) != 41
        or len(services) != 41
        or any(not re.fullmatch("ts-[a-z0-9-]+-service", s) for s in services)
    ):
        raise ValueError("invalid target inventory")
    return System("RE2-TT", services, tuple(opaque("service", "RE2-TT/" + s) for s in services))


def rewire(counts: Matrix, rng: Random, attempts: int) -> Matrix:
    """Perturb numeric inputs only. Preserve in/out degree and each caller's weights."""
    result = counts.copy()
    pairs = list(zip(*np.nonzero(counts), strict=True))
    if len(pairs) < 2:
        return result
    for _ in range(attempts * len(pairs)):
        i, j = rng.sample(range(len(pairs)), 2)
        (a, b), (c, d) = pairs[i], pairs[j]
        if a == d or b == c or result[a, d] or result[c, b]:
            continue
        result[a, d], result[c, b] = result[a, b], result[c, d]
        result[a, b] = result[c, d] = 0
        pairs[i], pairs[j] = (a, d), (c, b)
    return result


def frozen_models(folder: Path) -> dict[str, list[Weights]]:
    """Read only the five just-built, hash-verified source folds."""
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if not manifest["complete"] or manifest["config"] != graph_data.CONFIG_HASH:
        raise ValueError("wrong source experiment")
    cfg = graph_data.settings()
    models: dict[str, list[Weights]] = {m: [] for m in METHODS}
    for k in range(5):
        name = f"models/{k}.json"
        if sha(folder / name) != manifest["files"][name]:
            raise ValueError("source weights changed")
        data = json.loads((folder / name).read_bytes())
        for method in METHODS:
            if [r["seed"] for r in data[method]] != cfg["seeds"]:
                raise ValueError("incomplete source ensemble")
            for run in data[method]:
                weights = {
                    key: np.array(value, dtype=np.float64) for key, value in run["weights"].items()
                }
                for w in weights.values():
                    w.setflags(write=False)
                models[method].append(weights)
    return models


def mean_logits(batch: Batch, edges: Matrix, weights: list[Weights]) -> Matrix:
    graph = GraphBatch(batch, edges)
    logits: Matrix = np.mean([predict(graph, w)[0] for w in weights], axis=0)
    return logits


def score_frozen(
    batch: Batch, counts: list[Matrix], models: dict[str, list[Weights]], cfg: Row
) -> tuple[dict[str, Matrix], float]:
    """No target labels, split keys or adaptation. One prediction per arm and case."""

    observed = np.stack([normalize(c) for c in counts])
    scores = {
        "graphsage": mean_logits(batch, observed, models["graphsage"]),
        "no-edge": mean_logits(batch, np.zeros_like(observed), models["no-edge"]),
    }
    null = []
    changed = total = 0
    for seed in cfg["rewire_seeds"]:
        rng = Random(seed)
        edges = []
        for c in counts:
            swapped = rewire(c, rng, cfg["attempts_per_edge"])
            changed += int(np.count_nonzero((c > 0) & (swapped == 0)))
            total += int(np.count_nonzero(c))
            edges.append(normalize(swapped))
        null.append(mean_logits(batch, np.stack(edges), models["graphsage"]))
    scores["rewired"] = np.mean(null, axis=0)
    return scores, changed / total if total else 0.0


def trace_audit(cfg: Row, system: System) -> Row:
    """Descriptive full-file audit on verified training files, after prediction only."""
    paths = [
        str(graph_data.ROOT / name) for name in cfg["files"] if name.endswith("/traces.parquet")
    ]
    with duckdb.connect(config={"threads": 2}) as db:
        row = db.execute(
            """
            SELECT count(*),
                   count(*) FILTER (WHERE startTime IS NULL OR startTimeMillis IS NULL
                                    OR startTime // 1000 != startTimeMillis),
                   count(*) FILTER (WHERE duration IS NULL OR duration <= 0),
                   list(distinct serviceName)
            FROM read_parquet(?)
        """,
            [paths],
        ).fetchone()
    if row is None or not row[0]:
        raise ValueError("missing trace audit")
    spans, bad_clock, bad_duration, names = row
    mapped = set(names) & set(system.trace_nodes())
    return {
        "spans": spans,
        "clock_mismatches": bad_clock,
        "invalid_durations": bad_duration,
        "traced_candidates": len(mapped),
        "unmapped_trace_names": len(set(names) - mapped),
    }


def acquire_target(
    out: Path, cfg: Row, system: System, fetch: bool, *, by_root: bool = False
) -> tuple[list[graph_data.Case], list[Episode], list[Matrix], int, int]:
    """Replay the target once, using the same ledger and node order for every comparison."""
    budget = len(system.nodes)
    episodes: list[Episode] = []
    counts = []
    samples = graph_bytes = 0
    with duckdb.connect(config={"threads": 2}) as db, (out / "traces.jsonl").open("wb") as stream:
        _, cases = inventory(db, cfg, system)
        if by_root:
            cases = graph_data.root_folds(cases, system)
        verify_all(cfg, fetch)
        for case in cases:
            b = broker(db, case, budget, system)
            e = acquire_fixed(b, case.group, case.fold, stream)
            episodes.append(e)
            counts.append(call_counts(system.nodes, b.graph))
            samples += sum(r.summary.before_count + r.summary.after_count for r in e.evidence)
            graph_bytes += len(encoded([edge.wire() for edge in b.graph]))
    return cases, episodes, counts, samples, graph_bytes


def run_transfer(out: Path, fetch: bool = False) -> Row:
    start = perf_counter()
    cfg = settings()
    source_cfg = graph_data.settings()
    system = ticket(cfg)
    budget = len(system.nodes)
    write_json(out / "manifest.json", {"complete": False})
    source = out / "source"
    run_graph(source, fetch)
    models = frozen_models(source)
    source_s = perf_counter() - start
    cases, episodes, counts, samples, graph_bytes = acquire_target(out, cfg, system, fetch)
    replay_s = perf_counter() - start - source_s
    with threadpool_limits(limits=1):
        inputs = cpu_inputs(episodes, system.nodes, source_cfg["width"])
        scores, replaced = score_frozen(inputs, counts, models, cfg)
    targets = {c.incident: c.root for c in cases}
    with (out / "predictions.jsonl").open("wb") as stream:
        rows = record_predictions(stream, episodes, scores, targets, ALL_METHODS, system.nodes)
    protocol = {**source_cfg, "fixed_budgets": [budget], "cases": 45, "groups": 15}
    metrics, primary = aggregate(
        rows, protocol, methods=ALL_METHODS, contrast="graphsage_minus_no_edge"
    )
    pair = ("graphsage", "rewired")
    _, diagnostic = aggregate(
        [r for r in rows if r["method"] in pair],
        protocol,
        methods=pair,
        contrast="graphsage_minus_rewired",
    )
    degree = [int(np.count_nonzero(c.sum(axis=0) + c.sum(axis=1))) for c in counts]
    edge_counts = [int(np.count_nonzero(c)) for c in counts]
    has_edges = {str(e.incident): bool(n) for e, n in zip(episodes, edge_counts, strict=True)}
    by_availability = []
    for observed in (True, False):
        for method in ALL_METHODS:
            subset = [
                r for r in rows if r["method"] == method and has_edges[r["incident_id"]] == observed
            ]
            by_availability.append(
                {
                    "method": method,
                    "observed": observed,
                    "cases": len(subset),
                    "correct_first": sum(r["top1"] for r in subset),
                }
            )
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": TRANSFER_HASH,
        "source": "RE2-OB",
        "target": system.name,
        "split": "train",
        "source_models_per_arm": len(models["graphsage"]),
        "target_fits": 0,
        "cases": len(episodes),
        "groups": len({c.group for c in cases}),
        "candidates": budget,
        "predictions": len(rows),
        "cpu_samples": samples,
        "trace_audit": trace_audit(cfg, system),
        "topology": {
            "calls": int(np.sum(counts)),
            "snapshot_bytes": graph_bytes,
            "nodes_min": min(degree),
            "nodes_max": max(degree),
            "edges_min": min(edge_counts),
            "edges_max": max(edge_counts),
            "cases_with_edges": sum(n > 0 for n in degree),
            "fraction_rewired": replaced,
        },
        "metrics": metrics,
        "topology_strata": by_availability,
        "paired_top1": primary,
        "diagnostic_top1": diagnostic,
    }
    write_json(out / "eval.json", result)
    files = write_tables(out, metrics, rows)
    files.extend(["source/manifest.json", "eval.json", "predictions.jsonl", "traces.jsonl"])
    write_json(
        out / "timing.json",
        {"source_s": source_s, "target_replay_s": replay_s, "total_s": perf_counter() - start},
    )
    write_json(
        out / "manifest.json",
        {
            "complete": True,
            "config": TRANSFER_HASH,
            "source_config": graph_data.CONFIG_HASH,
            "files": {name: sha(out / name) for name in files},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
    return result
