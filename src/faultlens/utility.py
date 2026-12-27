"""One-step CPU action values. Only the offline teacher sees counterfactuals."""

from dataclasses import dataclass
from time import perf_counter
from uuid import UUID

import numpy as np
from numpy.typing import NDArray
from sklearn.linear_model import LogisticRegression  # type: ignore[import-untyped]
from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped]
from xgboost import XGBRegressor

from .benchmark import Row
from .contracts import DependencyEdge, EvidenceRecord
from .folds import Episode
from .graphsage import call_counts
from .tabular import Matrix, features

COLUMNS = (
    "log_incoming",
    "log_outgoing",
    "callers",
    "callees",
    "degree",
    "two_hop",
    "requested",
    "max_shift",
    "paid_neighbors",
    "observed_neighbors",
    "max_neighbor_shift",
    "mean_neighbor_shift",
    "max_neighbor_peak",
)


def descriptors(counts: Matrix, visible: Matrix) -> Matrix:
    """One row per service, invariant to the choice of service identifiers."""
    links = (counts + counts.T > 0).astype(float)
    shift = visible[:, 3]
    measured = links @ visible[:, 1]
    return np.column_stack(
        (
            np.log1p(counts.sum(axis=0)),
            np.log1p(counts.sum(axis=1)),
            (counts > 0).sum(axis=0),
            (counts > 0).sum(axis=1),
            links.sum(axis=1),
            (links @ links > 0).sum(axis=1),
            np.full(len(links), visible[:, 0].sum()),
            np.full(len(links), shift.max()),
            links @ visible[:, 0],
            measured,
            (links * shift).max(axis=1),
            (links @ shift) / np.maximum(measured, 1),
            (links * abs(visible[:, 4])).max(axis=1),
        )
    )


@dataclass
class Policy:
    model: XGBRegressor
    seconds: float = 0
    decisions: int = 0
    negative: int = 0

    def __call__(
        self,
        order: tuple[UUID, ...],
        edges: tuple[DependencyEdge, ...],
        paid: tuple[EvidenceRecord, ...],
    ) -> UUID:
        start = perf_counter()
        visible = features(order, paid)
        remaining = np.flatnonzero(visible[:, 0] == 0)
        if not len(remaining):
            raise ValueError("exhausted catalogue")
        x = descriptors(call_counts(order, edges), visible)[remaining]
        values = self.model.get_booster().inplace_predict(x)
        if values.shape != remaining.shape or not np.isfinite(values).all():
            raise ValueError("invalid utility predictions")
        best = int(values.argmax())
        self.negative += int(values[best] < 0)
        self.decisions += 1
        self.seconds += perf_counter() - start
        return order[int(remaining[best])]


def masked(full: Matrix, masks: NDArray[np.bool_]) -> Matrix:
    """Rebuild the CPU projection, including within-mask ranks, for offline training."""
    x = np.where(masks[:, :, None], full[None, :, :5], 0.0)
    seen = x[:, :, 1] > 0
    wins = (x[:, :, None, 3] > x[:, None, :, 3]) & seen[:, None, :]
    ranks = wins.sum(axis=2) * seen / np.maximum(1, seen.sum(axis=1, keepdims=True) - 1)
    return np.concatenate((x, ranks[:, :, None]), axis=2)


def gains(states: Matrix, weights: Matrix, root: int) -> Matrix:
    logits = states @ weights
    logp = logits[:, root] - np.logaddexp.reduce(logits, axis=1)
    return np.asarray(logp[1:] - logp[0], dtype=float)


def fit_policy(
    episodes: list[Episode],
    labels: dict[UUID, UUID],
    graphs: dict[UUID, Matrix],
    orders: dict[UUID, list[tuple[int, ...]]],
    nodes: tuple[UUID, ...],
    outer: int,
    cfg: Row,
) -> tuple[Policy, Row]:
    """Cross-fit teachers strictly within the supplied outer training partition."""
    ids = {e.incident for e in episodes}
    folds = sorted(set(range(cfg["folds"])) - {outer})
    if (
        ids != labels.keys()
        or ids != graphs.keys()
        or ids != orders.keys()
        or len(ids) != len(episodes)
        or {e.fold for e in episodes} != set(folds)
        or len({(e.group, e.fold) for e in episodes}) != len({e.group for e in episodes})
        or any(e.failed or not np.all(e.matrix[:, 0] == 1) for e in episodes)
    ):
        raise ValueError("invalid utility training partition")
    roots = {k: nodes.index(v) for k, v in labels.items()}
    prefixes = {}
    batches = {}
    for e in episodes:
        masks = np.array(
            [
                np.isin(np.arange(len(nodes)), order[:d])
                for order in orders[e.incident]
                for d in cfg["depths"]
            ]
        )
        prefixes[e.incident] = masks
        states = masked(e.matrix, np.vstack((masks, np.ones(len(nodes), dtype=bool))))
        x = states.reshape(-1, states.shape[-1])
        y = np.tile(np.arange(len(nodes)) == roots[e.incident], len(states))
        batches[e.incident] = x, y

    actions, targets, teachers = [], [], []
    for inner in folds:
        fit = [e for e in episodes if e.fold != inner]
        held = [e for e in episodes if e.fold == inner]
        train_x = np.concatenate([batches[e.incident][0] for e in fit])
        train_y = np.concatenate([batches[e.incident][1] for e in fit])
        scaler = StandardScaler().fit(train_x)
        teacher = LogisticRegression(**cfg["logistic"]).fit(scaler.transform(train_x), train_y)
        # The same additive offset cancels for every service under softmax.
        weights = teacher.coef_[0] / scaler.scale_
        teachers.append(
            {
                "target_fold": inner,
                "fit_groups": sorted({str(e.group) for e in fit}),
                "target_groups": sorted({str(e.group) for e in held}),
                "weights": weights.tolist(),
            }
        )
        for e in held:
            for prefix in prefixes[e.incident]:
                candidates = np.flatnonzero(~prefix)
                variants = np.tile(prefix, (len(candidates) + 1, 1))
                variants[np.arange(1, len(variants)), candidates] = True
                states = masked(e.matrix, variants)
                actions.append(descriptors(graphs[e.incident], states[0])[candidates])
                targets.append(gains(states, weights, roots[e.incident]))
    values = np.concatenate(targets)
    model = XGBRegressor(**cfg["utility_model"]).fit(np.concatenate(actions), values)
    return Policy(model), {
        "fold": outer,
        "teachers": teachers,
        "states": len(actions),
        "actions": len(values),
        "negative_targets": int((values < 0).sum()),
        "mean_gain": float(values.mean()),
        "columns": list(COLUMNS),
        "importance": model.feature_importances_.tolist(),
    }
