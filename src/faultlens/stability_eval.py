"""Paired terminal scoring and query-by-query reversals on pinned Sprint 26 evidence."""

import json
from math import fsum, isclose, log
from pathlib import Path
from statistics import fmean
from time import perf_counter
from uuid import UUID

from . import (
    confidence,
    confidence_eval,
    corroboration,
    network_eval,
    stability,
    tt_baselines,
    validation,
)
from . import corroboration_eval as prior
from .benchmark import Row, paired_interval
from .contracts import digest, encoded
from .folds import Episode
from .graph_data import Case, System
from .report import write_json
from .tabular import rank_margins

CONFIG_HASH = "fe7d7b55ff848d65f34d23478b58febf68359781a39649085cec98f2986cc392"
REFERENCE = Path("docs/examples/corroboration.json")
METHODS = ("original", "stable")


def protocol() -> Row:
    p = Path("configs/stability.json")
    if validation.fingerprint(p) != CONFIG_HASH:
        raise ValueError("stability protocol drift")
    cfg = json.loads(p.read_bytes())
    if (
        cfg["corroboration_sha256"] != prior.CONFIG_HASH
        or validation.fingerprint(REFERENCE) != cfg["corroboration_reference_sha256"]
    ):
        raise ValueError("Sprint 26 reference drift")
    return {**prior.protocol(), **cfg}


def predict(nodes: tuple[UUID, ...], e: Episode, cfg: Row) -> Row:
    if e.failed or not e.evidence or e.schedule.policy != "corroborate":
        raise ValueError("incomplete Sprint 26 evidence")
    raw, revised, limits = stability.compare(
        nodes,
        e.evidence,
        e.graph,
        network_eval.stopping_rule(cfg),
        network_eval.tail_rule(cfg),
        cfg["retained_margin"],
    )
    result = dict(
        incident_id=str(e.incident),
        budget=e.schedule.budget,
        audit_hash=e.audit,
        limits=[v.wire() for v in limits],
    )
    for method, scores in zip(METHODS, (raw, revised), strict=True):
        ranked = rank_margins(nodes, scores)
        result[method] = dict(
            ranking=[str(s.service_id) for s in ranked], logits=[s.logit for s in ranked]
        )
    return result


def evaluate(
    out: Path,
    cfg: Row,
    split: prior.Split,
    system: System,
    cases: list[Case],
    episodes: list[Episode],
    fits: list[Row],
    temps: dict[prior.Key, float],
) -> list[Row]:
    index = {(e.incident, e.schedule.budget): e for e in episodes}
    if len(episodes) != len(index) or set(index) != {
        (c.incident, b) for c in cases for b in cfg["budgets"]
    }:
        raise ValueError("incomplete trajectories")
    rows = []
    with (out / "predictions.jsonl").open("ab") as stream:
        for cap in cfg["budgets"]:
            batch = [index[c.incident, cap] for c in cases]
            predictions = [predict(system.nodes, e, cfg) for e in batch]
            for method in METHODS:
                key = system.name, cap, method
                if split == "validation":
                    sample = [
                        (tuple(p[method]["logits"]), p[method]["ranking"].index(str(c.root)))
                        for p, c in zip(predictions, cases, strict=True)
                    ]
                    temps[key] = confidence.fit_temperature(sample, cfg["temperature_grid"])
                    fits.append(
                        dict(
                            system=system.name,
                            budget=cap,
                            method=method,
                            temperature=temps[key],
                            ids=[str(c.incident) for c in cases],
                            groups=sorted({str(c.group) for c in cases}),
                        )
                    )
                if split == "calibration":
                    fit = next(
                        f for f in fits if (f["system"], f.get("budget"), f.get("method")) == key
                    )
                    if set(fit["groups"]) & {str(c.group) for c in cases} or set(fit["ids"]) & {
                        str(c.incident) for c in cases
                    }:
                        raise ValueError("validation overlap")
                    for p in predictions:
                        item = p[method]
                        item["temperature"] = temps[key]
                        item["probabilities"] = corroboration.smooth(
                            confidence.log_probabilities(item["logits"], temps[key]),
                            cfg["uniform_mass"],
                        )
            for p, e, c in zip(predictions, batch, cases, strict=True):
                stream.write(encoded(dict(split=split, system=system.name, **p)) + b"\n")
                row = dict(
                    split=split,
                    system=system.name,
                    incident_id=str(c.incident),
                    group=str(c.group),
                    budget=cap,
                    audit_hash=e.audit,
                    root=str(c.root),
                    service=system.services[system.nodes.index(c.root)],
                    fault=c.name.split("_")[-2],
                    queries=e.cost.queries,
                    credits=e.cost.credits,
                    returned_bytes=e.cost.returned_bytes,
                    limited=len(p["limits"]),
                )
                for method in METHODS:
                    item = p[method]
                    i = item["ranking"].index(row["root"])
                    prefix = "" if method == "original" else "stable_"
                    row[prefix + "position"] = i + 1
                    row[prefix + "top1"] = int(i == 0)
                    row[prefix + "top_k"] = int(i < 3)
                    row[prefix + "leader"] = item["ranking"][0]
                    if split == "calibration":
                        probs = item["probabilities"]
                        row[method + "_confidence"] = probs[0]
                        row[method + "_nll"] = -log(probs[i])
                        row[method + "_brier"] = fsum(
                            (v - (j == i)) ** 2 for j, v in enumerate(probs)
                        )
                rows.append(row)
    return rows


