"""Additional outage draws on the same inspected Online Boutique incidents."""

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from faultlens import graph_data, leaf_eval, recovery_eval, transfer, validation
from faultlens.benchmark import Row
from faultlens.report import write_json


def repeat(
    folder: Path,
    split: Literal["validation", "calibration"],
    cfg: Row,
    *,
    comparison: Literal["leaf", "resource"] = "leaf",
) -> list[Row]:
    folder.mkdir()
    training = transfer.settings() if comparison == "resource" else graph_data.settings()
    system = transfer.ticket(training) if comparison == "resource" else graph_data.BOUTIQUE
    selection = cfg if split == "validation" else {**cfg, "files": cfg["calibration_files"]}
    for source in cfg["scenarios"]:
        for prefix in ("", comparison + "-"):
            (folder / (prefix + source)).mkdir()
    cases, batches, _ = validation.replay(
        folder,
        selection,
        system,
        training,
        False,
        study="resilience",
        split=split,
        comparison=comparison,
    )
    labels = {c.incident: c for c in cases}
    rows: list[Row] = []
    with (folder / "predictions.jsonl").open("wb") as stream:
        for source in cfg["scenarios"]:
            if not source.startswith("channels-"):
                continue
            for a, b in zip(batches[source], batches[comparison + "-" + source], strict=True):
                views = recovery_eval.paired(stream, cfg, system, labels[a.incident], source, a, b)
                rows.extend(r for r in views if r["scenario"] == "channel-loss")
    return rows


def count(rows: list[Row]) -> Row:
    delta = [r["new_stable_top1"] - r["stable_top1"] for r in rows]
    return dict(
        observations=len(rows),
        control=sum(r["stable_top1"] for r in rows),
        leaf=sum(r["new_stable_top1"] for r in rows),
        gains=delta.count(1),
        losses=delta.count(-1),
        credits=sum(r["credits"] for r in rows),
        new_credits=sum(r["new_credits"] for r in rows),
    )


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--relative", action="store_true")
    args = parser.parse_args()
    cfg = leaf_eval.relative_protocol() if args.relative else leaf_eval.protocol()
    seeds = list(range(32001, 32011))
    assert not set(seeds).intersection(cfg["mask_seeds"])
    fixed = [s for s in cfg["scenarios"] if not s.startswith("channels-")]
    cfg.update(
        budgets=[10],
        mask_seeds=seeds,
        scenarios=fixed + [f"channels-{i}" for i in range(len(seeds))],
    )
    with TemporaryDirectory() as temp:
        rows = repeat(Path(temp) / "validation", "validation", cfg)
        rows += repeat(Path(temp) / "calibration", "calibration", cfg)
    assert len(rows) == len({(r["incident_id"], r["seed"]) for r in rows}) == 300
    email = [r for r in rows if r["service"] == "emailservice"]
    assert len(email) == 60
    report = dict(
        system=graph_data.BOUTIQUE.name,
        config=leaf_eval.RELATIVE_HASH if args.relative else leaf_eval.CONFIG_HASH,
        cap=10,
        mask_seeds=seeds,
        overall=count(rows),
        email={f: count([r for r in email if r["fault"] == f]) for f in ("cpu", "socket")},
        other=count([r for r in rows if r["service"] != "emailservice"]),
        by_seed=[count([r for r in rows if r["seed"] == seed]) for seed in seeds],
    )
    directory = "leaf-relative-masks" if args.relative else "leaf-masks"
    write_json(Path("artifacts", directory, "eval.json"), report)


if __name__ == "__main__":
    main()
