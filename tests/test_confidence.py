from datetime import UTC, datetime, timedelta
from math import exp, inf, nan
from pathlib import Path
from random import Random
from uuid import UUID

import duckdb
import pytest

from faultlens import confidence as c
from faultlens import confidence_eval as study
from faultlens import graph_data
from faultlens.contracts import (
    RE2_FEATURES,
    Budget,
    Cost,
    Diagnosis,
    IncidentSpec,
    Observation,
    Score,
)
from faultlens.replay import RE2_CPU, ReplayProvider


@pytest.mark.parametrize("t", [0.25, 0.5, 1, 2, 4])
def test_scaling_preserves_order_and_shift(t: float) -> None:
    rng = Random(432)
    for n in (2, 10, 41):
        logits = [rng.uniform(-100, 100) for _ in range(n)]
        logs = c.log_probabilities(logits, t)
        assert sum(map(exp, logs)) == pytest.approx(1)
        assert sorted(range(n), key=logs.__getitem__) == sorted(range(n), key=logits.__getitem__)
        assert logs == pytest.approx(c.log_probabilities([x + 100 for x in logits], t))
    assert c.log_probabilities([1000, -1000], t)[1] == -2000 / t


@pytest.mark.parametrize("value", [0, -1, nan, inf])
def test_invalid_inputs(value: float) -> None:
    with pytest.raises(ValueError):
        c.log_probabilities([0, 1], value)
    with pytest.raises(ValueError):
        c.threshold([0.4], value)


def test_temperature_fit_and_tie() -> None:
    grid = [0.25, 1.0, 4.0]
    assert c.fit_temperature([((1, 0), 0)], grid) == 0.25
    assert c.fit_temperature([((1, 0), 1)], grid) == 4
    assert c.fit_temperature([((1, 1), 1)], grid) == 1
    with pytest.raises(ValueError):
        c.fit_temperature([((1, 1), -1)], grid)
    with pytest.raises(ValueError):
        c.log_probabilities([nan, 0], 1)


def test_order_statistics_and_group_maxima() -> None:
    assert c.threshold([], 0.1) == c.Threshold(0, 1, None)
    assert c.threshold([0.2] * 8, 0.1) == c.Threshold(8, 9, None)
    assert c.threshold([0.2] * 9, 0.1) == c.Threshold(9, 9, 0.2)
    assert c.threshold([0.9, 0.1, 0.3], 0.5) == c.Threshold(3, 2, 0.3)
    scores = {UUID(int=i): [0.2, 0.3, 0.4 + i / 10] for i in range(5)}
    q = study.quantiles(scores, 0.1)
    assert q["grouped"] == c.Threshold(5, 6, None)
    assert q["incident"] == c.Threshold(15, 15, 0.8)
    assert study.quantiles(scores, 0.2)["grouped"] == c.Threshold(5, 5, 0.8)
    with pytest.raises(ValueError):
        c.threshold([1.1], 0.1)


def test_terminal_ties_abstention_and_cost() -> None:
    nodes = graph_data.BOUTIQUE.nodes[:2]
    d = Diagnosis(
        incident_id=UUID(int=9),
        status="candidate_set",
        ranking=tuple(Score(service_id=n, logit=1, probability=0.5) for n in nodes),
        prediction_set=nodes,
        observations=(
            Observation(
                service_id=nodes[0], feature="cpu", unit="ratio", value=0.1, evidence_id="1" * 64
            ),
        ),
        inferences=(),
        limitations=(),
        cost=Cost(queries=1, credits=1),
        model_version="fixture",
        policy_version="fixture",
        audit_hash="2" * 64,
    )
    for q in (0.5, None):
        result = c.terminal(d, 1, c.Threshold(1, 2 if q is None else 1, q))
        assert result.prediction_set == nodes and result.status == "candidate_set"
        assert result.cost == d.cost and result.audit_hash == d.audit_hash
    assert c.terminal(d, 1, c.Threshold(1, 1, 0.49)).status == "abstain"


def test_calibration_edges() -> None:
    result = study.reliability(
        [dict(raw_confidence=x, top1=int(x >= 0.5)) for x in (0, 0.5, 1)], "raw", 10, [0.5, 1]
    )
    assert [b["bin"] for b in result["bins"]] == [0, 5, 9]
    assert result["ece"] == pytest.approx(1 / 6)
    assert result["selective"][0]["accepted"] == 2
    empty = study.reliability([dict(raw_confidence=0.1, top1=0)], "raw", 10, [0.9])
    assert empty["selective"][0]["risk"] is None


def test_calibration_requires_explicit_scope() -> None:
    t = datetime.now(UTC)
    spec = IncidentSpec(
        incident_id=UUID(int=1),
        system_id="RE2-TT",
        history_start=t - timedelta(seconds=1),
        alert_time_utc=t,
        horizon_end=t + timedelta(seconds=1),
        allowed_service_ids=(UUID(int=2),),
        permitted_modality_mask=("metrics", "traces"),
        topology_source="unknown",
        budget_vector=Budget(credits=1, queries=1),
        split_id="calibration",
    )
    ReplayProvider(spec, (), catalogue=RE2_FEATURES, calibration=True)
    with pytest.raises(ValueError):
        ReplayProvider(spec, (), catalogue=RE2_CPU, calibration=True)
    with pytest.raises(ValueError):
        ReplayProvider(
            spec.model_copy(update={"split_id": "test"}),
            (),
            catalogue=RE2_FEATURES,
            calibration=True,
        )
    with duckdb.connect() as db, pytest.raises(ValueError, match="sealed"):
        graph_data.inventory(db, {}, split="test")  # type: ignore[arg-type]


def test_manifest_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = study.protocol()
    assert len(cfg["calibration_files"]) == 60
    assert not cfg["calibration_files"].keys() & cfg["files"].keys()
    (tmp_path / "foreign").touch()
    with pytest.raises(ValueError, match="separate"):
        study.run_confidence(tmp_path)
    monkeypatch.setattr(study, "CONFIG_HASH", "changed")
    with pytest.raises(ValueError, match="drift"):
        study.protocol()