def transitions(rows: list[Row], cap: int) -> Row:
    a = {r["incident_id"]: r for r in rows if r["budget"] == cap - 1}
    b = {r["incident_id"]: r for r in rows if r["budget"] == cap}
    if (
        not a
        or a.keys() != b.keys()
        or len(a) + len(b) != sum(r["budget"] in (cap - 1, cap) for r in rows)
    ):
        raise ValueError("unpaired caps")
    pairs = [(x, b[k]) for k, x in a.items()]
    for x, y in pairs:
        if y["queries"] - x["queries"] not in (0, 1) or (
            x["queries"] == y["queries"] and any(x[k] != y[k] for k in ("leader", "stable_leader"))
        ):
            raise ValueError("invalid extra purchase")
    result: Row = dict(
        cap=cap, cases=len(a), extra_queries=sum(y["queries"] - x["queries"] for x, y in pairs)
    )
    for name, prefix in (("original", ""), ("stable", "stable_")):
        key = prefix + "top1"
        leader = prefix + "leader"
        result[name] = dict(
            changes=sum(x[leader] != y[leader] for x, y in pairs),
            gains=sum(x[key] < y[key] for x, y in pairs),
            losses=sum(x[key] > y[key] for x, y in pairs),
        )
    return result


def probability(rows: list[Row], cfg: Row, temps: dict[prior.Key, float]) -> list[Row]:
    ref = json.loads(REFERENCE.read_bytes())["reliability"]
    results = []
    for system in sorted({r["system"] for r in rows}):
        for cap in cfg["budgets"]:
            batch = [r for r in rows if r["system"] == system and r["budget"] == cap]
            baseline = next(
                m
                for m in ref
                if m["system"] == system
                and m["budget"] == cap
                and m["policy"] == "corroborate"
                and m["method"] == "smoothed"
            )
            report: Row = dict(system=system, budget=cap)
            for name in METHODS:
                cohort = (
                    [dict(r, top1=r["stable_top1"]) for r in batch] if name == "stable" else batch
                )
                values = {
                    k: fmean(r[name + "_" + k] for r in batch)
                    for k in ("nll", "brier", "confidence")
                }
                report[name] = dict(
                    temperature=temps[system, cap, name],
                    **values,
                    **confidence_eval.reliability(
                        cohort, name, cfg["bins"], cfg["confidence_cuts"]
                    ),
                )
            if not all(
                isclose(report["original"][k], baseline[k], abs_tol=1e-10)
                for k in ("nll", "brier", "confidence", "ece", "temperature")
            ):
                raise ValueError("previous calibration drift")
            means = [
                fmean(r["stable_nll"] - r["original_nll"] for r in batch if r["group"] == g)
                for g in sorted({r["group"] for r in batch})
            ]
            report["nll_delta"] = paired_interval(
                means, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "mean"
            )
            results.append(report)
    return results


def summarize(rows: list[Row], cfg: Row, temps: dict[prior.Key, float]) -> Row:
    if (
        digest(sorted(tuple(r[k] for k in cfg["stability_fields"]) for r in rows))
        != cfg["control_sha256"]
    ):
        raise ValueError("Sprint 26 controls changed")
    metrics = []
    shifts = []
    for split in ("train", "validation", "calibration"):
        cohort = [r for r in rows if r["split"] == split]
        for cap in cfg["budgets"]:
            part = [r for r in cohort if r["budget"] == cap]
            metrics.append(
                dict(
                    split=split,
                    budget=cap,
                    cases=len(part),
                    **{
                        k: sum(r[k] for r in part)
                        for k in (
                            "queries",
                            "credits",
                            "returned_bytes",
                            "limited",
                            "top1",
                            "stable_top1",
                            "top_k",
                            "stable_top_k",
                        )
                    },
                    freeze_at_eight=sum(r["top1"] for r in cohort if r["budget"] == 8),
                    gains=sum(r["stable_top1"] > r["top1"] for r in part),
                    regressions=sum(r["stable_top1"] < r["top1"] for r in part),
                )
            )
            if cap > 8:
                shifts.append(dict(split=split, **transitions(cohort, cap)))
    calibration = [r for r in rows if r["split"] == "calibration"]
    target = [
        r
        for r in calibration
        if r["service"] == "ts-train-service"
        and r["fault"] == "delay"
        and r["budget"] == cfg["primary_cap"]
    ]
    if len(target) != 3:
        raise ValueError("missing Train delay cases")
    return dict(
        metrics=metrics,
        transitions=shifts,
        train_delay=dict(
            before=sum(r["top1"] for r in target),
            after=sum(r["stable_top1"] for r in target),
            cases=len(target),
        ),
        reliability=probability(calibration, cfg, temps),
    )


def run_stability(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate stability output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=CONFIG_HASH))
    files = ["eval.json", "fits.json", "predictions.jsonl"]
    (out / "predictions.jsonl").write_bytes(b"")
    fits: list[Row] = []
    rows: list[Row] = []
    temps: dict[prior.Key, float] = {}
    replay_s = 0.0
    splits: tuple[prior.Split, ...] = ("validation", "calibration", "train")
    for split in splits:
        batches, seconds = prior.acquire(out, cfg, split, fetch, fits, files, "stability")
        replay_s += seconds
        for system, cases, episodes in batches:
            rows.extend(evaluate(out, cfg, split, system, cases, episodes, fits, temps))
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary_cap=cfg["primary_cap"],
        pairs=len(rows),
        **summarize(rows, cfg, temps),
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
