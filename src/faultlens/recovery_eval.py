"""Matched recovery and control trajectories with optional selective diagnosis."""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from statistics import fmean
from time import perf_counter
from typing import BinaryIO, Literal
from uuid import UUID

from . import (
    delay_stress,
    graph_data,
    guard,
    leaf,
    network_eval,
    packet,
    recovery,
    resilience,
    resource_policy,
    stability,
    transfer,
    tt_baselines,
    validation,
)
from .benchmark import Row, paired_interval
from .contracts import BACKUPS, DependencyEdge, digest, encoded
from .folds import Episode
from .graph_data import Case, System
from .report import write_json
from .tabular import rank_margins

CONFIG_HASH = "b11c369b077de6ecbc1309d89d9ae4be822a62447f2c6a645788892f974a9ec2"
REFERENCE = Path("docs/examples/resilience.json")


def protocol() -> Row:
    p = Path("configs/recovery.json")
    if validation.fingerprint(p) != CONFIG_HASH:
        raise ValueError("recovery protocol drift")
    cfg = json.loads(p.read_bytes())
    if (
        cfg["resilience_sha256"] != resilience.CONFIG_HASH
        or validation.fingerprint(REFERENCE) != cfg["reference_sha256"]
    ):
        raise ValueError("resilience reference drift")
    return {**resilience.protocol(), **cfg}


def predict(
    nodes: tuple[UUID, ...], paid: recovery.Paid, graph: tuple[DependencyEdge, ...], cfg: Row
) -> Row:
    rule = network_eval.stopping_rule(cfg)
    _, scores, limits = stability.compare(
        nodes, paid, graph, rule, network_eval.tail_rule(cfg), cfg["retained_margin"]
    )
    ranked = rank_margins(nodes, scores)
    a, b = ranked[:2]
    tie = a.logit == b.logit
    conflict = recovery.conflict((a.service_id, b.service_id), paid, rule)
    return dict(
        ranking=[str(s.service_id) for s in ranked],
        logits=[s.logit for s in ranked],
        limits=[v.wire() for v in limits],
        tie=int(tie),
        conflict=int(conflict),
        decision=None if tie or conflict else str(a.service_id),
    )


def guarded(nodes: tuple[UUID, ...], e: Episode, full: Row, cfg: Row) -> Row:
    """Keep optional conflict detection on all purchases, even when the ranking is retained."""
    if len(e.evidence) != 10 or full["tie"]:
        return full
    earlier = predict(nodes, e.evidence[:-1], e.graph, cfg)
    if earlier["tie"]:
        return full
    leader, second = map(UUID, earlier["ranking"][:2])
    rule = network_eval.stopping_rule(cfg)
    reason = guard.retain(
        leader, UUID(full["ranking"][0]), e.evidence, rule, network_eval.tail_rule(cfg)
    )
    if reason is None:
        return full
    conflict = recovery.conflict((leader, second), e.evidence, rule)
    return {
        **earlier,
        "retained": reason,
        "conflict": int(conflict),
        "decision": None if conflict else str(leader),
    }


def packet_prediction(base: Row, paid: recovery.Paid, cfg: Row) -> Row:
    rule = network_eval.stopping_rule(cfg)
    floor = packet.support(paid, rule, network_eval.tail_rule(cfg), base["logits"][0])
    return apply_floor(base, paid, cfg, floor)


def apply_floor(
    base: Row, paid: recovery.Paid, cfg: Row, floor: tuple[UUID, float, str] | None
) -> Row:
    if floor is None:
        return base
    rule = network_eval.stopping_rule(cfg)
    node, score, reason = floor
    logits = dict(zip(base["ranking"], base["logits"], strict=True))
    if score <= logits[str(node)]:
        return base
    logits[str(node)] = score
    ranking = sorted(logits, key=logits.__getitem__, reverse=True)
    a, b = ranking[:2]
    tie = logits[a] == logits[b]
    conflict = recovery.conflict((UUID(a), UUID(b)), paid, rule)
    return {
        **base,
        "ranking": ranking,
        "logits": [logits[k] for k in ranking],
        "support": reason,
        "tie": int(tie),
        "conflict": int(conflict),
        "decision": None if tie or conflict else a,
    }


