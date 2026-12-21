from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from random import Random
from uuid import UUID

import pytest
from pydantic import ValidationError

from faultlens.contracts import EvidenceAction, EvidenceRecord, Measurement, Sample
from faultlens.replay import EvidenceBroker, ReplayProvider
from faultlens.synthetic import ALERT, CASE, SERVICES, fixture

SECOND = timedelta(seconds=1)


def ready(credits: int = 8, queries: int = 8) -> EvidenceBroker:
    b = fixture(credits, queries)
    b.advance(b.spec.horizon_end)
    return b


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"service_id": UUID(int=0)}, "service"),
        ({"incident_id": UUID(int=0)}, "incident"),
        ({"modality": "traces"}, "modality"),
        ({"modality": "logs"}, "modality"),
        ({"end": ALERT + 7 * SECOND}, "window"),
        ({"start": ALERT - 9 * SECOND}, "window"),
        ({"start": ALERT + 6 * SECOND}, "schema"),
        ({"end": ALERT - 9 * SECOND}, "schema"),
        ({"end": datetime(2020, 1, 1)}, "schema"),
        ({"end": ALERT}, "window"),
        ({"limit": 5}, "catalogue"),
        ({"limit": 65}, "schema"),
        ({"estimated_credits": 2}, "catalogue"),
        ({"template": "select *"}, "schema"),
        ({"feature": "secret"}, "schema"),
        ({"granularity_s": 10}, "schema"),
    ],
)
def test_rejection(change: dict[str, object], reason: str) -> None:
    b = ready()
    q = b.available_actions()[0].model_copy(update=change)
    assert b.request(q) is None
    assert b.ledger[-1].reason == reason
    assert not b.evidence and b.remaining == b.spec.budget_vector


def test_invalid_extra_fields_redacted() -> None:
    b = ready()
    assert b.request({**b.available_actions()[0].model_dump(), "shell": "danger"}) is None
    assert "danger" not in str(b.ledger)
    assert b.ledger[-1].reason == "schema"


@pytest.mark.parametrize(
    ("unit", "value"), [("ratio", 1.5), ("ms", 1.0), ("ratio", float("nan")), ("ratio", -1.0)]
)
def test_units(unit: str, value: float) -> None:
    with pytest.raises(ValidationError):
        Measurement.model_validate(dict(feature="cpu", unit=unit, value=value))


def test_idempotent_with_exhausted_budget() -> None:
    b = ready(1, 1)
    q, other = b.available_actions()[:2]
    x = b.request(q, CASE)
    assert x and b.request(q, CASE) == b.request(q) == x
    assert b.request(other, CASE) is None
    assert b.request(other) is None
    assert [e.reason for e in b.ledger] == [None, None, None, "key_conflict", "budget"]
    assert b.total == x.cost
    assert b.evidence == (x,)
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(x.model_copy(update={"provenance_hash": "0" * 64}))


def sample(t: int, delay: int = 0, value: float = 0.0) -> Sample:
    return Sample(
        incident_id=CASE,
        service_id=SERVICES[0],
        feature="latency",
        unit="ms",
        event_time=ALERT + t * SECOND,
        available_at=ALERT + (t + delay) * SECOND,
        value=value,
    )


def test_clock_zero_missing_late_arrival_and_future() -> None:
    spec = fixture().spec
    rows = (sample(-1), sample(0), sample(1, 3, 55.0), sample(2, 0, 90.0))
    b = EvidenceBroker(spec, ReplayProvider(spec, rows))
    b.advance(ALERT + 2 * SECOND)
    q, missing = b.available_actions()[:2]
    assert b.request(q.model_copy(update={"end": spec.horizon_end})) is None
    zero, unknown = b.request(q), b.request(missing)
    assert zero and zero.availability == "observed" and zero.summary.after == 0
    assert unknown and unknown.availability == "unavailable" and unknown.summary.after is None
    assert unknown.cost.credits == 1
    b.advance(spec.horizon_end)
    assert b.request(q) == zero
    current = b.request(b.available_actions()[0])
    assert current and current.summary.after == 55 and current.evidence_id != zero.evidence_id
    with pytest.raises(ValueError):
        b.advance(ALERT)
    with pytest.raises(ValueError):
        b.advance(spec.horizon_end + SECOND)


def test_foreign_sample_and_duplicate_events() -> None:
    with pytest.raises(ValueError):
        ReplayProvider(fixture().spec, (sample(0).model_copy(update={"incident_id": UUID(int=0)}),))
    with pytest.raises(ValueError):
        ReplayProvider(fixture().spec, (sample(0), sample(0)))


@pytest.mark.parametrize("failure", ["exception", "out_of_scope", "timeout"])
def test_failure_billed_once_and_no_data_exposed(failure: str) -> None:
    clock = [0.0]

    class Broken(ReplayProvider):
        def query(self, action: EvidenceAction, cursor: datetime) -> tuple[Sample, ...]:
            if failure == "exception":
                raise OSError("hidden/path")
            if failure == "timeout":
                clock[0] = 6.0
                return ()
            return (sample(10),)

    spec = fixture().spec
    b = EvidenceBroker(spec, Broken(spec, ()), now=lambda: clock[0])
    b.advance(spec.horizon_end)
    q = b.available_actions()[0]
    assert b.request(q) is None and b.request(q) is None
    assert b.ledger[0].outcome == "failed" and b.ledger[1].outcome == "rejected"
    assert "hidden" not in str(b.ledger)
    assert b.total.queries == b.total.credits == 1 and not b.evidence


def test_concurrent_dispatch_does_not_overspend() -> None:
    b = ready(2, 1)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(b.request, b.available_actions() * 5))
    assert b.total.queries == len(b.evidence) == 1
    assert len(b.ledger) == 40 and b.total.credits <= 2


@pytest.mark.parametrize("seed", range(10))
def test_random_ledger_prefixes(seed: int) -> None:
    rng = Random(seed)
    choices = ready(12).available_actions()
    for credits in range(13):
        count = rng.randrange(10)
        b = ready(credits, count)
        for _ in range(15):
            q = rng.choice(choices)
            if rng.random() < 0.2:
                q = q.model_copy(update={"service_id": UUID(int=0)})
            b.request(q)
            assert credits - b.total.credits == b.remaining.credits >= 0
            assert count - b.total.queries == b.remaining.queries >= 0
            assert len({x.evidence_id for x in b.evidence}) == len(b.evidence) == b.total.queries
            assert b.ledger[-1].credits_left == b.remaining.credits
