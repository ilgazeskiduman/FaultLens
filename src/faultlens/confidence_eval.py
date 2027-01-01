"""Trusted grouped evaluation of the frozen terminal loss policy."""

import json
from collections import Counter
from dataclasses import asdict, dataclass
from math import exp, fsum
from pathlib import Path
from statistics import fmean
from time import perf_counter
from typing import Literal
from uuid import UUID

from . import (
    confidence,
    crossfit,
    graph_data,
    loss,
    loss_eval,
    network_eval,
    stopping,
    transfer,
    tt_baselines,
    validation,
)
from .benchmark import Row, paired_interval
from .contracts import Diagnosis, digest, encoded
from .evaluation import score_service
from .report import write_json

CONFIG_HASH = "b712331e056d1b8f7a29303a939ab33e2e35855ea856950535b4a4ab43a67383"
type Split = Literal["validation", "calibration"]


def protocol() -> Row:
    path = Path("configs/confidence.json")
    if validation.fingerprint(path) != CONFIG_HASH:
        raise ValueError("confidence protocol drift")
    cfg = json.loads(path.read_bytes())
    base = loss_eval.protocol()
    if (
        cfg["loss_config_sha256"] != loss_eval.CONFIG_HASH
        or any(
            validation.fingerprint(Path(__file__).with_name(k + ".py")) != v
            for k, v in cfg["terminal_sha256"].items()
        )
        or cfg["files"].keys() & base["files"].keys()
    ):
        raise ValueError("Sprint 24 drift or split overlap")
    cfg["calibration_files"] = cfg.pop("files")
    return {**base, **cfg}


@dataclass(frozen=True)
class Outcome:
    decision: Diagnosis
    root: UUID
    group: UUID

    def target(self) -> tuple[tuple[float, ...], int]:
        scores = self.decision.ranking
        return tuple(s.logit for s in scores), [s.service_id for s in scores].index(self.root)


def replay(
    out: Path, cfg: Row, split: Split, fetch: bool, files: list[str], fits: list[Row]
) -> dict[tuple[str, int], list[Outcome]]:
    directory = out / split
    trace = directory / "as-recorded" / "traces.jsonl"
    trace.parent.mkdir(exist_ok=True, parents=True)
    trace.write_bytes(b"")
    files.append(trace.relative_to(out).as_posix())
    target = transfer.settings()
    batches: dict[tuple[str, int], list[Outcome]] = {}
    if split == "calibration":
        cfg = {**cfg, "files": cfg["calibration_files"]}
    for system, training in [
        (graph_data.BOUTIQUE, graph_data.settings()),
        (transfer.ticket(target), target),
    ]:
        cases, episodes, fit = validation.replay(
            directory, cfg, system, training, fetch, study="confidence", split=split
        )
        fits.append(dict(split=split, **fit))
        files.append(f"{split}/{system.name}/traces.jsonl")
        labels = {c.incident: c.root for c in cases}
        for e in episodes["as-recorded"]:
            base = stopping.scores(system.nodes, e.evidence, network_eval.stopping_rule(cfg))[1]
            scores = loss.adjust(system.nodes, e.evidence, base, network_eval.tail_rule(cfg))
            decision = crossfit.predictions(
                e, {"with-tail": scores}, methods=("with-tail",), nodes=system.nodes
            )[0]
            if len(decision.ranking) != len(system.nodes):
                raise ValueError("incomplete terminal ranking")
            batches.setdefault((system.name, e.schedule.budget), []).append(
                Outcome(decision, labels[e.incident], e.group)
            )
    return batches


def check_batch(batch: list[Outcome]) -> None:
    groups = Counter(o.group for o in batch)
    if (
        len({o.decision.incident_id for o in batch}) != 15
        or len(groups) != 5
        or set(groups.values()) != {3}
    ):
        raise ValueError("invalid terminal cohort")


