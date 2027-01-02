"""Trusted RCAEval Parquet inventory and pinned RE2 training and validation downloads."""

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from typing import Literal
from urllib.error import URLError
from urllib.request import urlopen
from uuid import UUID

import duckdb

from .benchmark import Row
from .contracts import (
    BACKUPS,
    PACKET_FEATURES,
    RE2_FEATURES,
    RESOURCE_FEATURES,
    Budget,
    DependencyEdge,
    Feature,
    IncidentSpec,
    Sample,
)
from .re1 import opaque
from .replay import RE2_CPU, TT_MULTI, EvidenceBroker, ReplayProvider
from .training import HALF, INVENTORY, SERVICES

ROOT = Path("data/raw/graph")
CONFIG_HASH = "9eb2487c42ef5445a96b723879b48bb7d138659165a3006269fbb65f0ec527de"


def settings() -> Row:
    raw = Path("configs/graph.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(raw).hexdigest() != CONFIG_HASH:
        raise ValueError("graph protocol drift")
    cfg: Row = json.loads(raw)
    return cfg


def verified(name: str, cfg: Row, fetch: bool) -> Path:
    entry = cfg["files"][name]
    path = ROOT / name
    if path.exists():
        raw = path.read_bytes()
    elif fetch:
        url = (
            f"https://huggingface.co/datasets/{cfg['repository']}/resolve/{cfg['revision']}/{name}"
        )
        for attempt in range(3):
            try:
                with urlopen(url, timeout=90) as response:
                    raw = response.read(entry["size"] + 1)
                break
            except (TimeoutError, URLError):
                if attempt == 2:
                    raise RuntimeError(f"download failed for {name}") from None
                sleep(2**attempt)
    else:
        raise FileNotFoundError("missing graph data, rerun the experiment with --fetch")
    if len(raw) != entry["size"] or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError(f"checksum mismatch for {name}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(raw)
    return path


def verify_all(cfg: Row, fetch: bool) -> None:
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda name: verified(name, cfg, fetch), cfg["files"]))


@dataclass(frozen=True)
class Case:
    name: str
    onset: int
    group: UUID
    fold: int
    root: UUID
    split: Literal["train", "validation", "calibration"] = "train"

    @property
    def incident(self) -> UUID:
        return opaque("case", self.name)


@dataclass(frozen=True)
class System:
    name: str
    services: tuple[str, ...]
    nodes: tuple[UUID, ...]

    def trace_nodes(self) -> dict[str, UUID]:
        nodes = dict(zip(self.services, self.nodes, strict=True))
        if self.name == "RE2-OB":
            nodes["frontendservice"] = nodes.pop("frontend")
        return nodes


BOUTIQUE = System("RE2-OB", SERVICES, INVENTORY)


def root_folds(cases: list[Case], system: System) -> list[Case]:
    """Partition the training manifest by injected service before any fitting."""
    roots = {c.root for c in cases}
    ordered = [node for node in system.nodes if node in roots]
    groups = Counter(c.group for c in cases)
    if (
        system.name not in ("RE2-TT", "RE2-OB")
        or len(ordered) != 5
        or len(roots) != 5
        or len(cases) != len({c.incident for c in cases})
        or len(groups) != 15
        or set(groups.values()) != {3}
        or any(len({c.group for c in cases if c.root == root}) != 3 for root in ordered)
    ):
        raise ValueError("invalid Train Ticket root partition")
    return [replace(c, fold=ordered.index(c.root)) for c in cases]


