from pathlib import Path
from random import Random
from uuid import UUID

import pytest

from faultlens import adaptive, tt_adaptive
from faultlens.benchmark import Row

NODES = tuple(UUID(int=i) for i in range(1, 8))


def test_roles_use_distinct_neighbors_and_ignore_one_transient_graph() -> None:
    hub, relay, sparse, leaf, other, a, b = NODES
    regular = {
        (hub, relay),
        (hub, leaf),
        (hub, a),
        (hub, b),
        (a, relay),
        (relay, b),
        (other, relay),
    }
    roles = adaptive.profile(
        dict(zip(NODES, (3.0, 2.0, 9.0, 7.0, 6.0, 5.0, 4.0), strict=True)),
        [regular, regular, {(sparse, b)}],
    )
    assert roles[hub].degree == roles[relay].degree == 4 and roles[relay].surplus == 2
    assert roles[hub].load > roles[relay].load
    assert roles[hub].regular == {relay, leaf, a, b}
    assert roles[sparse].degree == 0
    assert adaptive.role_order(roles, tuple(reversed(NODES)))[:5] == (hub, relay, sparse, leaf, b)


@pytest.mark.parametrize("seed", range(6))
def test_role_selection_is_invariant_to_identifier_changes(seed: int) -> None:
    rng = Random(seed)
    mapping = {n: UUID(int=rng.getrandbits(128)) for n in NODES}
    graphs = [{tuple(rng.sample(NODES, 2)) for _ in range(9)} for _ in range(7)]
    loads = {n: float(i % 2) for i, n in enumerate(NODES)}
    roles = adaptive.profile(loads, [{(a, b) for a, b in g} for g in graphs])
    renamed = adaptive.profile(
        {mapping[n]: v for n, v in loads.items()},
        [{(mapping[a], mapping[b]) for a, b in g} for g in graphs],
    )
    order = adaptive.role_order(roles, NODES)
    assert set(order) == set(NODES) and len(order) == len(NODES)
    assert adaptive.role_order(renamed, tuple(mapping.values())) == tuple(mapping[n] for n in order)


def test_fallback_and_invalid_histories() -> None:
    loads = dict.fromkeys(NODES, 1.0)
    roles = adaptive.profile(loads, [set()])
    assert adaptive.role_order(roles, NODES) == NODES
    with pytest.raises(ValueError, match="inventory"):
        adaptive.role_order(roles, NODES[:-1] + NODES[:1])
    for g in [{(NODES[0], NODES[0])}, {(NODES[1], UUID(int=100))}]:
        with pytest.raises(ValueError, match="historical"):
            adaptive.profile(loads, [g])


def test_pairing_requires_equal_cost_and_identity() -> None:
    row: Row = dict(
        incident_id="case",
        budget=8,
        seed=7,
        fold=0,
        group="g",
        service="s",
        fault="f",
        method="multimodal",
        credits=8,
        queries=8,
        top1=1,
        root_queried=True,
    )
    assert tt_adaptive.counts(tt_adaptive.paired([row], [{**row, "top1": 0}]))["gains"] == 1
    for change in (
        {"credits": 7},
        {"queries": 9},
        {"seed": 27},
        {"group": "new"},
        {"fold": 2},
        {"method": "other"},
    ):
        with pytest.raises(ValueError):
            tt_adaptive.paired([row], [{**row, **change}])
    with pytest.raises(ValueError):
        tt_adaptive.paired([row, row], [row, row])


def test_reference_is_protected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ref = tmp_path / "prior"
    monkeypatch.setattr(tt_adaptive, "REFERENCE", ref)
    for p in (ref, ref / "other", tmp_path):
        with pytest.raises(ValueError, match="separate"):
            tt_adaptive.run_adaptive(p)
