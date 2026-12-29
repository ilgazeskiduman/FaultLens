"""Measure transfer to unseen injected services on the training cohort only."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from time import perf_counter

import duckdb

from . import graph_data, transfer, tt_baselines, tt_policies, tt_utility
from .benchmark import Row, paired_interval
from .plot import interval_chart
from .report import sha, write_json

CONFIG_HASH = "b781e540d17dabd18ab20d1dddc4f33050d3227a45afe05da9aebea9a71e9d48"
REFERENCE = Path("artifacts/tt-utility")


def protocol() -> Row:
    raw = Path("configs/tt-held-root.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("held-root configuration drift")
    cfg: Row = json.loads(raw)
    if cfg["utility_config_sha256"] != tt_utility.CONFIG_HASH:
        raise ValueError("Sprint 12 configuration drift")
    return {**tt_utility.protocol(), **cfg}


def pair_rows(
    rows: list[Row], previous: list[Row], cases: list[graph_data.Case], system: graph_data.System
) -> list[tuple[Row, Row]]:
    """Pair only after prediction. Reject changed controls and wrong fold assignments."""

    def key(r: Row) -> tuple[str, str, int, int | None, str]:
        return r["incident_id"], r["policy"], r["budget"], r["seed"], r["method"]

    baseline = {key(r): r for r in previous}
    if len(baseline) != len(previous) or len(rows) != len(previous):
        raise ValueError("unpaired results")
    original = {str(c.incident): c for c in cases}
    current = {str(c.incident): c.fold for c in graph_data.root_folds(cases, system)}
    pairs = []
    for r in rows:
        old = baseline.pop(key(r), None)
        incident = r["incident_id"]
        case = original.get(incident)
        if (
            old is None
            or case is None
            or old["group"] != str(case.group)
            or r["group"] != old["group"]
            or old["fold"] != case.fold
            or r["fold"] != current[incident]
        ):
            raise ValueError("mismatched held-root pair")
        if r["policy"] != "utility":
            if r["audit_hash"] != old["audit_hash"] or r["root_queried"] != old["root_queried"]:
                raise ValueError("control evidence changed")
            if r["method"] in ("baro-score", "median-mad"):
                if any(
                    r[k] != old[k] for k in ("top1", "top_k", "reciprocal_rank", "uniform_top1")
                ):
                    raise ValueError("statistical control changed")
        pairs.append((old, r))
    return pairs


def compare(
    pairs: list[tuple[Row, Row]], cfg: Row, names: list[str]
) -> tuple[list[Row], list[Row]]:
    """Aggregate paired trajectories within each root before any resampling."""
    grouped: dict[tuple[str, str, int, int], list[tuple[Row, Row]]] = defaultdict(list)
    for old, r in pairs:
        grouped[r["policy"], r["method"], r["budget"], r["fold"]].append((old, r))
    changes, services = [], []
    for policy in cfg["policies"]:
        for method in cfg["methods"]:
            roots = []
            for fold, name in enumerate(names):
                points = []
                for b in cfg["budgets"]:
                    full = b == cfg["reference"]
                    batch = grouped["fixed" if full else policy, method, b, fold]
                    if len(batch) != cfg["cases"] // cfg["folds"] * (
                        1 if full else len(cfg["random_seeds"])
                    ):
                        raise ValueError("incomplete service block")
                    points.append(
                        {
                            "budget": b,
                            **{
                                prefix + field: fmean(pair[i][field] for pair in batch)
                                for i, prefix in enumerate(("previous_", ""))
                                for field in ("top1", "root_queried")
                            },
                        }
                    )
                primary = next(p for p in points if p["budget"] == cfg["primary_budget"])
                roots.append(
                    {
                        "service": name,
                        "fold": fold,
                        "policy": policy,
                        "method": method,
                        "top1_at_8": primary["top1"],
                        "previous_top1_at_8": primary["previous_top1"],
                        "coverage_at_8": primary["root_queried"],
                        "previous_coverage_at_8": primary["previous_root_queried"],
                        "normalized_area": tt_policies.area(
                            {p["budget"]: p["top1"] for p in points}
                        ),
                        "previous_normalized_area": tt_policies.area(
                            {p["budget"]: p["previous_top1"] for p in points}
                        ),
                        "full_top1": points[-1]["top1"],
                        "previous_full_top1": points[-1]["previous_top1"],
                    }
                )
            services.extend(roots)
            for field in ("top1_at_8", "coverage_at_8", "normalized_area", "full_top1"):
                prior = [r["previous_" + field] for r in roots]
                values = [r[field] for r in roots]
                changes.append(
                    {
                        "policy": policy,
                        "method": method,
                        "endpoint": field,
                        "previous": fmean(prior),
                        "held_root": fmean(values),
                        **paired_interval(
                            [x - y for x, y in zip(values, prior, strict=True)],
                            cfg["bootstrap_draws"],
                            cfg["bootstrap_seed"],
                            "delta",
                        ),
                    }
                )
    return changes, services


def run_held_root(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    if out.resolve().is_relative_to(REFERENCE.resolve()) or REFERENCE.resolve().is_relative_to(
        out.resolve()
    ):
        raise ValueError("use a separate output directory")
    if not REFERENCE.exists():
        tt_utility.run_utility(REFERENCE, fetch)
    reference = REFERENCE / "per_case.json"
    if sha(reference) != cfg["previous_rows_sha256"]:
        raise ValueError("Sprint 12 reference mismatch")
    start = perf_counter()
    result, rows, fits, files, replay_s = tt_utility.evaluate(out, fetch, cfg, CONFIG_HASH)
    target = transfer.settings()
    system = transfer.ticket(target)
    with duckdb.connect() as db:
        _, cases = graph_data.inventory(db, target, system)
    names = [
        s
        for node, s in zip(system.nodes, system.services, strict=True)
        if node in {c.root for c in cases}
    ]
    raw = reference.read_bytes()
    if hashlib.sha256(raw).hexdigest() != cfg["previous_rows_sha256"]:
        raise ValueError("Sprint 12 reference changed")
    pairs = pair_rows(rows, json.loads(raw), cases, system)
    changes, services = compare(pairs, cfg, names)
    result.update(
        split_unit="root",
        bootstrap_unit="root",
        previous_rows_sha256=cfg["previous_rows_sha256"],
        changes=changes,
        services=services,
    )
    write_json(out / "eval.json", result)
    summary = [r for r in changes if r["policy"] == "utility" and r["endpoint"] == "top1_at_8"]
    labels = {"graphsage": "GraphSAGE", **tt_baselines.LABELS}
    chart = interval_chart(
        summary,
        "delta",
        "Holding out the injected service",
        "RE2-TT training only · Utility at 8 CPU queries · 45 incidents · 5 held services · known onset",
        "Ranker",
        [labels[r["method"]] for r in summary],
        "Held service minus Sprint 12 configuration split. Paired intervals resample five services. Negative values indicate a drop.",
    )
    (out / "held-root.svg").write_bytes(chart.encode())
    (out / "curves.svg").write_bytes(
        tt_policies.chart(result["metrics"], utility=True, held_root=True).encode()
    )
    files.extend(["held-root.svg", "curves.svg"])
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
