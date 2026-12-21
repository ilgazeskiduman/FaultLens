from pathlib import Path
from random import Random
from uuid import UUID
from xml.etree import ElementTree

import pytest

from faultlens.benchmark import Row, aggregate, paired_interval, protocol
from faultlens.comparison import METHODS, Schedule, compare, order, project
from faultlens.contracts import DistributionSummary, EvidenceRecord, digest
from faultlens.plot import paired_chart
from faultlens.replay import LEGACY, ReplayProvider
from faultlens.scorers import Reading, channel_score, service_scores
from faultlens.synthetic import fixture
from faultlens.training import INVENTORY, Window, seconds, window

T = 1685220134
ID = UUID(int=100)


def example() -> Window:
    rows = ["time,adservice_cpu,adservice_mem,adservice_latency,main_cpu,time,adservice_error"]
    for i in range(-35, 35):
        rows.append(f"{T + i}.0,{i + 35},4000000,0,999,{T + i + 5},234")
    return window(ID, T, "\n".join(rows).encode())


@pytest.mark.parametrize(
    "bad", ["1685220134.1", "1685220134.00000001", "1685220134000", "1e9", "", "-1"]
)
def test_strict_timestamps(bad: str) -> None:
    with pytest.raises(ValueError):
        seconds(bad)


def test_window_units_clocks_and_cutoffs() -> None:
    w = example()
    assert w.divergent_clock == 70 and len(w.samples) == 64 * 3
    assert {x.service_id for x in w.samples} == {INVENTORY[0]}
    assert {x.feature for x in w.samples} == {"re1_cpu", "re1_mem", "re1_latency"}
    assert all(x.value == 4 and x.unit == "MB" for x in w.samples if x.feature == "re1_mem")
    assert all(x.unit == "source" for x in w.samples if x.feature == "re1_cpu")
    assert min(x.event_time.timestamp() for x in w.samples) == T - 32
    assert max(x.event_time.timestamp() for x in w.samples) == T + 31
    assert w.catalogue == LEGACY


def test_unstamped_and_missing_cells_stay_unknown() -> None:
    w = window(ID, T, f"time,frontend_cpu\n,123\n{T - 1},0\n{T},NaN".encode())
    assert w.blank_clock == 1 and len(w.samples) == 1 and w.samples[0].value == 0
    b = w.broker(10)
    _, ds = compare(b, Schedule(policy="fixed", budget=10), None)
    assert all(d.status == "abstain" and d.cost.credits == 10 for d in ds)
    assert b.evidence[5].summary.before == 0 and b.evidence[5].summary.after is None
    assert not project(b.evidence)


@pytest.mark.parametrize(
    "data",
    [
        "time,frontend_cpu,frontend_cpu\n1685220134,1,2",
        "time,frontend_cpu\n1685220134,1\n1685220134,2",
        "time,frontend_cpu\n1685220134,inf",
        "time,frontend_cpu\n1685220134,-0.1",
        "time,frontend_latency,frontend_workload\n1685220134,1,1",
        "time,frontend-external_cpu\n1685220134,0",
    ],
)
def test_fail_closed_on_schema_drift(data: str) -> None:
    with pytest.raises(ValueError):
        window(ID, T, data.encode())


def test_summary_and_scorers_match_known_distribution() -> None:
    w = example()
    b = w.broker(10)
    trace, ds = compare(b, Schedule(policy="fixed", budget=10), None)
    r = b.evidence[0]
    assert EvidenceRecord.model_validate_json(r.model_dump_json()) == r
    assert isinstance(r.summary, DistributionSummary)
    assert (r.summary.before, r.summary.after, r.summary.iqr, r.summary.peak) == (
        18.5,
        50.5,
        15.5,
        66,
    )
    assert len(project(b.evidence)) == 1
    x = project(b.evidence)[0]
    assert channel_score(x, "baro-score") == pytest.approx((66 - 18.5) / 15.5)
    assert channel_score(x, "median-mad") == pytest.approx(32 / (1.4826 * 8))
    assert all(d.audit_hash == digest(trace) and d.cost == b.total for d in ds)
    assert all(d.prediction_set == (INVENTORY[0],) for d in ds)
    assert all(d.observations[0].evidence_id == r.evidence_id for d in ds)


