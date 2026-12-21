"""Numeric feature projection and CPU estimators for acquired evidence only."""

import json
from dataclasses import dataclass
from math import copysign, log1p
from typing import Any
from uuid import UUID

import numpy as np
from numpy.typing import NDArray
from sklearn.linear_model import LogisticRegression  # type: ignore[import-untyped]
from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped]
from xgboost import XGBClassifier

from .contracts import DistributionSummary, EvidenceRecord, Feature, Score

Matrix = NDArray[np.float64]
CHANNELS: tuple[Feature, ...] = (
    "re1_cpu",
    "re1_mem",
    "re1_latency",
    "latency-90",
    "latency-50",
    "load",
    "workload",
)
FIELDS = (
    "requested",
    "observed",
    "signed_shift",
    "absolute_shift",
    "peak_shift",
    "relative_shift_rank",
)
LEARNERS = ("logistic", "xgboost")


def compress(value: float) -> float:
    return copysign(log1p(abs(value)), value)


def features(services: tuple[UUID, ...], records: tuple[EvidenceRecord, ...]) -> Matrix:
    """IDs are join keys only. Return one fixed-width row per candidate."""
    values = np.zeros((len(services), len(CHANNELS), len(FIELDS)), dtype=np.float64)
    for record in records:
        q = record.query
        i, j = services.index(q.service_id), CHANNELS.index(q.feature)
        slot = values[i, j]
        if slot[0]:
            raise ValueError("duplicate service-channel slot")
        slot[0] = 1
        if record.availability != "observed":
            continue
        s = record.summary
        if (
            not isinstance(s, DistributionSummary)
            or s.before is None
            or s.after is None
            or s.peak is None
            or s.mad is None
        ):
            raise ValueError("incomplete acquired summary")
        scale = max(1.4826 * s.mad, 0.01 * abs(s.before), 1e-12)
        change = compress((s.after - s.before) / scale)
        slot[1:5] = [1, change, abs(change), compress((s.peak - s.before) / scale)]
    for channel in range(len(CHANNELS)):
        observed = values[:, channel, 1] == 1
        shifts = values[observed, channel, 3]
        if len(shifts) > 1:
            values[observed, channel, 5] = np.sum(shifts[:, None] > shifts[None, :], axis=1) / (
                len(shifts) - 1
            )
    return values.reshape(len(services), -1)


def rank_margins(services: tuple[UUID, ...], margins: Matrix) -> tuple[Score, ...]:
    if margins.shape != (len(services),) or not np.isfinite(margins).all():
        raise ValueError("invalid model output")
    weights = np.exp(margins - margins.max())
    weights /= weights.sum()
    return tuple(
        Score(service_id=services[i], logit=float(margins[i]), probability=float(weights[i]))
        for i in np.argsort(-margins, kind="stable")
    )


@dataclass(frozen=True)
class Fitted:
    scaler: StandardScaler
    linear: LogisticRegression
    trees: XGBClassifier

    def margins(self, x: Matrix) -> dict[str, Matrix]:
        return {
            "logistic": np.asarray(
                self.linear.decision_function(self.scaler.transform(x)), dtype=np.float64
            ),
            "xgboost": np.asarray(self.trees.predict(x, output_margin=True), dtype=np.float64),
        }

    def export(self) -> dict[str, object]:
        return {
            "channels": CHANNELS,
            "fields": FIELDS,
            "logistic": {
                "mean": self.scaler.mean_.tolist(),
                "scale": self.scaler.scale_.tolist(),
                "weights": self.linear.coef_[0].tolist(),
                "intercept": float(self.linear.intercept_[0]),
            },
            "xgboost": json.loads(self.trees.get_booster().save_raw(raw_format="json")),
        }


def fit(x: Matrix, y: Matrix, weight: Matrix, cfg: dict[str, Any]) -> Fitted:
    if (
        x.ndim != 2
        or x.shape[1] != len(CHANNELS) * len(FIELDS)
        or y.shape != weight.shape
        or y.shape != (len(x),)
    ):
        raise ValueError("invalid training batch")
    if (
        set(np.unique(y)) != {0, 1}
        or not np.isfinite(x).all()
        or not np.isfinite(weight).all()
        or not np.all(weight > 0)
    ):
        raise ValueError("invalid training data")
    # Uniform weights cancel in the moments. Avoid tiny negative variances for
    # constant masks when all three acquisition repeats have weight 1/3.
    scale_weights = None if np.all(weight == weight[0]) else weight
    scaler = StandardScaler().fit(x, sample_weight=scale_weights)
    lr = LogisticRegression(**cfg["logistic"])
    lr.fit(scaler.transform(x), y, sample_weight=weight)
    if int(lr.n_iter_.max()) >= lr.max_iter:
        raise ValueError("logistic regression did not converge")
    trees = XGBClassifier(**cfg["xgboost"])
    trees.fit(x, y, sample_weight=weight)
    return Fitted(scaler, lr, trees)