def inventory(
    db: duckdb.DuckDBPyConnection,
    cfg: Row,
    system: System = BOUTIQUE,
    *,
    split: Literal["train", "validation", "calibration"] = "train",
) -> tuple[list[Row], list[Case]]:
    if split not in ("train", "validation", "calibration"):
        raise ValueError("sealed partition")
    path = str(verified("cases.parquet", cfg, False))
    rows = db.execute(
        """
        SELECT dataset, count(*), count(distinct (root_cause_service, fault)),
               sum(has_traces and n_traces>0), sum(has_logs)
        FROM read_parquet(?) GROUP BY 1 ORDER BY 1
    """,
        [path],
    ).fetchall()
    summary = [
        dict(dataset=d, cases=n, groups=g, traced=t, logged=logs) for d, n, g, t, logs in rows
    ]
    data = db.execute(
        """
        SELECT "case", root_cause_service, fault, repetition, inject_time
        FROM read_parquet(?) WHERE dataset=? ORDER BY 1
    """,
        [path, system.name],
    ).fetchall()
    services = sorted({r[1] for r in data})
    faults = sorted({r[2] for r in data})
    if len(services) != 5 or len(faults) != 6 or len(data) != 90 or len({r[0] for r in data}) != 90:
        raise ValueError("unexpected RE2 inventory")
    prefix = system.name.lower().replace("-", "")
    selected = []
    for name, service, fault, rep, onset in data:
        i = services.index(service)
        col = (faults.index(fault) - i) % 6
        if name != f"{prefix}_{service}_{fault}_{rep}" or rep not in (1, 2, 3):
            raise ValueError("case key drift")
        if cfg["split_by_rotated_fault"][col] != split:
            continue
        selected.append(
            Case(
                name,
                onset,
                opaque("group", f"{system.name}/{i}/{col}"),
                (i + 2 * col) % 5,
                system.nodes[system.services.index(service)],
                split,
            )
        )
    expected = {
        f"{case.name}/{kind}.parquet" for case in selected for kind in ("metrics", "traces")
    }
    if (
        expected | {"cases.parquet"} != set(cfg["files"])
        or Counter(c.fold for c in selected)
        != Counter({i: 9 if split == "train" else 3 for i in range(5)})
        or set(Counter(c.group for c in selected).values()) != {3}
    ):
        raise ValueError(f"{split} manifest mismatch")
    return summary, selected


def topology(
    db: duckdb.DuckDBPyConnection, path: Path, onset: int, system: System = BOUTIQUE
) -> tuple[DependencyEdge, ...]:
    """Only completed, nested parent-child pairs in the same trace and pre-alert window."""
    start, end = (onset - HALF) * 1_000_000, onset * 1_000_000
    rows = db.execute(
        """
        WITH eligible AS MATERIALIZED (
            SELECT traceID, spanID, parentSpanID, serviceName, startTime, duration,
                   startTime + duration AS finish
            FROM read_parquet(?)
            WHERE startTime >= ? AND startTime + duration <= ? AND duration > 0
              AND startTime // 1000 = startTimeMillis
              AND length(traceID)>0 AND length(spanID)>0
            QUALIFY count(*) OVER (PARTITION BY traceID, spanID) = 1
        )
        SELECT p.serviceName, c.serviceName, count(*), quantile_disc(c.duration,0.95),
            min(c.startTime), max(c.finish)
        FROM eligible p JOIN eligible c ON p.traceID=c.traceID AND p.spanID=c.parentSpanID
        WHERE p.serviceName<>c.serviceName AND p.startTime<=c.startTime AND c.finish<=p.finish
        GROUP BY 1,2 ORDER BY 1,2
    """,
        [str(path), start, end],
    ).fetchall()
    nodes = system.trace_nodes()
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    return tuple(
        DependencyEdge(
            caller=nodes[a],
            callee=nodes[b],
            observed=True,
            count=n,
            latency_p95_ms=p95 / 1000,
            start=epoch + timedelta(microseconds=lo),
            end=epoch + timedelta(microseconds=hi),
        )
        for a, b, n, p95, lo, hi in rows
        if a in nodes and b in nodes
    )


def broker(
    db: duckdb.DuckDBPyConnection, case: Case, budget: int, system: System = BOUTIQUE
) -> EvidenceBroker:
    return broker_factory(db, case, system)(budget)