def controls(batches: dict[tuple[str, int], list[Outcome]], cfg: Row) -> list[Row]:
    rows = []
    for (system, cap), batch in batches.items():
        check_batch(batch)
        for o in batch:
            d = o.decision
            rows.append(
                dict(
                    system=system,
                    budget=cap,
                    audit_hash=d.audit_hash,
                    **score_service(d, d.incident_id, o.root),
                )
            )
    keys = cfg["control_fields"]
    if digest(sorted(tuple(r[k] for k in keys) for r in rows)) != cfg["validation_controls_sha256"]:
        raise ValueError("Sprint 24 validation controls changed")
    return rows


def losses(o: Outcome, t: float) -> Row:
    x, i = o.target()
    logs = confidence.log_probabilities(x, t)
    return dict(
        nll=-logs[i],
        brier=fsum((exp(p) - (j == i)) ** 2 for j, p in enumerate(logs)),
        confidence=exp(logs[0]),
        score=1 - exp(logs[i]),
    )


def reliability(rows: list[Row], method: str, bins: int, cuts: list[float]) -> Row:
    key = method + "_confidence"
    data = []
    for i in range(bins):
        part = [r for r in rows if min(int(r[key] * bins), bins - 1) == i]
        if part:
            data.append(
                dict(
                    bin=i,
                    count=len(part),
                    confidence=fmean(r[key] for r in part),
                    accuracy=fmean(r["top1"] for r in part),
                )
            )
    curve = []
    for cut in cuts:
        kept = [r for r in rows if r[key] >= cut]
        curve.append(
            dict(
                cut=cut,
                accepted=len(kept),
                coverage=len(kept) / len(rows),
                risk=fmean(1 - r["top1"] for r in kept) if kept else None,
            )
        )
    return dict(
        ece=fsum(b["count"] * abs(b["accuracy"] - b["confidence"]) for b in data) / len(rows),
        bins=data,
        selective=curve,
    )


def quantiles(scores: dict[UUID, list[float]], alpha: float) -> dict[str, confidence.Threshold]:
    return {
        "grouped": confidence.threshold([max(v) for v in scores.values()], alpha),
        "incident": confidence.threshold([x for v in scores.values() for x in v], alpha),
    }


def summarize(rows: list[Row], cfg: Row, scope: Row) -> Row:
    groups = [[r for r in rows if r["group"] == g] for g in sorted({r["group"] for r in rows})]

    def interval(values: list[float]) -> Row:
        return paired_interval(values, cfg["bootstrap_draws"], cfg["bootstrap_seed"], "mean")

    metric = dict(
        **scope,
        cases=len(rows),
        top1=sum(r["top1"] for r in rows),
        top3=sum(r["top_k"] for r in rows),
        queries=sum(r["queries"] for r in rows),
        credits=sum(r["credits"] for r in rows),
    )
    curves = {}
    for method in ("raw", "scaled"):
        curves[method] = reliability(rows, method, cfg["bins"], cfg["confidence_cuts"])
        metric[method + "_ece"] = curves[method]["ece"]
        for k in ("nll", "brier", "confidence"):
            key = method + "_" + k
            metric[key] = fmean(r[key] for r in rows)
    changes = {
        k: interval([fmean(r["scaled_" + k] - r["raw_" + k] for r in part) for part in groups])
        for k in ("nll", "brier")
    }
    sets = {}
    for kind in ("grouped", "incident"):
        hits = [fmean(r[kind + "_hit"] for r in part) for part in groups]
        sizes = [r[kind + "_size"] for r in rows]
        sets[kind] = dict(
            coverage=interval(hits),
            worst_group=min(hits),
            complete_groups=hits.count(1),
            mean_size=fmean(sizes),
            singleton=sizes.count(1),
            empty=sizes.count(0),
        )
    return dict(metrics=metric, reliability=curves, scaled_minus_raw=changes, held_group_sets=sets)


