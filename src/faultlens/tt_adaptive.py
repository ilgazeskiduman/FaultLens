"""Paired adaptive versus fixed-role and Sprint 17 Train Ticket replays."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter
from typing import BinaryIO
from uuid import UUID

import duckdb
import numpy as np

from . import (
    adaptive,
    graph_data,
    multimodal,
    transfer,
    tt_baselines,
    tt_budgets,
    tt_explore,
    tt_fusion,
    tt_held_root,
    tt_multimodal,
    tt_sparse,
)
from .benchmark import Row, paired_interval
from .comparison import Schedule
from .contracts import digest
from .folds import Episode
from .plot import interval_chart
from .replay import EvidenceBroker
from .report import write_json
from .temporal_eval import record_predictions

CONFIG_HASH = "113902490b0e1c7cebb367af1584d6bd74b789766c39a4182334fb74138fa2b9"
REFERENCE = Path("artifacts/tt-multimodal")
TARGETS = ("ts-travel-service", "ts-order-service")


def protocol() -> Row:
    raw = Path("configs/tt-adaptive.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("adaptive configuration drift")
    cfg: Row = json.loads(raw)
    if cfg["multimodal_config_sha256"] != tt_multimodal.CONFIG_HASH:
        raise ValueError("multimodal protocol drift")
    return {**tt_multimodal.protocol(), **cfg}


def profiles(
    cfg: Row, cases: list[graph_data.Case], nodes: tuple[UUID, ...]
) -> tuple[dict[int, dict[UUID, adaptive.Role]], list[Row]]:
    raw = tt_explore.verified("traces.jsonl", cfg["target_trace_sha256"])
    return historical_roles(raw, cases, nodes)


def historical_roles(
    raw: bytes, cases: list[graph_data.Case], nodes: tuple[UUID, ...]
) -> tuple[dict[int, dict[UUID, adaptive.Role]], list[Row]]:
    loads, audit = tt_sparse.load_profiles(raw, cases, nodes)
    graphs = [
        {(UUID(e["caller"]), UUID(e["callee"])) for e in json.loads(line)["graph"]}
        for line in raw.splitlines()
    ]
    roles = {}
    for k, entry in enumerate(audit):
        training = [g for c, g in zip(cases, graphs, strict=True) if c.fold != k]
        roles[k] = adaptive.profile(loads[k], training)
        entry["roles"] = [
            {
                "degree": r.degree,
                "outgoing": r.outgoing,
                "surplus": r.surplus,
                "regular": sorted(map(str, r.regular)),
            }
            for r in roles[k].values()
        ]
    return roles, audit


def acquire(
    b: EvidenceBroker,
    group: UUID,
    fold: int,
    schedule: Schedule,
    order: tuple[UUID, ...],
    stream: BinaryIO,
    cfg: Row,
) -> Episode:
    if (
        schedule.policy not in cfg["arms"]
        or schedule.budget != b.remaining.queries
        or len(order) != len(b.spec.allowed_service_ids)
        or set(order) != set(b.spec.allowed_service_ids)
    ):
        raise ValueError("invalid adaptive scope")
    b.advance(b.spec.horizon_end)
    actions = {(q.service_id, q.feature): q for q in b.available_actions()}
    for _ in range(schedule.budget):
        key = adaptive.next_query(
            order,
            b.evidence,
            adaptive=schedule.policy != "roles",
            reserve_relay=schedule.policy == "relay",
            ratio=cfg["ratio"],
            minimum=cfg["min_trace_seconds"],
        )
        action = actions.pop(key, None)
        if action is None or b.request(action) is None:
            raise ValueError("invalid or failed adaptive purchase")
    return tt_multimodal.finish_acquisition(
        b, group, fold, schedule, stream, cfg["min_trace_seconds"]
    )


def replay(
    out: Path, cfg: Row, cases: list[graph_data.Case], system: graph_data.System
) -> tuple[list[Episode], list[Row]]:
    roles, audit = profiles(cfg, cases, system.nodes)
    streams = {s: Random(s) for s in cfg["random_seeds"]}
    episodes = []
    with duckdb.connect(config={"threads": 2}) as db, (out / "traces.jsonl").open("wb") as stream:
        for case in cases:
            extra = multimodal.samples(db, case, system)
            create = graph_data.broker_factory(db, case, system, extra=extra)
            for seed, perm in tt_budgets.orders(len(system.nodes), streams).items():
                order = adaptive.role_order(roles[case.fold], tuple(system.nodes[i] for i in perm))
                for arm in cfg["arms"]:
                    prefix: tuple[str, ...] = ()
                    for budget in cfg["budgets"]:
                        schedule = Schedule(policy=arm, budget=budget, seed=seed)
                        e = acquire(
                            create(budget), case.group, case.fold, schedule, order, stream, cfg
                        )
                        ids = tuple(r.evidence_id for r in e.evidence)
                        if ids[: len(prefix)] != prefix:
                            raise ValueError("future-dependent purchases")
                        prefix = ids
                        episodes.append(e)
    return episodes, audit


def evaluate(
    out: Path, cases: list[graph_data.Case], episodes: list[Episode], system: graph_data.System
) -> list[Row]:
    labels = {c.incident: c.root for c in cases}
    names = dict(zip(system.nodes, system.services, strict=True))
    families = {c.incident: c.name.split("_")[-2] for c in cases}
    # Keep the Sprint 17 score fixed. Labels are used only by evaluation.
    x = np.stack([e.matrix for e in episodes])
    scores = {"multimodal": x[:, :, 0] + x[:, :, 1] + x[:, :, 2]}
    with (out / "predictions.jsonl").open("wb") as stream:
        rows = record_predictions(
            stream, episodes, scores, labels, ("multimodal",), system.nodes, audit_ties=True
        )
    for r, e in zip(rows, episodes, strict=True):
        root = labels[e.incident]
        counts = Counter(rec.query.feature for rec in e.evidence)
        r.update(
            service=names[root],
            fault=families[e.incident],
            root_queried=any(rec.query.service_id == root for rec in e.evidence),
            cpu=counts["re1_cpu"],
            spans=counts["span-p90"],
            latency=counts["latency-90"],
        )
    return rows


def paired(
    batch: list[Row], control: list[Row], *, methods: tuple[str, str] | None = None
) -> list[tuple[Row, Row]]:
    def key(r: Row) -> tuple[str, int, int]:
        return r["incident_id"], r["budget"], r["seed"]

    index = {key(r): r for r in control}
    if len(index) != len(control) or len(batch) != len(control):
        raise ValueError("unpaired budget grid")
    result = []
    for r in batch:
        prior = index.pop(key(r), None)
        if prior is None or any(prior[f] != r[f] for f in ("group", "fold", "service", "fault")):
            raise ValueError("unpaired incident")
        expected = methods if methods is not None else (r["method"], r["method"])
        if (r["method"], prior["method"]) != expected:
            raise ValueError("unpaired incident")
        for row in (prior, r):
            if row["queries"] != row["budget"] or row["credits"] != row["budget"]:
                raise ValueError("cost mismatch")
        result.append((r, prior))
    return result


def counts(batch: list[tuple[Row, Row]]) -> Row:
    delta = [r["top1"] - old["top1"] for r, old in batch]
    return {
        "replays": len(batch),
        "hits": sum(r["top1"] for r, _ in batch),
        "control_hits": sum(old["top1"] for _, old in batch),
        "coverage": sum(r["root_queried"] for r, _ in batch),
        "control_coverage": sum(old["root_queried"] for _, old in batch),
        "gains": delta.count(1),
        "losses": delta.count(-1),
        "delta": fmean(delta),
    }


def summarize(rows: list[Row], old: list[Row], cfg: Row) -> Row:
    metrics, services, effects = [], [], []
    for budget in cfg["budgets"]:
        prior = [r for r in old if r["method"] == "multimodal" and r["budget"] == budget]
        for arm in cfg["arms"]:
            sample = [r for r in rows if r["budget"] == budget and r["policy"] == arm]
            if len(sample) != 135 or len({r["incident_id"] for r in sample}) != 45:
                raise ValueError("incomplete adaptive grid")
            key = {"budget": budget, "policy": arm}
            pairs = paired(sample, prior)
            metrics.append(
                {
                    **key,
                    **counts(pairs),
                    **{
                        f: fmean(r[f] for r in sample)
                        for f in (
                            "top1",
                            "top_k",
                            "reciprocal_rank",
                            "uniform_top1",
                            "unavailable",
                            "failed",
                            "abstained",
                            "cpu",
                            "spans",
                            "latency",
                            "raw_bytes",
                            "returned_bytes",
                        )
                    },
                }
            )
            for service in sorted({r["service"] for r in sample}):
                group = [p for p in pairs if p[0]["service"] == service]
                if len(group) != 27:
                    raise ValueError("incomplete service block")
                services.append(
                    {
                        **key,
                        "service": service,
                        **counts(group),
                        "faults": {
                            fault: counts([p for p in group if p[0]["fault"] == fault])
                            for fault in sorted({r["fault"] for r, _ in group})
                        },
                    }
                )
            references = {"multimodal": pairs}
            if arm in ("adaptive", "relay"):
                references["roles"] = paired(
                    sample, [r for r in rows if r["budget"] == budget and r["policy"] == "roles"]
                )
            if arm == "relay":
                references["adaptive"] = paired(
                    sample, [r for r in rows if r["budget"] == budget and r["policy"] == "adaptive"]
                )
            for reference, match in references.items():
                changes = [
                    fmean(r["top1"] - p["top1"] for r, p in match if r["fold"] == k)
                    for k in range(5)
                ]
                effects.append(
                    {
                        **key,
                        "baseline": reference,
                        **counts(match),
                        "target": counts([p for p in match if p[0]["service"] in TARGETS]),
                        **paired_interval(
                            changes, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "delta"
                        ),
                    }
                )
    tested = "relay" if "relay" in cfg["arms"] else "adaptive"
    primary = next(
        e["target"]
        for e in effects
        if e["budget"] == 8 and e["policy"] == tested and e["baseline"] == "multimodal"
    )
    return {"metrics": metrics, "services": services, "effects": effects, "primary_result": primary}


def run_adaptive(out: Path, fetch: bool = False, *, relay_check: bool = False) -> Row:
    cfg = protocol()
    config_hash = CONFIG_HASH
    if relay_check:
        # Separate post-hoc experiment. Preserve the original seven-budget comparison.
        change = {
            "protocol": "re2-tt-relay-check-v1",
            "primary": "post-hoc-travel-order-top1-at-8-relay-minus-multimodal",
            "arms": ["roles", "adaptive", "relay"],
            "budgets": [8],
        }
        config_hash = digest({"parent": CONFIG_HASH, **change})
        cfg.update(change)
    for folder in (
        REFERENCE,
        tt_multimodal.REFERENCE,
        tt_fusion.REFERENCE,
        tt_sparse.REFERENCE,
        tt_explore.REFERENCE,
        tt_held_root.REFERENCE,
    ):
        if out.resolve().is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(
            out.resolve()
        ):
            raise ValueError("use a separate output directory")
    if not REFERENCE.exists():
        tt_multimodal.run_multimodal(REFERENCE, fetch)
    tt_sparse.reference_manifest(REFERENCE, tt_multimodal.CONFIG_HASH)
    start = perf_counter()
    write_json(out / "manifest.json", {"complete": False})
    target = transfer.settings()
    system = transfer.ticket(target)
    graph_data.verify_all(target, fetch)
    with duckdb.connect() as db:
        _, original = graph_data.inventory(db, target, system)
    cases = graph_data.root_folds(original, system)
    episodes, fits = replay(out, cfg, cases, system)
    replay_s = perf_counter() - start
    rows = evaluate(out, cases, episodes, system)
    old = json.loads(tt_fusion.pinned(REFERENCE / "per_case.json", cfg["previous_sha256"]))
    result = {
        "protocol": cfg["protocol"],
        "config_sha256": config_hash,
        "split": "train",
        "bootstrap_unit": "root",
        "cases": len(cases),
        "primary": cfg["primary"],
        "queries": sum(e.cost.queries for e in episodes),
        "predictions": len(rows),
        **summarize(rows, old, cfg),
    }
    write_json(out / "eval.json", result)
    comparisons = [
        e for e in result["effects"] if e["policy"] == "adaptive" and e["baseline"] == "multimodal"
    ]
    if relay_check:
        comparisons = [e for e in result["effects"] if e["policy"] == "relay"]
    chart = interval_chart(
        comparisons,
        "delta",
        "Relay reservation at 8 queries" if relay_check else "Adaptive compared with Sprint 17",
        "RE2-TT training split · Matched query budgets · 45 incidents · 5 held services · known onset",
        "Baseline" if relay_check else "Budget",
        [e["baseline"] if relay_check else str(e["budget"]) + " queries" for e in comparisons],
        "Same additive ranker for both policies. Paired intervals resample five held services.",
    )
    (out / "adaptive.svg").write_bytes(chart.encode())
    files = ["traces.jsonl", "predictions.jsonl", "eval.json", "adaptive.svg"]
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, config_hash)
    return result
