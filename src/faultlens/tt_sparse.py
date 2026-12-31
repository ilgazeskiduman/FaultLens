"""Compare low-degree exploration with Sprint 14 on the same held-service folds."""

import hashlib
import json
from math import isfinite
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import UUID

import duckdb

from . import graph_data, transfer, tt_baselines, tt_explore, tt_held_root, tt_policies
from .benchmark import Row
from .report import write_json

CONFIG_HASH = "e7e5c4394b71baa923345cf2b8a2cef0370dbf86f0e46b554fc6435c53f1d530"
REFERENCE = Path("artifacts/tt-explore")


def protocol() -> Row:
    raw = Path("configs/tt-sparse.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("sparse protocol drift")
    cfg: Row = json.loads(raw)
    if cfg["explore_config_sha256"] != tt_explore.CONFIG_HASH:
        raise ValueError("Sprint 14 protocol drift")
    return {**tt_explore.protocol(), **cfg, "policies": cfg["arms"]}


def training_medians(
    raw: bytes, cases: list[graph_data.Case], nodes: tuple[UUID, ...]
) -> dict[UUID, dict[UUID, float]]:
    """Project only pre-onset CPU medians from paid training evidence."""
    observations: dict[UUID, dict[UUID, float]] = {}
    for case, line in zip(cases, raw.splitlines(), strict=True):
        trace = json.loads(line)
        if (
            case.split != "train"
            or trace["spec"]["incident_id"] != str(case.incident)
            or trace["spec"]["split_id"] != "train"
            or case.incident in observations
            or trace["schedule"]["policy"] != "fixed"
            or trace["schedule"]["budget"] != len(nodes)
        ):
            raise ValueError("unexpected profile trace")
        values: dict[UUID, float] = {}
        for record, entry in zip(trace["evidence"], trace["ledger"], strict=True):
            q = record["query"]
            node = UUID(q["service_id"])
            before = record["summary"]["before"]
            if (
                node in values
                or record["availability"] != "observed"
                or q["feature"] != "re1_cpu"
                or q["incident_id"] != str(case.incident)
                or entry["outcome"] != "accepted"
                or entry["evidence_id"] != record["evidence_id"]
                or before is None
                or not isfinite(before)
                or before < 0
            ):
                raise ValueError("invalid profile evidence")
            values[node] = before
        if values.keys() != set(nodes):
            raise ValueError("incomplete training snapshot")
        observations[case.incident] = values
    return observations


def load_profiles(
    raw: bytes, cases: list[graph_data.Case], nodes: tuple[UUID, ...]
) -> tuple[dict[int, dict[UUID, float]], list[Row]]:
    observations = training_medians(raw, cases, nodes)
    profiles = {}
    audit = []
    for fold in range(5):
        train = [c for c in cases if c.fold != fold]
        held = [c for c in cases if c.fold == fold]
        if (
            len(train) != 36
            or len(held) != 9
            or len({c.root for c in held}) != 1
            or {c.root for c in held} & {c.root for c in train}
        ):
            raise ValueError("invalid fold for historical load")
        profile = {n: median(observations[c.incident][n] for c in train) for n in nodes}
        profiles[fold] = profile
        audit.append(
            {
                "fold": fold,
                "fit_incidents": [str(c.incident) for c in train],
                "median_cpu": [profile[n] for n in nodes],
            }
        )
    return profiles, audit


def reference_manifest(folder: Path, digest: str) -> Row:
    status: Row = json.loads((folder / "manifest.json").read_bytes())
    if not status["complete"] or status["config"] != digest:
        raise ValueError("incomplete reference")
    return status


def run_sparse(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    for folder in (REFERENCE, tt_explore.REFERENCE, tt_held_root.REFERENCE):
        if out.resolve().is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(
            out.resolve()
        ):
            raise ValueError("use a separate output directory")
    if not REFERENCE.exists():
        tt_explore.run_explore(REFERENCE, fetch)
    reference_manifest(REFERENCE, tt_explore.CONFIG_HASH)
    status = reference_manifest(tt_explore.REFERENCE, tt_held_root.CONFIG_HASH)
    start = perf_counter()
    write_json(out / "manifest.json", {"complete": False})
    target = transfer.settings()
    system = transfer.ticket(target)
    graph_data.verify_all(target, fetch)
    with duckdb.connect() as db:
        _, original = graph_data.inventory(db, target, system)
    cases = graph_data.root_folds(original, system)
    profiles, audit = load_profiles(
        tt_explore.verified("traces.jsonl", cfg["target_trace_sha256"]), cases, system.nodes
    )
    write_json(out / "profiles.json", audit)
    batches, graphs, costs = tt_explore.replay(out, cfg, cases, system, status, profiles)
    replay_s = perf_counter() - start
    rows, fits = tt_explore.score(out, cfg, cases, system.nodes, status, batches, graphs)

    raw = (REFERENCE / "per_case.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != cfg["explore_rows_sha256"]:
        raise ValueError("Sprint 14 reference drift")
    tt_explore.check_greedy(rows, json.loads(raw), "hybrid")
    old = json.loads(tt_explore.verified("per_case.json", cfg["held_rows_sha256"]))
    full = [r for r in old if r["policy"] == "fixed"]
    metrics, areas = tt_policies.summarize(
        [{**r, "group": str(r["fold"])} for r in rows + full], {**cfg, "groups": cfg["folds"]}
    )
    names = [
        s
        for n, s in zip(system.nodes, system.services, strict=True)
        if n in {c.root for c in cases}
    ]
    effects, services = tt_explore.paired(rows, cfg, names)
    primary = next(
        r
        for r in services
        if r["service"] == "ts-auth-service"
        and r["endpoint"] == "root_queried"
        and r["policy"] == "sparse"
        and r["budget"] == cfg["primary_budget"]
    )
    result: Row = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "reference_sha256": cfg["explore_rows_sha256"],
        "system": system.name,
        "split": "train",
        "bootstrap_unit": "root",
        "cases": len(cases),
        "folds": cfg["folds"],
        "budgets": cfg["budgets"],
        "seeds": cfg["random_seeds"],
        "primary": cfg["primary"],
        "primary_result": primary,
        "period": cfg["period"],
        "max_degree": cfg["max_degree"],
        "profile": cfg["profile"],
        "profile_source_queries": len(cases) * len(system.nodes),
        "predictions": len(rows),
        "shared_full_predictions": len(full),
        "frozen_fits": len(fits),
        "costs": costs,
        "metrics": metrics,
        "areas": areas,
        "effects": effects,
        "services": services,
    }
    write_json(out / "eval.json", result)
    (out / "sparse.svg").write_bytes(
        tt_policies.chart(metrics, held_root=True, sparse=True).encode()
    )
    files = [
        "profiles.json",
        "traces.jsonl",
        "predictions.jsonl",
        "eval.json",
        "sparse.svg",
        "fits.json",
    ]
    tt_baselines.finish(out, files, fits, metrics, rows, start, replay_s, CONFIG_HASH)
    return result
