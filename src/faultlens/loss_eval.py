"""Paired purchase and terminal ranking ablations on inspected RE2 cohorts."""

import json
from pathlib import Path
from time import perf_counter

from . import graph_data, latency_eval, stopping_eval, transfer, tt_baselines, validation
from .benchmark import Row
from .contracts import digest
from .report import write_json

CONFIG_HASH = "3963f690d897638d3600a13d997c3ad0180f503b9cc73aee2db4cd1c94447b48"


def protocol() -> Row:
    path = Path("configs/loss.json")
    if validation.fingerprint(path) != CONFIG_HASH:
        raise ValueError("loss protocol drift")
    cfg = json.loads(path.read_bytes())
    if cfg["latency_config_sha256"] != latency_eval.CONFIG_HASH:
        raise ValueError("latency configuration drift")
    return {**latency_eval.protocol(), **cfg}


def summarize(rows: list[Row], cfg: Row) -> Row:
    paid = [r for r in rows if r["method"] == "with-burst"]
    controls = [r for r in paid if r["policy"] == "latency"]
    if len(controls) != 630 or digest(controls) != cfg["latency_controls_sha256"]:
        raise ValueError("Sprint 23 controls changed")

    def key(r: Row) -> tuple[str, str, str]:
        return r["split"], r["scenario"], r["audit_hash"]

    revised = {key(r): r for r in rows if r["method"] == "with-tail"}
    if (
        len(rows) != 2520
        or len(paid) != 1260
        or len(revised) != 1260
        or revised.keys() != {key(r) for r in paid}
    ):
        raise ValueError("missing paired predictions")
    for r in paid:
        other = revised[key(r)]
        if any(
            r[k] != other[k]
            for k in (
                "incident_id",
                "system",
                "group",
                "fold",
                "policy",
                "budget",
                "seed",
                "service",
                "fault",
                "credits",
                "queries",
                "returned_bytes",
                "raw_bytes",
            )
        ):
            raise ValueError("changed scoring scope")
    metrics, effects, groups = [], [], []
    for split in ("train", "validation"):
        train = split == "train"
        for system in ("RE2-OB", "RE2-TT"):
            for scenario in ["as-recorded"] if train else cfg["scenarios"]:
                sample = [
                    r
                    for r in paid
                    if (r["split"], r["system"], r["scenario"]) == (split, system, scenario)
                ]
                for cap in cfg["budgets"]:
                    scope = dict(split=split, system=system, scenario=scenario, cap=cap)
                    pairs = stopping_eval.pair(
                        sample,
                        cap,
                        cap,
                        expected=45 if train else 15,
                        candidate="loss",
                        reference="latency",
                    )
                    probes = [r for r, _ in pairs]
                    control = [c for _, c in pairs]
                    tail = [revised[key(c)] for c in control]
                    both = [revised[key(r)] for r in probes]
                    for arm, part in (
                        ("sprint23", control),
                        ("tail", tail),
                        ("probes", probes),
                        ("both", both),
                    ):
                        metrics.append(dict(**scope, arm=arm, **validation.totals(part)))
                    matched = list(zip(both, control, strict=True))
                    effects.append(
                        dict(
                            **scope,
                            **stopping_eval.comparison(matched, cfg),
                            lost_coverage=sum(
                                r["root_queried"] < c["root_queried"] for r, c in matched
                            ),
                            changed_cost=sum(r["queries"] != c["queries"] for r, c in matched),
                        )
                    )
                    for service, fault in sorted({(r["service"], r["fault"]) for r in both}):
                        subset = [
                            (r, c)
                            for r, c in matched
                            if (r["service"], r["fault"]) == (service, fault)
                        ]
                        if len(subset) != 3:
                            raise ValueError("incomplete fault group")
                        hits = sum(r["top1"] for r, _ in subset)
                        prior = sum(c["top1"] for _, c in subset)
                        losses = sum(r["top1"] < c["top1"] for r, c in subset)
                        if hits != prior or losses or fault == "loss":
                            groups.append(
                                dict(
                                    **scope,
                                    service=service,
                                    fault=fault,
                                    hits=hits,
                                    control_hits=prior,
                                    losses=losses,
                                )
                            )
    targets = [
        g
        for g in groups
        if g["scenario"] == "as-recorded"
        and g["fault"] == "loss"
        and (g["split"], g["service"], g["cap"])
        in (("train", "productcatalogservice", 10), ("validation", "ts-auth-service", 9))
    ]
    if len(targets) != 2:
        raise ValueError("missing packet loss groups")
    return dict(
        trajectories=len(paid),
        predictions=len(rows),
        queries=sum(r["queries"] for r in paid),
        metrics=metrics,
        effects=effects,
        targets=targets,
        loss_and_changed_groups=groups,
    )


def run_loss(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate loss output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=CONFIG_HASH))
    files = ["eval.json"]
    rows: list[Row] = []
    fits: list[Row] = []
    replay_s = 0.0
    for split in ("train", "validation"):
        sample, profiles, paths, seconds = latency_eval.replay_split(out, cfg, split, fetch, "loss")
        rows.extend(dict({"scenario": "as-recorded"}, split=split, **r) for r in sample)
        fits.extend(profiles)
        files.extend(paths)
        replay_s += seconds
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary=cfg["primary"],
        history_queries=2
        * 45
        * (len(graph_data.BOUTIQUE.nodes) + len(transfer.settings()["services"])),
        **summarize(rows, cfg),
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
