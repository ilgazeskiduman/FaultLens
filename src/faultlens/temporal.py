"""Shared-node temporal ranking. Learning receives only numeric incident batches."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import numpy as np

from .contracts import EvidenceRecord, SeriesRecord
from .tabular import CHANNELS, Matrix, compress
from .training import HALF

Weights = dict[str, Matrix]


def signals(services: tuple[UUID, ...], records: tuple[EvidenceRecord, ...]) -> Matrix:
    """Pack shift, observation mask and age for each acquired channel."""
    length = 2 * HALF
    data = np.zeros((len(services), length, 2, 3))
    data[..., 2] = 1
    seen = set()
    for record in records:
        q = record.query
        slot = (services.index(q.service_id), CHANNELS[:2].index(q.feature))
        if (
            not isinstance(record, SeriesRecord)
            or slot in seen
            or (q.end - q.start).total_seconds() != length
        ):
            raise ValueError("expected unique temporal windows")
        seen.add(slot)
        if record.availability != "observed":
            continue
        s = record.summary
        if (
            s.before is None
            or s.mad is None
            or sum(t < HALF for t, _ in record.points) != s.before_count
        ):
            raise ValueError("wrong pre-window")
        scale = max(1.4826 * s.mad, 0.01 * abs(s.before), 1e-12)
        channel = data[slot[0], :, slot[1]]
        for t, value in record.points:
            channel[t] = compress((value - s.before) / scale), 1, 0
        for t in range(1, length):
            if not channel[t, 1]:
                channel[t, 2] = min(1, channel[t - 1, 2] + 1 / length)
    return data.reshape(len(services), length, -1)


def causal_windows(x: Matrix, width: int) -> Matrix:
    """[incident, service, tick, input] -> current tick and its left context."""
    if x.ndim != 4 or not 1 <= width <= x.shape[2]:
        raise ValueError("invalid convolution window")
    padded = np.pad(x, ((0, 0), (0, 0), (width - 1, 0), (0, 0)))
    windows = np.lib.stride_tricks.sliding_window_view(padded, width, axis=2)
    return np.ascontiguousarray(windows.reshape(*x.shape[:3], -1))


@dataclass(frozen=True)
class Batch:
    summary: Matrix
    windows: Matrix | None

    def select(self, indices: list[int]) -> "Batch":
        return Batch(self.summary[indices], None if self.windows is None else self.windows[indices])


def initialize(batch: Batch, seed: int, filters: int) -> Weights:
    rng = np.random.default_rng(seed)
    params: Weights = {"head": rng.normal(0, 0.05, (batch.summary.shape[-1],))}
    if batch.windows is not None:
        fan_in = batch.windows.shape[-1]
        params.update(
            kernel=rng.normal(0, fan_in**-0.5, (fan_in, filters)),
            bias=np.zeros(filters),
            pool=rng.normal(0, 0.05, 2 * filters),
        )
    return params


def encode(x: Batch, p: Weights) -> Matrix:
    if x.windows is None:
        raise ValueError("missing temporal inputs")
    h = np.tanh(x.windows @ p["kernel"] + p["bias"])
    return h.reshape(*x.summary.shape[:2], 2, HALF, -1)


def forward(x: Batch, p: Weights) -> tuple[Matrix, Matrix | None]:
    logits = x.summary @ p["head"]
    if x.windows is None:
        return logits, None
    # The same filters and head apply to every service, independent of its position.
    h = encode(x, p)
    pooled = h.mean(axis=3).reshape(*logits.shape, -1)
    return logits + pooled @ p["pool"], h


def cross_entropy(logits: Matrix, y: Matrix) -> tuple[float, Matrix]:
    if (
        logits.shape != y.shape
        or logits.ndim != 2
        or not len(y)
        or not np.isfinite(logits).all()
        or not np.all((y == 0) | (y == 1))
        or not np.all(y.sum(axis=1) == 1)
    ):
        raise ValueError("expected one root per finite incident")
    shifted = logits - logits.max(axis=1, keepdims=True)
    log_probs = shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))
    return -float((y * log_probs).sum()) / len(y), (np.exp(log_probs) - y) / len(y)


def objective(x: Batch, y: Matrix, p: Weights, l2: float) -> tuple[float, Weights]:
    """Softmax loss and its analytic gradient, including both temporal pools."""
    logits, h = forward(x, p)
    loss, delta = cross_entropy(logits, y)
    grad = {"head": x.summary.reshape(-1, x.summary.shape[-1]).T @ delta.ravel()}
    if h is not None and x.windows is not None:
        pooled = h.mean(axis=3).reshape(delta.size, -1)
        grad["pool"] = pooled.T @ delta.ravel()
        dh = delta[..., None, None, None] * p["pool"].reshape(2, 1, -1) / HALF
        dz = (dh * (1 - h * h)).reshape(-1, h.shape[-1])
        grad["kernel"] = x.windows.reshape(-1, x.windows.shape[-1]).T @ dz
        grad["bias"] = dz.sum(axis=0)
    for key, param in p.items():
        grad[key] += l2 * param
        loss += l2 * float(np.sum(param**2)) / 2
    return loss, grad


def train(
    x: Batch,
    y: Matrix,
    cfg: dict[str, Any],
    seed: int,
    epochs: int,
    stop: tuple[Batch, Matrix] | None = None,
) -> tuple[Weights, int]:
    """Full-batch Adam. Save the first minimum on the inner stopping groups."""
    params = initialize(x, seed, cfg["filters"])

    def gradient() -> Weights:
        return objective(x, y, params, cfg["l2"])[1]

    def validation() -> float:
        assert stop is not None
        return cross_entropy(forward(stop[0], params)[0], stop[1])[0]

    return adam(params, cfg, epochs, gradient, validation if stop is not None else None)


def adam(
    params: Weights,
    cfg: dict[str, Any],
    epochs: int,
    gradient: Callable[[], Weights],
    validation: Callable[[], float] | None,
) -> tuple[Weights, int]:
    """Update the same parameter arrays used by both callbacks."""
    m = {k: np.zeros_like(v) for k, v in params.items()}
    v = {k: np.zeros_like(w) for k, w in params.items()}
    best, best_epoch, best_loss = params, 0, float("inf")
    for epoch in range(1, epochs + 1):
        grad = gradient()
        for key, g in grad.items():
            m[key] = 0.9 * m[key] + 0.1 * g
            v[key] = 0.999 * v[key] + 0.001 * g * g
            step = (m[key] / (1 - 0.9**epoch)) / (np.sqrt(v[key] / (1 - 0.999**epoch)) + 1e-8)
            params[key] -= cfg["learning_rate"] * step
        if validation is not None:
            val_loss = validation()
            if val_loss < best_loss:
                best, best_epoch, best_loss = (
                    {k: w.copy() for k, w in params.items()},
                    epoch,
                    val_loss,
                )
            elif epoch - best_epoch >= cfg["patience"]:
                break
    return (best, best_epoch) if validation is not None else (params, epochs)
