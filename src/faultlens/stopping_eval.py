"""Paired early stopping versus exact fixed-budget Sprint 20 controls."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import fmean
from time import perf_counter

import numpy as np

from . import coverage_eval, graph_data, loss, network_eval, stopping, transfer, tt_baselines
from .benchmark import Row, paired_interval
from .contracts import digest
from .folds import Episode
from .graph_data import Case, System
from .report import write_json
from .temporal_eval import record_predictions

CONFIG_HASH = "3a0a04c970bbf26af4800612ccdfd306ddae9a00b64b484f32cb49beb1f246e5"


def protocol() -> Row:
    raw = Path("configs/stopping.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("stopping protocol drift")
    cfg = json.loads(raw)
    if cfg["coverage_config_sha256"] != coverage_eval.CONFIG_HASH:
        raise ValueError("coverage protocol drift")
    return {**coverage_eval.protocol(), **cfg}


def evaluate(
    out: Path, cfg: Row, system: System, cases: list[Case], episodes: list[Episode]
) -> list[Row]:
    fixed = {
        (e.incident, e.schedule.budget): e for e in episodes if e.schedule.policy == "coverage"
    }
    for e in episodes:
        ref = fixed[e.incident, e.schedule.budget]
        if e.evidence != ref.evidence[: len(e.evidence)]:
            raise ValueError("changed acquisition prefix")
    return score_paid(out, cfg, system, cases, episodes)


def score_paid(
    out: Path,
    cfg: Row,
    system: System,
    cases: list[Case],
    episodes: list[Episode],
    *,
    tail: loss.Tail | None = None,
) -> list[Row]:
    rule = network_eval.stopping_rule(cfg)
    scores = np.stack([stopping.scores(system.nodes, e.evidence, rule)[1] for e in episodes])
    variants = {"with-burst": scores}
    if tail is not None:
        variants["with-tail"] = np.stack(
            [
                loss.adjust(system.nodes, e.evidence, v, tail)
                for e, v in zip(episodes, scores, strict=True)
            ]
        )
    labels = {c.incident: c.root for c in cases}
    families = {c.incident: c.name.split("_")[-2] for c in cases}
    with (out / "predictions.jsonl").open("ab") as stream:
        rows = record_predictions(
            stream,
            episodes,
            variants,
            labels,
            tuple(variants),
            system.nodes,
            audit_ties=True,
            validation=cases[0].split == "validation",
        )
    decisions = (e for e in episodes for _ in variants)
    for r, e in zip(rows, decisions, strict=True):
        root = labels[e.incident]
        r.update(
            system=system.name,
            service=system.services[system.nodes.index(root)],
            fault=families[e.incident],
            root_queried=any(v.query.service_id == root for v in e.evidence),
            unspent=e.schedule.budget - e.cost.queries,
        )
    return rows


def pair(
    rows: list[Row],
    cap: int,
    control: int,
    *,
    expected: int = 45,
    candidate: str = "stop",
    reference: str = "coverage",
) -> list[tuple[Row, Row]]:
    def index(policy: str, budget: int) -> dict[str, Row]:
        sample = [r for r in rows if r["policy"] == policy and r["budget"] == budget]
        by_id = {r["incident_id"]: r for r in sample}
        if len(sample) != expected or len(by_id) != expected:
            raise ValueError("incomplete stopping cohort")
        for r in sample:
            if (
                r["credits"] != r["queries"]
                or not 0 < r["queries"] <= budget
                or r["unspent"] != budget - r["queries"]
                or (policy == "coverage" and r["unspent"])
            ):
                raise ValueError("incorrect stopping cost")
        return by_id

    current, prior = index(candidate, cap), index(reference, control)
    if current.keys() != prior.keys():
        raise ValueError("changed incident")
    pairs = [(r, prior[i]) for i, r in current.items()]
    if any(
        r[k] != c[k]
        for r, c in pairs
        for k in ("system", "group", "service", "fault", "seed", "fold", "method")
    ):
        raise ValueError("changed comparison scope")
    return pairs


def comparison(pairs: list[tuple[Row, Row]], cfg: Row) -> Row:
    def interval(field: str) -> Row:
        changes = [fmean(r[field] - c[field] for r, c in pairs if r["fold"] == k) for k in range(5)]
        return paired_interval(changes, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "delta")

    return dict(
        incidents=len(pairs),
        hits=sum(r["top1"] for r, _ in pairs),
        control_hits=sum(c["top1"] for _, c in pairs),
        gains=sum(r["top1"] > c["top1"] for r, c in pairs),
        losses=sum(r["top1"] < c["top1"] for r, c in pairs),
        saved=sum(c["queries"] - r["queries"] for r, c in pairs),
        top1_change=interval("top1"),
        query_change=interval("queries"),
    )


def summarize(rows: list[Row], cfg: Row) -> Row:
    fixed = sorted(
        (
            r["incident_id"],
            r["budget"],
            r["audit_hash"],
            r["top1"],
            r["top_k"],
            r["reciprocal_rank"],
            r["credits"],
        )
        for r in rows
        if r["policy"] == "coverage"
    )
    if len(rows) != 540 or len(fixed) != 270 or digest(fixed) != cfg["control_sha256"]:
        raise ValueError("Sprint 20 controls changed")
    metrics, effects, transitions, services = [], [], [], []
    for system in ("RE2-OB", "RE2-TT"):
        cohort = [r for r in rows if r["system"] == system]
        for cap in cfg["budgets"]:
            pairs = pair(cohort, cap, cap)
            effects.append(dict(system=system, cap=cap, control=cap, **comparison(pairs, cfg)))
            for sample in ([c for _, c in pairs], [r for r, _ in pairs]):
                metrics.append(
                    dict(
                        system=system,
                        cap=cap,
                        policy=sample[0]["policy"],
                        **{
                            field: sum(r[field] for r in sample)
                            for field in (
                                "queries",
                                "credits",
                                "raw_bytes",
                                "returned_bytes",
                                "top1",
                                "top_k",
                                "failed",
                                "abstained",
                                "unavailable",
                                "root_queried",
                            )
                        },
                        mrr=fmean(r["reciprocal_rank"] for r in sample),
                        mean_queries=fmean(r["queries"] for r in sample),
                        early=sum(r["unspent"] > 0 for r in sample),
                        lengths=dict(sorted(Counter(str(r["queries"]) for r in sample).items())),
                    )
                )
            for name in sorted({r["service"] for r, _ in pairs}):
                part = [p for p in pairs if p[0]["service"] == name]
                services.append(
                    dict(
                        system=system,
                        cap=cap,
                        service=name,
                        hits=sum(r["top1"] for r, _ in part),
                        control_hits=sum(c["top1"] for _, c in part),
                        queries=sum(r["queries"] for r, _ in part),
                        covered=sum(r["root_queried"] for r, _ in part),
                    )
                )
        cross = pair(cohort, 10, 9)
        effects.append(dict(system=system, cap=10, control=9, **comparison(cross, cfg)))
        nine = {c["incident_id"]: c["top1"] for _, c in cross}
        ten = pair(cohort, 10, 10)
        lost = [r for r, c in ten if nine[r["incident_id"]] > c["top1"]]
        gained = [r for r, c in ten if nine[r["incident_id"]] < c["top1"]]
        transitions.append(
            dict(
                system=system,
                lost_at_ten=len(lost),
                protected=sum(r["top1"] for r in lost),
                gained_at_ten=len(gained),
                retained=sum(r["top1"] for r in gained),
            )
        )
    return dict(metrics=metrics, effects=effects, services=services, transitions=transitions)


def chart(metrics: list[Row]) -> str:
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="470" viewBox="0 0 900 470">',
        "<title>Mean queries used and saved, with correct first diagnoses per 45 training incidents</title>",
        '<rect width="100%" height="100%" fill="#f6f9fc"/>',
        '<g font-family="Segoe UI, sans-serif" fill="#172c47" font-size="15">',
        '<text x="28" y="39" font-size="23" font-weight="600">Adaptive stopping under fixed query caps</text>',
        '<text x="28" y="68">45 training incidents per system · Known onset · Same ranking and query order</text>',
        '<text x="28" y="110">System / cap</text><text x="255" y="110" fill="#08796a">Mean queries used</text>',
        '<text x="585" y="110">Saved</text><text x="695" y="110">Top-1 · fixed → stop</text>',
    ]
    for i, (fixed, stop) in enumerate(zip(metrics[::2], metrics[1::2], strict=True)):
        y = 145 + 48 * i
        cap, used = stop["cap"], stop["mean_queries"]
        name = "Online Boutique" if stop["system"] == "RE2-OB" else "Train Ticket"
        svg.extend(
            [
                f'<text x="28" y="{y}">{name} / {cap}</text>',
                f'<rect x="220" y="{y - 17}" width="{cap * 33}" height="23" rx="3" fill="#d5e0ed"/>',
                f'<rect x="220" y="{y - 17}" width="{used * 33:.2f}" height="23" rx="3" fill="#08796a"/>',
                f'<text x="235" y="{y}" fill="white">{used:.2f}</text>',
                f'<text x="585" y="{y}">{(cap - used) / cap:.1%}</text>',
                f'<text x="712" y="{y}">{fixed["top1"]}/45 → {stop["top1"]}/45</text>',
            ]
        )
    svg.append(
        '<text x="28" y="443" fill="#415873">Gray shows unused credits. Each query costs one credit. Historical acquisition is separate.</text></g></svg>'
    )
    return "\n".join(svg)


def run_stopping(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate stopping output directory")
    start = perf_counter()
    write_json(manifest, {"complete": False, "config": CONFIG_HASH})
    files = ["traces.jsonl", "predictions.jsonl", "eval.json", "stopping.svg"]
    for name in files[:2]:
        (out / name).write_bytes(b"")
    target = transfer.settings()
    systems = [(graph_data.BOUTIQUE, graph_data.settings()), (transfer.ticket(target), target)]
    fits, rows = [], []
    replay_s = 0.0
    history = 0
    for system, settings in systems:
        then = perf_counter()
        cases, episodes, profiles = network_eval.replay(
            out, cfg, system, settings, fetch, study="stopping"
        )
        replay_s += perf_counter() - then
        fits.extend(profiles)
        files.append(system.name + "/traces.jsonl")
        rows.extend(evaluate(out, cfg, system, cases, episodes))
        history += len(cases) * len(system.nodes)
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary=cfg["primary"],
        split="train",
        cases=90,
        queries=sum(r["queries"] for r in rows),
        history_queries=history,
        trajectories=len(rows),
        predictions=len(rows),
        **summarize(rows, cfg),
    )
    write_json(out / "eval.json", result)
    (out / "stopping.svg").write_bytes(chart(result["metrics"]).encode())
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
