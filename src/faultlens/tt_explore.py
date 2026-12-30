"""Interleave label-blind exploration with the frozen Sprint 13 policies."""

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter
from uuid import UUID

import duckdb
import numpy as np
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]
from xgboost import Booster, XGBRegressor

from . import graph_data, transfer, tt_baselines, tt_budgets, tt_held_root, tt_policies
from .benchmark import Row, paired_interval
from .comparison import Schedule
from .contracts import DependencyEdge, EvidenceRecord
from .folds import Episode
from .graph_eval import cpu_inputs
from .graph_policy import choose, neighbors
from .graphsage import adjacency
from .report import write_json
from .tabular import CHANNELS, FIELDS, Matrix
from .temporal_eval import Selector, acquire_series, record_predictions
from .utility import Policy

CONFIG_HASH = "45e3c9e6cc4fc2fb1e53c824e355ec7348bca1cd258b905540145f10308ad0bd"
REFERENCE = Path("artifacts/tt-held-root")


def protocol() -> Row:
    raw = Path("configs/tt-explore.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("exploration protocol drift")
    cfg: Row = json.loads(raw)
    if cfg["held_root_config_sha256"] != tt_held_root.CONFIG_HASH:
        raise ValueError("held-root protocol drift")
    return {**tt_held_root.protocol(), **cfg, "policies": cfg["arms"]}


@dataclass
class Explorer:
    greedy: Selector
    arm: str
    period: int
    permutation: tuple[UUID, ...]
    profile: dict[UUID, float] | None = None
    max_degree: int = 1

    def __call__(
        self,
        order: tuple[UUID, ...],
        edges: tuple[DependencyEdge, ...],
        paid: tuple[EvidenceRecord, ...],
    ) -> UUID:
        targeted = self.arm in ("lottery", "sparse")
        if (not targeted and self.arm not in ("utility", "explore", "hybrid")) or self.period < 1:
            raise ValueError("invalid exploration rule")
        step = len(paid) + 1
        if self.arm == "utility" or step % self.period:
            return self.greedy(order, edges, paid)
        odd = (step // self.period) % 2 == 1
        if (self.arm == "hybrid" and odd) or (targeted and not odd):
            return choose("centrality", order, neighbors(order, edges), paid)
        if len(self.permutation) != len(order) or set(self.permutation) != set(order):
            raise ValueError("invalid exploration permutation")
        bought = {r.query.service_id for r in paid}
        remaining = [node for node in self.permutation if node not in bought]
        if not remaining:
            raise ValueError("exhausted catalogue")
        if targeted:
            links = neighbors(order, edges)
            eligible = [node for node in remaining if len(links[node]) <= self.max_degree]
            if eligible:
                if self.arm == "lottery":
                    return eligible[0]
                if self.profile is None or self.profile.keys() != set(order):
                    raise ValueError("incomplete load profile")
                return max(eligible, key=self.profile.__getitem__)
        return remaining[0]


def verified(name: str, expected: str) -> bytes:
    raw = (REFERENCE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"changed Sprint 13 artifact: {name}")
    return raw


def frozen_scores(
    episodes: list[Episode],
    graphs: dict[UUID, Matrix],
    model: Row,
    nodes: tuple[UUID, ...],
    cfg: Row,
) -> dict[str, Matrix]:
    """Use the original nine-case inference batches. No labels or adaptation."""
    tab = model["tabular"]
    if (
        tuple(tab["fields"]) != FIELDS
        or tuple(tab["channels"]) != CHANNELS
        or [r["seed"] for r in model["graphsage"]] != cfg["seeds"]
    ):
        raise ValueError("invalid frozen rankers")
    weights = [
        {k: np.asarray(v, dtype=float) for k, v in r["weights"].items()} for r in model["graphsage"]
    ]
    inputs = cpu_inputs(episodes, nodes, cfg["width"])
    edges = np.stack([graphs[e.incident] for e in episodes])
    x = np.concatenate([e.matrix for e in episodes])
    lr = tab["logistic"]
    logits = ((x - lr["mean"]) / lr["scale"]) @ np.asarray(lr["weights"]) + lr["intercept"]
    trees = Booster(params={"nthread": 1})
    trees.load_model(bytearray(json.dumps(tab["xgboost"]).encode()))
    margins = trees.inplace_predict(x, predict_type="margin")
    shape = (len(episodes), len(nodes))
    return {
        "graphsage": transfer.mean_logits(inputs, edges, weights),
        "logistic": logits.reshape(shape),
        "xgboost": np.asarray(margins, dtype=float).reshape(shape),
    }


def replay(
    out: Path,
    cfg: Row,
    cases: list[graph_data.Case],
    system: graph_data.System,
    manifest: Row,
    profiles: dict[int, dict[UUID, float]] | None = None,
) -> tuple[dict[Schedule, list[Episode]], dict[UUID, Matrix], Row]:
    policies = {}
    for fold in range(cfg["folds"]):
        name = f"teacher/{fold}.json"
        model = XGBRegressor(n_jobs=1)
        model.load_model(bytearray(verified(name, manifest["files"][name])))
        policies[fold] = Policy(model)
    batches: dict[Schedule, list[Episode]] = defaultdict(list)
    graphs = {}
    streams = {s: Random(s) for s in cfg["random_seeds"]}
    extra = {s: Random(s + cfg["exploration_seed_offset"]) for s in streams}
    nodes = system.nodes
    with duckdb.connect(config={"threads": 2}) as db, (out / "traces.jsonl").open("wb") as stream:
        for case in cases:
            create = graph_data.broker_factory(db, case, system)
            orders = tt_budgets.orders(len(nodes), streams)
            draws = tt_budgets.orders(len(nodes), extra)
            for budget in cfg["budgets"][:-1]:
                for seed, order in orders.items():
                    for arm in cfg["arms"]:
                        schedule = Schedule(policy=arm, budget=budget, seed=seed)
                        selector = Explorer(
                            policies[case.fold],
                            arm,
                            cfg["period"],
                            tuple(nodes[i] for i in draws[seed]),
                            profiles[case.fold]
                            if profiles is not None and arm == "sparse"
                            else None,
                            cfg.get("max_degree", 1),
                        )
                        broker = create(budget)
                        if case.incident not in graphs:
                            graphs[case.incident] = adjacency(nodes, broker.graph)
                        batches[schedule].append(
                            acquire_series(
                                broker, case.group, case.fold, stream, schedule, order, selector
                            )
                        )
    counts = Counter({arm: 0 for arm in cfg["arms"]})
    forced = Counter({arm: 0 for arm in cfg["arms"]})
    degree = Counter({arm: 0 for arm in cfg["arms"]})
    for s, batch in batches.items():
        counts[s.policy] += sum(e.cost.queries for e in batch)
        if s.policy != "utility":
            slots = s.budget // cfg["period"]
            forced[s.policy] += slots * len(batch)
            if s.policy == "hybrid":
                degree[s.policy] += (slots + 1) // 2 * len(batch)
            elif s.policy in ("sparse", "lottery"):
                degree[s.policy] += slots // 2 * len(batch)
    if sum(p.decisions for p in policies.values()) != sum(counts.values()) - sum(forced.values()):
        raise ValueError("incorrect exploration count")
    return (
        batches,
        graphs,
        {"queries": dict(counts), "forced": dict(forced), "degree": dict(degree)},
    )


def score(
    out: Path,
    cfg: Row,
    cases: list[graph_data.Case],
    nodes: tuple[UUID, ...],
    manifest: Row,
    batches: dict[Schedule, list[Episode]],
    graphs: dict[UUID, Matrix],
) -> tuple[list[Row], list[Row]]:
    registry = json.loads(verified("fits.json", cfg["held_fits_sha256"]))
    fits = []
    rows = []
    targets = {c.incident: c.root for c in cases}
    with threadpool_limits(limits=1), (out / "predictions.jsonl").open("wb") as stream:
        for fit in registry:
            b, seed, k = fit["budget"], fit["seed"], fit["fold"]
            if b == cfg["reference"]:
                continue
            name = f"models/{b}/{seed}/{k}.json"
            if (
                fit["artifact"] != name
                or fit["policy"] != "random"
                or set(fit["held_groups"]) != {str(c.group) for c in cases if c.fold == k}
                or set(fit["fit_groups"]) != {str(c.group) for c in cases if c.fold != k}
            ):
                raise ValueError("misaligned frozen fit")
            expected = manifest["files"][name]
            model = json.loads(verified(name, expected))
            fits.append(
                {
                    **fit,
                    "sha256": expected,
                    "selector_sha256": manifest["files"][f"teacher/{k}.json"],
                }
            )
            for arm in cfg["arms"]:
                s = Schedule(policy=arm, budget=b, seed=seed)
                held = [e for e in batches[s] if e.fold == k]
                if len(held) != fit["held_cases"]:
                    raise ValueError("incorrect frozen batch")
                scores = frozen_scores(held, graphs, model, nodes, cfg)
                scored = record_predictions(
                    stream, held, scores, targets, tuple(cfg["methods"]), nodes, audit_ties=True
                )
                coverage = {
                    e.audit: targets[e.incident] in {r.query.service_id for r in e.evidence}
                    for e in held
                }
                for r in scored:
                    r["root_queried"] = coverage[r["audit_hash"]]
                rows.extend(scored)
    return rows, fits


def check_greedy(rows: list[Row], old: list[Row], policy: str = "utility") -> None:
    def key(r: Row) -> tuple[str, int, int, str]:
        return r["incident_id"], r["budget"], r["seed"], r["method"]

    control = {key(r): r for r in old if r["policy"] == policy}
    for r in rows:
        if r["policy"] == policy and control.pop(key(r), None) != r:
            raise ValueError(f"greedy replay drift for {policy}")
    if control:
        raise ValueError("missing greedy results")


def paired(rows: list[Row], cfg: Row, names: list[str]) -> tuple[list[Row], list[Row]]:
    """Match each case and order seed before counting gains and losses within roots."""
    cells: dict[tuple[str, int, str, int], dict[tuple[str, int], Row]] = defaultdict(dict)
    for r in rows:
        cell = cells[r["policy"], r["budget"], r["method"], r["fold"]]
        key = (r["incident_id"], r["seed"])
        if key in cell:
            raise ValueError("duplicate trajectory")
        cell[key] = r
    effects: list[Row] = []
    services: list[Row] = []
    reference = cfg["arms"][0]
    for arm in cfg["arms"][1:]:
        for b in cfg["budgets"][:-1]:
            for method in cfg["methods"]:
                for field in ("top1", "root_queried") if method == "graphsage" else ("top1",):
                    groups = []
                    for fold, service in enumerate(names):
                        control = cells[reference, b, method, fold]
                        sample = cells[arm, b, method, fold]
                        if (
                            not sample
                            or sample.keys() != control.keys()
                            or any(sample[k]["group"] != control[k]["group"] for k in sample)
                        ):
                            raise ValueError("unpaired exploration")
                        diffs = [sample[k][field] - control[k][field] for k in sample]
                        groups.append(
                            {
                                "service": service,
                                "control_hits": sum(r[field] for r in control.values()),
                                "hits": sum(r[field] for r in sample.values()),
                                "replays": len(sample),
                                "gains": diffs.count(1),
                                "losses": diffs.count(-1),
                                "delta": fmean(diffs),
                            }
                        )
                    meta = {"policy": arm, "method": method, "budget": b, "endpoint": field}
                    services.extend({**meta, **g} for g in groups)
                    effects.append(
                        {
                            **meta,
                            **{
                                k: sum(g[k] for g in groups)
                                for k in ("control_hits", "hits", "replays", "gains", "losses")
                            },
                            **paired_interval(
                                [g["delta"] for g in groups],
                                cfg["bootstrap_draws"],
                                cfg["bootstrap_seed"],
                                f"delta_vs_{reference}",
                            ),
                        }
                    )
    return effects, services


def run_explore(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    for folder in (REFERENCE, tt_held_root.REFERENCE):
        if out.resolve().is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(
            out.resolve()
        ):
            raise ValueError("use a separate output directory")
    if not REFERENCE.exists():
        tt_held_root.run_held_root(REFERENCE, fetch)
    manifest = json.loads((REFERENCE / "manifest.json").read_bytes())
    if not manifest["complete"] or manifest["config"] != tt_held_root.CONFIG_HASH:
        raise ValueError("incomplete Sprint 13 reference")
    start = perf_counter()
    write_json(out / "manifest.json", {"complete": False})
    target = transfer.settings()
    system = transfer.ticket(target)
    graph_data.verify_all(target, fetch)
    with duckdb.connect() as db:
        _, original = graph_data.inventory(db, target, system)
    cases = graph_data.root_folds(original, system)
    batches, graphs, costs = replay(out, cfg, cases, system, manifest)
    replay_s = perf_counter() - start
    rows, fits = score(out, cfg, cases, system.nodes, manifest, batches, graphs)
    old = json.loads(verified("per_case.json", cfg["held_rows_sha256"]))
    check_greedy(rows, old)
    full = [r for r in old if r["policy"] == "fixed"]
    metrics, areas = tt_policies.summarize(
        [{**r, "group": str(r["fold"])} for r in rows + full], {**cfg, "groups": cfg["folds"]}
    )
    names = [
        s
        for n, s in zip(system.nodes, system.services, strict=True)
        if n in {c.root for c in cases}
    ]
    effects, services = paired(rows, cfg, names)
    result: Row = {
        "protocol": cfg["protocol"],
        "config_sha256": CONFIG_HASH,
        "reference_sha256": cfg["held_rows_sha256"],
        "system": system.name,
        "split": "train",
        "bootstrap_unit": "root",
        "cases": len(cases),
        "folds": cfg["folds"],
        "budgets": cfg["budgets"],
        "seeds": cfg["random_seeds"],
        "primary": cfg["primary"],
        "period": cfg["period"],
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
    (out / "exploration.svg").write_bytes(
        tt_policies.chart(metrics, held_root=True, exploration=True).encode()
    )
    files = ["traces.jsonl", "predictions.jsonl", "eval.json", "exploration.svg", "fits.json"]
    tt_baselines.finish(out, files, fits, metrics, rows, start, replay_s, CONFIG_HASH)
    return result
