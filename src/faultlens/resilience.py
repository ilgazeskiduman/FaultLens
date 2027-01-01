"""Frozen RE2 robustness audit. Alternative graph views share a single paid trace."""

import json
from dataclasses import replace
from math import log
from pathlib import Path
from statistics import fmean
from time import perf_counter
from typing import BinaryIO

from . import (
    confidence,
    corroboration,
    delay_stress,
    graph_data,
    transfer,
    tt_baselines,
    validation,
)
from . import stability_eval as prior
from .benchmark import Row, paired_interval
from .contracts import DependencyEdge, digest, encoded
from .folds import Episode
from .graph_data import Case, System
from .report import write_json

CONFIG_HASH = "0eae14c6782d8d033aee5fb2a43fc340db2a22406750cc70a1fe1631859742d8"
REFERENCE = Path("docs/examples/stability.json")
FIXED = ("as-recorded", "no-graph", "hub-cpu-missing", "no-traces")
RANDOM = ("edge-loss", "channel-loss", "joint-loss")


def protocol() -> Row:
    p = Path("configs/resilience.json")
    if validation.fingerprint(p) != CONFIG_HASH:
        raise ValueError("resilience protocol drift")
    cfg = json.loads(p.read_bytes())
    if (
        cfg["stability_sha256"] != prior.CONFIG_HASH
        or validation.fingerprint(REFERENCE) != cfg["stability_reference_sha256"]
        or any(
            validation.fingerprint(Path(__file__).with_name(k + ".py")) != v
            for k, v in cfg["frozen_sha256"].items()
        )
    ):
        raise ValueError("frozen policy or results changed")
    names = [
        "as-recorded",
        "hub-cpu-missing",
        "no-traces",
        *[f"channels-{i}" for i in range(len(cfg["mask_seeds"]))],
    ]
    return {**prior.protocol(), **cfg, "scenarios": names}


def thin(e: Episode, seed: int, probability: float) -> tuple[DependencyEdge, ...]:
    """Pair masks across budgets and randomized outages, independent of edge order."""
    if not 0 <= probability <= 1:
        raise ValueError("invalid edge probability")
    cutoff = int(probability * 2**64)
    return tuple(
        edge
        for edge in e.graph
        if int(digest([seed, str(e.incident), str(edge.caller), str(edge.callee)])[:16], 16)
        >= cutoff
    )


def views(e: Episode, source: str, cfg: Row) -> list[tuple[str, int, Episode]]:
    seeds: list[int] = cfg["mask_seeds"]
    if source.startswith("channels-"):
        seed = seeds[int(source.split("-")[1])]
        return [
            ("channel-loss", seed, e),
            ("joint-loss", seed, replace(e, graph=thin(e, seed, cfg["edge_probability"]))),
        ]
    result = [(source, 0, e)]
    if source == "as-recorded":
        result.append(("no-graph", 0, replace(e, graph=())))
        result.extend(
            ("edge-loss", seed, replace(e, graph=thin(e, seed, cfg["edge_probability"])))
            for seed in seeds
        )
    return result


def score(
    stream: BinaryIO,
    cfg: Row,
    system: System,
    c: Case,
    e: Episode,
    scenario: str,
    seed: int,
    source: str,
    temperatures: Row,
) -> Row:
    p = prior.predict(system.nodes, e, cfg)
    p.update(
        source=source,
        scenario=scenario,
        seed=seed,
        split=c.split,
        system=system.name,
        visible_edges=[(str(v.caller), str(v.callee)) for v in e.graph],
    )
    row = dict(
        system=system.name,
        split=c.split,
        incident_id=str(e.incident),
        group=str(c.group),
        budget=e.schedule.budget,
        source=source,
        scenario=scenario,
        seed=seed,
        audit_hash=e.audit,
        edges=len(e.graph),
        limited=len(p["limits"]),
        queries=e.cost.queries,
        credits=e.cost.credits,
        returned_bytes=e.cost.returned_bytes,
        unavailable=sum(r.availability == "unavailable" for r in e.evidence),
    )
    for name in prior.METHODS:
        item = p[name]
        if c.split == "calibration":
            t = temperatures[name]["temperature"]
            probs = corroboration.smooth(
                confidence.log_probabilities(item["logits"], t), cfg["uniform_mass"]
            )
            item.update(temperature=t, probabilities=probs)
    stream.write(encoded(p) + b"\n")
    # Join truth only after writing the two shared-evidence predictions.
    row["root"] = str(c.root)
    for name in prior.METHODS:
        item = p[name]
        prefix = "" if name == "original" else "stable_"
        i = item["ranking"].index(row["root"])
        tie = item["logits"][0] == item["logits"][1]
        row[prefix + "position"] = i + 1
        row[prefix + "tie"] = int(tie)
        row[prefix + "top1"] = int(i == 0 and not tie)
        row[prefix + "leader"] = None if tie else item["ranking"][0]
        row[prefix + "top3"] = int(i < 3 and not tie)
        if c.split == "calibration":
            row[prefix + "nll"] = -log(item["probabilities"][i])
            row[prefix + "high_error"] = int(i != 0 and item["probabilities"][0] >= 0.9)
            row[prefix + "accepted"] = int(item["probabilities"][0] >= 0.9)
    return row


