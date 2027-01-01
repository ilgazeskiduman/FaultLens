import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from random import Random
from uuid import UUID

import numpy as np
import pytest

from faultlens import delay_stress, graph_data, network_eval, stability, validation
from faultlens import resilience as study
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, TRACE_FEATURES
from faultlens.folds import Episode


@pytest.mark.parametrize("prob", [0.0, 0.2, 1.0])
def test_channel_draws(prob: float) -> None:
    nodes = graph_data.BOUTIQUE.nodes

    def mask() -> dict[str, validation.Mask]:
        return validation.stress_masks(nodes, nodes[0], [Random(2207), Random(2801)], prob)

    a = mask()
    assert a == mask()
    assert not a["as-recorded"]
    assert a["no-traces"] == {(n, f) for n in nodes for f in TRACE_FEATURES}
    assert a["hub-cpu-missing"] == {(nodes[0], "re1_cpu")}
    assert a["channels-0"] == validation.masks(nodes, nodes[0], Random(2207), prob)["channel-loss"]
    if prob == 0:
        assert not a["channels-1"]
    elif prob == 1:
        assert a["channels-1"] == {(n, f) for n in nodes for f in RE2_FEATURES}
    else:
        assert a["channels-0"] != a["channels-1"]


@pytest.mark.parametrize("delay", [150, 300, 600])
@pytest.mark.parametrize("baseline", [8, 12, 16])
def test_equal_evidence_different_causes(delay: int, baseline: int) -> None:
    cfg = study.protocol()
    a, remote = delay_stress.fixture("remote-queue", delay, baseline, True)
    b, local = delay_stress.fixture("local-stall", delay, baseline, True)
    assert remote != local and a.evidence == b.evidence and a.graph == b.graph
    assert len(a.ledger) == a.total.queries == b.total.credits == 6
    nodes = a.spec.allowed_service_ids
    rule = network_eval.stopping_rule(cfg)
    tail = network_eval.tail_rule(cfg)
    old, new, limits = stability.compare(
        nodes, a.evidence, a.graph, rule, tail, cfg["retained_margin"]
    )
    assert nodes[old.argmax()] == local and nodes[new.argmax()] == remote and len(limits) == 1
    for mode in ("local-cpu", "local-latency", "local-work"):
        broker, truth = delay_stress.fixture(mode, delay, baseline, True)
        original, stable, adjustment = stability.compare(
            nodes, broker.evidence, broker.graph, rule, tail, cfg["retained_margin"]
        )
        assert not adjustment and nodes[original.argmax()] == nodes[stable.argmax()] == truth


def test_graph_views_cost_and_isolation() -> None:
    cfg = study.protocol()
    b, _ = delay_stress.fixture("remote-queue", 150, 8, True)
    nodes = b.spec.allowed_service_ids
    graph = tuple(
        b.graph[0].model_copy(update={"caller": x, "callee": y})
        for x in nodes
        for y in nodes
        if x != y
    )
    e = Episode(
        b.spec.incident_id,
        UUID(int=7),
        0,
        Schedule(policy="corroborate", budget=8, seed=7),
        "0" * 64,
        b.evidence,
        np.zeros((3, 2)),
        b.total,
        False,
        graph,
    )
    assert study.thin(e, 2207, 0) == graph and study.thin(e, 2207, 1) == ()
    for seed in cfg["mask_seeds"]:
        a = study.thin(e, seed, 0.5)
        reverse = replace(e, graph=graph[::-1], schedule=Schedule(policy="corroborate", budget=10))
        assert study.thin(reverse, seed, 0.5) == a[::-1]
    views = study.views(e, "as-recorded", cfg)
    assert views[0][2] == e and views[1][2].graph == ()
    for j, (_, seed, partial) in enumerate(views[2:]):
        full, joint = study.views(e, f"channels-{j}", cfg)
        assert full[2] is e and joint[:2] == ("joint-loss", seed)
        assert joint[2].graph == partial.graph and joint[2].evidence == partial.evidence
        assert partial.evidence == e.evidence and partial.cost == e.cost
    with pytest.raises(ValueError, match="probability"):
        study.thin(e, 7, -1)


def test_no_evidence_does_not_guess_first_service() -> None:
    cfg = study.protocol()
    b, _ = delay_stress.fixture("local-work", 150, 8, True)
    case = graph_data.Case(
        "fixture", 100, UUID(int=5), 0, b.spec.allowed_service_ids[0], "validation"
    )
    system = graph_data.System("RE2-TT", ("one", "two", "three"), b.spec.allowed_service_ids)
    e = Episode(
        case.incident,
        case.group,
        0,
        Schedule(policy="corroborate", budget=8),
        "0" * 64,
        (),
        np.zeros((3, 2)),
        b.total,
        False,
    )
    stream = BytesIO()
    with pytest.raises(ValueError, match="incomplete"):
        study.score(stream, cfg, system, case, e, "no-graph", 0, "as-recorded", {})
    flat = replace(e, evidence=b.evidence[:3])
    row = study.score(stream, cfg, system, case, flat, "no-graph", 0, "as-recorded", {})
    assert row["stable_tie"] == 1 and row["stable_top1"] == 0 and row["stable_leader"] is None
    assert "root" not in json.loads(stream.getvalue())


@pytest.mark.parametrize("mode", ["unknown", ""])
def test_bad_mode(mode: str) -> None:
    with pytest.raises(ValueError, match="fixture"):
        delay_stress.fixture(mode, 150, 8, False)


def test_study_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "foreign"
    p.touch()
    with pytest.raises(ValueError, match="separate"):
        study.run_resilience(tmp_path)
    with pytest.raises(ValueError, match="replay"):
        study.summarize([], study.protocol())
    monkeypatch.setattr(study, "REFERENCE", p)
    with pytest.raises(ValueError, match="frozen"):
        study.protocol()
