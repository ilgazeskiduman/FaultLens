"""Paired policy evaluation with common fold weights and a shared full endpoint."""

import hashlib
import json
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from statistics import fmean
from time import perf_counter

from . import tt_baselines, tt_budgets
from .benchmark import Row, aggregate, paired_interval
from .report import write_json

CONFIG_HASH = "df4503aa64facf3f942814366e20b658123da22b6a77b2c49ba16b834a48e248"


def protocol() -> Row:
    raw = Path("configs/tt-policies.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("Train Ticket policy protocol drift")
    cfg: Row = json.loads(raw)
    if cfg["budget_config_sha256"] != tt_budgets.CONFIG_HASH:
        raise ValueError("budget configuration drift")
    return {**tt_budgets.protocol(), **cfg}


def area(points: dict[int, float]) -> float:
    """Normalized trapezoidal area across the measured query range."""
    grid = sorted(points)
    if len(grid) < 2:
        raise ValueError("need at least two budgets")
    return sum((b - a) * (points[b] + points[a]) / 2 for a, b in pairwise(grid)) / (
        grid[-1] - grid[0]
    )


def summarize(rows: list[Row], cfg: Row) -> tuple[list[Row], list[Row]]:
    full = cfg["reference"]
    policies = cfg["policies"]
    control = policies[0]
    delta = f"delta_vs_{control}"
    methods = tuple(cfg["methods"])
    buckets: dict[tuple[int, str], list[Row]] = defaultdict(list)
    for r in rows:
        if r["queries"] != r["budget"] or r["credits"] != r["budget"]:
            raise ValueError("query cost mismatch")
        buckets[r["budget"], r["policy"]].append(r)
    expected = {(b, p) for b in cfg["budgets"][:-1] for p in policies} | {(full, "fixed")}
    if set(buckets) != expected:
        raise ValueError("incomplete policy grid")
    population = {r["incident_id"]: (r["fold"], r["group"]) for r in buckets[full, "fixed"]}
    if len(population) != cfg["cases"] or any(
        population.get(r["incident_id"]) != (r["fold"], r["group"]) for r in rows
    ):
        raise ValueError("policy population drift")
    metrics = []
    # Equal seed counts and equal group sizes are enforced by aggregate.
    grouped: dict[tuple[str, str, str], dict[int, float]] = defaultdict(dict)
    groups = sorted({g for _, g in population.values()})
    for policy in policies:
        for b in cfg["budgets"]:
            subset = buckets[full, "fixed"] if b == full else buckets[b, policy]
            spec = {
                **cfg,
                "fixed_budgets": [full] if b == full else [],
                "random_budget": None if b == full else b,
            }
            points, _ = aggregate(subset, spec, methods=methods, seeded_policy=policy)
            for m in points:
                method = m["method"]
                selected = [r for r in subset if r["method"] == method]
                for g in groups:
                    grouped[policy, method, g][b] = fmean(
                        r["top1"] for r in selected if r["group"] == g
                    )
                diff = [
                    grouped[policy, method, g][b] - grouped[control, method, g][b] for g in groups
                ]
                metrics.append(
                    {
                        **m,
                        "policy": policy,
                        "shared_endpoint": b == full,
                        "root_queried": fmean(r["root_queried"] for r in selected),
                        "uniform_top1": fmean(r["uniform_top1"] for r in selected),
                        "first_place_ties": sum(r["first_place_size"] > 1 for r in selected),
                        **paired_interval(
                            diff, cfg["bootstrap_draws"], cfg["bootstrap_seed"], delta
                        ),
                    }
                )
    areas = []
    for method in methods:
        reference = [area(grouped[control, method, g]) for g in groups]
        for policy in policies:
            values = [area(grouped[policy, method, g]) for g in groups]
            diff = [x - y for x, y in zip(values, reference, strict=True)]
            areas.append(
                {
                    "policy": policy,
                    "method": method,
                    "normalized_area": fmean(values),
                    **paired_interval(diff, cfg["bootstrap_draws"], cfg["bootstrap_seed"], delta),
                }
            )
    return metrics, areas


def chart(
    metrics: list[Row],
    *,
    utility: bool = False,
    held_root: bool = False,
    exploration: bool = False,
    sparse: bool = False,
) -> str:
    """Share the horizontal scale and keep all five accuracy panels on the same axis."""
    styles = {
        "random": ("#53627b", "5 4"),
        "centrality": ("#0064ae", "none"),
        "neighborhood": ("#b44313", "10 3 2 3"),
    }
    labels = {"coverage": "Root queried", "graphsage": "GraphSAGE", **tt_baselines.LABELS}
    budgets = protocol()["budgets"]
    if utility or exploration or sparse:
        styles["utility"] = ("#7b32a8", "none")
        budgets = sorted([*budgets, 8])
    if exploration:
        styles = {
            "utility": ("#7b32a8", "5 4"),
            "explore": ("#006a63", "none"),
            "hybrid": ("#b44313", "10 3 2 3"),
        }
    if sparse:
        styles = {
            "hybrid": ("#b44313", "10 3 2 3"),
            "lottery": ("#53627b", "5 4"),
            "sparse": ("#006a63", "none"),
        }
    points = {(m["method"], m["policy"], m["budget"]): m for m in metrics}
    if len(points) != len(metrics) or set(points) != {
        (m, p, b) for m in list(labels)[1:] for p in styles for b in budgets
    }:
        raise ValueError("incomplete chart")
    ceiling = max(50, 10 * int(max(m["top1"] for m in metrics) * 10 + 1))
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1020" height="676" viewBox="0 0 1020 676">',
        "<title>Train Ticket root query coverage and top-1 accuracy by policy</title>",
        '<rect width="100%" height="100%" fill="#f7f9fc"/>',
        '<g font-family="Segoe UI, sans-serif" fill="#172e49">',
        '<text x="26" y="36" font-size="23" font-weight="600">Train Ticket · Which services should we query?</text>',
        '<text x="26" y="64" font-size="15">Root query coverage and top-1 accuracy · 45 training incidents · 41 services · known onset</text>',
    ]
    if exploration:
        svg[-2] = svg[-2].replace(
            "Which services should we query?", "Does controlled exploration help?"
        )
    if sparse:
        svg[-2] = svg[-2].replace(
            "Which services should we query?", "Exploring low-degree services"
        )
    if held_root:
        svg[-1] = svg[-1].replace(
            "45 training incidents",
            "45 training incidents · one injected service held out per fold",
        )
    for i, (p, (color, dash)) in enumerate(styles.items()):
        x = 28 + 205 * i
        svg.append(
            f'<path d="M{x} 96h39" stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/><text x="{x + 49}" y="101" font-size="16">{p.title()}</text>'
        )
    for i, (method, label) in enumerate(labels.items()):
        left = 64 + 336 * (i % 3)
        base = 322 + 240 * (i // 3)
        limit = 100 if i == 0 else ceiling
        svg.append(
            f'<text x="{left}" y="{base - 171}" font-size="18" font-weight="600">{label}</text>'
        )
        for tick in (0, limit / 2, limit):
            y = base - 146 * tick / limit
            svg.append(
                f'<path d="M{left} {y}h244" stroke="#ccd7e4"/><text x="{left - 9}" y="{y + 5}" text-anchor="end" font-size="14">{tick:g}%</text>'
            )
        for b in budgets:
            x = left + 244 * (b - 5) / 36
            svg.append(
                f'<text x="{x:.2f}" y="{base + 24}" text-anchor="middle" font-size="14">{b}</text>'
            )
        for p, (color, dash) in styles.items():
            coords = []
            for b in budgets:
                value = points[method if i else "graphsage", p, b]["top1" if i else "root_queried"]
                x = left + 244 * (b - 5) / 36
                y = base - 146 * 100 * value / limit
                coords.append(f"{x:.2f},{y:.2f}")
                svg.append(
                    f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3.5" fill="{color}"><title>{p.title()} · {b} queries · {value:.1%}</title></circle>'
                )
            svg.append(
                f'<polyline points="{" ".join(coords)}" stroke="{color}" stroke-width="2.5" stroke-dasharray="{dash}" fill="none"/>'
            )
    svg.extend(
        [
            '<text x="510" y="620" font-size="16" text-anchor="middle">Paid CPU queries per incident</text>',
            '<text x="26" y="654" font-size="14">Three order seeds per partial budget. All policies share fitted rankers and the 41-query endpoint. Pre-alert graph supplied up front.</text></g></svg>',
        ]
    )
    return "\n".join(svg)


def run_policies(out: Path, fetch: bool = False) -> Row:
    start = perf_counter()
    cfg = protocol()
    result, rows, fits, files, replay_s = tt_budgets.collect(out, fetch, cfg, start)
    metrics, areas = summarize(rows, cfg)
    result.update(
        config_sha256=CONFIG_HASH,
        fit_policy=cfg["fit_policy"],
        metrics=metrics,
        areas=areas,
        random_trace_sha256=cfg["random_trace_sha256"],
    )
    write_json(out / "eval.json", result)
    (out / "policies.svg").write_bytes(chart(metrics).encode())
    files.append("policies.svg")
    tt_baselines.finish(out, files, fits, metrics, rows, start, replay_s, CONFIG_HASH)
    return result