def summarize(rows: list[Row], cfg: Row) -> Row:
    baseline = [r for r in rows if r["scenario"] == "as-recorded"]
    if (
        digest(sorted(tuple(r[k] for k in cfg["resilience_fields"]) for r in baseline))
        != cfg["resilience_controls"]
    ):
        raise ValueError("Sprint 27 replay changed")
    by_key = {(r["incident_id"], r["budget"]): r for r in baseline}
    metrics = []
    changes = []
    for split in ("validation", "calibration"):
        for scenario in (*FIXED, *RANDOM):
            seeds = cfg["mask_seeds"] if scenario in RANDOM else [0]
            cohort = [r for r in rows if r["split"] == split and r["scenario"] == scenario]
            for cap in cfg["budgets"]:
                part = [r for r in cohort if r["budget"] == cap]
                ids = {r["incident_id"] for r in part}
                if (
                    len(ids) != 30
                    or len(part) != 30 * len(seeds)
                    or {(r["incident_id"], r["seed"]) for r in part}
                    != {(i, s) for i in ids for s in seeds}
                ):
                    raise ValueError("incomplete stress cohort")
                clean = [by_key[r["incident_id"], cap] for r in part]
                pairs = list(zip(part, clean, strict=True))
                per_seed = [sum(r["stable_top1"] for r in part if r["seed"] == s) for s in seeds]
                metric: Row = dict(
                    split=split,
                    scenario=scenario,
                    budget=cap,
                    cases=len(ids),
                    draws=len(seeds),
                    observations=len(part),
                    min_hits=min(per_seed),
                    max_hits=max(per_seed),
                    losses=sum(r["stable_top1"] < ref["stable_top1"] for r, ref in pairs),
                    gains=sum(r["stable_top1"] > ref["stable_top1"] for r, ref in pairs),
                    **{
                        k: sum(r[k] for r in part)
                        for k in (
                            "queries",
                            "credits",
                            "returned_bytes",
                            "unavailable",
                            "edges",
                            "limited",
                            "top1",
                            "stable_top1",
                            "stable_top3",
                            "stable_tie",
                        )
                    },
                )
                if split == "calibration":
                    metric.update(
                        nll=fmean(r["stable_nll"] for r in part),
                        high_errors=sum(r["stable_high_error"] for r in part),
                        accepted=sum(r["stable_accepted"] for r in part),
                    )
                metrics.append(metric)
                groups = sorted({r["group"] for r in part})
                means = [
                    fmean(
                        r["stable_top1"] - ref["stable_top1"] for r, ref in pairs if r["group"] == g
                    )
                    for g in groups
                ]
                change: Row = dict(
                    split=split,
                    scenario=scenario,
                    budget=cap,
                    per_seed_hits=per_seed,
                    delta=paired_interval(
                        means, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "mean"
                    ),
                    by_system=[
                        dict(
                            system=s,
                            hits=sum(r["stable_top1"] for r in part if r["system"] == s),
                            total=sum(r["system"] == s for r in part),
                        )
                        for s in ("RE2-OB", "RE2-TT")
                    ],
                )
                if cap > 8:
                    change["transitions"] = [
                        prior.transitions([r for r in cohort if r["seed"] == s], cap) for s in seeds
                    ]
                changes.append(change)
    return dict(
        metrics=metrics, changes=changes, recorded_controls=len(baseline), scored_views=len(rows)
    )


def run_resilience(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate resilience output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=CONFIG_HASH))
    files = ["eval.json", "predictions.jsonl", "fits.json", "synthetic.jsonl"]
    ref = json.loads(REFERENCE.read_bytes())
    temperatures = {(r["system"], r["budget"]): r for r in ref["reliability"]}
    rows: list[Row] = []
    fits = []
    replay_s = 0.0
    tt = transfer.settings()
    with (out / "predictions.jsonl").open("wb") as stream:
        for split in ("validation", "calibration"):
            directory = out / split
            for source in cfg["scenarios"]:
                trace = directory / source / "traces.jsonl"
                trace.parent.mkdir(exist_ok=True, parents=True)
                trace.write_bytes(b"")
                files.append(trace.relative_to(out).as_posix())
            selection = cfg if split == "validation" else {**cfg, "files": cfg["calibration_files"]}
            for system, training in [
                (graph_data.BOUTIQUE, graph_data.settings()),
                (transfer.ticket(tt), tt),
            ]:
                then = perf_counter()
                cases, batches, fit = validation.replay(
                    directory,
                    selection,
                    system,
                    training,
                    fetch,
                    study="resilience",
                    split="validation" if split == "validation" else "calibration",
                )
                replay_s += perf_counter() - then
                fits.append(dict(split=split, **fit))
                files.append(f"{split}/{system.name}/traces.jsonl")
                labels = {c.incident: c for c in cases}
                for source, batch in batches.items():
                    for episode in batch:
                        for scenario, seed, view in views(episode, source, cfg):
                            rows.append(
                                score(
                                    stream,
                                    cfg,
                                    system,
                                    labels[view.incident],
                                    view,
                                    scenario,
                                    seed,
                                    source,
                                    temperatures[system.name, view.schedule.budget],
                                )
                            )
    paid = [r for r in rows if r["scenario"] not in ("edge-loss", "joint-loss", "no-graph")]
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary_cap=cfg["primary_cap"],
        acquisitions=len(paid),
        queries=sum(r["queries"] for r in paid),
        synthetic=delay_stress.run(out, cfg),
        **summarize(rows, cfg),
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
