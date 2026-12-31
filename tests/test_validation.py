import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from random import Random
from uuid import UUID

import duckdb
import pytest

from faultlens import graph_data, network_eval, transfer, validation
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES, TRACE_FEATURES
from faultlens.replay import RE2_CPU, ReplayProvider


def test_protocol_and_partitions() -> None:
    cfg = validation.protocol()
    target = transfer.settings()
    assert cfg["budgets"] == [8, 9, 10] and cfg["primary_cap"] == 9
    for system, settings in [
        (graph_data.BOUTIQUE, graph_data.settings()),
        (transfer.ticket(target), target),
    ]:
        held = validation.partition(settings, cfg, system)
        assert len(held["files"]) == 31
        assert held["files"].keys() & settings["files"].keys() == {"cases.parquet"}
        with pytest.raises(ValueError, match="overlap"):
            validation.partition(held, cfg, system)


def test_protocol_drift_and_foreign_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "manifest.json").write_text('{"config":"other"}')
    with pytest.raises(ValueError, match="separate"):
        validation.run_validation(tmp_path)
    monkeypatch.setattr(validation, "REFERENCE", tmp_path / "manifest.json")
    with pytest.raises(ValueError, match="reference"):
        validation.protocol()


@pytest.mark.parametrize("seed", range(5))
def test_channel_masks(seed: int) -> None:
    nodes = graph_data.BOUTIQUE.nodes
    masks = validation.masks(nodes, nodes[0], Random(seed), 0.2)
    assert masks == validation.masks(nodes, nodes[0], Random(seed), 0.2)
    assert not masks["as-recorded"]
    assert masks["no-traces"] == {(n, f) for n in nodes for f in TRACE_FEATURES}
    assert masks["hub-cpu-missing"] == {(nodes[0], "re1_cpu")}
    channels = {(n, f) for n in nodes for f in RE2_FEATURES}
    assert not validation.masks(nodes, nodes[0], Random(seed), 0)["channel-loss"]
    assert (
        masks["channel-loss"]
        < channels
        == validation.masks(nodes, nodes[0], Random(seed), 1)["channel-loss"]
    )


@pytest.mark.parametrize("cap", [8, 9, 10])
def test_mask_before_purchase_and_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cap: int
) -> None:
    nodes = graph_data.BOUTIQUE.nodes[:7]
    system = graph_data.System("RE2-OB", tuple("abcdefg"), nodes)
    case = graph_data.Case("fixture", 100, UUID(int=1), 0, nodes[1], "validation")
    monkeypatch.setattr(graph_data, "ROOT", tmp_path)
    folder = tmp_path / case.name
    folder.mkdir()
    cols = ",".join(f"1 AS {name}_cpu" for name in "bcdefg")
    with duckdb.connect() as db:
        db.sql(
            f'SELECT i AS "time", if(i>=100,100,1) AS a_cpu,{cols} FROM range(96,104) r(i)'
        ).to_parquet(str(folder / "metrics.parquet"))
        with pytest.raises(ValueError, match="masks"):
            graph_data.broker_factory(db, replace(case, split="train"), system, hide_graph=True)
        for masked in [True, False]:
            factory = graph_data.broker_factory(
                db,
                case,
                system,
                network=True,
                extra=(),
                hide_graph=True,
                missing=frozenset({(nodes[0], "re1_cpu")}) if masked else frozenset(),
            )
            b = factory(cap)
            for split in ("calibration", "test"):
                with pytest.raises(ValueError, match="scope"):
                    ReplayProvider(
                        b.spec.model_copy(update={"split_id": split}), (), catalogue=RE2_FEATURES
                    )
            with pytest.raises(ValueError, match="scope"):
                ReplayProvider(b.spec, (), catalogue=RE2_CPU)
            stream = BytesIO()
            network_eval.acquire(
                b,
                case.group,
                case.fold,
                Schedule(policy="stop", budget=cap, seed=7),
                nodes,
                stream,
                validation.protocol(),
                nodes[5:],
            )
            trace = json.loads(stream.getvalue())
            assert trace["spec"]["split_id"] == "validation" and not trace["graph"]
            assert b.total.queries == b.total.credits == (cap if masked else 7)
            first = b.evidence[0]
            if masked:
                assert (
                    first.availability == "unavailable"
                    and first.summary.before is None
                    and first.summary.after is None
                )
                assert trace["termination"] == "cap" and all(
                    c["reason"] == "incomplete" for c in trace["checks"]
                )
            else:
                assert first.availability == "observed" and trace["termination"] == "margin"
