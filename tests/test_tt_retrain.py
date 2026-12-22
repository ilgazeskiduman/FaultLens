import hashlib
from pathlib import Path
from xml.etree import ElementTree

import pytest

from faultlens import tt_retrain
from faultlens.benchmark import Row
from faultlens.tt_retrain import chart, paired, protocol, run_retrain, summarize, verified


def fixture() -> tuple[list[Row], list[Row], Row]:
    cfg = {**protocol(), "cases": 2, "groups": 2, "bootstrap_draws": 100}
    before = []
    after = []
    for b in cfg["budgets"]:
        for p in cfg["policies"] if b < 41 else ["fixed"]:
            for seed in cfg["random_seeds"] if b < 41 else [None]:
                for i in range(2):
                    for m in cfg["methods"]:
                        hit = int(b == 41 or seed == 7)
                        row = dict(
                            policy=p,
                            budget=b,
                            seed=seed,
                            incident_id=str(i),
                            group=str(i),
                            fold=i,
                            method=m,
                            audit_hash=f"{p}-{b}-{seed}-{i}",
                            top1=hit,
                            top_k=hit,
                            reciprocal_rank=hit,
                            uniform_top1=hit,
                            first_place_size=1,
                            root_queried=True,
                            failed=False,
                            unavailable=0,
                            abstained=False,
                            credits=b,
                            queries=b,
                            raw_bytes=b * 20,
                            returned_bytes=b * 4,
                        )
                        before.append(row)
                        if p in cfg["refit_policies"]:
                            new = dict(row)
                            if m in cfg["learned"]:
                                new["top1"] = int(p == "centrality")
                            after.append(new)
    return after, before, cfg


def test_paired_training_changes_and_shared_endpoint() -> None:
    rows, old, cfg = fixture()
    metrics, areas = summarize(rows[::-1], old, cfg)
    assert len(metrics) == 50 and len(areas) == 10
    for m in metrics:
        assert m["previous_top1"] == pytest.approx(1 if m["budget"] == 41 else 1 / 3)
        unchanged = m["budget"] == 41 or m["method"] not in cfg["learned"]
        shift = 0 if unchanged else (2 / 3 if m["policy"] == "centrality" else -1 / 3)
        assert m["delta_vs_previous"] == pytest.approx(shift)
    for a in areas:
        delta = (
            0.0
            if a["method"] not in cfg["learned"]
            else (2 / 3 if a["policy"] == "centrality" else -1 / 3) * (36 - 11 / 2) / 36
        )
        assert a["normalized_area"] - a["previous_area"] == pytest.approx(delta)
        assert a["low"] == a["high"] == pytest.approx(delta)
    svg = ElementTree.fromstring(chart(areas))
    dots = svg.findall(".//{*}circle")
    assert len(dots) == 6
    assert float(dots[0].attrib["cx"]) > 415 > float(dots[1].attrib["cx"])
    assert "Normalized top-1 area change" in " ".join(svg.itertext())


@pytest.mark.parametrize(
    "key", ["seed", "policy", "fold", "group", "audit_hash", "raw_bytes", "queries", "root_queried"]
)
def test_pairing_rejects_drift(key: str) -> None:
    rows, old, cfg = fixture()
    rows[0][key] = 999
    with pytest.raises(ValueError, match="unpaired"):
        paired(rows, old, cfg)


def test_missing_held_prediction_rejected() -> None:
    rows, old, cfg = fixture()
    with pytest.raises(ValueError, match="missing"):
        paired(rows[:-1], old, cfg)


def test_statistical_control_must_not_move() -> None:
    rows, old, cfg = fixture()
    next(r for r in rows if r["method"] == "baro-score")["reciprocal_rank"] = 0.25
    with pytest.raises(ValueError, match="control"):
        paired(rows, old, cfg)


def test_pins_override_local_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tt_retrain, "REFERENCE", tmp_path)
    path = tmp_path / "guided.jsonl"
    path.write_bytes(b"first")
    cfg = {"reference_files": {path.name: hashlib.sha256(b"first").hexdigest()}}
    assert verified(path.name, cfg) == b"first"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="reference mismatch"):
        verified(path.name, cfg)


def test_reference_is_protected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tt_retrain, "REFERENCE", tmp_path)
    for out in (tmp_path, tmp_path / "models"):
        with pytest.raises(ValueError, match="separate output"):
            run_retrain(out)
    assert not list(tmp_path.iterdir())


def test_incomplete_reference_blocks_training(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref = tmp_path / "ref"
    ref.mkdir()
    (ref / "manifest.json").write_bytes(b'{"complete":false}')
    monkeypatch.setattr(tt_retrain, "REFERENCE", ref)
    out = tmp_path / "new"
    with pytest.raises(ValueError, match="incomplete"):
        run_retrain(out)
    assert b'"complete": false' in (out / "manifest.json").read_bytes()
