"""Paired replay of Sprint 25 controls and corroborating probes on inspected RE2 cohorts."""

import json
from math import fsum, isclose, log
from pathlib import Path
from statistics import fmean
from time import perf_counter
from typing import Literal

from . import (
    confidence,
    corroboration,
    crossfit,
    graph_data,
    loss,
    network_eval,
    stopping,
    transfer,
    tt_baselines,
    validation,
)
from . import confidence_eval as prior
from .benchmark import Row, paired_interval
from .contracts import digest, encoded
from .folds import Episode
from .graph_data import Case, System
from .report import write_json

CONFIG_HASH = "86f338bf758ae341fd9df13e5f9732e6413b5fb160b013be7c8a3e13902ce533"
REFERENCE = Path("docs/examples/confidence.json")
type Split = Literal["train", "validation", "calibration"]
type Key = tuple[str, int, str]
POLICIES = ("loss", "corroborate")


def protocol() -> Row:
    p = Path("configs/corroboration.json")
    if validation.fingerprint(p) != CONFIG_HASH:
        raise ValueError("corroboration protocol drift")
    cfg = json.loads(p.read_bytes())
    if cfg["confidence_config_sha256"] != prior.CONFIG_HASH or cfg[
        "reference_sha256"
    ] != validation.fingerprint(REFERENCE):
        raise ValueError("Sprint 25 reference drift")
    return {**prior.protocol(), **cfg}


def rank(system: System, e: Episode, cfg: Row) -> tuple[Row, tuple[float, ...]]:
    base = stopping.scores(system.nodes, e.evidence, network_eval.stopping_rule(cfg))[1]
    tail = network_eval.tail_rule(cfg)
    scores = loss.adjust(system.nodes, e.evidence, base, tail)
    if e.schedule.policy == "corroborate":
        scores = corroboration.adjust(system.nodes, e.evidence, scores, tail)
    d = crossfit.predictions(e, {"terminal": scores}, methods=("terminal",), nodes=system.nodes)[0]
    if len(d.ranking) != len(system.nodes):
        raise ValueError("incomplete ranking")
    prediction = dict(
        incident_id=str(d.incident_id),
        audit_hash=d.audit_hash,
        system=system.name,
        policy=e.schedule.policy,
        budget=e.schedule.budget,
        ranking=[str(v.service_id) for v in d.ranking],
        logits=[v.logit for v in d.ranking],
    )
    return prediction, tuple(v.logit for v in d.ranking)


