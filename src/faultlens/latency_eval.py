"""Paired latency study with previously inspected validation and training controls."""

import json
from pathlib import Path
from time import perf_counter
from typing import Literal

from . import graph_data, network_eval, stopping_eval, transfer, tt_baselines, validation
from .benchmark import Row
from .contracts import digest
from .folds import Episode
from .report import write_json

CONFIG_HASH = "d100457830d03421f9318d5db338f2a0218481a6cdc077a7d4942bae77b1bdf2"


def protocol() -> Row:
    path = Path("configs/latency.json")
    if validation.fingerprint(path) != CONFIG_HASH:
        raise ValueError("latency protocol drift")
    cfg = json.loads(path.read_bytes())
    if cfg["validation_config_sha256"] != validation.CONFIG_HASH:
        raise ValueError("validation configuration drift")
    return {**validation.protocol(), **cfg}


def compare(rows: list[Row], cfg: Row, split: str) -> Row:
    controls = [r for r in rows if r["policy"] == "stop"]
    train = split == "train"
    key = "training_controls_sha256" if train else "validation_controls_sha256"
    if (
        len(controls) != (270 if train else 360)
        or len(rows) != 2 * len(controls)
        or digest(controls) != cfg[key]
    ):
        raise ValueError("previous stopping controls changed")
    metrics, effects, groups = [], [], []
    for system in ("RE2-OB", "RE2-TT"):
        for scenario in ["as-recorded"] if train else cfg["scenarios"]:
            cohort = [
                r
                for r in rows
                if r["system"] == system and r.get("scenario", "as-recorded") == scenario
            ]
            for cap in cfg["budgets"]:
                pairs = stopping_eval.pair(
                    cohort,
                    cap,
                    cap,
                    expected=45 if train else 15,
                    candidate="latency",
                    reference="stop",
                )
                scope = dict(split=split, system=system, scenario=scenario, cap=cap)
                for arm in ([c for _, c in pairs], [r for r, _ in pairs]):
                    metrics.append(dict(**scope, policy=arm[0]["policy"], **validation.totals(arm)))
                effects.append(
                    dict(
                        **scope,
                        **stopping_eval.comparison(pairs, cfg),
                        lost_coverage=sum(r["root_queried"] < c["root_queried"] for r, c in pairs),
                    )
                )
                for service, fault in sorted({(r["service"], r["fault"]) for r, _ in pairs}):
                    part = [
                        (r, c) for r, c in pairs if (r["service"], r["fault"]) == (service, fault)
                    ]
                    if len(part) != 3:
                        raise ValueError("incomplete service and fault group")
                    groups.append(
                        dict(
                            **scope,
                            service=service,
                            fault=fault,
                            hits=sum(r["top1"] for r, _ in part),
                            control_hits=sum(c["top1"] for _, c in part),
                            losses=sum(r["top1"] < c["top1"] for r, c in part),
                        )
                    )
    return dict(metrics=metrics, effects=effects, groups=groups)


def check_prefix(episodes: list[Episode], reference: str = "stop", length: int = 6) -> None:
    base = {(e.incident, e.schedule.budget): e for e in episodes if e.schedule.policy == reference}
    for e in episodes:
        prior = base[e.incident, e.schedule.budget]
        if e.evidence[:length] != prior.evidence[:length] or len(e.evidence) < min(6, length):
            raise ValueError("changed initial evidence")


def replay_split(
    out: Path, cfg: Row, split: str, fetch: bool, study: Literal["latency", "loss"]
) -> tuple[list[Row], list[Row], list[str], float]:
    target = transfer.settings()
    tail = network_eval.tail_rule(cfg) if study == "loss" else None
    files: list[str] = []
    fits: list[Row] = []
    replay_s = 0.0
    directory = out / split
    train = split == "train"
    for folder in [directory] if train else [directory / s for s in cfg["scenarios"]]:
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("traces.jsonl", "predictions.jsonl"):
            (folder / name).write_bytes(b"")
            files.append((folder / name).relative_to(out).as_posix())
    sample: list[Row] = []
    for system, training in [
        (graph_data.BOUTIQUE, graph_data.settings()),
        (transfer.ticket(target), target),
    ]:
        then = perf_counter()
        if train:
            cases, episodes, profiles = network_eval.replay(
                directory, cfg, system, training, fetch, study=study
            )
            by_scenario = {"as-recorded": episodes}
        else:
            cases, by_scenario, fit = validation.replay(
                directory, cfg, system, training, fetch, study=study
            )
            profiles = [fit]
        replay_s += perf_counter() - then
        files.append(f"{split}/{system.name}/traces.jsonl")
        fits.extend(dict(split=split, **p) for p in profiles)
        for scenario, batch in by_scenario.items():
            check_prefix(batch, "latency" if tail else "stop", 7 if tail else 6)
            folder = directory if train else directory / scenario
            scored = stopping_eval.score_paid(folder, cfg, system, cases, batch, tail=tail)
            sample.extend(scored if train else [dict(scenario=scenario, **r) for r in scored])
    return sample, fits, files, replay_s


def run_latency(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate latency output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=CONFIG_HASH))
    files = ["eval.json"]
    target = transfer.settings()
    fits: list[Row] = []
    rows: list[Row] = []
    combined: dict[str, list[Row]] = {"effects": [], "metrics": [], "groups": []}
    replay_s = 0.0
    for split in ("train", "validation"):
        sample, profiles, paths, seconds = replay_split(out, cfg, split, fetch, "latency")
        fits.extend(profiles)
        files.extend(paths)
        replay_s += seconds
        summary = compare(sample, cfg, split)
        for name in combined:
            combined[name].extend(summary[name])
        rows.extend(dict({"scenario": "as-recorded"}, split=split, **r) for r in sample)
    primary = [
        g
        for g in combined["groups"]
        if g["split"] == "validation"
        and g["scenario"] == "as-recorded"
        and g["cap"] == cfg["primary_cap"]
        and g["fault"] == "delay"
        and g["service"] in ("recommendationservice", "ts-travel-service")
    ]
    if len(primary) != 2:
        raise ValueError("missing target delay groups")
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary=cfg["primary"],
        target_hits=sum(g["hits"] for g in primary),
        target_control_hits=sum(g["control_hits"] for g in primary),
        trajectories=len(rows),
        queries=sum(r["queries"] for r in rows),
        history_queries=2 * 45 * (len(graph_data.BOUTIQUE.nodes) + len(target["services"])),
        **combined,
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