def assess(out: Path, batch: list[Outcome], cfg: Row, scope: Row) -> tuple[list[Row], Row, Row]:
    check_batch(batch)
    t = scope["temperature"]
    scores: dict[UUID, list[float]] = {}
    for o in batch:
        scores.setdefault(o.group, []).append(losses(o, t)["score"])
    rows = []
    folds = []
    with (out / "predictions.jsonl").open("ab") as stream:
        for held in scores:
            fit = {g: v for g, v in scores.items() if g != held}
            thresholds = quantiles(fit, cfg["alpha"])
            folds.append(
                dict(
                    held=str(held),
                    fit=list(map(str, fit)),
                    thresholds={k: asdict(v) for k, v in thresholds.items()},
                )
            )
            for o in batch:
                if o.group != held:
                    continue
                d = o.decision
                decisions = {k: confidence.terminal(d, t, v) for k, v in thresholds.items()}
                stream.write(
                    encoded(
                        dict(
                            **scope,
                            group=str(held),
                            decisions={k: v.wire() for k, v in decisions.items()},
                        )
                    )
                    + b"\n"
                )
                row = dict(
                    **scope,
                    group=str(held),
                    root=str(o.root),
                    audit_hash=d.audit_hash,
                    **score_service(decisions["grouped"], d.incident_id, o.root),
                )
                for k, v in decisions.items():
                    row[k + "_size"] = len(v.prediction_set)
                    row[k + "_hit"] = int(o.root in v.prediction_set)
                for method, temp in (("raw", 1.0), ("scaled", t)):
                    row.update({method + "_" + k: v for k, v in losses(o, temp).items()})
                rows.append(row)
    final = quantiles(scores, cfg["alpha"])
    bundle = dict(
        **scope,
        thresholds={k: dict(**asdict(v), all_candidates=v.q is None) for k, v in final.items()},
    )
    return rows, dict(**scope, folds=folds), bundle


def chart(reports: list[Row], cap: int) -> str:
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 465" role="img">',
        "<title>Reliability by system. Diagonal denotes perfect calibration.</title>",
        '<rect width="800" height="465" fill="#f8fafc"/>',
        '<g font-family="Arial, sans-serif" fill="#16314a" font-size="13">',
        f'<text x="30" y="32" font-size="20" font-weight="bold">Terminal confidence at cap {cap}</text>',
        '<text x="30" y="55">Each mark represents an occupied bin. Area reflects the number of incidents.</text>',
        '<text x="30" y="80" fill="#075baf">● Sprint 24 raw</text><text x="170" y="80" fill="#ae410e">□ Temperature scaled</text>',
        '<text x="400" y="80">Dashed line = perfect calibration</text>',
    ]
    for j, report in enumerate(reports):
        metric = report["metrics"]
        x = 78 + 390 * j
        svg.append(
            f'<text x="{x}" y="113" font-weight="bold">{metric["system"]} / 15 incidents</text>'
        )
        for i in range(5):
            tick = i / 4
            px = x + i * 65
            py = 393 - i * 65
            svg.extend(
                [
                    f'<path d="M{x} {py}h260 M{px} 133v260" stroke="#cbd5e1"/>',
                    f'<text x="{px}" y="414" text-anchor="middle">{tick:g}</text>',
                    f'<text x="{x - 12}" y="{py + 4}" text-anchor="end">{tick:g}</text>',
                ]
            )
        svg.extend(
            [
                f'<path d="M{x} 393l260 -260" stroke="#64748b" stroke-dasharray="5 4"/>',
                f'<text x="{x + 130}" y="442" text-anchor="middle">Mean confidence</text>',
                f'<text transform="translate({x - 52},263) rotate(-90)" text-anchor="middle">Top-1 accuracy</text>',
            ]
        )
        for method in ("raw", "scaled"):
            for b in report["reliability"][method]["bins"]:
                cx = x + 260 * b["confidence"]
                cy = 393 - 260 * b["accuracy"]
                r = 3 * b["count"] ** 0.5
                title = f"<title>{method}, n={b['count']}, confidence {b['confidence']:.3f}, accuracy {b['accuracy']:.3f}</title>"
                if method == "raw":
                    svg.append(
                        f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r:.3f}" fill="#075baf" opacity=".8">{title}</circle>'
                    )
                else:
                    h = r * 0.88623
                    svg.append(
                        f'<rect x="{cx - h:.3f}" y="{cy - h:.3f}" width="{2 * h:.3f}" height="{2 * h:.3f}" fill="none" stroke="#ae410e" stroke-width="2">{title}</rect>'
                    )
    return "\n".join([*svg, "</g></svg>", ""])


