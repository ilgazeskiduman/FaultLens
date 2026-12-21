"""Cross-fitted service rankings and paired evaluation on the training split."""

import platform
from collections import defaultdict
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from uuid import UUID

import duckdb
import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from .benchmark import Row, aggregate, benchmark_training, protocol
from .comparison import METHODS, project
from .contracts import Diagnosis, Observation, Score, digest, encoded
from .evaluation import score_service
from .folds import (
    CONFIG_HASH,
    REPLAY,
    Episode,
    configuration,
    fit_batch,
    load_episodes,
    partitions,
    training_index,
)
from .plot import paired_chart
from .re1 import SPLIT_HASH
from .report import sha, write_json
from .scorers import service_scores
from .tabular import CHANNELS, FIELDS, LEARNERS, Matrix, fit, rank_margins
from .training import INVENTORY

ALL_METHODS = ("xgboost", "logistic", *METHODS)


def predictions(
    e: Episode,
    margins: dict[str, Matrix],
    *,
    methods: tuple[str, ...] = ALL_METHODS,
    nodes: tuple[UUID, ...] = INVENTORY,
) -> list[Diagnosis]:
    if len(set(nodes)) != len(nodes) or any(r.query.service_id not in nodes for r in e.evidence):
        raise ValueError("candidate inventory mismatch")
    readings = project(e.evidence)
    rankings: dict[str, tuple[Score, ...]] = {m: () for m in methods}
    if readings and not e.failed:
        for reference in METHODS:
            if reference in rankings:
                rankings[reference] = service_scores(nodes, readings, reference)
        for method in methods:
            if method not in METHODS:
                rankings[method] = rank_margins(nodes, margins[method])
    observations = tuple(
        Observation(
            service_id=r.query.service_id,
            evidence_id=r.evidence_id,
            feature=r.query.feature,
            unit=r.unit,
            value=r.summary.after,
        )
        for r in e.evidence
        if r.availability == "observed" and r.summary.after is not None
    )
    decisions = []
    for name, ranking in rankings.items():
        candidates = tuple(s.service_id for s in ranking[:3])
        decisions.append(
            Diagnosis(
                incident_id=e.incident,
                status="candidate_set" if ranking else "abstain",
                ranking=ranking,
                prediction_set=candidates,
                observations=observations,
                inferences=(),
                limitations=("Uncalibrated oracle-onset training comparison.",),
                cost=e.cost,
                model_version=name,
                policy_version=e.schedule.policy + "-train-v1",
                audit_hash=e.audit,
            )
        )
    return decisions


def summarize_oof(rows: list[Row], replay: Row) -> tuple[list[Row], list[Row]]:
    metrics, contrasts = aggregate(
        rows, replay, methods=ALL_METHODS, contrast="xgboost_minus_logistic"
    )
    for method in LEARNERS:
        pair = (method, "baro-score")
        _, vs_reference = aggregate(
            [r for r in rows if r["method"] in pair],
            replay,
            methods=pair,
            contrast=method + "_minus_baro",
        )
        for row, reference in zip(contrasts, vs_reference, strict=True):
            row[method + "_vs_baro"] = {
                "delta": reference[method + "_minus_baro"],
                "low": reference["low"],
                "high": reference["high"],
            }
    return metrics, contrasts


def write_tables(out: Path, metrics: list[Row], rows: list[Row]) -> list[str]:
    files = []
    with duckdb.connect(":memory:") as db:
        for name, table in (("metrics", metrics), ("per_case", rows)):
            write_json(out / f"{name}.json", table)
            db.read_json(str(out / f"{name}.json"), format="array").to_parquet(
                str(out / f"{name}.parquet")
            )
            files.extend([f"{name}.json", f"{name}.parquet"])
    return files


