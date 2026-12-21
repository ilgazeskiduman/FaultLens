import json
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest
from xgboost import Booster, DMatrix

from faultlens.benchmark import protocol
from faultlens.comparison import Schedule, compare
from faultlens.contracts import Cost
from faultlens.crossfit import predictions
from faultlens.folds import Episode, configuration, fit_batch, load_episodes, partitions
from faultlens.tabular import features, fit, rank_margins
from faultlens.training import INVENTORY, window


def synthetic_batch() -> list[Episode]:
    cfg = configuration()
    rows: list[Episode] = []
    for fold, groups in enumerate(cfg["held_out_groups"]):
        for group in groups:
            for _ in range(5):
                iid = UUID(int=len(rows) + 1)
                for seed in (7, 17, 27):
                    x = np.zeros((10, 42))
                    x[:, 1] = 1
                    x[0, 2] = 1
                    rows.append(
                        Episode(
                            iid,
                            UUID(group),
                            fold,
                            Schedule(policy="random", budget=20, seed=seed),
                            "0" * 64,
                            (),
                            x,
                            Cost(),
                            False,
                        )
                    )
    return rows


def test_folds_all_repeats_and_weights() -> None:
    seen: set[UUID] = set()
    for fold, train, held in partitions(synthetic_batch(), configuration(), protocol()):
        fit_ids = {e.incident for e in train}
        test_ids = {e.incident for e in held}
        assert len(fit_ids) == 60 and len(test_ids) == 15
        assert not fit_ids & test_ids and not seen & test_ids
        assert all(e.fold == fold for e in held)
        assert not {e.group for e in train} & {e.group for e in held}
        seen.update(test_ids)
        x, y, w = fit_batch(train, {iid: INVENTORY[0] for iid in fit_ids})
        assert x.shape == (1800, 42) and w.sum() == pytest.approx(600)
        assert y @ w == pytest.approx(60)
    assert len(seen) == 75


@pytest.mark.parametrize("change", ["missing", "repeat", "fold", "seed", "group", "policy"])
def test_unsafe_partition_rejected(change: str) -> None:
    eps = synthetic_batch()
    if change == "missing":
        eps.pop()
    elif change == "repeat":
        eps.append(eps[0])
    elif change == "fold":
        eps[0] = replace(eps[0], fold=2)
    elif change == "seed":
        eps[0] = replace(eps[0], schedule=Schedule(policy="random", budget=20, seed=99))
    elif change == "group":
        for i in range(3):
            eps[i] = replace(eps[i], group=eps[-1].group)
    else:
        eps[0] = replace(eps[0], schedule=Schedule(policy="fixed", budget=20))
    with pytest.raises(ValueError):
        list(partitions(eps, configuration(), protocol()))


def test_evidence_only_features_and_permutation() -> None:
    csv = b"time,adservice_cpu,cartservice_cpu,frontend_cpu\n1685220133,0,1,2\n1685220134,0,9,1"
    b = window(UUID(int=83), 1685220134, csv).broker(10)
    compare(b, Schedule(policy="fixed", budget=10), None)
    x = features(INVENTORY, b.evidence)
    assert list(x[0, :6]) == [1, 1, 0, 0, 0, 0]
    assert list(x[2, :6]) == [1, 0, 0, 0, 0, 0]
    assert x[1, 5] == 1 and x[5, 5] == 0.5 and x[5, 2] < 0
    assert not x[:, 6:].any()
    assert np.array_equal(x[::-1], features(INVENTORY[::-1], b.evidence[::-1]))
    assert not features(INVENTORY, b.evidence[:1])[1:].any()
    with pytest.raises(ValueError):
        features(INVENTORY, b.evidence * 2)


def test_empty_evidence_abstains() -> None:
    ds = predictions(synthetic_batch()[0], {})
    assert len(ds) == 4 and all(d.status == "abstain" for d in ds)


def test_replay_digest_required(tmp_path: Path) -> None:
    path = tmp_path / "incomplete.jsonl"
    path.write_text('{"trace":{}}', encoding="utf8")
    with pytest.raises(ValueError, match="replay mismatch"):
        load_episodes(path, configuration(), {})


def test_stable_softmax_and_invalid_margins() -> None:
    scores = rank_margins(INVENTORY, np.full(10, 2000.0))
    assert tuple(s.service_id for s in scores) == INVENTORY
    assert sum(s.probability for s in scores) == pytest.approx(1)
    for values in (np.ones(11), np.full(10, np.nan)):
        with pytest.raises(ValueError):
            rank_margins(INVENTORY, values)


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_fit_only_training_rows_and_reload_json() -> None:
    _, train, held = next(partitions(synthetic_batch(), configuration(), protocol()))
    for e in held:
        e.matrix[:, 1] = 999
    x, y, w = fit_batch(train, {e.incident: INVENTORY[0] for e in train})
    models = fit(x, y, w, configuration())
    assert models.scaler.mean_[1] == 1 and models.scaler.var_[1] == 0
    test = held[0].matrix
    margins = models.margins(test)
    saved = json.loads(json.dumps(models.export()))
    lr = saved["logistic"]
    manual = (test - lr["mean"]) / lr["scale"] @ lr["weights"] + lr["intercept"]
    assert np.allclose(manual, margins["logistic"])
    booster = Booster(params={"nthread": 1})
    booster.load_model(bytearray(json.dumps(saved["xgboost"]).encode()))
    assert np.allclose(
        booster.predict(DMatrix(test, nthread=1), output_margin=True), margins["xgboost"]
    )
    for values in margins.values():
        assert np.isfinite(values).all() and values[0] > values[1]
    for bad in (np.zeros_like(w), np.full_like(w, np.inf)):
        with pytest.raises(ValueError):
            fit(x, y, bad, configuration())
