import json
from dataclasses import replace
from pathlib import Path
from random import Random
from uuid import UUID

import pytest

from faultlens import tt_sparse
from faultlens.benchmark import Row
from faultlens.graph_data import Case

NODES = tuple(UUID(int=i + 1) for i in range(5))


def fixture() -> tuple[list[Row], list[Case]]:
    cases = [Case(str(i), 0, UUID(int=100 + i // 3), i // 9, NODES[i // 9]) for i in range(45)]
    traces = []
    for i, c in enumerate(cases):
        incident = str(c.incident)
        traces.append(
            dict(
                spec=dict(incident_id=incident, split_id="train"),
                schedule=dict(policy="fixed", budget=len(NODES)),
                evidence=[
                    dict(
                        query=dict(incident_id=incident, service_id=str(n), feature="re1_cpu"),
                        availability="observed",
                        evidence_id=j,
                        summary=dict(before=float(i + j), after=1.0),
                    )
                    for j, n in enumerate(NODES)
                ],
                ledger=[dict(evidence_id=j, outcome="accepted") for j in range(len(NODES))],
            )
        )
    return traces, cases


def encode(traces: list[Row]) -> bytes:
    return b"\n".join(json.dumps(t).encode() for t in traces)


def test_profiles_exclude_outer_incidents_post_alert_and_record_order() -> None:
    traces, cases = fixture()
    base, audit = tt_sparse.load_profiles(encode(traces), cases, NODES)
    assert base[0][NODES[0]] == 26.5
    assert base[4][NODES[0]] == 17.5
    assert all(len(r["fit_incidents"]) == 36 for r in audit)
    rng = Random(71)
    for t in traces:
        for r in t["evidence"]:
            r["summary"]["after"] = rng.random() * 1e6
        t["evidence"].reverse()
        t["ledger"].reverse()
    assert tt_sparse.load_profiles(encode(traces), cases, NODES) == (base, audit)
    for fold in range(5):
        rows, _ = fixture()
        for case, trace in zip(cases, rows, strict=True):
            if case.fold == fold:
                for r in trace["evidence"]:
                    # Move the block across the median. A larger maximum alone
                    # need not change a training fold's median.
                    r["summary"]["before"] = 1e7 if fold < 2 else 0.0
        changed, _ = tt_sparse.load_profiles(encode(rows), cases, NODES)
        assert changed[fold] == base[fold]
        assert any(changed[k] != base[k] for k in range(5) if k != fold)


@pytest.mark.parametrize(
    "bad",
    [
        "missing",
        "unavailable",
        "negative",
        "nan",
        "duplicate",
        "ledger",
        "test",
        "overlap",
        "scope",
    ],
)
def test_invalid_profile_input_rejected(bad: str) -> None:
    traces, cases = fixture()
    trace = traces[0]
    r = trace["evidence"][0]
    if bad == "missing":
        trace["evidence"].pop()
        trace["ledger"].pop()
    elif bad == "unavailable":
        r["availability"] = "unavailable"
    elif bad in ("negative", "nan"):
        r["summary"]["before"] = -1 if bad == "negative" else float("nan")
    elif bad == "duplicate":
        r["query"]["service_id"] = str(NODES[1])
    elif bad == "ledger":
        trace["ledger"][0]["outcome"] = "failed"
    elif bad == "test":
        trace["spec"]["split_id"] = "test"
    elif bad == "overlap":
        cases[0] = replace(cases[0], root=NODES[1])
    else:
        r["query"]["incident_id"] = str(cases[1].incident)
    with pytest.raises(ValueError):
        tt_sparse.load_profiles(encode(traces), cases, NODES)


def test_protect_reference_directories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ref = tmp_path / "prior"
    ref.mkdir()
    monkeypatch.setattr(tt_sparse, "REFERENCE", ref)
    for path in (tmp_path, ref, ref / "sub"):
        with pytest.raises(ValueError, match="separate"):
            tt_sparse.run_sparse(path)
    (ref / "manifest.json").write_text('{"complete":false}')
    with pytest.raises(ValueError, match="incomplete"):
        tt_sparse.run_sparse(tmp_path / "output")
