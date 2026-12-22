"""Training-only paired baseline runner. Keep all per-incident outputs local."""

import hashlib
import json
import platform
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path
from random import Random
from statistics import fmean, median, quantiles
from time import perf_counter
from typing import Any

import duckdb

from .comparison import METHODS, Schedule, compare
from .contracts import digest, encoded
from .evaluation import GroundTruth, score
from .plot import paired_chart
from .re1 import SPLIT_HASH, opaque
from .replay import RE1_TARIFF
from .report import sha, write_json
from .training import HALF, INVENTORY, training_windows

PROTOCOL_HASH = "55dd1701d6c1f7307b13aeb502fa2b21a3321f8241a3ff50875d09530c610e4a"
Row = dict[str, Any]


def protocol() -> Row:
    content = Path("configs/re1-training.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(content).hexdigest() != PROTOCOL_HASH:
        raise ValueError("training protocol drift")
    cfg: Row = json.loads(content)
    if (
        tuple(cfg["methods"]) != METHODS
        or cfg["seconds_per_side"] != HALF
        or set(RE1_TARIFF.values()) != {cfg["credits_per_request"]}
        or cfg["catalogue_size"] != len(INVENTORY) * 5
    ):
        raise ValueError("incompatible comparison")
    return cfg


def paired_interval(
    groups: list[float], draws: int, seed: int, label: str = "mad_minus_baro_top1"
) -> dict[str, float]:
    rng = Random(seed)
    means = [fmean(rng.choices(groups, k=len(groups))) for _ in range(draws)]
    cuts = quantiles(means, n=40, method="inclusive")
    return {label: fmean(groups), "low": cuts[0], "high": cuts[-1]}


def aggregate(
    rows: list[Row],
    cfg: Row,
    *,
    methods: tuple[str, ...] = METHODS,
    contrast: str = "mad_minus_baro_top1",
    seeded_policy: str = "random",
) -> tuple[list[Row], list[Row]]:
    """First average repeats of one incident across seeds, then resample whole groups."""
    metrics = []
    contrasts = []
    expected = {(b, "fixed") for b in cfg["fixed_budgets"]}
    if cfg.get("random_budget") is not None:
        expected.add((cfg["random_budget"], seeded_policy))
    by_case: dict[tuple[int, str], dict[str, list[Row]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        by_case[row["budget"], row["policy"]][row["incident_id"]].append(row)
    if set(by_case) != expected:
        raise ValueError("missing or unexpected schedule")
    population: dict[str, str] | None = None
    for (budget, policy), cases in sorted(by_case.items()):
        seeds = cfg["random_seeds"] if policy == seeded_policy else [None]
        pairs = {(seed, m) for seed in seeds for m in methods}
        identities = {key: repeats[0]["group"] for key, repeats in cases.items()}
        if len(cases) != cfg["cases"] or (population is not None and population != identities):
            raise ValueError("case population changed")
        population = identities
        differences: dict[str, list[float]] = defaultdict(list)
        summaries: dict[str, list[Row]] = defaultdict(list)
        for repeats in cases.values():
            if len(repeats) != len(pairs) or {(r["seed"], r["method"]) for r in repeats} != pairs:
                raise ValueError("unpaired results")
            if len({r["group"] for r in repeats}) != 1:
                raise ValueError("group drift")
            for seed in seeds:
                if len({r["audit_hash"] for r in repeats if r["seed"] == seed}) != 1:
                    raise ValueError("evidence mismatch")
            for method in methods:
                subset = [r for r in repeats if r["method"] == method]
                summaries[method].append(
                    {
                        key: fmean(r[key] for r in subset)
                        for key in (
                            "top1",
                            "top_k",
                            "reciprocal_rank",
                            "raw_bytes",
                            "returned_bytes",
                            "credits",
                            "queries",
                            "unavailable",
                            "abstained",
                            "failed",
                        )
                    }
                )
            differences[repeats[0]["group"]].append(
                summaries[methods[0]][-1]["top1"] - summaries[methods[1]][-1]["top1"]
            )
        if len(differences) != cfg["groups"] or any(
            len(v) * cfg["groups"] != len(cases) for v in differences.values()
        ):
            raise ValueError("unequal configuration groups")
        common = {"budget": budget, "policy": policy, "cases": len(cases), "seeds": len(seeds)}
        for method_name, values in summaries.items():
            metrics.append(
                {
                    **common,
                    "method": method_name,
                    **{key: fmean(v[key] for v in values) for key in values[0]},
                }
            )
        contrasts.append(
            {
                **common,
                **paired_interval(
                    [fmean(v) for v in differences.values()],
                    cfg["bootstrap_draws"],
                    cfg["bootstrap_seed"],
                    contrast,
                ),
            }
        )
    return metrics, contrasts


def benchmark_training(out: Path) -> dict[str, object]:
    cfg = protocol()
    schedules = [Schedule(policy="fixed", budget=b) for b in cfg["fixed_budgets"]]
    streams = {s: Random(s) for s in cfg["random_seeds"]}
    schedules.extend(
        Schedule(policy="random", budget=cfg["random_budget"], seed=s) for s in streams
    )
    out.mkdir(exist_ok=True, parents=True)
    manifest = out / "manifest.json"
    # A previous successful manifest must never describe a partial rerun.
    write_json(manifest, {"complete": False})
    rows = []
    timing = []
    sizes = []
    profile: Counter[str] = Counter()
    availability: Counter[str] = Counter()
    with (out / "traces.jsonl").open("wb") as traces:
        for case, w in training_windows():
            if case.split != "train" or case.incident != w.incident:
                raise ValueError("case isolation")
            profile["blank_first_clock"] += w.blank_clock
            profile["second_clock_missing_or_different"] += w.divergent_clock
            profile["legacy" if "re1_latency" in w.catalogue else "percentiles"] += 1
            for schedule in schedules:
                start = perf_counter()
                b = w.broker(schedule.budget)
                trace, decisions = compare(b, schedule, streams.get(schedule.seed))
                timing.append(
                    {
                        "audit_hash": decisions[0].audit_hash,
                        "episode_ms": (perf_counter() - start) * 1000,
                        "query_ms": b.timings_ms,
                    }
                )
                if any(e.cost.raw_bytes > cfg["bytes_per_credit"] for e in b.ledger):
                    raise ValueError("request exceeds frozen tariff")
                if b.total.credits > schedule.budget or b.total.queries > schedule.budget:
                    raise ValueError("overspend")
                if schedule.budget == cfg["catalogue_size"]:
                    for e in b.evidence:
                        if e.availability == "observed":
                            sizes.append(e.cost.raw_bytes)
                            availability[e.query.feature] += 1
                traces.write(
                    encoded({"trace": trace, "decisions": [d.wire() for d in decisions]}) + b"\n"
                )
                # Join only after both decisions have been finalized.
                truth = GroundTruth(
                    incident_id=case.incident,
                    service_id=opaque("service", case.service),
                    fault_type=case.fault,
                    injection_time=w.boundary,
                )
                if truth.service_id not in INVENTORY:
                    raise ValueError("unsupported root")
                for d in decisions:
                    rows.append(
                        {
                            **score(d, truth),
                            **schedule.wire(),
                            "method": d.model_version,
                            "group": str(case.group),
                            "audit_hash": d.audit_hash,
                            "failed": any(x.outcome != "accepted" for x in b.ledger),
                            "unavailable": sum(e.availability == "unavailable" for e in b.evidence),
                        }
                    )
    metrics, contrasts = aggregate(rows, cfg)
    tariff = {
        "windows": len(sizes),
        "min_bytes": min(sizes, default=None),
        "median_bytes": median(sizes) if sizes else None,
        "max_bytes": max(sizes, default=None),
    }
    if tariff != cfg["tariff_audit"] and not any(r["failed"] for r in rows):
        raise ValueError("tariff audit drift")
    result: dict[str, object] = {
        "protocol": cfg["protocol"],
        "protocol_sha256": PROTOCOL_HASH,
        "split_sha256": SPLIT_HASH,
        "split": "train",
        "groups": cfg["groups"],
        "cases": cfg["cases"],
        "episodes": len(timing),
        "predictions": len(rows),
        "inventory_size": len(INVENTORY),
        "observed_channels": dict(availability),
        "schema": dict(profile),
        "tariff_audit": tariff,
        "metrics": metrics,
        "paired_top1": contrasts,
    }
    write_json(out / "eval.json", result)
    (out / "paired.svg").write_bytes(paired_chart(contrasts).encode())
    write_json(out / "timing.json", timing)
    with duckdb.connect(":memory:") as db:
        for name, table in (("per_case", rows), ("metrics", metrics)):
            write_json(out / f"{name}.json", table)
            db.read_json(str(out / f"{name}.json"), format="array").to_parquet(
                str(out / f"{name}.parquet")
            )
    names = (
        "paired.svg",
        "per_case.json",
        "per_case.parquet",
        "metrics.json",
        "metrics.parquet",
        "eval.json",
        "traces.jsonl",
    )
    write_json(
        manifest,
        {
            "complete": True,
            "python": platform.python_version(),
            "packages": {name: version(name) for name in ("faultlens", "pydantic", "duckdb")},
            "protocol": PROTOCOL_HASH,
            "split": SPLIT_HASH,
            "source": digest({p.name: sha(p) for p in Path(__file__).parent.glob("*.py")}),
            "archive": sha(Path("data/raw/RE1-OB.zip")),
            "lock": sha(Path("requirements.lock")),
            "files": {name: sha(out / name) for name in names},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
    return result