def backup_samples(
    db: duckdb.DuckDBPyConnection, case: Case, system: System, *, memory: bool = False
) -> tuple[Sample, ...]:
    """Offer the same catalogue even when a source metric has no usable values."""
    fields: dict[Feature, str] = {f: f for f in BACKUPS}
    if memory:
        fields["memory"] = "mem"
    path = str(ROOT / case.name / "metrics.parquet")
    cols = {r[0] for r in db.execute("DESCRIBE SELECT * FROM read_parquet(?)", [path]).fetchall()}
    wanted = {
        s + "_" + column: (n, f)
        for s, n in zip(system.services, system.nodes, strict=True)
        for f, column in fields.items()
        if s + "_" + column in cols
    }
    if not wanted:
        return ()
    names = ", ".join(f'"{name}"' for name in wanted)
    rows = db.execute(
        f"SELECT time,{names} FROM read_parquet(?) WHERE time>=? AND time<? ORDER BY time",
        [path, case.onset - HALF, case.onset + HALF],
    ).fetchall()
    samples = []
    for tick, *values in rows:
        at = datetime.fromtimestamp(tick, UTC)
        for (node, f), v in zip(wanted.values(), values, strict=True):
            if v is not None:
                samples.append(
                    Sample(
                        incident_id=case.incident,
                        service_id=node,
                        feature=f,
                        unit="source",
                        event_time=at,
                        available_at=at,
                        value=float(v),
                    )
                )
    return tuple(samples)


def broker_factory(
    db: duckdb.DuckDBPyConnection,
    case: Case,
    system: System,
    *,
    extra: tuple[Sample, ...] | None = None,
    network: bool = False,
    packet: bool = False,
    memory: bool = False,
    missing: frozenset[tuple[UUID, Feature]] = frozenset(),
    hide_graph: bool = False,
    calibration_stress: bool = False,
) -> Callable[[int], EvidenceBroker]:
    """Load one incident once. Each replay gets a private clock, cache and ledger."""
    folder = ROOT / case.name
    if memory and not packet:
        raise ValueError("memory requires packet scope")
    if packet and not network:
        raise ValueError("packet probes require network scope")
    if calibration_stress and (case.split != "calibration" or not network):
        raise ValueError("invalid calibration stress scope")
    if (missing or hide_graph) and case.split != "validation" and not calibration_stress:
        raise ValueError("masks require validation")
    graph = () if hide_graph else topology(db, folder / "traces.parquet", case.onset, system)
    boundary = datetime.fromtimestamp(case.onset, UTC)
    spec = IncidentSpec(
        incident_id=case.incident,
        system_id=system.name,
        split_id=case.split,
        history_start=boundary - timedelta(seconds=HALF),
        alert_time_utc=boundary,
        horizon_end=boundary + timedelta(seconds=HALF),
        permitted_modality_mask=("metrics",) if extra is None else ("metrics", "traces"),
        allowed_service_ids=system.nodes,
        topology_source="observed" if graph else "unknown",
        budget_vector=Budget(credits=0, queries=0),
    )
    columns = ", ".join(f'"{s}_cpu"' for s in system.services)
    rows = db.execute(
        f"SELECT time,{columns} FROM read_parquet(?) WHERE time >= ? AND time < ? ORDER BY time",
        [str(folder / "metrics.parquet"), case.onset - HALF, case.onset + HALF],
    ).fetchall()
    samples = []
    for tick, *values in rows:
        at = datetime.fromtimestamp(tick, UTC)
        for node, value in zip(system.nodes, values, strict=True):
            if value is not None:
                samples.append(
                    Sample(
                        incident_id=case.incident,
                        service_id=node,
                        feature="re1_cpu",
                        unit="source",
                        event_time=at,
                        available_at=at,
                        value=float(value),
                    )
                )
    catalogue = RE2_CPU
    if network and extra is None:
        raise ValueError("missing network channels")
    if extra is not None:
        catalogue = (
            RESOURCE_FEATURES
            if memory
            else PACKET_FEATURES
            if packet
            else RE2_FEATURES
            if network
            else TT_MULTI
        )
        if (not network and system.name != "RE2-TT") or any(
            s.feature not in catalogue[1:] for s in extra
        ):
            raise ValueError("invalid RE2 channels")
        samples.extend(extra)
    if missing:
        if any(n not in system.nodes or f not in catalogue for n, f in missing):
            raise ValueError("unknown masked channel")
        samples = [s for s in samples if (s.service_id, s.feature) not in missing]
    provider = ReplayProvider(
        spec, tuple(samples), catalogue=catalogue, calibration=case.split == "calibration"
    )

    def create(budget: int) -> EvidenceBroker:
        limit = Budget(credits=budget, queries=budget)
        scoped = spec.model_copy(update={"budget_vector": limit})
        return EvidenceBroker(scoped, provider, graph, series=extra is None)

    return create
