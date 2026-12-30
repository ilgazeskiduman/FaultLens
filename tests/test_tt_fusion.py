import hashlib
from io import BytesIO
from math import log1p
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

from faultlens import fusion, tt_fusion
from faultlens.folds import Episode
from faultlens.temporal_eval import acquire
from faultlens.training import INVENTORY, window


def sample() -> Episode:
    t = 1685220134
    data = "time,adservice_cpu\n" + "".join(
        f"{t + i},{v}\n" for i, v in zip((-3, -2, -1, 0, 1, 2), (1, 2, 3, 1, 5, 9), strict=True)
    )
    return acquire(window(UUID(int=1), t, data.encode()), UUID(int=2), 0, 1, BytesIO())


def test_only_observed_ticks_contribute_to_the_local_branch() -> None:
    e = sample()
    x = fusion.node_inputs([e], INVENTORY, 3)
    assert x.summary.shape == (1, 10, 12)
    np.testing.assert_allclose(
        x.summary[0, 0, 6:], [log1p(7), log1p(3), log1p(7), log1p(4) - log1p(1), 2 / 3, 0]
    )
    assert not x.summary[0, 1:].any()
    assert not fusion.local_features(INVENTORY, ()).any()
    with pytest.raises(ValueError, match="unique CPU"):
        fusion.local_features(INVENTORY, e.evidence * 2)


def test_strong_local_evidence_survives_opposing_messages() -> None:
    e = sample()
    logits = np.arange(len(INVENTORY), dtype=float)
    for scores in fusion.blend(INVENTORY, e.evidence, logits, 0.25):
        assert scores[0] == 0.75 and scores[-1] == 0.25
        assert scores.argmax() == 0
    _, fallback = fusion.blend(INVENTORY, (), logits, 0.25)
    np.testing.assert_array_equal(fallback, logits)


@pytest.mark.parametrize("seed", range(5))
def test_reordering_and_affine_rescaling_preserve_blends(seed: int) -> None:
    rng = np.random.default_rng(seed)
    e = sample()
    logits = rng.normal(size=len(INVENTORY))
    order = rng.permutation(len(INVENTORY))
    nodes = tuple(INVENTORY[i] for i in order)
    original = fusion.blend(INVENTORY, e.evidence, logits, 0.25)
    changed = fusion.blend(nodes, e.evidence, logits[order] * 7 + 4, 0.25)
    for x, y in zip(original, changed, strict=True):
        np.testing.assert_allclose(x[order], y, atol=1e-12)


@pytest.mark.parametrize("bad", [[], [np.inf], [np.nan], [[1, 2]]])
def test_normalization_rejects_invalid_inputs(bad: list[object]) -> None:
    assert not fusion.unit_range(np.ones(4)).any()
    with pytest.raises(ValueError):
        fusion.unit_range(np.asarray(bad, dtype=float))


def test_pinned_input_and_reference_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "sparse"
    folder.mkdir()
    monkeypatch.setattr(tt_fusion, "REFERENCE", folder)
    for out in (folder, folder / "other", tmp_path):
        with pytest.raises(ValueError, match="separate"):
            tt_fusion.run_fusion(out)
    source = folder / "input"
    source.write_bytes(b"broker")
    key = hashlib.sha256(b"broker").hexdigest()
    assert tt_fusion.pinned(source, key) == b"broker"
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed replay"):
        tt_fusion.pinned(source, key)
