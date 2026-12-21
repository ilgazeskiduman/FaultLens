import io
from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import numpy as np
import pytest

from faultlens.contracts import SeriesRecord, digest, encoded
from faultlens.temporal import (
    Batch,
    causal_windows,
    cross_entropy,
    forward,
    initialize,
    objective,
    signals,
    train,
)
from faultlens.temporal_eval import acquire, neural_scores, settings
from faultlens.training import INVENTORY, Window, window

T = 1685220134


def small() -> Window:
    return window(
        UUID(int=11),
        T,
        f"time,adservice_cpu,adservice_mem\n{T - 1},0,1000000\n{T + 1},3,2000000\n{T + 2},4,3000000".encode(),
    )


def test_series_releases_only_charged_samples() -> None:
    w = small()
    late = w.samples[-2].model_copy(update={"available_at": w.boundary + timedelta(seconds=50)})
    b = replace(w, samples=(*w.samples[:-2], late, w.samples[-1])).broker(1, series=True)
    b.advance(b.spec.horizon_end)
    actions = b.available_actions()
    assert len(actions) == 20
    assert all(q.feature in ("re1_cpu", "re1_mem") for q in actions)
    r = b.request(actions[0])
    assert isinstance(r, SeriesRecord)
    assert r.points == ((31, 0.0), (33, 3.0))
    assert r.cost.returned_bytes == len(
        encoded({k: r.wire()[k] for k in ("summary", "unit", "availability", "points")})
    )
    assert b.request(actions[0]) == r and b.ledger[-1].outcome == "cached"
    assert b.request(actions[10]) is None and b.ledger[-1].reason == "budget"
    assert b.total == r.cost and b.evidence == (r,)
    x = signals(INVENTORY, b.evidence)
    assert x.shape == (10, 64, 6)
    assert x[0, 31, :3].tolist() == [0, 1, 0]
    assert x[0, 32, :3].tolist() == [0, 0, 1 / 64]
    assert x[0, 34, 1] == 0 and not x[:, :, 4].any()
    assert (x[1:, :, 2] == 1).all()


def test_no_series_backfill_or_summary_upgrade() -> None:
    w = small()
    b = w.broker(1, series=True)
    b.advance(w.boundary + timedelta(seconds=1))
    action = b.available_actions()[0]
    r = b.request(action)
    assert isinstance(r, SeriesRecord) and not r.points and r.availability == "unavailable"
    b.advance(b.spec.horizon_end)
    assert b.request(action) == r
    standard = w.broker(1)
    standard.advance(b.spec.horizon_end)
    standard.request(standard.available_actions()[0])
    with pytest.raises(ValueError, match="unique temporal"):
        signals(INVENTORY, standard.evidence)


@pytest.mark.parametrize("times", [[31, 34, 33], [31, 31, 34], [31, 33, 64], [31, 33]])
def test_invalid_offsets_rejected_even_with_recomputed_id(times: list[int]) -> None:
    e = acquire(small(), UUID(int=4), 0, 10, io.BytesIO())
    body = e.evidence[0].wire()
    del body["evidence_id"]
    body["points"] = [(t, 0.0) for t in times]
    with pytest.raises(ValueError, match="invalid series"):
        SeriesRecord.model_validate_json(encoded({**body, "evidence_id": digest(body)}))


def test_unobserved_cohort_fails_closed() -> None:
    with pytest.raises(ValueError, match="no usable"):
        acquire(replace(small(), samples=()), UUID(int=4), 0, 10, io.BytesIO())


@pytest.mark.parametrize("width", [1, 3, 5])
def test_no_future_context(width: int) -> None:
    x = np.ones((2, 3, 64, 6))
    before = causal_windows(x, width)
    x[:, :, 35:] = 42
    after = causal_windows(x, width)
    np.testing.assert_array_equal(before[:, :, :35], after[:, :, :35])
    assert not np.array_equal(before[:, :, 35], after[:, :, 35])


def tiny() -> Batch:
    rng = np.random.default_rng(79)
    return Batch(rng.normal(size=(4, 3, 2)), causal_windows(rng.normal(size=(4, 3, 64, 2)), 3))


def test_all_gradients_by_finite_difference() -> None:
    batch = tiny()
    y = np.eye(3)[[0, 2, 1, 1]]
    params = initialize(batch, 45, 2)
    _, grad = objective(batch, y, params, 0.07)
    eps = 1e-6
    for k, p in params.items():
        for index in np.ndindex(p.shape):
            old = p[index]
            p[index] = old + eps
            plus = objective(batch, y, params, 0.07)[0]
            p[index] = old - eps
            minus = objective(batch, y, params, 0.07)[0]
            p[index] = old
            assert grad[k][index] == pytest.approx((plus - minus) / (2 * eps), abs=1e-8)


@pytest.mark.parametrize("seed", [7, 17, 27])
def test_training_and_service_permutation(seed: int) -> None:
    batch = tiny()
    assert batch.windows is not None
    y = np.eye(3)[[0, 2, 1, 1]]
    cfg = settings()
    first = initialize(batch, seed, cfg["filters"])
    p, _ = train(batch, y, cfg, seed, 10)
    assert objective(batch, y, p, 0)[0] < objective(batch, y, first, 0)[0]
    scores = forward(batch, p)[0]
    swapped = Batch(batch.summary[:, ::-1], batch.windows[:, ::-1])
    np.testing.assert_allclose(scores[:, ::-1], forward(swapped, p)[0])
    repeated, _ = train(batch, y, cfg, seed, 10)
    np.testing.assert_array_equal(scores, forward(batch, repeated)[0])


def test_stopping_and_target_guards() -> None:
    batch = tiny()
    y = np.eye(3)[[0, 2, 1, 1]]
    with pytest.raises(ValueError, match="inner split"):
        neural_scores(batch, y, batch, [0, 1, 2], [2, 3], settings())
    with pytest.raises(ValueError, match="one root"):
        cross_entropy(y, np.zeros_like(y))
    frozen = {**settings(), "learning_rate": 0.0, "patience": 2}
    _, epoch = train(batch.select([0, 1]), y[:2], frozen, 7, 10, (batch.select([2, 3]), y[2:]))
    assert epoch == 1
