"""Nested, train-only acquisition experiment with fixed downstream rankers."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter

from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from . import graph_data, transfer, tt_baselines, tt_budgets, tt_policies
from .benchmark import Row, paired_interval
from .report import sha, write_json
from .utility import Policy, fit_policy

CONFIG_HASH = "c9424d16cd140dbccac5a01be347e58bb15053a87977037f6d1f0284017299e0"


def protocol() -> Row:
    raw = Path("configs/tt-utility.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("utility configuration drift")
    cfg: Row = json.loads(raw)
    if cfg["policy_config_sha256"] != tt_policies.CONFIG_HASH:
        raise ValueError("Sprint 10 configuration drift")
    return {**tt_policies.protocol(), **cfg}


def train(out: Path, cfg: Row, fetch: bool) -> tuple[dict[int, Policy], list[Row]]:
    target = transfer.settings()
    system = transfer.ticket(target)
    graph_data.verified("cases.parquet", target, fetch)
    out.mkdir(parents=True, exist_ok=True)
    cases, episodes, counts, _, _ = transfer.acquire_target(
        out, target, system, fetch, by_root=cfg.get("split_unit") == "root"
    )
    if sha(out / "traces.jsonl") != cfg["target_trace_sha256"]:
        raise ValueError("teacher acquisition drift")
    streams = {s: Random(s) for s in cfg["random_seeds"]}
    orders = {
        e.incident: list(tt_budgets.orders(len(system.nodes), streams).values()) for e in episodes
    }
    models, details = {}, []
    with threadpool_limits(limits=1):
        for outer in range(cfg["folds"]):
            training = [e for e in episodes if e.fold != outer]
            labels = {c.incident: c.root for c in cases if c.fold != outer}
            graphs = {
                e.incident: g for e, g in zip(episodes, counts, strict=True) if e.fold != outer
            }
            if {e.group for e in training} & {e.group for e in episodes if e.fold == outer}:
                raise ValueError("outer group overlap")
            policy, audit = fit_policy(
                training, labels, graphs, {k: orders[k] for k in labels}, system.nodes, outer, cfg
            )
            models[outer] = policy
            details.append(audit)
            policy.model.save_model(out / f"{outer}.json")
    return models, details


def verify_controls(out: Path, cfg: Row) -> None:
    """Recover the complete Sprint 10 byte streams by removing only new schedules."""
    for filename, key in (("partial", "random_trace_sha256"), ("guided", "guided_trace_sha256")):
        digest = hashlib.sha256()
        with (out / f"{filename}.jsonl").open("rb") as stream:
            for line in stream:
                schedule = json.loads(line)["schedule"]
                if schedule["budget"] != cfg["primary_budget"] and schedule["policy"] != "utility":
                    digest.update(line)
        if digest.hexdigest() != cfg[key]:
            raise ValueError(f"historical {filename} acquisition drift")


def contrasts(rows: list[Row], cfg: Row) -> list[Row]:
    """Group-paired GraphSAGE effects on the primary budget and the common grid."""
    points = [r for r in rows if r["method"] == "graphsage"]
    groups = sorted({r["group"] for r in points})
    by_group: dict[tuple[str, str, int], list[float]] = defaultdict(list)
    for r in points:
        by_group[r["group"], r["policy"], r["budget"]].append(r["top1"])
    result = []
    for control in cfg["policies"][:-1]:
        curves = []
        for g in groups:
            curves.append(
                {
                    b: (
                        0.0
                        if b == cfg["reference"]
                        else fmean(by_group[g, "utility", b]) - fmean(by_group[g, control, b])
                    )
                    for b in cfg["budgets"]
                }
            )
        for endpoint, values in (
            ("top1_at_8", [c[cfg["primary_budget"]] for c in curves]),
            ("normalized_area", [tt_policies.area(c) for c in curves]),
        ):
            result.append(
                {
                    "method": "graphsage",
                    "control": control,
                    "endpoint": endpoint,
                    **paired_interval(
                        values,
                        cfg["bootstrap_draws"],
                        cfg["bootstrap_seed"],
                        "utility_minus_control",
                    ),
                }
            )
    return result


def evaluate(
    out: Path, fetch: bool, cfg: Row, config_hash: str
) -> tuple[Row, list[Row], list[Row], list[str], float]:
    start = perf_counter()
    write_json(out / "manifest.json", {"complete": False})
    models, details = train(out / "teacher", cfg, fetch)
    ready = perf_counter()
    result, rows, fits, files, replay_s = tt_budgets.collect(
        out, fetch, cfg, ready, selectors={k: v for k, v in models.items()}
    )
    verify_controls(out, cfg)
    # Preserve configuration IDs in the ledgers. Only the resampling unit changes.
    by_root = cfg.get("split_unit") == "root"
    clustered = [{**r, "group": str(r["fold"])} for r in rows] if by_root else rows
    spec = {**cfg, "groups": cfg["folds"]} if by_root else cfg
    metrics, areas = tt_policies.summarize(clustered, spec)
    decisions = sum(p.decisions for p in models.values())
    if decisions != (result["queries"] - cfg["cases"] * cfg["reference"]) // len(cfg["policies"]):
        raise ValueError("utility decision count drift")
    result.update(
        config_sha256=config_hash,
        fit_policy=cfg["fit_policy"],
        metrics=metrics,
        areas=areas,
        primary=cfg["primary"],
        contrasts=contrasts(clustered, spec),
        training_queries=cfg["cases"] * cfg["reference"],
        decisions=decisions,
        negative_choices=sum(p.negative for p in models.values()),
    )
    write_json(out / "teacher/audit.json", details)
    write_json(
        out / "policy-timing.json",
        {
            "training_with_replay_s": ready - start,
            "selection_s": sum(p.seconds for p in models.values()),
        },
    )
    files.extend(
        [
            "teacher/audit.json",
            "teacher/traces.jsonl",
            "policy-timing.json",
            *(f"teacher/{k}.json" for k in models),
        ]
    )
    return result, rows, fits, files, replay_s


def run_utility(out: Path, fetch: bool = False) -> Row:
    start = perf_counter()
    result, rows, fits, files, replay_s = evaluate(out, fetch, protocol(), CONFIG_HASH)
    write_json(out / "eval.json", result)
    (out / "utility.svg").write_bytes(tt_policies.chart(result["metrics"], utility=True).encode())
    files.append("utility.svg")
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
