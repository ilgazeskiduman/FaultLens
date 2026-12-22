from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

import numpy as np
import pytest

from faultlens import folds, graph_data, transfer, tt_baselines
from faultlens.comparison import Schedule
from faultlens.contracts import Cost
from faultlens.evaluation import top_tie
from faultlens.tabular import rank_margins
from faultlens.tt_baselines import chart, protocol, run_baselines

NODES = tuple(UUID(int=i) for i in range(1, 42))


def episode(idx: int) -> folds.Episode:
    x = np.zeros((41, 42))
    x[:, 0:2] = 1
    x[:, 2] = np.arange(41)
    return folds.Episode(
        UUID(int=100 + idx),
        UUID(int=200 + idx),
        idx,
        Schedule(policy="fixed", budget=41),
        "a" * 64,
        (),
        x,
        Cost(),
        False,
    )


@pytest.mark.parametrize("position", [0, 10, 40])
def test_labels_track_all_41_candidates(position: int) -> None:
    train = [episode(i) for i in range(3)]
    labels = {e.incident: NODES[position] for e in train}
    x, y, w = folds.fit_batch(train, labels, NODES)
    assert x.shape == (123, 42)
    np.testing.assert_array_equal(y.reshape(3, 41).argmax(axis=1), [position] * 3)
    assert y.sum() == 3 and w.sum() == 123
    _, reverse, _ = folds.fit_batch(train, labels, NODES[::-1])
    np.testing.assert_array_equal(reverse.reshape(3, 41), y.reshape(3, 41)[:, ::-1])


def test_guard_training_labels_and_candidate_rows() -> None:
    a, b = episode(0), episode(1)
    with pytest.raises(ValueError, match="label scope"):
        folds.fit_batch([a], {a.incident: NODES[0], b.incident: NODES[1]}, NODES)
    with pytest.raises(ValueError, match="inventory"):
        folds.fit_batch([a], {a.incident: NODES[0]}, NODES[:-1])
    with pytest.raises(ValueError, match="inventory"):
        folds.fit_batch([a], {a.incident: NODES[0]}, (NODES[0],) * 41)
    with pytest.raises(ValueError, match="one root"):
        folds.fit_batch([a], {a.incident: UUID(int=444)}, NODES)


def test_ties_keep_inventory_order_and_fractional_diagnostic() -> None:
    margins = np.zeros(41)
    margins[[2, 5, 40]] = 1
    scores = rank_margins(NODES, margins)
    assert scores[0].service_id == NODES[2]
    assert top_tie(scores, NODES[40]) == {"first_place_size": 3, "uniform_top1": 1 / 3}
    assert top_tie(scores, NODES[4])["uniform_top1"] == 0
    assert top_tie((), NODES[0]) == {"first_place_size": 0, "uniform_top1": 0.0}
    margins[40] += 1e-10
    assert top_tie(rank_margins(NODES, margins), NODES[40])["uniform_top1"] == 1.0


def test_chart_uses_signed_data_and_comparison_order() -> None:
    rows = [
        {"right": right, "delta": delta, "low": delta - 0.02, "high": delta + 0.02}
        for (_, right), delta in zip(protocol()["contrasts"], [0.1, -0.1, 0.02, 0.0], strict=True)
    ]
    svg = ElementTree.fromstring(chart(rows))
    dots = svg.findall(".//{*}circle")
    assert len(dots) == 4 and float(dots[0].attrib["cx"]) > float(dots[3].attrib["cx"]) > float(
        dots[1].attrib["cx"]
    )
    text = " ".join(svg.itertext())
    assert all(label in text for label in tt_baselines.LABELS.values())
    assert "+10.0" in text and "-10.0" in text


def test_no_source_download_and_trace_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requested = []

    def verify(name: str, cfg: dict[str, object], fetch: bool) -> Path:
        requested.append(name)
        return tmp_path / name

    monkeypatch.setattr(graph_data, "verified", verify)
    monkeypatch.setattr(transfer, "acquire_target", lambda *_: ([], [], [], 0, 0))
    (tmp_path / "traces.jsonl").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="evidence differs"):
        run_baselines(tmp_path)
    assert requested == ["cases.parquet"]
    assert b'"complete": false' in (tmp_path / "manifest.json").read_bytes()
