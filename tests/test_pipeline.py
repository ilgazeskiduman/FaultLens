import json
import subprocess
import sys
from pathlib import Path
from random import Random
from uuid import UUID
from xml.etree import ElementTree

import duckdb
import pytest

from faultlens import controller
from faultlens.baseline import Policy, Signal, choose, rank
from faultlens.contracts import Diagnosis, Feature, Score
from faultlens.controller import Trace, investigate, verify_observations
from faultlens.evaluation import GroundTruth, score
from faultlens.plot import chart
from faultlens.report import demo, sha
from faultlens.synthetic import CASE, SERVICES, fixture


def truth() -> GroundTruth:
    return GroundTruth.model_validate_json(Path("fixtures/evaluator/synthetic.json").read_bytes())


@pytest.mark.parametrize("policy", ["fixed", "random"])
def test_repeat_and_score(policy: Policy) -> None:
    d, t = investigate(fixture(), policy, 7)
    assert (d, t) == investigate(fixture(), policy, 7)
    assert d.status == "candidate_set" and d.prediction_set[0] == truth().service_id
    assert len(t.states) == 7 and len(t.ledger) == len(t.evidence) == 6
    assert len(d.ranking) == 4 and sum(s.probability for s in d.ranking) == pytest.approx(1)
    assert score(d, truth())["top1"] == 1 and score(d, truth())["strict_success"] == 0
    other = truth().model_copy(update={"service_id": SERVICES[1]})
    assert score(d, other)["top1"] == 0 and score(d, other)["top_k"] == 1
    with pytest.raises(ValueError):
        score(d, truth().model_copy(update={"incident_id": UUID(int=0)}))
    assert all(
        t.states[i].evidence_ids == tuple(e.evidence_id for e in t.evidence[:i]) for i in range(7)
    )


def test_same_start_seeded_followup() -> None:
    _, f = investigate(fixture(), "fixed", 7)
    _, r = investigate(fixture(), "random", 7)
    assert f.evidence[:4] == r.evidence[:4] and f.evidence[4:] != r.evidence[4:]
    _, r2 = investigate(fixture(), "random", 2)
    assert r.evidence[4:] != r2.evidence[4:]


@pytest.mark.parametrize(
    ("credits", "queries", "empty", "spent"),
    [(0, 8, False, 0), (9, 0, False, 0), (12, 8, True, 12)],
)
def test_abstention(credits: int, queries: int, empty: bool, spent: int) -> None:
    d, t = investigate(fixture(credits, queries, empty), "fixed", 0)
    assert not d.ranking and not d.observations and d.status == "abstain"
    assert d.cost.credits == spent and not t.states[-1].observed
    assert score(d, truth())["top_k"] == 0


def test_missing_channel() -> None:
    d, t = investigate(fixture(12), "fixed", 7)
    assert d.cost.credits == 12 and t.states[-1].unavailable == ((SERVICES[3], "cpu"),)
    assert len(d.observations) == 7 and t.evidence[-1].summary.before is None


def test_plot_uses_only_acquired_medians() -> None:
    _, partial = investigate(fixture(), "fixed", 7)
    root = ElementTree.fromstring(chart(partial))
    labels = list(root.itertext())
    assert labels.count("Unqueried") == 2 and "45" in labels and "0.85" not in labels
    _, full = investigate(fixture(12), "fixed", 7)
    labels = list(ElementTree.fromstring(chart(full)).itertext())
    assert "0.85" in labels and labels.count("Unavailable") == 1


def test_exposure_boundary(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    counts = []

    def spy_rank(services: tuple[UUID, ...], evidence: tuple[Signal, ...]) -> tuple[Score, ...]:
        assert services == SERVICES
        assert all(
            type(e) is Signal and e._fields == ("service_id", "unit", "before", "after", "mad")
            for e in evidence
        )
        counts.append(len(evidence))
        return rank(services, evidence)

    def spy_choose(features: tuple[Feature, ...], policy: Policy, rng: Random) -> int:
        assert set(features) <= {"latency", "cpu"}
        return choose(features, policy, rng)

    def deny(*args: object, **kwargs: object) -> None:
        raise AssertionError("unexpected file read")

    monkeypatch.setattr(controller, "rank", spy_rank)
    monkeypatch.setattr(controller, "choose", spy_choose)
    monkeypatch.setattr("builtins.open", deny)
    monkeypatch.setattr(Path, "open", deny)
    _, t = investigate(fixture(2), "random", 12)
    assert counts == [0, 1, 2]
    assert all(
        word not in t.model_dump_json()
        for word in (
            "injection_time",
            "fault_type",
            "data.csv",
            "synthetic-saturation",
            "indicator",
        )
    )


def test_reject_unverified_claim() -> None:
    d, t = investigate(fixture(), "fixed", 1)
    o = d.observations[0]
    for change in ({"value": 1000.0}, {"evidence_id": "0" * 64}, {"service_id": SERVICES[2]}):
        with pytest.raises(ValueError):
            verify_observations(
                d.model_copy(update={"observations": (o.model_copy(update=change),)}), t
            )


def test_cli_and_artifacts(tmp_path: Path) -> None:
    run = subprocess.run(
        [sys.executable, "-m", "faultlens.cli", "demo", "--out", str(tmp_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(run.stdout) == json.loads((tmp_path / "eval.json").read_bytes())
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert all(sha(tmp_path / name) == checksum for name, checksum in manifest["files"].items())
    with duckdb.connect() as db:
        assert db.read_parquet(str(tmp_path / "per_case.parquet")).project(
            "top1,credits,queries"
        ).fetchall() == [(1, 8, 6)]
        assert db.read_parquet(str(tmp_path / "metrics.parquet")).project("cases").fetchall() == [
            (1,)
        ]
    d = Diagnosis.model_validate_json((tmp_path / "diagnosis.json").read_bytes())
    t = Trace.model_validate_json((tmp_path / "trace.json").read_bytes())
    assert d.incident_id == CASE
    verify_observations(d, t)
    assert (d, t) == investigate(fixture(), "fixed", 7)
    demo(tmp_path, "fixed", 7, 8, 8, False)
    assert json.loads((tmp_path / "manifest.json").read_bytes())["files"] == manifest["files"]