def evaluate(
    out: Path,
    cfg: Row,
    split: Split,
    system: System,
    cases: list[Case],
    episodes: list[Episode],
    temps: dict[Key, float],
    fits: list[Row],
) -> list[Row]:
    labels = {c.incident: c for c in cases}
    control = {(e.incident, e.schedule.budget): e for e in episodes if e.schedule.policy == "loss"}
    if len(control) != len(cases) * 3 or len(episodes) != 2 * len(control):
        raise ValueError("incomplete policy pairs")
    records = []
    with (out / "predictions.jsonl").open("ab") as stream:
        for policy in POLICIES:
            for cap in cfg["budgets"]:
                batch = [
                    e for e in episodes if e.schedule.policy == policy and e.schedule.budget == cap
                ]
                if {e.incident for e in batch} != labels.keys() or len(batch) != len(cases):
                    raise ValueError("unmatched incident")
                key = system.name, cap, policy
                ranked = [rank(system, e, cfg) for e in batch]
                targets = [
                    p["ranking"].index(str(labels[e.incident].root))
                    for (p, _), e in zip(ranked, batch, strict=True)
                ]
                if split == "validation":
                    sample = [(x, i) for (_, x), i in zip(ranked, targets, strict=True)]
                    temps[key] = confidence.fit_temperature(sample, cfg["temperature_grid"])
                    fits.append(
                        dict(
                            system=system.name,
                            budget=cap,
                            policy=policy,
                            temperature=temps[key],
                            temperature_ids=[str(e.incident) for e in batch],
                            groups=sorted({str(e.group) for e in batch}),
                        )
                    )
                if split == "calibration":
                    fit = next(
                        f for f in fits if (f["system"], f.get("budget"), f.get("policy")) == key
                    )
                    if set(fit["groups"]) & {str(e.group) for e in batch} or set(
                        fit["temperature_ids"]
                    ) & {str(e.incident) for e in batch}:
                        raise ValueError("temperature fit overlap")
                for (p, x), i, e in zip(ranked, targets, batch, strict=True):
                    old = control[e.incident, cap]
                    if (
                        old.evidence[:7] != e.evidence[:7]
                        or e.cost.credits != e.cost.queries
                        or e.cost.queries > cap
                    ):
                        raise ValueError("changed prefix or invalid cost")
                    c = labels[e.incident]
                    row = dict(
                        split=split,
                        incident_id=str(e.incident),
                        system=system.name,
                        group=str(e.group),
                        budget=cap,
                        policy=policy,
                        audit_hash=e.audit,
                        top1=int(i == 0),
                        top_k=int(i < 3),
                        position=i + 1,
                        root=str(c.root),
                        service=system.services[system.nodes.index(c.root)],
                        fault=c.name.split("_")[-2],
                        changed=int(old.evidence != e.evidence),
                        queries=e.cost.queries,
                        credits=e.cost.credits,
                        returned_bytes=e.cost.returned_bytes,
                    )
                    if split == "calibration":
                        logs = confidence.log_probabilities(x, temps[key])
                        p["temperature"] = temps[key]
                        for name, mass in [("scaled", 0.0), ("smoothed", cfg["uniform_mass"])]:
                            probs = corroboration.smooth(logs, mass)
                            p[name] = probs
                            row[name + "_confidence"] = probs[0]
                            row[name + "_brier"] = fsum(
                                (v - (j == i)) ** 2 for j, v in enumerate(probs)
                            )
                            row[name + "_nll"] = -log(probs[i]) if mass else -logs[i]
                    stream.write(encoded(dict(split=split, **p)) + b"\n")
                    records.append(row)
    return records


def acquire(
    out: Path,
    cfg: Row,
    split: Split,
    fetch: bool,
    fits: list[Row],
    files: list[str],
    study: Literal["corroborate", "stability"],
) -> tuple[list[tuple[System, list[Case], list[Episode]]], float]:
    directory = out / split
    trace = (
        directory / "traces.jsonl"
        if split == "train"
        else directory / "as-recorded" / "traces.jsonl"
    )
    trace.parent.mkdir(parents=True, exist_ok=True)
    trace.write_bytes(b"")
    files.append(trace.relative_to(out).as_posix())
    if split == "calibration":
        cfg = {**cfg, "files": cfg["calibration_files"]}
    tt = transfer.settings()
    batches = []
    seconds = 0.0
    for system, training in [
        (graph_data.BOUTIQUE, graph_data.settings()),
        (transfer.ticket(tt), tt),
    ]:
        start = perf_counter()
        if split == "train":
            cases, episodes, profiles = network_eval.replay(
                directory, cfg, system, training, fetch, study=study
            )
        else:
            cases, by_scenario, fit = validation.replay(
                directory, cfg, system, training, fetch, study=study, split=split
            )
            episodes = by_scenario["as-recorded"]
            profiles = [fit]
        seconds += perf_counter() - start
        fits.extend(dict(**f, split=split) for f in profiles)
        files.append(f"{split}/{system.name}/traces.jsonl")
        batches.append((system, cases, episodes))
    return batches, seconds


def replay(
    out: Path,
    cfg: Row,
    split: Split,
    fetch: bool,
    temps: dict[Key, float],
    fits: list[Row],
    files: list[str],
) -> tuple[list[Row], float]:
    batches, seconds = acquire(out, cfg, split, fetch, fits, files, "corroborate")
    rows = []
    for system, cases, episodes in batches:
        rows.extend(evaluate(out, cfg, split, system, cases, episodes, temps, fits))
    controls = sorted(
        tuple(r[k] for k in cfg["control_fields"]) for r in rows if r["policy"] == "loss"
    )
    if digest(controls) != cfg["controls"][split]:
        raise ValueError("previous controls changed")
    return rows, seconds