def packet_ranking(nodes: tuple[UUID, ...], e: Episode, cfg: Row) -> Row:
    paid = e.evidence
    if paid[-1].query.feature in BACKUPS:
        e = replace(e, evidence=paid[:-1])
    base = guarded(nodes, e, predict(nodes, e.evidence, e.graph, cfg), cfg)
    return packet_prediction(base, paid, cfg)


def leaf_ranking(nodes: tuple[UUID, ...], e: Episode, cfg: Row) -> Row:
    """Sprint 32 relative arm cannot consume the new terminal memory measurement."""
    if e.evidence[-1].query.feature == "memory":
        e = replace(e, evidence=e.evidence[:-1])
    base = packet_ranking(nodes, e, cfg)
    rule, tail = network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg)
    floor = leaf.support(e.evidence, rule, tail) or leaf.relative_support(e.evidence, rule, tail)
    return apply_floor(base, e.evidence, cfg, floor)


def synthetic(out: Path, cfg: Row) -> list[Row]:
    report = []
    with (out / "synthetic.jsonl").open("wb") as stream:
        for visible in (True, False):
            for mode in delay_stress.MODES:
                rows = []
                for delay in cfg["delay_ms"]:
                    for baseline in cfg["span_baselines_ms"]:
                        b, truth = delay_stress.fixture(mode, delay, baseline, visible)
                        p = predict(b.spec.allowed_service_ids, b.evidence, b.graph, cfg)
                        stream.write(
                            encoded(
                                dict(
                                    synthetic=True,
                                    mode=mode,
                                    visible=visible,
                                    delay_ms=delay,
                                    baseline_ms=baseline,
                                    ledger=[v.wire() for v in b.ledger],
                                    evidence=[r.wire() for r in b.evidence],
                                    graph=[g.wire() for g in b.graph],
                                    **p,
                                )
                            )
                            + b"\n"
                        )
                        rows.append(
                            dict(
                                forced=int(p["ranking"][0] == str(truth) and not p["tie"]),
                                correct=int(p["decision"] == str(truth)),
                                abstained=int(p["decision"] is None),
                                wrong=int(p["decision"] not in (str(truth), None)),
                                queries=b.total.queries,
                            )
                        )
                report.append(
                    dict(
                        mode=mode,
                        visible=visible,
                        cases=len(rows),
                        **{k: sum(r[k] for r in rows) for k in rows[0]},
                    )
                )
    ref = json.loads(REFERENCE.read_bytes())["synthetic"]
    if any(
        (r["mode"], r["visible"], r["forced"], r["queries"])
        != (s["mode"], s["visible"], s["sprint27"], s["queries"])
        for r, s in zip(report, ref, strict=True)
    ):
        raise ValueError("delay control drift")
    return report


