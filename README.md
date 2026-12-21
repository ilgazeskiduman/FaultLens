# FaultLens

**How much telemetry does it take to find a failing service?**

FaultLens replays a distributed-system incident under a fixed query budget. It ranks candidate services from the measurements it has acquired and records the evidence and cost behind each decision. The current research prototype runs on a CPU with Python 3.13.

[Example result](docs/examples/eval.json) · [Evidence trace](docs/examples/trace.json) · [Reproducibility report](docs/STATUS.md) · [Data card](docs/DATA_CARD.md) · [Research blueprint](docs/RESEARCH_BLUEPRINT.md)

## One incident, eight credits

In the synthetic demo, the investigator spends four credits on latency across four services. It spends the remaining four on CPU measurements for S1 and S2. **S3 ranks first** because its median latency rose from 20 to 45 ms. Its CPU usage remains unknown to the investigator.

![Synthetic incident. S3 has the largest median latency increase. Only S1 and S2 have acquired CPU measurements.](docs/examples/medians.svg)

Both the fixed and seeded-random schedules ranked the injected service first in this single case. Each used six queries. The result is an uncalibrated candidate set. With no usable observations, the investigator abstains. These runs demonstrate the replay mechanics and cannot establish benchmark accuracy.

## Get started in VS Code

Clone once using **Git: Clone** in the Command Palette or run these commands in a terminal signed in to GitHub with repository access.

```sh
git clone https://github.com/ilgazeskiduman/FaultLens.git
cd FaultLens
code .
```

If you already have the repository open, use `git pull --ff-only` on `main`. Run the following commands from the project root. After setup, choose the interpreter under `.venv` with **Python: Select Interpreter** in VS Code.

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python -m pip install --only-binary=:all: -r requirements.lock
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -m pytest -q
faultlens demo
```

### Linux or WSL

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: -r requirements.lock
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -m pytest -q
faultlens demo
```

Installation requires PyPI access or cached wheels. The demo and default tests run offline without API keys. Windows was tested with CPython 3.13.1. The Linux instructions have yet to be verified.

## Explore the evidence

Open `artifacts/demo/medians.svg` and `artifacts/demo/diagnosis.json`. Follow an observation's evidence ID into `trace.json` to inspect the time window, measurement units, availability and ledger entry. Each run also writes JSON and Parquet metrics, timing and a checksum manifest. Use separate output directories to keep comparisons.

| Experiment | Command | What to inspect |
| --- | --- | --- |
| Change the schedule | `faultlens demo --policy random --seed 7 --out artifacts/random` | CPU queries change after the same latency measurements |
| Buy all eight summaries | `faultlens demo --credits 12 --out artifacts/full` | S4 CPU is unavailable even after a paid query |
| Remove all telemetry | `faultlens demo --empty --out artifacts/empty` | Abstention and the cost of empty responses |

The [evidence broker](src/faultlens/replay.py) enforces incident scope, UTC cutoffs, query limits and credits. The [baseline](src/faultlens/baseline.py) ranks each service by its largest median shift, scaled by the reference median absolute deviation. Only the [evaluator](src/faultlens/evaluation.py) joins the synthetic ground truth after the controller finishes. See the [replay rules](docs/adr/0002-replay.md) for missingness, costs, caching and failure handling.

## Optional RCAEval ingestion pilot

```sh
faultlens audit --fetch
faultlens audit
python -m pytest -q tests checks
```

The first command downloads the pinned 31 MB RE1 Online Boutique archive if absent. The second repeats the audit offline. The integration test in `checks/` requires the archive. Source data by Luan Pham, [RCAEval on Zenodo](https://zenodo.org/records/14590730), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The audit inventoried **125 cases** and parsed **10 training cases** containing **21,130 rows**. It checked duplicate timestamps, service prefixes and the grouped split. No held-out telemetry was opened. Real-data localization accuracy remains unmeasured. Metric units and service aliases need verification before scoring.

## Development

```sh
ruff check src tests checks
ruff format --check src tests checks
mypy src tests checks
python -m pytest -q
```

Sprint 01 recorded 63 offline tests and one additional public-data integration test, all passing. See [the status report](docs/STATUS.md) for exact results and limitations. The [project scope](docs/adr/0001-scope.md) covers the current implementation. Neural models, LLM proposals and live interventions remain research proposals.

FaultLens is a working name. The project code has no public release license yet.
