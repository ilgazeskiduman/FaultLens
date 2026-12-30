"""Local CPU features and bounded residual ranking on paid windows only."""

from math import log1p
from uuid import UUID

import numpy as np

from .comparison import project
from .contracts import EvidenceRecord, SeriesRecord
from .folds import Episode
from .graph_eval import cpu_inputs
from .scorers import channel_score, service_scores
from .tabular import Matrix, compress
from .temporal import Batch
from .training import HALF

FIELDS = (
    "log_peak_rise",
    "log_median_change",
    "peak_iqr",
    "spread_change",
    "elevated_fraction",
    "depressed_fraction",
)


def local_features(nodes: tuple[UUID, ...], records: tuple[EvidenceRecord, ...]) -> Matrix:
    values = np.zeros((len(nodes), len(FIELDS)))
    signals = {x.service: x for x in project(records)}
    seen: set[UUID] = set()
    for record in records:
        node = record.query.service_id
        if (
            node in seen
            or node not in nodes
            or record.query.feature != "re1_cpu"
            or not isinstance(record, SeriesRecord)
        ):
            raise ValueError("expected unique CPU series")
        seen.add(node)
        if record.availability != "observed":
            continue
        x = signals[node]
        after = np.array([v for t, v in record.points if t >= HALF])
        if not len(after):
            raise ValueError("empty post-onset series")
        lo, hi = np.percentile(after, [25, 75])
        peak = channel_score(x, "baro-score")
        values[nodes.index(node)] = (
            log1p(max(0, x.peak - x.reference)),
            log1p(abs(x.current - x.reference)),
            compress(peak) if peak is not None else 0,
            log1p(hi - lo) - log1p(x.iqr),
            np.mean(after > x.reference + x.iqr),
            np.mean(after < x.reference - x.iqr),
        )
    return values


def node_inputs(episodes: list[Episode], nodes: tuple[UUID, ...], width: int) -> Batch:
    base = cpu_inputs(episodes, nodes, width)
    extra = np.stack([local_features(nodes, e.evidence) for e in episodes])
    return Batch(np.concatenate((base.summary, extra), axis=-1), base.windows)


def unit_range(values: Matrix) -> Matrix:
    if values.ndim != 1 or not len(values) or not np.isfinite(values).all():
        raise ValueError("invalid ranking scores")
    width = float(np.ptp(values))
    return (values - values.min()) / width if width else np.zeros_like(values)


def blend(
    nodes: tuple[UUID, ...], records: tuple[EvidenceRecord, ...], logits: Matrix, weight: float
) -> tuple[Matrix, Matrix]:
    """Score a single replay independently, without labels or batch statistics."""
    if logits.shape != (len(nodes),) or not 0 < weight < 1:
        raise ValueError("invalid blend settings")
    graph = weight * unit_range(logits)
    direct = local_features(nodes, records)[:, :2].max(axis=1)
    local = graph + (1 - weight) * unit_range(direct)
    baro = {s.service_id: s.logit for s in service_scores(nodes, project(records), "baro-score")}
    if not baro:
        return local, logits.copy()
    return local, graph + (1 - weight) * unit_range(np.array([baro[n] for n in nodes]))