def paired(
    stream: BinaryIO, cfg: Row, system: System, c: Case, source: str, old: Episode, new: Episode
) -> list[Row]:
    miss = next((i for i, r in enumerate(old.evidence, 1) if r.availability == "unavailable"), None)
    if (
        old.failed
        or new.failed
        or old.incident != new.incident
        or old.incident != c.incident
        or old.schedule.budget != new.schedule.budget
        or old.graph != new.graph
        or old.evidence[:miss] != new.evidence[:miss]
    ):
        raise ValueError("unmatched outage prefix")
    rows = []
    for (scenario, seed, a), (name, draw, b) in zip(
        resilience.views(old, source, cfg), resilience.views(new, source, cfg), strict=True
    ):
        if (scenario, seed, a.graph) != (name, draw, b.graph):
            raise ValueError("unmatched graph")
        key = dict(
            system=system.name,
            split=c.split,
            incident_id=str(old.incident),
            budget=old.schedule.budget,
            source=source,
            scenario=scenario,
            seed=seed,
        )
        arm = b.schedule.policy
        prior = (
            leaf_ranking(system.nodes, a, cfg)
            if arm == "resource"
            else packet_ranking(system.nodes, a, cfg)
            if arm == "leaf"
            else predict(system.nodes, a.evidence, a.graph, cfg)
        )
        backup = b.evidence[-1].query.feature in BACKUPS
        evidence = b.evidence[:-1] if backup else b.evidence
        full = (
            leaf_ranking(system.nodes, b, cfg)
            if arm == "resource"
            else predict(system.nodes, evidence, b.graph, cfg)
        )
        extra: Row = {}
        if arm == "resource":
            if a.evidence != b.evidence and (
                len(b.evidence) != 10
                or a.evidence[:9] != b.evidence[:9]
                or b.evidence[-1].query.feature not in ("memory", "span-p90")
            ):
                raise ValueError("invalid resource redirect")
            floor = resource_policy.support(
                b.evidence, network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg)
            )
            candidate = apply_floor(full, b.evidence, cfg, floor)
            extra["acquisition"] = full
        elif arm == "leaf":
            full = guarded(system.nodes, replace(b, evidence=evidence), full, cfg)
            full = packet_prediction(full, b.evidence, cfg)
            floor = leaf.support(
                b.evidence, network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg)
            )
            if cfg["protocol"] == "re2-leaf-relative-v1" and floor is None:
                floor = leaf.relative_support(
                    b.evidence, network_eval.stopping_rule(cfg), network_eval.tail_rule(cfg)
                )
            candidate = apply_floor(full, b.evidence, cfg, floor)
            extra["acquisition"] = full
            if a.evidence != b.evidence and (
                len(b.evidence) != 10
                or a.evidence[:9] != b.evidence[:9]
                or b.evidence[-1].query.feature != "span-p90"
                or b.evidence[-1].query.service_id != b.evidence[5].query.service_id
            ):
                raise ValueError("invalid terminal leaf redirect")
        elif arm == "packet":
            prior = guarded(system.nodes, a, prior, cfg)
            full = guarded(system.nodes, replace(b, evidence=evidence), full, cfg)
            candidate = packet_prediction(full, b.evidence, cfg)
            extra["acquisition"] = full
        elif arm == "guard":
            candidate = guarded(system.nodes, b, full, cfg)
            extra["unguarded"] = full
        else:
            candidate = full
        extra[arm] = dict(audit_hash=b.audit, **candidate)
        stream.write(
            encoded(
                dict(
                    **key,
                    visible_edges=[(str(e.caller), str(e.callee)) for e in a.graph],
                    control=dict(audit_hash=a.audit, **prior),
                    **extra,
                )
            )
            + b"\n"
        )
        # Truth joins only after the two predictions have been written.
        root = str(c.root)
        row: Row = dict(
            **key,
            root=root,
            group=str(c.group),
            edges=len(a.graph),
            first_miss=miss,
            changed=int(a.evidence != b.evidence),
        )
        if arm in ("guard", "packet", "leaf", "resource"):
            row.update(
                service=system.services[system.nodes.index(c.root)],
                fault=c.name.split("_")[-2],
                retained=candidate.get("retained"),
                acquisition_top1=int(full["ranking"][0] == root and not full["tie"]),
            )
        if arm == "resource":
            row.update(
                supported=candidate.get("support"),
                probe=b.evidence[-1].query.feature if row["changed"] else None,
                redirect_available=int(
                    row["changed"] and b.evidence[-1].availability == "observed"
                ),
            )
        if arm == "leaf":
            row.update(
                supported=candidate.get("support"),
                redirect_available=int(
                    row["changed"] and b.evidence[-1].availability == "observed"
                ),
            )
        if arm == "packet":
            row.update(
                backup=b.evidence[-1].query.feature if backup else None,
                supported=candidate.get("support"),
                without_backup=row["acquisition_top1"]
                if backup
                else int(candidate["ranking"][0] == root and not candidate["tie"]),
            )
        for prefix, e, p in (("", a, prior), ("new_", b, candidate)):
            position = p["ranking"].index(root) + 1
            fields = dict(
                audit_hash=e.audit,
                queries=e.cost.queries,
                credits=e.cost.credits,
                returned_bytes=e.cost.returned_bytes,
                unavailable=sum(r.availability == "unavailable" for r in e.evidence),
                stable_position=position,
                stable_top1=int(position == 1 and not p["tie"]),
                stable_tie=p["tie"],
                stable_leader=None if p["tie"] else p["ranking"][0],
                limited=len(p["limits"]),
                conflict=p["conflict"],
                abstained=int(p["decision"] is None),
                correct=int(p["decision"] == root),
                wrong=int(p["decision"] not in (None, root)),
            )
            row.update({prefix + k: v for k, v in fields.items()})
        rows.append(row)
    return rows


