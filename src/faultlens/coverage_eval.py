"""Paired coverage and burst scoring on the Sprint 19 training cases."""

import hashlib
import json
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter
from uuid import UUID

from . import (
    adaptive,
    coverage,
    graph_data,
    network_eval,
    transfer,
    tt_adaptive,
    tt_baselines,
    tt_sparse,
)
from .benchmark import Row, paired_interval
from .contracts import digest
from .graph_data import Case, System
from .plot import interval_chart
from .report import write_json

CONFIG_HASH = "aa98a13c35136fae7753c804d00d4e4a62d408f6bc65786e7c046d935bb80e86"


def protocol() -> Row:
    raw = Path("configs/coverage.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("coverage protocol drift")
    cfg = json.loads(raw)
    if cfg["network_config_sha256"] != network_eval.CONFIG_HASH:
        raise ValueError("network protocol drift")
    return {**network_eval.protocol(), **cfg}


def stress(raw: bytes, cases: list[Case], system: System, cfg: Row) -> Row:
    """Thin historical edges only. Count selected roots after fixing the CPU sets."""
    loads, _ = tt_sparse.load_profiles(raw, cases, system.nodes)
    graphs = [
        sorted((UUID(e["caller"]), UUID(e["callee"])) for e in json.loads(line)["graph"])
        for line in raw.splitlines()
    ]
    runs = []
    for seed in range(cfg["stress_seeds"]):
        rng = Random(seed)
        thinned = [{e for e in g if rng.random() >= cfg["edge_dropout"]} for g in graphs]
        profiles = {
            k: adaptive.profile(
                loads[k], [g for c, g in zip(cases, thinned, strict=True) if c.fold != k]
            )
            for k in loads
        }
        ties = Random(cfg["seed"])
        selected = {}
        for case in cases:
            profile = profiles[case.fold]
            order = adaptive.role_order(
                profile, tuple(ties.sample(system.nodes, len(system.nodes)))
            )
            added = coverage.leaves(order, profile, cfg["extra_leaves"])
            selected[case.incident] = (order[:5], order[:5] + added)
        rates = {}
        for i, arm in enumerate(("network", "coverage")):
            rates[arm] = sum(c.root in selected[c.incident][i] for c in cases)
            if system.name == "RE2-OB":
                email = system.nodes[system.services.index("emailservice")]
                rates[arm + "_email"] = sum(
                    c.root in selected[c.incident][i] for c in cases if c.root == email
                )
        runs.append(dict(seed=seed, **rates))
    return dict(system=system.name, dropout=cfg["edge_dropout"], runs=runs)


def summarize(rows: list[Row], cfg: Row) -> Row:
    controls = [r for r in rows if r["policy"] == "network"]
    projection = sorted(
        (
            r["incident_id"],
            r["budget"],
            r["audit_hash"],
            r["top1"],
            r["top_k"],
            r["reciprocal_rank"],
        )
        for r in controls
    )
    if len(projection) != 270 or digest(projection) != cfg["network_projection_sha256"]:
        raise ValueError("Sprint 19 Network mismatch")
    metrics, services, effects = [], [], []
    primary = {}
    for system in ("RE2-OB", "RE2-TT"):
        for budget in cfg["budgets"]:
            cohort = [r for r in rows if r["system"] == system and r["budget"] == budget]
            prior = [r for r in cohort if r["policy"] == "network"]
            if len(cohort) != 135 or len({r["incident_id"] for r in prior}) != 45:
                raise ValueError("incomplete coverage comparison")
            for variant, arm, method in (
                ("network", "network", "with-gap"),
                ("selection", "coverage", "with-gap"),
                ("burst", "coverage", "with-burst"),
            ):
                sample = [r for r in cohort if r["policy"] == arm and r["method"] == method]
                pairs = tt_adaptive.paired(sample, prior, methods=(method, "with-gap"))
                key = dict(system=system, budget=budget, variant=variant)
                metrics.append(
                    {
                        **key,
                        **{
                            f: sum(r[f] for r in sample)
                            for f in (
                                "top1",
                                "top_k",
                                "root_queried",
                                "distinct",
                                "queries",
                                "credits",
                                "gaps",
                                "unavailable",
                                "failed",
                                "abstained",
                                "returned_bytes",
                            )
                        },
                        "mrr": fmean(r["reciprocal_rank"] for r in sample),
                    }
                )
                if variant == "network":
                    continue
                changes = [
                    fmean(r["top1"] - c["top1"] for r, c in pairs if r["fold"] == k)
                    for k in range(5)
                ]
                effects.append(
                    {
                        **key,
                        **tt_adaptive.counts(pairs),
                        **paired_interval(
                            changes, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "delta"
                        ),
                    }
                )
                for name in sorted({r["service"] for r in sample}):
                    part = [p for p in pairs if p[0]["service"] == name]
                    if len(part) != 9:
                        raise ValueError("invalid service block")
                    counts = tt_adaptive.counts(part)
                    services.append(
                        {
                            **key,
                            "service": name,
                            **counts,
                            "faults": {
                                f: sum(r["top1"] for r, _ in part if r["fault"] == f)
                                for f in sorted({r["fault"] for r, _ in part})
                            },
                        }
                    )
                    if name == "emailservice" and budget == 8 and variant == "burst":
                        primary = dict(
                            incidents=len(part),
                            covered=counts["coverage"],
                            control_covered=counts["control_coverage"],
                            hits=counts["hits"],
                            control_hits=counts["control_hits"],
                        )
    if not primary:
        raise ValueError("missing primary cohort")
    return dict(metrics=metrics, services=services, effects=effects, primary_result=primary)


def run_coverage(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate coverage output directory")
    start = perf_counter()
    write_json(manifest, {"complete": False, "config": CONFIG_HASH})
    files = ["traces.jsonl", "predictions.jsonl", "eval.json", "coverage.svg"]
    for name in files[:2]:
        (out / name).write_bytes(b"")
    target = transfer.settings()
    systems = [(graph_data.BOUTIQUE, graph_data.settings()), (transfer.ticket(target), target)]
    fits, rows, checks = [], [], []
    replay_s = 0.0
    queries = trajectories = history = 0
    for system, settings in systems:
        then = perf_counter()
        cases, episodes, profiles = network_eval.replay(
            out, cfg, system, settings, fetch, coverage_study=True
        )
        replay_s += perf_counter() - then
        fits.extend(profiles)
        files.append(system.name + "/traces.jsonl")
        checks.append(stress((out / files[-1]).read_bytes(), cases, system, cfg))
        rows.extend(network_eval.evaluate(out, cfg, system, cases, episodes, coverage_study=True))
        queries += sum(e.cost.queries for e in episodes)
        trajectories += len(episodes)
        history += len(cases) * len(system.nodes)
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary=cfg["primary"],
        split="train",
        cases=90,
        queries=queries,
        history_queries=history,
        trajectories=trajectories,
        predictions=len(rows),
        stress=checks,
        **summarize(rows, cfg),
    )
    write_json(out / "eval.json", result)
    effects = [r for r in result["effects"] if r["variant"] == "burst"]
    chart = interval_chart(
        effects,
        "delta",
        "Coverage with burst scoring versus Network",
        "RE2 training · Known onset · 45 incidents per system · Equal budgets",
        "System / queries",
        [f"{r['system']} / {r['budget']}" for r in effects],
        "Paired intervals resample five held services. Top-1 counts correct first diagnoses.",
    )
    (out / "coverage.svg").write_bytes(chart.encode())
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