def run_tabular(out: Path) -> dict[str, object]:
    cfg = configuration()
    replay = protocol()
    index, targets = training_index(cfg)
    if not (REPLAY / "traces.jsonl").exists():
        benchmark_training(REPLAY)
    if out.resolve() == REPLAY.resolve():
        raise ValueError("use a separate output directory")
    episodes = load_episodes(REPLAY / "traces.jsonl", cfg, index)
    by_schedule: dict[tuple[int, str], list[Episode]] = defaultdict(list)
    for e in episodes:
        by_schedule[e.schedule.budget, e.schedule.policy].append(e)
    out.mkdir(exist_ok=True, parents=True)
    write_json(out / "manifest.json", {"complete": False})
    rows: list[Row] = []
    fits = []
    times = []
    files = []
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as predictions_file:
        for (budget, policy), subset in sorted(by_schedule.items()):
            for fold, train, held in partitions(subset, cfg, replay):
                x, y, weights = fit_batch(train, {e.incident: targets[e.incident] for e in train})
                start = perf_counter()
                fitted = fit(x, y, weights, cfg)
                elapsed = perf_counter() - start
                scores = fitted.margins(np.concatenate([e.matrix for e in held]))
                times.append(
                    {
                        "budget": budget,
                        "policy": policy,
                        "fold": fold,
                        "fit_s": elapsed,
                        "predict_s": perf_counter() - start - elapsed,
                    }
                )
                filename = f"models/{budget}-{policy}-{fold}.json"
                write_json(out / filename, fitted.export())
                files.append(filename)
                fits.append(
                    {
                        "budget": budget,
                        "policy": policy,
                        "fold": fold,
                        "fit_cases": len({e.incident for e in train}),
                        "held_cases": len({e.incident for e in held}),
                        "fit_groups": sorted({str(e.group) for e in train}),
                        "held_groups": sorted({str(e.group) for e in held}),
                        "effective_rows": float(weights.sum()),
                        "artifact": filename,
                    }
                )
                for i, episode in enumerate(held):
                    sl = slice(i * len(INVENTORY), (i + 1) * len(INVENTORY))
                    ds = predictions(episode, {k: v[sl] for k, v in scores.items()})
                    predictions_file.write(
                        encoded(
                            {
                                "fold": fold,
                                "schedule": episode.schedule.wire(),
                                "decisions": [d.wire() for d in ds],
                            }
                        )
                        + b"\n"
                    )
                    for d in ds:
                        rows.append(
                            {
                                **score_service(d, episode.incident, targets[episode.incident]),
                                **episode.schedule.wire(),
                                "group": str(episode.group),
                                "fold": fold,
                                "audit_hash": d.audit_hash,
                                "method": d.model_version,
                                "failed": episode.failed,
                                "unavailable": sum(
                                    r.availability == "unavailable" for r in episode.evidence
                                ),
                            }
                        )
    metrics, contrasts = summarize_oof(rows, replay)
    result: dict[str, object] = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "split": "train",
        "cases": len(index),
        "groups": replay["groups"],
        "folds": len(cfg["held_out_groups"]),
        "episodes": len(episodes),
        "predictions": len(rows),
        "features": len(CHANNELS) * len(FIELDS),
        "trace_digest": cfg["trace_digest"],
        "metrics": metrics,
        "paired_top1": contrasts,
    }
    write_json(out / "eval.json", result)
    (out / "paired.svg").write_bytes(paired_chart(contrasts, tabular=True).encode())
    write_json(out / "fits.json", fits)
    write_json(out / "timing.json", times)
    files.extend(["eval.json", "predictions.jsonl", "fits.json", "paired.svg"])
    files.extend(write_tables(out, metrics, rows))
    write_json(
        out / "manifest.json",
        {
            "complete": True,
            "python": platform.python_version(),
            "versions": {
                p: version(p)
                for p in (
                    "faultlens",
                    "numpy",
                    "scipy",
                    "scikit-learn",
                    "xgboost-cpu",
                    "duckdb",
                    "pydantic",
                )
            },
            "config": CONFIG_HASH,
            "split": SPLIT_HASH,
            "trace_digest": cfg["trace_digest"],
            "source": digest({p.name: sha(p) for p in Path(__file__).parent.glob("*.py")}),
            "lock": sha(Path("requirements.lock")),
            "files": {name: sha(out / name) for name in files},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
    return result
