"""Matched network-probe replay on two pinned training cohorts."""

import hashlib
import json
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter
from typing import BinaryIO, Literal
from uuid import UUID

import duckdb
import numpy as np

from . import (
    adaptive,
    corroboration,
    coverage,
    graph_data,
    latency,
    loss,
    multimodal,
    network,
    stopping,
    transfer,
    tt_adaptive,
    tt_baselines,
    tt_fusion,
    tt_multimodal,
)
from .benchmark import Row, paired_interval
from .comparison import Schedule
from .contracts import digest
from .folds import Episode
from .graph_data import Case, System
from .plot import interval_chart
from .replay import EvidenceBroker
from .report import write_json
from .temporal_eval import record_predictions

CONFIG_HASH = "2b17d2832ebf6c2ef79bd66d6cee238343e094ff048f2f16462a7e85e3cdb977"


def protocol() -> Row:
    raw = Path("configs/network.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("network protocol drift")
    cfg = json.loads(raw)
    if cfg["adaptive_config_sha256"] != tt_adaptive.CONFIG_HASH:
        raise ValueError("adaptive protocol drift")
    return {**tt_adaptive.protocol(), **cfg}


def stopping_rule(cfg: Row) -> stopping.Rule:
    """Only numeric settings cross from the trusted runner to the stop policy."""
    return stopping.Rule(
        min_trace_seconds=cfg["min_trace_seconds"],
        median_ratio=cfg["median_ratio"],
        peak_floor_ms=cfg["peak_floor_ms"],
        burst_minimum_after=cfg["burst_minimum_after"],
        burst_ratio=cfg["burst_ratio"],
        burst_scale=cfg["burst_scale"],
        earliest=cfg["earliest"],
        cpu_ratio=cfg["cpu_ratio"],
        margin_ratio=cfg["margin_ratio"],
        streak=cfg["streak"],
    )


def tail_rule(cfg: Row) -> loss.Tail:
    return loss.Tail(
        cfg["peak_multiple"],
        cfg["span_floor_ms"],
        cfg["tail_cap_ratio"],
        cfg["weak_cpu_ratio"],
        cfg["ratio"],
        cfg["min_trace_seconds"],
    )


def acquire(
    b: EvidenceBroker,
    group: UUID,
    fold: int,
    schedule: Schedule,
    order: tuple[UUID, ...],
    stream: BinaryIO,
    cfg: Row,
    added: tuple[UUID, ...] = (),
    child: UUID | None = None,
) -> Episode:
    if (
        schedule.policy
        not in ("network", "relay", "coverage", "stop", "latency", "loss", "corroborate")
        or (added and schedule.policy not in ("coverage", "stop", "latency", "loss", "corroborate"))
        or schedule.budget not in cfg["budgets"]
        or b.remaining.queries != schedule.budget
        or len(order) != len(b.spec.allowed_service_ids)
        or set(order) != set(b.spec.allowed_service_ids)
    ):
        raise ValueError("invalid network scope")
    b.advance(b.spec.horizon_end)
    actions = {(q.service_id, q.feature): q for q in b.available_actions()}
    rule = (
        stopping_rule(cfg)
        if schedule.policy in ("stop", "latency", "loss", "corroborate")
        else None
    )
    tail = tail_rule(cfg) if schedule.policy in ("loss", "corroborate") else None
    last = stopping.Check(0)
    checks = []
    for _ in range(schedule.budget):
        selected = None
        if tail is not None and rule is not None:
            selected = loss.priority(order, added, child, b.evidence, rule, tail)
            if selected is None and schedule.policy == "corroborate":
                selected = corroboration.priority(order, added, child, b.evidence, rule, tail)
        if (
            selected is None
            and schedule.policy in ("latency", "loss", "corroborate")
            and rule is not None
        ):
            selected = latency.priority(
                order, added, b.evidence, rule, cfg["weak_cpu_ratio"], cfg["ratio"]
            )
        if selected is not None:
            key = selected
        elif added:
            key = coverage.next_query(
                order,
                added,
                b.evidence,
                minimum=cfg["min_trace_seconds"],
                after=cfg["burst_minimum_after"],
                floor=cfg["peak_floor_ms"],
                ratio=cfg["burst_ratio"],
            )
        else:
            key = network.next_query(
                order,
                b.evidence,
                network=schedule.policy != "relay",
                minimum=cfg["min_trace_seconds"],
                ratio=cfg["ratio"],
                weak_cpu=cfg["weak_cpu_ratio"],
            )
        action = actions.pop(key, None)
        if action is None or b.request(action) is None:
            raise ValueError("invalid network purchase")
        if rule is not None:
            last = stopping.check(
                b.spec.allowed_service_ids, order[:5] + added, b.evidence, last, rule
            )
            checks.append(last.wire())
            if last.stop:
                break
    return tt_multimodal.finish_acquisition(
        b,
        group,
        fold,
        schedule,
        stream,
        cfg["min_trace_seconds"],
        checks=checks if rule is not None else None,
    )


def replay(
    out: Path,
    cfg: Row,
    system: System,
    target: Row,
    fetch: bool,
    *,
    study: Literal[
        "network", "coverage", "stopping", "latency", "loss", "corroborate", "stability"
    ] = "network",
) -> tuple[list[Case], list[Episode], list[Row]]:
    # Recreate the pinned CPU histories without requiring any learned models.
    history = out / system.name
    history.mkdir(parents=True, exist_ok=True)
    graph_data.verified("cases.parquet", target, fetch)
    original, _, _, _, _ = transfer.acquire_target(history, target, system, fetch)
    cases = graph_data.root_folds(original, system)
    expected = cfg["ob_history_sha256" if system.name == "RE2-OB" else "target_trace_sha256"]
    raw = tt_fusion.pinned(history / "traces.jsonl", expected)
    profiles, fits = tt_adaptive.historical_roles(raw, cases, system.nodes)
    rng = Random(cfg["seed"])
    arms: tuple[
        Literal["coverage", "stop", "relay", "network", "latency", "loss", "corroborate"], ...
    ]
    if study == "stability":
        arms = ("corroborate",)
    elif study == "corroborate":
        arms = ("loss", "corroborate")
    elif study == "loss":
        arms = ("latency", "loss")
    elif study == "latency":
        arms = ("stop", "latency")
    elif study == "stopping":
        arms = ("stop", "coverage")
    elif study == "coverage":
        arms = ("network", "coverage")
    else:
        arms = ("relay", "network")
    episodes = []
    with duckdb.connect(config={"threads": 2}) as db, (out / "traces.jsonl").open("ab") as stream:
        for case in cases:
            extra = multimodal.samples(db, case, system) + network.samples(db, case, system)
            create = graph_data.broker_factory(db, case, system, extra=extra, network=True)
            order = adaptive.role_order(
                profiles[case.fold], tuple(rng.sample(system.nodes, len(system.nodes)))
            )
            child = (
                loss.shared_terminal(order, profiles[case.fold])
                if study in ("loss", "corroborate", "stability")
                else None
            )
            for arm in arms:
                added = (
                    coverage.leaves(order, profiles[case.fold], cfg["extra_leaves"])
                    if arm in ("coverage", "stop", "latency", "loss", "corroborate")
                    else ()
                )
                prefix: tuple[str, ...] = ()
                for budget in cfg["budgets"]:
                    schedule = Schedule(policy=arm, budget=budget, seed=cfg["seed"])
                    e = acquire(
                        create(budget),
                        case.group,
                        case.fold,
                        schedule,
                        order,
                        stream,
                        cfg,
                        added,
                        child,
                    )
                    ids = tuple(r.evidence_id for r in e.evidence)
                    if ids[: len(prefix)] != prefix:
                        raise ValueError("non-nested purchases")
                    prefix = ids
                    episodes.append(e)
    return cases, episodes, [dict(system=system.name, **f) for f in fits]


def evaluate(
    out: Path,
    cfg: Row,
    system: System,
    cases: list[Case],
    episodes: list[Episode],
    *,
    coverage_study: bool = False,
) -> list[Row]:
    labels = {c.incident: c.root for c in cases}
    families = {c.incident: c.name.split("_")[-2] for c in cases}
    names = dict(zip(system.nodes, system.services, strict=True))
    rows = []
    with (out / "predictions.jsonl").open("ab") as stream:
        for e in episodes:
            base = e.matrix[:, :3].sum(axis=1)
            extra = network.bonus(
                system.nodes,
                e.evidence,
                cfg["min_trace_seconds"],
                cfg["median_ratio"],
                cfg["peak_floor_ms"],
            )
            scores = {} if coverage_study else {"multimodal": base[None, :]}
            if e.schedule.policy in ("network", "coverage"):
                scores["with-gap"] = (base + extra)[None, :]
            revised = extra
            if e.schedule.policy == "coverage":
                revised = coverage.bonus(
                    system.nodes,
                    e.evidence,
                    extra,
                    minimum=cfg["min_trace_seconds"],
                    after=cfg["burst_minimum_after"],
                    floor=cfg["peak_floor_ms"],
                    ratio=cfg["burst_ratio"],
                    scale=cfg["burst_scale"],
                )
                scores["with-burst"] = (base + revised)[None, :]
            batch = record_predictions(
                stream, [e], scores, labels, tuple(scores), system.nodes, audit_ties=True
            )
            root = labels[e.incident]
            gaps = [r for r in e.evidence if r.query.feature == "call-gap"]
            for r in batch:
                r.update(
                    system=system.name,
                    service=names[root],
                    fault=families[e.incident],
                    gaps=len(gaps),
                    unsupported=sum(
                        min(v.summary.before_count, v.summary.after_count)
                        < cfg["min_trace_seconds"]
                        for v in gaps
                    ),
                    bonuses=int(np.count_nonzero(extra)),
                    root_queried=any(v.query.service_id == root for v in e.evidence),
                )
                if r["method"] == "with-burst":
                    r["bonuses"] = int(np.count_nonzero(revised))
                    r["unsupported"] = sum(
                        v.summary.before_count < cfg["min_trace_seconds"]
                        or v.summary.after_count < cfg["burst_minimum_after"]
                        for v in gaps
                    )
                if coverage_study:
                    r["distinct"] = len({v.query.service_id for v in e.evidence})
                rows.append(r)
    return rows


def summarize(rows: list[Row], cfg: Row) -> Row:
    metrics, services, effects = [], [], []
    primary = {}
    for system in ("RE2-TT", "RE2-OB"):
        for budget in cfg["budgets"]:
            cohort = [r for r in rows if r["system"] == system and r["budget"] == budget]
            controls = [r for r in cohort if r["policy"] == "relay"]
            if (
                len(cohort) != 135
                or len(controls) != 45
                or len({r["incident_id"] for r in controls}) != 45
            ):
                raise ValueError("incomplete system grid")
            if system == "RE2-TT" and budget == 8:
                projection = sorted(
                    (r["incident_id"], r["audit_hash"], r["top1"], r["top_k"], r["reciprocal_rank"])
                    for r in controls
                )
                if digest(projection) != cfg["relay_projection_sha256"]:
                    raise ValueError("Sprint 18 Relay mismatch")
            for variant in ("relay", "ablation", "network"):
                sample = (
                    controls
                    if variant == "relay"
                    else [
                        r
                        for r in cohort
                        if r["policy"] == "network"
                        and (r["method"] == "with-gap") == (variant == "network")
                    ]
                )
                key = dict(system=system, budget=budget, variant=variant)
                metrics.append(
                    {
                        **key,
                        **{
                            k: sum(r[k] for r in sample)
                            for k in (
                                "top1",
                                "top_k",
                                "queries",
                                "credits",
                                "gaps",
                                "unsupported",
                                "bonuses",
                                "root_queried",
                                "unavailable",
                                "failed",
                                "abstained",
                                "returned_bytes",
                            )
                        },
                        "mrr": fmean(r["reciprocal_rank"] for r in sample),
                    }
                )
                if variant == "relay":
                    continue
                # Match acquisitions and scoring variants by case, fold, seed and cost.
                pairs = tt_adaptive.paired(
                    sample,
                    controls,
                    methods=("with-gap" if variant == "network" else "multimodal", "multimodal"),
                )
                changes = [
                    fmean(r["top1"] - c["top1"] for r, c in pairs if r["fold"] == k)
                    for k in range(5)
                ]
                loss = [p for p in pairs if p[0]["fault"] == "loss"]
                effect = {
                    **key,
                    **tt_adaptive.counts(pairs),
                    **paired_interval(
                        changes, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "delta"
                    ),
                    "loss": tt_adaptive.counts(loss) if loss else None,
                }
                effects.append(effect)
                for name in sorted({r["service"] for r in sample}):
                    part = [p for p in pairs if p[0]["service"] == name]
                    subset = [p for p in part if p[0]["fault"] == "loss"]
                    services.append(
                        {
                            **key,
                            "service": name,
                            **tt_adaptive.counts(part),
                            "loss": tt_adaptive.counts(subset) if subset else None,
                        }
                    )
                if system == "RE2-TT" and variant == "network" and budget == 8:
                    target = [
                        p
                        for p in loss
                        if p[0]["service"] in ("ts-route-service", "ts-train-service")
                    ]
                    if len(target) != 6 or sum(c["top1"] for _, c in target) != 2:
                        raise ValueError("changed packet-loss cohort")
                    primary = tt_adaptive.counts(target)
    return dict(metrics=metrics, services=services, effects=effects, primary_result=primary)


def run_network(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    start = perf_counter()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate network output directory")
    write_json(manifest, {"complete": False, "config": CONFIG_HASH})
    for name in ("traces.jsonl", "predictions.jsonl"):
        (out / name).write_bytes(b"")
    ticket = transfer.settings()
    systems = [(transfer.ticket(ticket), ticket), (graph_data.BOUTIQUE, graph_data.settings())]
    fits, rows = [], []
    replay_s = 0.0
    queries = 0
    trajectories = 0
    files = ["traces.jsonl", "predictions.jsonl", "eval.json", "network.svg"]
    for system, target in systems:
        then = perf_counter()
        cases, episodes, profiles = replay(out, cfg, system, target, fetch)
        replay_s += perf_counter() - then
        fits.extend(profiles)
        files.append(system.name + "/traces.jsonl")
        rows.extend(evaluate(out, cfg, system, cases, episodes))
        queries += sum(e.cost.queries for e in episodes)
        trajectories += len(episodes)
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary=cfg["primary"],
        split="train",
        cases=90,
        queries=queries,
        history_queries=sum(45 * len(s.nodes) for s, _ in systems),
        trajectories=trajectories,
        predictions=len(rows),
        **summarize(rows, cfg),
    )
    write_json(out / "eval.json", result)
    effects = [r for r in result["effects"] if r["variant"] == "network"]
    chart = interval_chart(
        effects,
        "delta",
        "Network versus Relay",
        "RE2 training · Known onset · 45 incidents per system · Matched costs",
        "System / queries",
        [f"{r['system']} / {r['budget']}" for r in effects],
        "Paired intervals resample five held services per system. Gap measurements include non-network overhead.",
    )
    (out / "network.svg").write_bytes(chart.encode())
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