def summarize(rows: list[Row], cfg: Row, temps: dict[Key, float]) -> Row:
    reference = json.loads(REFERENCE.read_bytes())["metrics"]
    metrics = []
    changes = []
    reliability = []
    targets = []
    for split in ("train", "validation", "calibration"):
        for system in ("RE2-OB", "RE2-TT"):
            for cap in cfg["budgets"]:
                scope = dict(split=split, system=system, budget=cap)
                cohort = [r for r in rows if all(r[k] == v for k, v in scope.items())]
                a, b = ([r for r in cohort if r["policy"] == policy] for policy in POLICIES)
                pairs = list(zip(a, b, strict=True))
                if not pairs or any(x["incident_id"] != y["incident_id"] for x, y in pairs):
                    raise ValueError("unpaired scores")
                for arm in (a, b):
                    metrics.append(
                        dict(
                            **scope,
                            policy=arm[0]["policy"],
                            cases=len(arm),
                            **{
                                k: sum(r[k] for r in arm)
                                for k in (
                                    "queries",
                                    "credits",
                                    "returned_bytes",
                                    "top1",
                                    "top_k",
                                    "changed",
                                )
                            },
                        )
                    )
                changes.append(
                    dict(
                        **scope,
                        gains=sum(x["top1"] < y["top1"] for x, y in pairs),
                        regressions=sum(x["top1"] > y["top1"] for x, y in pairs),
                    )
                )
                for service, fault in sorted({(r["service"], r["fault"]) for r in a}):
                    group = [
                        (x, y) for x, y in pairs if (x["service"], x["fault"]) == (service, fault)
                    ]
                    if any(y["changed"] or x["top1"] != y["top1"] for x, y in group):
                        targets.append(
                            dict(
                                **scope,
                                service=service,
                                fault=fault,
                                before=sum(x["top1"] for x, y in group),
                                after=sum(y["top1"] for x, y in group),
                            )
                        )
                if split != "calibration":
                    continue
                for arm in (a, b):
                    policy = arm[0]["policy"]
                    for method in ("scaled", "smoothed"):
                        report = prior.reliability(arm, method, cfg["bins"], cfg["confidence_cuts"])
                        vals = {
                            k: fmean(r[method + "_" + k] for r in arm)
                            for k in ("nll", "brier", "confidence")
                        }
                        t = temps[system, cap, policy]
                        if policy == "loss" and method == "scaled":
                            prior_row = next(
                                r for r in reference if r["system"] == system and r["budget"] == cap
                            )
                            if t != prior_row["temperature"] or any(
                                not isclose(v, prior_row["scaled_" + k], abs_tol=1e-10)
                                for k, v in vals.items()
                            ):
                                raise ValueError("Sprint 25 probability mismatch")
                        reliability.append(
                            dict(
                                system=system,
                                budget=cap,
                                policy=policy,
                                method=method,
                                temperature=t,
                                **vals,
                                **report,
                            )
                        )
                for key in ("nll", "brier"):
                    means = [
                        fmean(
                            y["smoothed_" + key] - x["scaled_" + key]
                            for x, y in pairs
                            if x["group"] == g
                        )
                        for g in sorted({r["group"] for r in a})
                    ]
                    changes[-1][key + "_delta"] = paired_interval(
                        means, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "mean"
                    )
    return dict(metrics=metrics, changes=changes, reliability=reliability, affected_groups=targets)


def run_corroboration(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate corroboration output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=CONFIG_HASH))
    files = ["eval.json", "fits.json", "predictions.jsonl"]
    (out / "predictions.jsonl").write_bytes(b"")
    fits: list[Row] = []
    rows: list[Row] = []
    temps: dict[Key, float] = {}
    replay_s = 0.0
    splits: tuple[Split, ...] = ("validation", "calibration", "train")
    for split in splits:
        batch, seconds = replay(out, cfg, split, fetch, temps, fits, files)
        replay_s += seconds
        rows.extend(batch)
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        uniform_mass=cfg["uniform_mass"],
        primary_cap=cfg["primary_cap"],
        pairs=len(rows) // 2,
        **summarize(rows, cfg, temps),
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
