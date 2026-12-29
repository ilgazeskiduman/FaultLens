from dataclasses import replace
from pathlib import Path
from random import Random
from uuid import UUID

import pytest

from faultlens import tt_held_root
from faultlens.benchmark import Row
from faultlens.graph_data import Case, System, root_folds

NODES = tuple(UUID(int=i + 1) for i in range(41))
SYSTEM = System("RE2-TT", tuple(map(str, NODES)), NODES)


def inventory() -> list[Case]:
    return [
        Case(
            f"fixture-{i}",
            0,
            UUID(int=100 + i // 3),
            (i // 9 + 2 * (i // 3 % 3)) % 5,
            NODES[(i // 9) * 7],
        )
        for i in range(45)
    ]


def test_order_independent_root_folds_preserve_replay_order() -> None:
    cases = inventory()
    for seed in range(12):
        Random(seed).shuffle(cases)
        mapped = root_folds(cases, SYSTEM)
        assert [c.incident for c in mapped] == [c.incident for c in cases]
        assert [c.group for c in mapped] == [c.group for c in cases]
        for outer in range(5):
            held = [c for c in mapped if c.fold == outer]
            train = [c for c in mapped if c.fold != outer]
            assert len(held) == 9 and len(train) == 36
            assert {c.root for c in held} == {NODES[outer * 7]}
            assert all(c.root != NODES[outer * 7] for c in train)
            assert len({c.group for c in train}) == 12
            for inner in range(5):
                if inner == outer:
                    continue
                fit = [c for c in train if c.fold != inner]
                assert len(fit) == 27 and len({c.root for c in fit}) == 3
                assert not {c.root for c in fit} & {NODES[outer * 7], NODES[inner * 7]}


@pytest.mark.parametrize("bad", ["duplicate", "missing", "crossed", "unknown", "unbalanced"])
def test_bad_manifest_rejected(bad: str) -> None:
    cases = inventory()
    if bad == "duplicate":
        cases[0] = cases[1]
    elif bad == "missing":
        cases.pop()
    elif bad == "crossed":
        cases[0] = replace(cases[0], root=cases[9].root)
        cases[9] = replace(cases[9], root=NODES[0])
    elif bad == "unknown":
        cases = [replace(c, root=UUID(int=333)) if c.root == NODES[0] else c for c in cases]
    else:
        for i in range(3):
            cases[i] = replace(cases[i], root=cases[9].root)
    with pytest.raises(ValueError, match="partition"):
        root_folds(cases, SYSTEM)


def paired_example() -> tuple[Row, Row]:
    c = inventory()[3]
    old: Row = dict(
        incident_id=str(c.incident),
        group=str(c.group),
        fold=c.fold,
        policy="random",
        seed=7,
        budget=8,
        method="median-mad",
        audit_hash="a",
        root_queried=True,
        top1=1,
        top_k=1,
        reciprocal_rank=1.0,
        uniform_top1=1.0,
    )
    return old, {**old, "fold": 0}


@pytest.mark.parametrize(
    "field", ["fold", "group", "method", "seed", "audit_hash", "top1", "root_queried"]
)
def test_pairing_protects_control_evidence_and_scores(field: str) -> None:
    old, new = paired_example()
    assert tt_held_root.pair_rows([new], [old], inventory(), SYSTEM) == [(old, new)]
    new[field] = 99
    with pytest.raises(ValueError):
        tt_held_root.pair_rows([new], [old], inventory(), SYSTEM)


def test_learned_acquisition_can_change_but_must_be_paired_once() -> None:
    old, new = paired_example()
    old["policy"] = new["policy"] = "utility"
    new.update(audit_hash="b", root_queried=False, top1=0)
    assert tt_held_root.pair_rows([new], [old], inventory(), SYSTEM) == [(old, new)]
    with pytest.raises(ValueError, match="unpaired"):
        tt_held_root.pair_rows([new, new], [old, old], inventory(), SYSTEM)


def test_repeat_averaging_and_paired_service_area() -> None:
    cfg: Row = {
        **tt_held_root.protocol(),
        "cases": 5,
        "methods": ["graphsage"],
        "policies": ["utility"],
        "bootstrap_draws": 100,
    }
    pairs = []
    for fold in range(5):
        for b in cfg["budgets"]:
            for seed in [None] if b == 41 else cfg["random_seeds"]:
                old: Row = dict(
                    policy="fixed" if b == 41 else "utility",
                    fold=fold,
                    budget=b,
                    seed=seed,
                    method="graphsage",
                    root_queried=True,
                    top1=int(b == 8),
                )
                pairs.append((old, {**old, "top1": int(b == 8 and seed == 7 and fold == 0)}))
    names = list("abcde")
    changes, services = tt_held_root.compare(pairs, cfg, names)
    effects = {r["endpoint"]: r for r in changes}
    assert len(services) == 5 and services[0]["top1_at_8"] == pytest.approx(1 / 3)
    assert effects["top1_at_8"]["delta"] == pytest.approx(-14 / 15)
    assert effects["normalized_area"]["delta"] == pytest.approx(-14 / 15 * 2.5 / 36)
    assert effects["coverage_at_8"]["delta"] == effects["full_top1"]["delta"] == 0
    with pytest.raises(ValueError, match="incomplete"):
        tt_held_root.compare(pairs[:-1], cfg, names)


def test_reference_is_protected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ref = tmp_path / "ref"
    ref.mkdir()
    monkeypatch.setattr(tt_held_root, "REFERENCE", ref)
    for out in [ref, ref / "nested", tmp_path]:
        with pytest.raises(ValueError, match="separate"):
            tt_held_root.run_held_root(out)
    (ref / "per_case.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="reference mismatch"):
        tt_held_root.run_held_root(tmp_path / "result")
