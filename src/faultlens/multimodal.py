"""Paid latency and completed-span summaries for Train Ticket training."""

from datetime import UTC, datetime, timedelta
from math import log, log1p
from pathlib import Path
from uuid import UUID

import duckdb
import numpy as np

from .contracts import DistributionSummary, EvidenceRecord, Sample
from .graph_data import ROOT, Case, System
from .tabular import Matrix
from .training import HALF

FIELDS = (
    "cpu_change",
    "latency_ratio",
    "span_ratio",
    "latency_rise",
    "span_rise",
    "latency_supported",
    "span_supported",
)


def span_buckets(
    db: duckdb.DuckDBPyConnection, path: Path, onset: int
) -> list[tuple[str, int, float]]:
    """One discrete p90 per completion second, without crossing the alert boundary."""
    return db.execute(
        """
        WITH eligible AS (
            SELECT serviceName, startTime, duration, startTime + duration AS finish
            FROM read_parquet(?)
            WHERE startTime >= ? AND startTime + duration < ? AND duration > 0
              AND startTime // 1000 = startTimeMillis
              AND length(traceID)>0 AND length(spanID)>0
            QUALIFY count(*) OVER (PARTITION BY traceID, spanID) = 1
        )
        SELECT serviceName, finish // 1000000, quantile_disc(duration,0.90)/1000.0
        FROM eligible
        WHERE finish < ? OR startTime >= ?
        GROUP BY 1,2 ORDER BY 1,2
    """,
        [
            str(path),
            (onset - HALF) * 1000000,
            (onset + HALF) * 1000000,
            onset * 1000000,
            onset * 1000000,
        ],
    ).fetchall()


def samples(db: duckdb.DuckDBPyConnection, case: Case, system: System) -> tuple[Sample, ...]:
    """Trusted adapter. Keep every candidate in the catalogue even without observations."""
    folder = ROOT / case.name
    nodes = system.trace_nodes()
    records = []
    for name, tick, p90 in span_buckets(db, folder / "traces.parquet", case.onset):
        if name not in nodes:
            continue
        at = datetime.fromtimestamp(tick, UTC)
        records.append(
            Sample(
                incident_id=case.incident,
                service_id=nodes[name],
                feature="span-p90",
                unit="ms",
                event_time=at,
                available_at=at + timedelta(seconds=1),
                value=p90,
            )
        )
    metric_nodes = dict(zip(system.services, system.nodes, strict=True))
    path = str(folder / "metrics.parquet")
    cols = {r[0] for r in db.execute("DESCRIBE SELECT * FROM read_parquet(?)", [path]).fetchall()}
    selected = [name for name in system.services if name + "_latency-90" in cols]
    if selected:
        columns = ", ".join(f'"{name}_latency-90"' for name in selected)
        rows = db.execute(
            f"SELECT time,{columns} FROM read_parquet(?) WHERE time>=? AND time<? ORDER BY time",
            [path, case.onset - HALF, case.onset + HALF],
        ).fetchall()
        for tick, *values in rows:
            at = datetime.fromtimestamp(tick, UTC)
            for name, value in zip(selected, values, strict=True):
                if value is not None:
                    records.append(
                        Sample(
                            incident_id=case.incident,
                            service_id=metric_nodes[name],
                            feature="latency-90",
                            unit="source",
                            event_time=at,
                            available_at=at,
                            value=value,
                        )
                    )
    return tuple(records)


def cpu_change(record: EvidenceRecord) -> float:
    s = record.summary
    if record.query.feature != "re1_cpu" or not isinstance(s, DistributionSummary):
        raise ValueError("expected a CPU summary")
    if record.availability != "observed":
        return 0.0
    assert s.peak is not None and s.after is not None and s.before is not None
    return log1p(max(s.peak - s.before, abs(s.after - s.before)))


def probe_order(cpu: tuple[EvidenceRecord, ...]) -> list[UUID]:
    """Prioritize the first Sparse exploration slot, then direct CPU change."""
    if len(cpu) < 4 or len({r.query.service_id for r in cpu}) != len(cpu):
        raise ValueError("incomplete CPU prefix")
    shifts = [cpu_change(r) for r in cpu]
    return [
        cpu[i].query.service_id for i in sorted(range(len(cpu)), key=lambda i: (i != 3, -shifts[i]))
    ]


def features(nodes: tuple[UUID, ...], records: tuple[EvidenceRecord, ...], minimum: int) -> Matrix:
    x = np.zeros((len(nodes), len(FIELDS)))
    seen = set()
    for r in records:
        key = r.query.service_id, r.query.feature
        if key in seen or key[1] not in ("re1_cpu", "span-p90", "latency-90"):
            raise ValueError("duplicate or unsupported observation")
        seen.add(key)
        row = x[nodes.index(key[0])]
        if key[1] == "re1_cpu":
            row[0] = cpu_change(r)
            continue
        span = key[1] == "span-p90"
        s = r.summary
        if r.availability != "observed" or (span and min(s.before_count, s.after_count) < minimum):
            continue
        assert s.before is not None and s.after is not None
        floor = 1.0 if span else 1e-6
        j = 2 if span else 1
        row[j] = max(0, log(max(floor, s.after) / max(floor, s.before)))
        row[j + 2] = log1p(max(0, s.after - s.before))
        row[j + 4] = 1
    return x


def scores(x: Matrix, weights: Matrix, intercept: float) -> dict[str, Matrix]:
    cpu, latency, trace = x[..., 0], x[..., 1], x[..., 2]
    return {
        "direct": cpu,
        "cpu-latency": cpu + latency,
        "cpu-trace": cpu + trace,
        "multimodal": cpu + latency + trace,
        "logistic-multi": x @ weights + intercept,
    }
