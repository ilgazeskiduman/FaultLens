"""Budget-matched Train Ticket rankers with nested label-blind CPU acquisitions."""

import hashlib
import json
from collections import defaultdict
from contextlib import nullcontext
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter

import duckdb
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from . import graph_data, transfer, tt_baselines
from .benchmark import Row, aggregate, paired_interval
from .comparison import Schedule
from .contracts import encoded
from .folds import Episode
from .graphsage import adjacency
from .report import sha, write_json
from .temporal_eval import Selector, acquire_series

CONFIG_HASH = "6e8c1bbcb9c2c69743dba4b468353d2682c9d593d72c4bdb58c17ce779b265c3"


def protocol() -> Row:
    raw = Path("configs/tt-budgets.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("Train Ticket budget protocol drift")
    cfg: Row = json.loads(raw)
    if cfg["baseline_config_sha256"] != tt_baselines.CONFIG_HASH:
        raise ValueError("baseline protocol drift")
    return {**tt_baselines.protocol(), **cfg}


def orders(count: int, streams: dict[int, Random]) -> dict[int, tuple[int, ...]]:
    return {seed: tuple(rng.sample(range(count), count)) for seed, rng in streams.items()}


def summarize(rows: list[Row], cfg: Row) -> list[Row]:
    """Match each incident to its own full-budget result before resampling groups."""
    reference = cfg["reference"]
    full = {(r["incident_id"], r["method"]): r for r in rows if r["budget"] == reference}
    if {r["budget"] for r in rows} != set(cfg["budgets"]):
        raise ValueError("unexpected budget grid")
    metrics = []
    for budget in cfg["budgets"]:
        subset = [r for r in rows if r["budget"] == budget]
        spec = {
            **cfg,
            "fixed_budgets": [reference] if budget == reference else [],
            "random_budget": None if budget == reference else budget,
        }
        points, _ = aggregate(subset, spec, methods=tuple(cfg["methods"]))
        for point in points:
            group_deltas: dict[str, list[float]] = defaultdict(list)
            selected = [r for r in subset if r["method"] == point["method"]]
            for r in selected:
                ref = full.get((r["incident_id"], r["method"]))
                if ref is None or (r["group"], r["fold"]) != (ref["group"], ref["fold"]):
                    raise ValueError("reference population changed")
                if r["queries"] != budget or r["credits"] != budget:
                    raise ValueError("query cost mismatch")
                group_deltas[r["group"]].append(r["top1"] - ref["top1"])
            # Every case contributes exactly the same number of draws, checked by aggregate.
            interval = paired_interval(
                [fmean(v) for v in group_deltas.values()],
                cfg["bootstrap_draws"],
                cfg["bootstrap_seed"],
                "delta_vs_full",
            )
            metrics.append(
                {
                    **point,
                    **interval,
                    "root_queried": fmean(r["root_queried"] for r in selected),
                    "first_place_ties": sum(r["first_place_size"] > 1 for r in selected),
                    "uniform_top1": fmean(r["uniform_top1"] for r in selected),
                }
            )
    return metrics


def collect(
    out: Path, fetch: bool, cfg: Row, start: float, selectors: dict[int, Selector] | None = None
) -> tuple[Row, list[Row], list[Row], list[str], float]:
    """Fit the random reference once and evaluate any paired held-out policies."""
    target = transfer.settings()
    system = transfer.ticket(target)
    nodes = system.nodes
    write_json(out / "manifest.json", {"complete": False})
    graph_data.verify_all(target, fetch)
    streams = {s: Random(s) for s in cfg["random_seeds"]}
    full = Schedule(policy="fixed", budget=cfg["reference"])
    schedules = [
        Schedule(policy="random", budget=b, seed=s) for b in cfg["budgets"][:-1] for s in streams
    ]
    batches: dict[Schedule, list[Episode]] = {s: [] for s in [full, *schedules]}
    challengers = {
        schedule: [
            Schedule(policy=p, budget=schedule.budget, seed=schedule.seed)
            for p in cfg.get("policies", ["random"])[1:]
        ]
        for schedule in schedules
    }
    alternatives: dict[Schedule, list[Episode]] = {
        s: [] for batch in challengers.values() for s in batch
    }
    graphs = {}
    graph_bytes = 0
    with (
        duckdb.connect(config={"threads": 2}) as db,
        (out / "traces.jsonl").open("wb") as traces,
        (out / "partial.jsonl").open("wb") as partial,
        (out / "guided.jsonl").open("wb") if alternatives else nullcontext() as guided,
    ):
        _, cases = graph_data.inventory(db, target, system)
        if cfg.get("split_unit") == "root":
            cases = graph_data.root_folds(cases, system)
        for case in cases:
            create = graph_data.broker_factory(db, case, system)
            permutations = orders(len(nodes), streams)
            for s, episodes in batches.items():
                broker = create(s.budget)
                if s.seed is None:
                    graphs[case.incident] = adjacency(nodes, broker.graph)
                    graph_bytes += len(encoded([edge.wire() for edge in broker.graph]))
                episodes.append(
                    acquire_series(
                        broker,
                        case.group,
                        case.fold,
                        traces if s.seed is None else partial,
                        s,
                        None if s.seed is None else permutations[s.seed],
                    )
                )
                if guided is not None and s.seed is not None:
                    for other in challengers[s]:
                        alternatives[other].append(
                            acquire_series(
                                create(s.budget),
                                case.group,
                                case.fold,
                                guided,
                                other,
                                permutations[s.seed],
                                selectors[case.fold]
                                if selectors and other.policy == "utility"
                                else None,
                            )
                        )
    if sha(out / "traces.jsonl") != cfg["target_trace_sha256"]:
        raise ValueError("Train Ticket full acquisition drift")
    if (
        alternatives
        and selectors is None
        and sha(out / "partial.jsonl") != cfg["random_trace_sha256"]
    ):
        raise ValueError("Train Ticket random acquisition drift")
    replay_s = perf_counter() - start
    groups = [sorted({str(c.group) for c in cases if c.fold == k}) for k in range(cfg["folds"])]
    targets = {c.incident: c.root for c in cases}
    fits: list[Row] = []
    rows: list[Row] = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for schedule, episodes in batches.items():
            extra = tuple(alternatives[s] for s in challengers.get(schedule, []))
            models, predictions = tt_baselines.evaluate_schedule(
                out,
                stream,
                episodes,
                groups,
                graphs,
                targets,
                cfg,
                nodes,
                prefix=f"{schedule.budget}/{schedule.seed or 'fixed'}/",
                alternatives=extra,
            )
            acquired = {
                e.audit: {r.query.service_id for r in e.evidence}
                for batch in (episodes, *extra)
                for e in batch
            }
            by_id = {str(e.incident): targets[e.incident] for e in episodes}
            for row in predictions:
                row["root_queried"] = by_id[row["incident_id"]] in acquired[row["audit_hash"]]
            fits.extend(models)
            rows.extend(predictions)
    result = {
        "protocol": cfg["protocol"],
        "target_trace_sha256": cfg["target_trace_sha256"],
        "system": system.name,
        "split": "train",
        "cases": len(cases),
        "groups": cfg["groups"],
        "folds": cfg["folds"],
        "candidates": len(nodes),
        "snapshot_bytes": graph_bytes,
        "random_seeds": cfg["random_seeds"],
        "predictions": len(rows),
        "queries": sum(
            e.cost.queries for batch in (*batches.values(), *alternatives.values()) for e in batch
        ),
    }
    files = [
        "eval.json",
        "fits.json",
        "predictions.jsonl",
        "traces.jsonl",
        "partial.jsonl",
    ]
    if alternatives:
        files.append("guided.jsonl")
    files.extend(f["artifact"] for f in fits)
    return result, rows, fits, files, replay_s


def run_budgets(out: Path, fetch: bool = False) -> Row:
    start = perf_counter()
    cfg = protocol()
    result, rows, fits, files, replay_s = collect(out, fetch, cfg, start)
    metrics = summarize(rows, cfg)
    result.update(config_sha256=CONFIG_HASH, metrics=metrics)
    write_json(out / "eval.json", result)
    (out / "accuracy-cost.svg").write_bytes(chart(metrics).encode())
    files.append("accuracy-cost.svg")
    tt_baselines.finish(out, files, fits, metrics, rows, start, replay_s, CONFIG_HASH)
    return result


def chart(metrics: list[Row]) -> str:
    from .plot import accuracy_cost

    return accuracy_cost(metrics, {"graphsage": "GraphSAGE", **tt_baselines.LABELS})
