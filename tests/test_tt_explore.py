from pathlib import Path
from uuid import UUID

import pytest

from faultlens import tt_explore
from faultlens.benchmark import Row
from faultlens.tt_explore import Explorer, check_greedy, paired, protocol

NODES = tuple(UUID(int=i + 1) for i in range(4))


@pytest.mark.parametrize(
    "arm,period,order",
    [
        ("bad", 1, NODES),
        ("explore", 0, NODES),
        ("explore", 1, NODES[1:]),
        ("explore", 1, (NODES[1],) * 4),
    ],
)
def test_invalid_exploration_fails_closed(arm: str, period: int, order: tuple[UUID, ...]) -> None:
    rule = Explorer(lambda *args: NODES[0], arm, period, order)
    with pytest.raises(ValueError, match="exploration"):
        rule(NODES, (), ())


def test_degree_ties_keep_greedy_order_and_draws_are_separate() -> None:
    def greedy(*args: object) -> UUID:
        return NODES[1]

    reverse = NODES[::-1]
    assert Explorer(greedy, "utility", 1, reverse)(NODES, (), ()) == NODES[1]
    assert Explorer(greedy, "explore", 1, reverse)(NODES, (), ()) == NODES[-1]
    assert Explorer(greedy, "hybrid", 1, reverse)(NODES, (), ()) == NODES[0]


def sample() -> tuple[list[Row], Row]:
    cfg = {**protocol(), "methods": ["graphsage"], "budgets": [8, 41], "bootstrap_draws": 200}
    rows = []
    for fold in range(2):
        for seed in (7, 17, 27):
            for arm in cfg["arms"]:
                hit = seed == 7 if arm == "utility" else seed != 7
                rows.append(
                    dict(
                        fold=fold,
                        group=str(fold),
                        incident_id=str(fold),
                        seed=seed,
                        method="graphsage",
                        policy=arm,
                        budget=8,
                        top1=int(hit),
                        root_queried=arm == "hybrid",
                    )
                )
    return rows, cfg


def test_gains_and_losses_preserve_pairs_and_negative_effects() -> None:
    rows, cfg = sample()
    effects, services = paired(rows, cfg, ["a", "b"])
    assert len(effects) == 4 and len(services) == 8
    assert effects[0]["gains"] == 4 and effects[0]["losses"] == 2
    assert effects[0]["delta_vs_utility"] == pytest.approx(1 / 3)
    assert effects[1]["delta_vs_utility"] == 0 and effects[3]["delta_vs_utility"] == 1
    for r in rows:
        r["top1"] = 1 - r["top1"]
    negative, _ = paired(rows[::-1], cfg, ["a", "b"])
    assert negative[0]["low"] == negative[0]["high"] == pytest.approx(-1 / 3)


@pytest.mark.parametrize("kind", ["seed", "group", "missing", "duplicate"])
def test_damaged_pairs_rejected(kind: str) -> None:
    rows, cfg = sample()
    if kind == "missing":
        rows.pop()
    elif kind == "duplicate":
        rows.append(rows[1])
    else:
        rows[-1][kind] = "broken"
    with pytest.raises(ValueError):
        paired(rows, cfg, ["a", "b"])


@pytest.mark.parametrize("field", ["top1", "root_queried", "audit_hash", "seed", "group", "fold"])
def test_exact_greedy_reproduction_required(field: str) -> None:
    rows, _ = sample()
    old = [dict(r) for r in rows]
    check_greedy(rows, old)
    rows[0][field] = 999
    with pytest.raises(ValueError, match="greedy"):
        check_greedy(rows, old)
    with pytest.raises(ValueError, match="missing"):
        check_greedy([], old)


def test_reference_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "held"
    source.mkdir()
    monkeypatch.setattr(tt_explore, "REFERENCE", source)
    for folder in (tmp_path, source, source / "sub"):
        with pytest.raises(ValueError, match="separate"):
            tt_explore.run_explore(folder)
    (source / "manifest.json").write_bytes(b'{"complete":false}')
    with pytest.raises(ValueError, match="incomplete"):
        tt_explore.run_explore(tmp_path / "out")
    with pytest.raises(ValueError, match="changed Sprint 13 artifact"):
        tt_explore.verified("manifest.json", "bad")
