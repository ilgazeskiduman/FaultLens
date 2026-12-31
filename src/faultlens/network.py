"""Paid call-gap evidence and selection from acquired records only."""

from datetime import UTC, datetime, timedelta
from math import log
from pathlib import Path
from uuid import UUID

import duckdb
import numpy as np

from . import adaptive, multimodal
from .contracts import DistributionSummary, EvidenceRecord, Feature, Sample
from .graph_data import ROOT, Case, System
from .tabular import Matrix
from .training import HALF


def buckets(db: duckdb.DuckDBPyConnection, path: Path, onset: int) -> list[tuple[str, int, float]]:
    """Maximum time outside a single nested remote call, per parent completion second."""
    a = onset * 1_000_000
    half = HALF * 1_000_000
    return db.execute(
        """
        WITH s AS MATERIALIZED (
            SELECT traceID, spanID, parentSpanID, serviceName, startTime, duration,
                   startTime + duration AS finish
            FROM read_parquet(?)
            WHERE startTime >= ? AND startTime + duration < ? AND duration > 0
              AND startTime // 1000 = startTimeMillis
              AND length(traceID) > 0 AND length(spanID) > 0
            QUALIFY count(*) OVER (PARTITION BY traceID, spanID) = 1
        ), links AS (
            SELECT c.serviceName AS callee, p.finish // 1000000 AS tick,
                   (p.duration - c.duration) / 1000.0 AS gap
            FROM s p JOIN s c ON p.traceID = c.traceID AND p.spanID = c.parentSpanID
            WHERE p.serviceName <> c.serviceName
              AND p.startTime <= c.startTime AND c.finish <= p.finish
              AND (p.finish < ? OR p.startTime >= ?)
            QUALIFY count(*) OVER (PARTITION BY p.traceID, p.spanID) = 1
        )
        SELECT callee,tick,max(gap) FROM links GROUP BY 1,2 ORDER BY 1,2
    """,
        [str(path), a - half, a + half, a, a],
    ).fetchall()


def samples(db: duckdb.DuckDBPyConnection, case: Case, system: System) -> tuple[Sample, ...]:
    nodes = system.trace_nodes()
    result = []
    for name, tick, value in buckets(db, ROOT / case.name / "traces.parquet", case.onset):
        if name in nodes:
            at = datetime.fromtimestamp(tick, UTC)
            result.append(
                Sample(
                    incident_id=case.incident,
                    service_id=nodes[name],
                    feature="call-gap",
                    unit="ms",
                    event_time=at,
                    available_at=at + timedelta(seconds=1),
                    value=value,
                )
            )
    return tuple(result)


def bonus(
    nodes: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    minimum: int,
    ratio: float,
    floor: float,
) -> Matrix:
    result = np.zeros(len(nodes))
    seen = set()
    for r in paid:
        if r.query.feature != "call-gap":
            continue
        node = r.query.service_id
        if node in seen or node not in nodes:
            raise ValueError("duplicate or foreign call gap")
        seen.add(node)
        s = r.summary
        if r.availability != "observed" or min(s.before_count, s.after_count) < minimum:
            continue
        if (
            not isinstance(s, DistributionSummary)
            or s.before is None
            or s.after is None
            or s.peak is None
        ):
            raise ValueError("missing gap summary")
        if s.after >= ratio * max(1.0, s.before) and s.peak > floor:
            result[nodes.index(node)] = log(s.peak / floor)
    return result


def next_query(
    order: tuple[UUID, ...],
    paid: tuple[EvidenceRecord, ...],
    *,
    network: bool,
    minimum: int,
    ratio: float,
    weak_cpu: float,
) -> tuple[UUID, Feature]:
    """Move the two probes forward when evidence is weak. Never consult the final budget."""
    ordinary = tuple(r for r in paid if r.query.feature != "call-gap")
    if network and len(paid) >= 6:
        prefix = multimodal.features(order, paid[:6], minimum)
        weak = prefix[:, 0].max() < log(weak_cpu) and prefix[2, 2] < log(ratio)
        gaps = len(paid) - len(ordinary)
        if gaps < 2 and (weak or len(ordinary) >= 8):
            return order[3 + gaps], "call-gap"
    return adaptive.next_query(
        order, ordinary, adaptive=True, ratio=ratio, minimum=minimum, reserve_relay=True
    )
