"""Additional matched outages on the inspected Train Ticket groups."""

from pathlib import Path
from tempfile import TemporaryDirectory

from checks.leaf_masks import repeat
from faultlens import resource_eval
from faultlens.report import write_json


def main() -> None:
    cfg = resource_eval.protocol()
    seeds = cfg["extra_mask_seeds"]
    assert not set(seeds).intersection(cfg["mask_seeds"])
    fixed = [s for s in cfg["scenarios"] if not s.startswith("channels-")]
    cfg.update(
        budgets=[10],
        mask_seeds=seeds,
        scenarios=fixed + [f"channels-{i}" for i in range(len(seeds))],
    )
    with TemporaryDirectory() as temp:
        rows = repeat(Path(temp) / "validation", "validation", cfg, comparison="resource")
        rows += repeat(Path(temp) / "calibration", "calibration", cfg, comparison="resource")
    assert len(rows) == len({(r["incident_id"], r["seed"]) for r in rows}) == 300
    report = resource_eval.groups(rows)
    assert all(group["observations"] == 30 for group in report["targets"].values())
    report.update(
        config=resource_eval.CONFIG_HASH,
        cap=10,
        mask_seeds=seeds,
        credits=sum(r["credits"] for r in rows),
        new_credits=sum(r["new_credits"] for r in rows),
        by_seed=[resource_eval.outcomes([r for r in rows if r["seed"] == seed]) for seed in seeds],
    )
    write_json(Path("artifacts/resource-masks/eval.json"), report)


if __name__ == "__main__":
    main()
