import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest

from faultlens import delay_stress, network_eval, recovery
from faultlens import recovery_eval as study
from faultlens.benchmark import Row
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, UNITS, Budget, Sample, digest
from faultlens.folds import Episode
from faultlens.replay import EvidenceBroker, ReplayProvider


def replay(
    cap: int, leaves: int, missing: int, cfg: Row, *, strong: bool = False, control: bool = False
) -> Episode:
    template, _ = delay_stress.fixture("local-work", 150, 8, False)
    nodes = tuple(UUID(int=i + 10) for i in range(7))
    spec = template.spec.model_copy(
        update={"allowed_service_ids": nodes, "budget_vector": Budget(queries=cap, credits=cap)}
    )
    samples = []
    for i, node in enumerate(nodes):
        for feature in RE2_FEATURES:
            if (
                missing & (1 << i)
                and feature == "re1_cpu"
                or missing & 128
                and feature in ("call-gap", "span-p90")
            ):
                continue
            rise = (strong and i == 1 and feature == "re1_cpu") or (
                i == 3 and feature == "call-gap"
            )
            for t in range(-6, 6):
                at = spec.alert_time_utc + timedelta(seconds=t)
                samples.append(
                    Sample(
                        incident_id=spec.incident_id,
                        service_id=node,
                        feature=feature,
                        unit=UNITS[feature],
                        value=200 if rise and t >= 0 else 1,
                        event_time=at,
                        available_at=at + timedelta(seconds=1),
                    )
                )
    broker = EvidenceBroker(spec, ReplayProvider(spec, tuple(samples), catalogue=RE2_FEATURES), ())
    schedule = Schedule(policy="corroborate" if control else "recovery", budget=cap, seed=7)
    stream = BytesIO()
    acquire = network_eval.acquire if control else recovery.acquire
    e = acquire(
        broker,
        UUID(int=1),
        0,
        schedule,
        nodes,
        stream,
        cfg,
        nodes[5 : 5 + leaves],
        nodes[4] if leaves else None,
    )
    assert len(e.evidence) == broker.total.queries == broker.total.credits <= cap
    assert len({(r.query.service_id, r.query.feature) for r in e.evidence}) == len(e.evidence)
    assert digest(json.loads(stream.getvalue())) == e.audit
    return e


@pytest.mark.parametrize("leaves", [0, 1, 2])
@pytest.mark.parametrize("missing", [0, 1, 4, 16, 31, 128, 255])
def test_prefixes(leaves: int, missing: int) -> None:
    cfg = study.protocol()
    a, b, c = [replay(cap, leaves, missing, cfg) for cap in (8, 9, 10)]
    assert c.evidence[:9] == b.evidence and b.evidence[:8] == a.evidence
    ref = replay(10, leaves, missing, cfg, control=True)
    first = next(
        (i for i, r in enumerate(ref.evidence, 1) if r.availability == "unavailable"), None
    )
    assert c.evidence[:first] == ref.evidence[:first]
    if missing & 31:
        assert c.cost.queries == 10
    if missing & 128 and not leaves:
        assert [r.query.feature for r in c.evidence[-3:]] == ["latency-90"] * 3


@pytest.mark.parametrize("leaves", [0, 2])
def test_response_to_weak_and_strong_cpu(leaves: int) -> None:
    cfg = study.protocol()
    e = replay(10, leaves, 1, cfg)
    if leaves:
        assert e.evidence[6].query.feature == "latency-90"
        assert e.evidence[6].query.service_id == UUID(int=11)
    else:
        assert [(r.query.service_id.int, r.query.feature) for r in e.evidence[6:8]] == [
            (13, "call-gap"),
            (10, "call-gap"),
        ]
    strong = replay(10, leaves, 1, cfg, strong=True)
    assert strong.evidence == replay(10, leaves, 1, cfg, strong=True, control=True).evidence


@pytest.mark.parametrize("visible", [True, False])
@pytest.mark.parametrize("delay", [150, 300, 600])
def test_identical_waits(visible: bool, delay: int) -> None:
    cfg = study.protocol()
    a, local = delay_stress.fixture("local-stall", delay, 12, visible)
    b, remote = delay_stress.fixture("remote-queue", delay, 12, visible)
    assert a.evidence == b.evidence and local != remote
    nodes = a.spec.allowed_service_ids
    p = study.predict(nodes, a.evidence, a.graph, cfg)
    assert p["decision"] is None and p["conflict"] and not p["tie"]
    assert {str(local), str(remote)} == set(p["ranking"][:2])
    flat = study.predict(nodes, a.evidence[:3], a.graph, cfg)
    assert flat["tie"] and flat["decision"] is None and not flat["conflict"]
    for mode in ("local-work", "local-cpu", "local-latency"):
        c, truth = delay_stress.fixture(mode, delay, 12, visible)
        assert study.predict(nodes, c.evidence, c.graph, cfg)["decision"] == str(truth)


def test_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    foreign = tmp_path / "file"
    foreign.touch()
    cfg = study.protocol()
    with pytest.raises(ValueError, match="separate"):
        study.run_recovery(tmp_path)
    with pytest.raises(ValueError, match="controls"):
        study.summarize([], cfg)
    monkeypatch.setattr(study, "REFERENCE", foreign)
    with pytest.raises(ValueError, match="reference"):
        study.protocol()