def summarize(rows: list[Row], cfg: Row) -> Row:
    if digest(sorted(tuple(r[k] for k in cfg["control_fields"]) for r in rows)) != cfg["controls"]:
        raise ValueError("pinned replay controls changed")
    metrics = []
    changes = []
    for split in ("validation", "calibration"):
        for scenario in (*resilience.FIXED, *resilience.RANDOM):
            seeds = cfg["mask_seeds"] if scenario in resilience.RANDOM else [0]
            for cap in cfg["budgets"]:
                part = [
                    r
                    for r in rows
                    if (r["split"], r["scenario"], r["budget"]) == (split, scenario, cap)
                ]
                delta = [r["new_stable_top1"] - r["stable_top1"] for r in part]
                metrics.append(
                    dict(
                        split=split,
                        scenario=scenario,
                        budget=cap,
                        observations=len(part),
                        gains=delta.count(1),
                        losses=delta.count(-1),
                        changed=sum(r["changed"] for r in part),
                        **{
                            prefix + k: sum(r[prefix + k] for r in part)
                            for prefix in ("", "new_")
                            for k in (
                                "stable_top1",
                                "stable_tie",
                                "queries",
                                "credits",
                                "unavailable",
                                "returned_bytes",
                                "conflict",
                                "abstained",
                                "correct",
                                "wrong",
                            )
                        },
                    )
                )
                groups = sorted({r["group"] for r in part})
                means = [
                    fmean(d for r, d in zip(part, delta, strict=True) if r["group"] == g)
                    for g in groups
                ]
                changes.append(
                    dict(
                        split=split,
                        scenario=scenario,
                        budget=cap,
                        delta=paired_interval(
                            means, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "mean"
                        ),
                        seed_hits=[
                            [
                                sum(r[k] for r in part if r["seed"] == s)
                                for k in ("stable_top1", "new_stable_top1")
                            ]
                            for s in seeds
                        ],
                    )
                )
    paid = [r for r in rows if r["scenario"] not in ("edge-loss", "no-graph", "joint-loss")]
    return dict(
        metrics=metrics,
        changes=changes,
        matched_views=len(rows),
        pairs=len(paid),
        queries=sum(r["queries"] for r in paid),
        new_queries=sum(r["new_queries"] for r in paid),
    )


def run_recovery(out: Path, fetch: bool = False) -> Row:
    return run_paired(out, fetch, protocol(), CONFIG_HASH, "recovery", summarize)


def run_paired(
    out: Path,
    fetch: bool,
    cfg: Row,
    config_hash: str,
    comparison: Literal["recovery", "guard", "packet", "leaf", "resource"],
    aggregate: Callable[[list[Row], Row], Row],
) -> Row:
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != config_hash
        )
    ):
        raise ValueError(f"use a separate {comparison} output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=config_hash))
    files = ["eval.json", "predictions.jsonl", "fits.json"]
    fixtures = {}
    if comparison == "recovery":
        files.append("synthetic.jsonl")
        fixtures["synthetic"] = synthetic(out, cfg)
    rows = []
    fits = []
    replay_s = 0.0
    tt = transfer.settings()
    with (out / "predictions.jsonl").open("wb") as stream:
        for split in ("validation", "calibration"):
            directory = out / split
            for source in cfg["scenarios"]:
                for prefix in ("", comparison + "-"):
                    trace = directory / (prefix + source) / "traces.jsonl"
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
                    comparison=comparison,
                )
                replay_s += perf_counter() - then
                fits.append(dict(split=split, **fit))
                files.append(f"{split}/{system.name}/traces.jsonl")
                labels = {c.incident: c for c in cases}
                for source in cfg["scenarios"]:
                    for old, new in zip(
                        batches[source], batches[comparison + "-" + source], strict=True
                    ):
                        rows.extend(
                            paired(stream, cfg, system, labels[old.incident], source, old, new)
                        )
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=config_hash,
        primary_cap=cfg["primary_cap"],
        primary_scenario=cfg["primary_scenario"],
        **fixtures,
        **aggregate(rows, cfg),
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, config_hash)
    return result
