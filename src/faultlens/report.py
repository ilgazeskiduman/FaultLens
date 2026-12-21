"""Local reproducibility artifacts. Separate timing noise from replay content."""

import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import duckdb

from .baseline import Policy
from .contracts import digest
from .controller import investigate
from .evaluation import GroundTruth, score
from .plot import chart
from .synthetic import fixture


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes((json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parquet(path: Path, row: dict[str, object]) -> None:
    # Column names come from the evaluator's fixed schema.
    with duckdb.connect(":memory:") as db:
        cols = ", ".join(f'? AS "{name}"' for name in row)
        db.sql(f"SELECT {cols}", params=list(row.values())).to_parquet(str(path))


def demo(
    out: Path, policy: Policy, seed: int, credits: int, queries: int, empty: bool
) -> dict[str, object]:
    start = perf_counter()
    broker = fixture(credits, queries, empty)
    decision, trace = investigate(broker, policy, seed)
    elapsed = (perf_counter() - start) * 1000
    # Evaluation is the first and only label read.
    label_path = Path("fixtures/evaluator/synthetic.json")
    truth = GroundTruth.model_validate_json(label_path.read_bytes())
    row = score(decision, truth)
    metrics = {
        "cases": 1,
        "top1_hits": row["top1"],
        "top3_hits": row["top_k"],
        "strict_successes": row["strict_success"],
        "abstentions": int(decision.status == "abstain"),
    }
    result: dict[str, object] = {
        "dataset": "synthetic-v1",
        "policy": policy,
        "seed": seed,
        "empty": empty,
        "budget": trace.spec.budget_vector.wire(),
        "metrics": metrics,
        "per_case": [row],
        "audit_hash": decision.audit_hash,
    }
    write_json(out / "eval.json", result)
    write_json(out / "diagnosis.json", decision.wire())
    write_json(out / "trace.json", trace.wire())
    write_json(out / "timing.json", {"investigation_ms": elapsed, "ledger_ms": broker.timings_ms})
    parquet(out / "per_case.parquet", row)
    parquet(out / "metrics.parquet", metrics)
    (out / "medians.svg").write_bytes(chart(trace).encode())
    files = (
        "eval.json",
        "diagnosis.json",
        "trace.json",
        "per_case.parquet",
        "metrics.parquet",
        "medians.svg",
    )
    write_json(
        out / "manifest.json",
        {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "versions": {name: version(name) for name in ("faultlens", "pydantic", "duckdb")},
            "lock_sha256": sha(Path("requirements.lock")),
            "source_digest": digest({p.name: sha(p) for p in Path(__file__).parent.glob("*.py")}),
            "truth_sha256": sha(label_path),
            "files": {name: sha(out / name) for name in files},
            "timing_sha256": sha(out / "timing.json"),
        },
    )
    return result
