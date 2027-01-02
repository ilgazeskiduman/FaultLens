"""Frozen RE2 validation on held configurations with matched channel outages."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from random import Random
from statistics import fmean, median
from time import perf_counter
from typing import Literal
from uuid import UUID

import duckdb

from . import (
    adaptive,
    coverage,
    graph_data,
    loss,
    multimodal,
    network,
    network_eval,
    stopping_eval,
    transfer,
    tt_baselines,
    tt_fusion,
    tt_sparse,
)
from .benchmark import Row
from .comparison import Schedule
from .contracts import RE2_FEATURES, TRACE_FEATURES, Feature
from .folds import Episode
from .graph_data import Case, System
from .report import write_json

CONFIG_HASH = "207e66dec7cf1664e4d966abad2095673c4e153e6639cf703d603827cdd76b8f"
REFERENCE = Path("docs/examples/stopping.json")
Mask = frozenset[tuple[UUID, Feature]]


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf8").encode()).hexdigest()


def protocol() -> Row:
    path = Path("configs/validation.json")
    if fingerprint(path) != CONFIG_HASH:
        raise ValueError("validation protocol drift")
    cfg = json.loads(path.read_bytes())
    if (
        cfg["stopping_config_sha256"] != stopping_eval.CONFIG_HASH
        or fingerprint(REFERENCE) != cfg["training_results_sha256"]
        or any(
            fingerprint(Path(__file__).with_name(name + ".py")) != expected
            for name, expected in cfg["policy_sha256"].items()
        )
    ):
        raise ValueError("Sprint 21 reference drift")
    return {**stopping_eval.protocol(), **cfg}


def partition(training: Row, cfg: Row, system: System) -> Row:
    prefix = system.name.lower().replace("-", "") + "_"
    files = {k: v for k, v in cfg["files"].items() if k.startswith(prefix)}
    if len(files) != 30 or files.keys() & training["files"].keys():
        raise ValueError("validation files overlap or missing")
    return {**training, "files": {"cases.parquet": training["files"]["cases.parquet"], **files}}


def history(
    raw: bytes,
    train: list[Case],
    held: list[Case],
    system: System,
    *,
    split: Literal["validation", "calibration"] = "validation",
) -> tuple[dict[UUID, adaptive.Role], Row]:
    if (
        len(train) != 45
        or len(held) != 15
        or any(c.split != split for c in held)
        or any(c.split != "train" for c in train)
        or {c.incident for c in train} & {c.incident for c in held}
        or {c.group for c in train} & {c.group for c in held}
        or len({c.incident for c in held}) != 15
        or Counter(c.fold for c in held) != Counter({k: 3 for k in range(5)})
        or len({(c.fold, c.group) for c in held}) != 5
        or len({c.group for c in held}) != 5
    ):
        raise ValueError("invalid validation groups")
    snapshots = tt_sparse.training_medians(raw, train, system.nodes)
    loads = {n: median(row[n] for row in snapshots.values()) for n in system.nodes}
    graphs = [
        {(UUID(e["caller"]), UUID(e["callee"])) for e in json.loads(line)["graph"]}
        for line in raw.splitlines()
    ]
    roles = adaptive.profile(loads, graphs)
    return roles, dict(
        system=system.name, fit_incidents=list(map(str, snapshots)), median_cpu=list(loads.values())
    )


def masks(nodes: tuple[UUID, ...], hub: UUID, rng: Random, probability: float) -> dict[str, Mask]:
    """Sample once per incident, before observing any outcomes or acquiring records."""
    return {
        "as-recorded": frozenset(),
        "no-traces": frozenset((n, f) for n in nodes for f in TRACE_FEATURES),
        "hub-cpu-missing": frozenset({(hub, "re1_cpu")}),
        "channel-loss": frozenset(
            (n, f) for n in nodes for f in RE2_FEATURES if rng.random() < probability
        ),
    }


def stress_masks(
    nodes: tuple[UUID, ...], hub: UUID, draws: list[Random], probability: float
) -> dict[str, Mask]:
    if not draws or not 0 <= probability <= 1 or hub not in nodes:
        raise ValueError("invalid stress masks")
    conditions: dict[str, Mask] = {}
    for i, rng in enumerate(draws):
        sample = masks(nodes, hub, rng, probability)
        conditions[f"channels-{i}"] = sample.pop("channel-loss")
        if i == 0:
            conditions.update(sample)
    return conditions


def replay(
    out: Path,
    cfg: Row,
    system: System,
    training: Row,
    fetch: bool,
    *,
    study: Literal[
        "validation", "latency", "loss", "confidence", "corroborate", "stability", "resilience"
    ] = "validation",
    split: Literal["validation", "calibration"] = "validation",
    comparison: Literal["recovery", "guard", "packet", "leaf", "resource"] | None = None,
) -> tuple[list[Case], dict[str, list[Episode]], Row]:
    if split == "calibration" and study not in (
        "confidence",
        "corroborate",
        "stability",
        "resilience",
    ):
        raise ValueError("calibration requires frozen confidence replay")
    folder = out / system.name
    folder.mkdir(exist_ok=True)
    graph_data.verified("cases.parquet", training, fetch)
    train, *_ = transfer.acquire_target(folder, training, system, fetch)
    key = "ob_history_sha256" if system.name == "RE2-OB" else "target_trace_sha256"
    raw = tt_fusion.pinned(folder / "traces.jsonl", cfg[key])
    validation = partition(training, cfg, system)
    tie_rng, mask_rng = Random(cfg["seed"]), Random(cfg["mask_seed"])
    episodes: dict[str, list[Episode]] = {s: [] for s in cfg["scenarios"]}
    arms: tuple[
        Literal[
            "stop",
            "latency",
            "loss",
            "coverage",
            "corroborate",
            "recovery",
            "guard",
            "packet",
            "leaf",
            "resource",
        ],
        ...,
    ]
    if comparison:
        if study != "resilience":
            raise ValueError("recovery requires resilience masks")
        episodes.update({comparison + "-" + s: [] for s in cfg["scenarios"]})
        if comparison == "resource":
            arms = ("leaf", "resource")
        elif comparison == "leaf":
            arms = ("packet", "leaf")
        elif comparison == "packet":
            arms = ("guard", "packet")
        else:
            arms = ("recovery", "guard") if comparison == "guard" else ("corroborate", "recovery")
    elif study in ("stability", "resilience"):
        arms = ("corroborate",)
    elif study == "corroborate":
        arms = ("loss", "corroborate")
    elif study == "confidence":
        arms = ("loss",)
    elif study == "loss":
        arms = ("latency", "loss")
    elif study == "latency":
        arms = ("stop", "latency")
    else:
        arms = ("stop", "coverage")
    draws = (
        [Random(seed + (10000 if split == "calibration" else 0)) for seed in cfg["mask_seeds"]]
        if study == "resilience"
        else []
    )
    audit = []
    with duckdb.connect(config={"threads": 2}) as db:
        _, cases = graph_data.inventory(db, validation, system, split=split)
        roles, fit = history(raw, train, cases, system, split=split)
        graph_data.verify_all(validation, fetch)
        for c in cases:
            order = adaptive.role_order(
                roles, tuple(tie_rng.sample(system.nodes, len(system.nodes)))
            )
            added = coverage.leaves(order, roles, cfg["extra_leaves"])
            required = set(order[:5] + added)
            child = (
                loss.shared_terminal(order, roles)
                if study in ("loss", "confidence", "corroborate", "stability", "resilience")
                else None
            )
            conditions: dict[str, Mask]
            if study == "resilience":
                conditions = stress_masks(system.nodes, order[0], draws, cfg["channel_probability"])
            elif study in ("confidence", "corroborate", "stability"):
                conditions = {"as-recorded": frozenset()}
            else:
                conditions = masks(system.nodes, order[0], mask_rng, cfg["drop_probability"])
            audit.append(
                dict(
                    incident_id=str(c.incident),
                    required=sorted(map(str, required)),
                    missing={
                        s: sorted((str(n), f) for n, f in mask) for s, mask in conditions.items()
                    },
                )
            )
            extra = multimodal.samples(db, c, system) + network.samples(db, c, system)
            if comparison in ("packet", "leaf", "resource"):
                extra += graph_data.backup_samples(db, c, system, memory=comparison == "resource")
            for scenario, mask in conditions.items():
                create = graph_data.broker_factory(
                    db,
                    c,
                    system,
                    extra=extra,
                    network=True,
                    packet=comparison in ("packet", "leaf", "resource"),
                    memory=comparison == "resource",
                    missing=mask,
                    hide_graph=scenario == "no-traces",
                    calibration_stress=study == "resilience" and split == "calibration",
                )
                for arm in arms:
                    name = arm + "-" + scenario if arm == comparison else scenario
                    acquire = network_eval.acquire
                    if arm in ("recovery", "guard", "packet", "leaf", "resource"):
                        from . import recovery

                        acquire = recovery.acquire
                    with (out / name / "traces.jsonl").open("ab") as stream:
                        previous: Episode | None = None
                        for cap in cfg["budgets"]:
                            schedule = Schedule(policy=arm, budget=cap, seed=cfg["seed"])
                            e = acquire(
                                create(cap),
                                c.group,
                                c.fold,
                                schedule,
                                order,
                                stream,
                                cfg,
                                added,
                                child,
                            )
                            if (
                                previous is not None
                                and e.evidence[: previous.schedule.budget] != previous.evidence
                            ):
                                raise ValueError("non-nested validation purchases")
                            observed = {
                                r.query.service_id
                                for r in e.evidence
                                if r.query.feature == "re1_cpu" and r.availability == "observed"
                            }
                            if len(e.evidence) < cap and not required <= observed:
                                raise ValueError("early exit without required CPU")
                            previous = e
                            episodes[name].append(e)
    fit["masks"] = audit
    return cases, episodes, fit


def totals(rows: list[Row]) -> Row:
    fields = (
        "queries",
        "credits",
        "raw_bytes",
        "returned_bytes",
        "top1",
        "top_k",
        "unavailable",
        "failed",
        "abstained",
        "root_queried",
    )
    return dict(
        **{k: sum(r[k] for r in rows) for k in fields},
        mrr=fmean(r["reciprocal_rank"] for r in rows),
        early=sum(r["unspent"] > 0 for r in rows),
        early_errors=sum(r["unspent"] > 0 and not r["top1"] for r in rows),
    )


def summarize(rows: list[Row], cfg: Row) -> Row:
    if len(rows) != 720:
        raise ValueError("incomplete validation")
    effects, metrics, groups = [], [], []
    for system in ("RE2-OB", "RE2-TT"):
        for cap in cfg["budgets"]:
            baseline: dict[str, int] = {}
            for scenario in cfg["scenarios"]:
                cohort = [r for r in rows if r["system"] == system and r["scenario"] == scenario]
                pairs = stopping_eval.pair(cohort, cap, cap, expected=15)
                stop = [r for r, _ in pairs]
                fixed = [c for _, c in pairs]
                if any(r["top1"] != c["top1"] and not r["unspent"] for r, c in pairs):
                    raise ValueError("full replay mismatch")
                key = dict(system=system, cap=cap, scenario=scenario)
                for arm in (fixed, stop):
                    metrics.append(dict(**key, policy=arm[0]["policy"], **totals(arm)))
                current = {r["incident_id"]: r["top1"] for r in stop}
                if scenario == cfg["primary"]:
                    baseline = current
                if baseline.keys() != current.keys():
                    raise ValueError("changed outage cohort")
                effects.append(
                    dict(
                        **key,
                        **stopping_eval.comparison(pairs, cfg),
                        lost_vs_recorded=sum(current[i] < v for i, v in baseline.items()),
                        gained_vs_recorded=sum(current[i] > v for i, v in baseline.items()),
                    )
                )
                for fold in range(5):
                    group = [(r, c) for r, c in pairs if r["fold"] == fold]
                    if len(group) != 3 or len({r["group"] for r, _ in group}) != 1:
                        raise ValueError("split validation repeats")
                    first = group[0][0]
                    groups.append(
                        dict(
                            **key,
                            service=first["service"],
                            fault=first["fault"],
                            hits=sum(r["top1"] for r, _ in group),
                            control_hits=sum(c["top1"] for _, c in group),
                            losses=sum(r["top1"] < c["top1"] for r, c in group),
                            queries=sum(r["queries"] for r, _ in group),
                        )
                    )
    primary = [
        e for e in effects if e["cap"] == cfg["primary_cap"] and e["scenario"] == cfg["primary"]
    ]
    stress = [
        e for e in effects if e["cap"] == cfg["primary_cap"] and e["scenario"] != cfg["primary"]
    ]
    gates = dict(
        primary=sum(e["saved"] for e in primary) > 0 and not any(e["losses"] for e in primary),
        stress=not any(e["losses"] for e in stress)
        and not any(m["early"] for m in metrics if m["scenario"] == "hub-cpu-missing"),
    )
    reference = json.loads(REFERENCE.read_bytes())
    prior = [
        {k: m[k] for k in ("system", "policy", "cap", "queries", "top1")}
        for m in reference["metrics"]
    ]
    return dict(
        metrics=metrics, effects=effects, groups=groups, gates=gates, training_reference=prior
    )


def run_validation(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate validation output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=CONFIG_HASH))
    files = ["eval.json"]
    for scenario in cfg["scenarios"]:
        (out / scenario).mkdir(exist_ok=True)
        for name in ("traces.jsonl", "predictions.jsonl"):
            files.append(f"{scenario}/{name}")
            (out / scenario / name).write_bytes(b"")
    target = transfer.settings()
    fits: list[Row] = []
    rows: list[Row] = []
    replay_s = 0.0
    history_queries = 0
    for system, training in [
        (graph_data.BOUTIQUE, graph_data.settings()),
        (transfer.ticket(target), target),
    ]:
        then = perf_counter()
        cases, episodes, fit = replay(out, cfg, system, training, fetch)
        replay_s += perf_counter() - then
        fits.append(fit)
        history_queries += len(fit["fit_incidents"]) * len(system.nodes)
        files.append(system.name + "/traces.jsonl")
        for scenario, arm in episodes.items():
            scored = stopping_eval.evaluate(out / scenario, cfg, system, cases, arm)
            rows.extend(dict(scenario=scenario, **r) for r in scored)
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        split="validation",
        cases=30,
        trajectories=len(rows),
        queries=sum(r["queries"] for r in rows),
        history_queries=history_queries,
        **summarize(rows, cfg),
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