def run_confidence(out: Path, fetch: bool = False) -> Row:
    cfg = protocol()
    manifest = out / "manifest.json"
    if (
        out.exists()
        and any(out.iterdir())
        and (
            not manifest.is_file() or json.loads(manifest.read_bytes()).get("config") != CONFIG_HASH
        )
    ):
        raise ValueError("use a separate confidence output directory")
    start = perf_counter()
    write_json(manifest, dict(complete=False, config=CONFIG_HASH))
    files = [
        "eval.json",
        "fits.json",
        "controls.json",
        "bundle.json",
        "predictions.jsonl",
        "reliability.svg",
    ]
    fits: list[Row] = []
    original = replay(out, cfg, "validation", fetch, files, fits)
    replay_s = perf_counter() - start
    reference = controls(original, cfg)
    write_json(out / "controls.json", reference)
    temperatures = {
        k: confidence.fit_temperature([o.target() for o in v], cfg["temperature_grid"])
        for k, v in original.items()
    }
    then = perf_counter()
    held = replay(out, cfg, "calibration", fetch, files, fits)
    replay_s += perf_counter() - then
    if held.keys() != original.keys():
        raise ValueError("scope mismatch")
    (out / "predictions.jsonl").write_bytes(b"")
    rows: list[Row] = []
    reports = []
    bundles = []
    for key, batch in held.items():
        system, cap = key
        fit = original[key]
        if {o.group for o in fit} & {o.group for o in batch} or {
            o.decision.incident_id for o in fit
        } & {o.decision.incident_id for o in batch}:
            raise ValueError("temperature fit overlaps calibration")
        scope = dict(system=system, budget=cap, temperature=temperatures[key])
        sample, folds, bundle = assess(out, batch, cfg, scope)
        fits.append(dict(**folds, temperature_ids=[str(o.decision.incident_id) for o in fit]))
        rows.extend(sample)
        reports.append(summarize(sample, cfg, scope))
        bundles.append(bundle)
    write_json(
        out / "bundle.json",
        dict(
            protocol=cfg["protocol"],
            config_sha256=CONFIG_HASH,
            loss_sha256=loss_eval.CONFIG_HASH,
            alpha=cfg["alpha"],
            terminal=bundles,
        ),
    )
    primary = cfg["primary_cap"]
    (out / "reliability.svg").write_text(
        chart([r for r in reports if r["metrics"]["budget"] == primary], primary),
        encoding="utf8",
        newline="\n",
    )
    result = dict(
        protocol=cfg["protocol"],
        config_sha256=CONFIG_HASH,
        primary_cap=primary,
        alpha=cfg["alpha"],
        validation_controls=len(reference),
        calibration_trajectories=len(rows),
        metrics=[r["metrics"] for r in reports],
        diagnostics=[
            dict(
                system=r["metrics"]["system"],
                budget=r["metrics"]["budget"],
                **{k: v for k, v in r.items() if k != "metrics"},
            )
            for r in reports
        ],
    )
    write_json(out / "eval.json", result)
    tt_baselines.finish(out, files, fits, result["metrics"], rows, start, replay_s, CONFIG_HASH)
    return result