def test_baro_constant_columns_sign_and_zero_iqr() -> None:
    x = Reading(INVENTORY[1], 10, 2, 1, 0, 3, True, True)
    assert channel_score(x, "baro-score") == -7
    assert channel_score(x._replace(after_varies=False), "baro-score") is None
    assert channel_score(x._replace(before_varies=False), "baro-score") is None
    assert service_scores(INVENTORY, (x,), "baro-score")[0].service_id == INVENTORY[1]
    with pytest.raises(ValueError):
        service_scores(INVENTORY, (x._replace(service=ID),), "median-mad")


@pytest.mark.parametrize("split", ["validation", "calibration", "test"])
def test_non_training_providers_rejected(split: str) -> None:
    spec = example().broker(10).spec.model_copy(update={"split_id": split})
    with pytest.raises(ValueError):
        ReplayProvider(spec, (), catalogue=LEGACY)


def test_cross_catalogue_requests_rejected_before_charge() -> None:
    b = example().broker(10)
    b.advance(b.spec.horizon_end)
    q = b.available_actions()[0]
    for f in ("cpu", "latency-90", "workload"):
        assert b.request(q.model_copy(update={"feature": f})) is None
        assert b.ledger[-1].reason == "catalogue"
    assert b.total.credits == 0
    other = fixture()
    other.advance(other.spec.horizon_end)
    assert (
        other.request(other.available_actions()[0].model_copy(update={"feature": "re1_cpu"}))
        is None
    )
    assert other.total.credits == 0


def test_schedule_properties() -> None:
    for seed in range(40):
        for budget in range(10, 51):
            cfg = Schedule(policy="random", budget=budget, seed=seed)
            seq = order(50, 10, cfg, Random(seed))
            assert seq == order(50, 10, cfg, Random(seed))
            assert seq[:10] == list(range(10)) and len(set(seq)) == len(seq) == budget
            assert set(seq) <= set(range(50))


def test_paired_bootstrap_and_denominators() -> None:
    cfg = protocol() | {"cases": 2, "groups": 2, "fixed_budgets": [10], "bootstrap_draws": 100}
    rows: list[Row] = []
    for i in range(2):
        for seed in [None, 7, 17, 27]:
            for m in METHODS:
                rows.append(
                    dict(
                        incident_id=str(i),
                        group=str(i),
                        seed=seed,
                        method=m,
                        policy="fixed" if seed is None else "random",
                        budget=10 if seed is None else 20,
                        audit_hash=f"{seed}-{i}",
                        top1=int(seed == 7 and m == METHODS[0]),
                        top_k=1,
                        reciprocal_rank=0.5,
                        raw_bytes=1,
                        returned_bytes=1,
                        credits=10,
                        queries=10,
                        unavailable=0,
                        abstained=0,
                        failed=0,
                    )
                )
    metrics, contrasts = aggregate(rows, cfg)
    assert len(metrics) == 4 and all(x["cases"] == 2 for x in metrics)
    assert contrasts[1]["mad_minus_baro_top1"] == pytest.approx(1 / 3)
    labels = list(ElementTree.fromstring(paired_chart(contrasts)).itertext())
    assert "+33.3 [+33.3, +33.3] pp" in labels
    assert paired_interval([1, 1], 100, 7) == {"mad_minus_baro_top1": 1, "low": 1, "high": 1}
    with pytest.raises(ValueError):
        aggregate(rows[:-1], cfg)
    rows[0]["audit_hash"] = "different"
    with pytest.raises(ValueError):
        aggregate(rows, cfg)


def test_synthetic_outputs_remain_compatible(tmp_path: Path) -> None:
    from faultlens.report import demo

    demo(tmp_path, "fixed", 7, 8, 8, False)
    for filename in ("medians.svg", "trace.json", "eval.json"):
        assert (tmp_path / filename).read_bytes() == (Path("docs/examples") / filename).read_bytes()
