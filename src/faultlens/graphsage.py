"""Directed count-weighted GraphSAGE over the shared temporal encoder."""

from dataclasses import dataclass
from uuid import UUID

import numpy as np

from .benchmark import Row
from .contracts import DependencyEdge
from .tabular import Matrix
from .temporal import Batch, Weights, adam, cross_entropy, encode, initialize


def call_counts(nodes: tuple[UUID, ...], edges: tuple[DependencyEdge, ...]) -> Matrix:
    counts = np.zeros((len(nodes), len(nodes)))
    for e in edges:
        i, j = nodes.index(e.caller), nodes.index(e.callee)
        if i == j or counts[i, j] or not e.observed or not e.count:
            raise ValueError("invalid directed edge")
        counts[i, j] = e.count
    return counts


def adjacency(nodes: tuple[UUID, ...], edges: tuple[DependencyEdge, ...]) -> Matrix:
    return normalize(call_counts(nodes, edges))


def normalize(counts: Matrix) -> Matrix:
    # Rows are receiving nodes. Channel 0 pools callers, channel 1 pools callees.
    pair = np.stack([counts.T, counts])
    pair /= np.maximum(pair.sum(axis=-1, keepdims=True), 1)
    return pair


@dataclass(frozen=True)
class GraphBatch:
    temporal: Batch
    edges: Matrix

    def select(self, indices: list[int]) -> "GraphBatch":
        return GraphBatch(self.temporal.select(indices), self.edges[indices])


def parameters(batch: GraphBatch, cfg: Row, seed: int) -> Weights:
    params = initialize(batch.temporal, seed, cfg["filters"])
    # Use the two temporal pools as node features instead of a direct pool readout.
    width = params.pop("pool").size + params["head"].size
    hidden = cfg["hidden"]
    rng = np.random.default_rng([seed, 1])
    for layer in (1, 2):
        params[f"w{layer}"] = rng.normal(0, (3 * width) ** -0.5, (3 * width, hidden))
        params[f"b{layer}"] = np.zeros(hidden)
        width = hidden
    params["out"] = rng.normal(0, hidden**-0.5, (hidden,))
    return params


def combine(nodes: Matrix, edges: Matrix) -> Matrix:
    return np.concatenate([nodes, edges[:, 0] @ nodes, edges[:, 1] @ nodes], axis=-1)


def propagate(delta: Matrix, edges: Matrix) -> Matrix:
    own, incoming, outgoing = np.split(delta, 3, axis=-1)
    return (
        own + edges[:, 0].transpose(0, 2, 1) @ incoming + edges[:, 1].transpose(0, 2, 1) @ outgoing
    )


def predict(batch: GraphBatch, p: Weights) -> tuple[Matrix, list[Matrix]]:
    x = batch.temporal
    h = encode(x, p)
    pooled = h.mean(axis=3).reshape(*x.summary.shape[:2], -1)
    first = combine(np.concatenate([x.summary, pooled], axis=-1), batch.edges)
    h1 = np.tanh(first @ p["w1"] + p["b1"])
    second = combine(h1, batch.edges)
    h2 = np.tanh(second @ p["w2"] + p["b2"])
    logits = x.summary @ p["head"] + (h1 + h2) @ p["out"]
    return logits, [h, first, h1, second, h2]


def objective(batch: GraphBatch, y: Matrix, p: Weights, l2: float) -> tuple[float, Weights]:
    logits, (h, first, h1, second, h2) = predict(batch, p)
    loss, delta = cross_entropy(logits, y)
    x = batch.temporal
    assert x.windows is not None
    grad: Weights = {
        "head": np.einsum("bni,bn->i", x.summary, delta),
        "out": np.einsum("bni,bn->i", h1 + h2, delta),
    }
    residual = delta[..., None] * p["out"]
    dh = residual
    for layer, inputs, activation in ((2, second, h2), (1, first, h1)):
        dz = dh * (1 - activation**2)
        grad[f"b{layer}"] = dz.sum(axis=(0, 1))
        grad[f"w{layer}"] = (inputs.transpose(0, 2, 1) @ dz).sum(axis=0)
        dh = propagate(dz @ p[f"w{layer}"].T, batch.edges)
        if layer == 2:
            dh += residual
    dpool = dh[..., x.summary.shape[-1] :].reshape(*h.shape[:3], 1, h.shape[-1])
    dz = (dpool * (1 - h * h) / h.shape[3]).reshape(-1, h.shape[-1])
    grad["kernel"] = x.windows.reshape(-1, x.windows.shape[-1]).T @ dz
    grad["bias"] = dz.sum(axis=0)
    for key, param in p.items():
        grad[key] += l2 * param
        loss += l2 * float(np.sum(param**2)) / 2
    return loss, grad


def train(
    x: GraphBatch,
    y: Matrix,
    cfg: Row,
    seed: int,
    epochs: int,
    stop: tuple[GraphBatch, Matrix] | None = None,
) -> tuple[Weights, int]:
    p = parameters(x, cfg, seed)

    def gradient() -> Weights:
        return objective(x, y, p, cfg["l2"])[1]

    def validation() -> float:
        assert stop is not None
        return cross_entropy(predict(stop[0], p)[0], stop[1])[0]

    return adam(p, cfg, epochs, gradient, validation if stop is not None else None)
