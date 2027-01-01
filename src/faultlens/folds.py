"""Trusted replay input. Model fitting only receives numeric batches."""

import hashlib
import io
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

import numpy as np

from .benchmark import Row
from .comparison import Schedule
from .contracts import Cost, DependencyEdge, EvidenceRecord, IncidentSpec, digest, encoded
from .re1 import opaque, pinned_archive, verified_cases
from .tabular import CHANNELS, FIELDS, Matrix, features
from .training import INVENTORY

CONFIG_HASH = "290cd07e55cea6602acfd9a2ee7a60b0bb02d5045b5fd2dfd8435523e7eab22b"
REPLAY = Path("artifacts/re1-training")


@dataclass(frozen=True)
class Episode:
    incident: UUID
    group: UUID
    fold: int
    schedule: Schedule
    audit: str
    evidence: tuple[EvidenceRecord, ...]
    matrix: Matrix
    cost: Cost
    failed: bool
    graph: tuple[DependencyEdge, ...] = ()


def configuration() -> Row:
    raw = Path("configs/tabular.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("changed tabular protocol")
    cfg: Row = json.loads(raw)
    if tuple(cfg["channels"]) != CHANNELS or tuple(cfg["features"]) != FIELDS:
        raise ValueError("feature order drift")
    return cfg


def training_index(cfg: Row) -> tuple[dict[UUID, tuple[UUID, int]], dict[UUID, UUID]]:
    """Read only the verified member list. No archived telemetry enters this join."""
    raw, rotations = pinned_archive(False)
    with ZipFile(io.BytesIO(raw)) as archive:
        cases = verified_cases(archive.namelist(), rotations, Path("artifacts/re1"))
    folds = {UUID(g): k for k, groups in enumerate(cfg["held_out_groups"]) for g in groups}
    index = {}
    targets = {}
    for c in cases:
        if c.split != "train":
            continue
        index[c.incident] = (c.group, folds[c.group])
        targets[c.incident] = opaque("service", c.service)
    if (
        Counter(k for _, k in index.values()) != Counter({k: 15 for k in range(5)})
        or len(folds) != 15
        or not set(targets.values()) <= set(INVENTORY)
    ):
        raise ValueError("training inventory mismatch")
    return index, targets


def load_episodes(path: Path, cfg: Row, index: dict[UUID, tuple[UUID, int]]) -> list[Episode]:
    # Ignore previous predictions. The pinned digest covers the ordered list of traces.
    with path.open("rb") as stream:
        traces = [json.loads(line)["trace"] for line in stream]
    hashes = [digest(t) for t in traces]
    if digest(hashes) != cfg["trace_digest"]:
        raise ValueError("replay mismatch. Regenerate with faultlens benchmark")
    episodes = []
    for trace, audit in zip(traces, hashes, strict=True):
        spec = IncidentSpec.model_validate_json(encoded(trace["spec"]))
        schedule = Schedule.model_validate_json(encoded(trace["schedule"]))
        if (
            spec.split_id != "train"
            or spec.incident_id not in index
            or spec.allowed_service_ids != INVENTORY
            or spec.system_id != "RE1-OB"
        ):
            raise ValueError("foreign incident")
        group, fold = index[spec.incident_id]
        records = tuple(EvidenceRecord.model_validate_json(encoded(e)) for e in trace["evidence"])
        ledger = trace["ledger"]
        if any(
            e.query.incident_id != spec.incident_id
            or e.eligible_horizon > spec.horizon_end
            or e.source != "re1-ob-v1"
            for e in records
        ):
            raise ValueError("foreign evidence")
        if [e.evidence_id for e in records] != [
            entry["evidence_id"] for entry in ledger if entry["outcome"] == "accepted"
        ]:
            raise ValueError("unacquired evidence")
        cost = Cost(
            **{
                key: sum(entry["cost"][key] for entry in ledger)
                for key in ("credits", "queries", "raw_bytes", "returned_bytes")
            }
        )
        if cost.credits > schedule.budget or cost.queries > schedule.budget:
            raise ValueError("replay overspend")
        episodes.append(
            Episode(
                spec.incident_id,
                group,
                fold,
                schedule,
                audit,
                records,
                features(INVENTORY, records),
                cost,
                any(entry["outcome"] != "accepted" for entry in ledger),
            )
        )
    return episodes


def partitions(
    episodes: list[Episode], cfg: Row, replay: Row
) -> Iterator[tuple[int, list[Episode], list[Episode]]]:
    if not episodes:
        raise ValueError("empty schedule")
    schedule = episodes[0].schedule
    seeds = {None} if schedule.policy == "fixed" else set(replay["random_seeds"])
    members: dict[UUID, set[tuple[UUID, int]]] = defaultdict(set)
    for e in episodes:
        if (e.schedule.budget, e.schedule.policy) != (schedule.budget, schedule.policy):
            raise ValueError("mixed schedules")
        members[e.incident].add((e.group, e.fold))
    if (
        len(members) != replay["cases"]
        or any(len(v) != 1 for v in members.values())
        or Counter((e.incident, e.schedule.seed) for e in episodes)
        != Counter((incident, seed) for incident in members for seed in seeds)
    ):
        raise ValueError("incomplete or duplicated incident")
    for fold, groups in enumerate(cfg["held_out_groups"]):
        train = [e for e in episodes if e.fold != fold]
        predict = [e for e in episodes if e.fold == fold]
        if (
            {str(e.group) for e in predict} != set(groups)
            or {e.group for e in train} & {e.group for e in predict}
            or len(predict) * len(cfg["held_out_groups"]) != len(episodes)
        ):
            raise ValueError("invalid group partition")
        yield fold, train, predict


def fit_batch(
    train: list[Episode], targets: dict[UUID, UUID], nodes: tuple[UUID, ...] = INVENTORY
) -> tuple[Matrix, Matrix, Matrix]:
    repeats = Counter(e.incident for e in train)
    if set(targets) != set(repeats):
        raise ValueError("training label scope mismatch")
    if len(set(nodes)) != len(nodes) or any(len(e.matrix) != len(nodes) for e in train):
        raise ValueError("training inventory mismatch")
    valid = [e for e in train if not e.failed and e.matrix[:, 1 :: len(FIELDS)].any()]
    x = np.concatenate([e.matrix for e in valid])
    y = np.array([sid == targets[e.incident] for e in valid for sid in nodes], dtype=np.float64)
    weight = np.repeat([1 / repeats[e.incident] for e in valid], len(nodes))
    if int(y.sum()) != len(valid):
        raise ValueError("expected one root per incident")
    return x, y, weight
