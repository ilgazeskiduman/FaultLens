# FaultLens

**How much telemetry does it take to find a failing service?**

FaultLens replays a distributed-system incident under a fixed query budget. It ranks candidate services from the measurements it has acquired and records the evidence and cost behind each decision. The current research prototype runs on a CPU with Python 3.13.

[Temporal results](docs/examples/temporal.json) · [Tabular comparison](docs/examples/tabular.json) · [Synthetic trace](docs/examples/trace.json) · [Reproducibility report](docs/STATUS.md) · [Data card](docs/DATA_CARD.md) · [Research blueprint](docs/RESEARCH_BLUEPRINT.md)

## Do individual readings help beyond window summaries?

At ten CPU queries, the masked temporal model ranked the injected service first in **58 of 75 incidents**. Its summary-only control got 54 right. With ten more queries for memory, the two models succeeded on exactly the same 60 incidents.

| Fixed schedule | Temporal Conv1D | Summary control | Logistic regression | XGBoost |
| --- | ---: | ---: | ---: | ---: |
| CPU · 10 credits | 77.3% | 72.0% | 74.7% | 72.0% |
| CPU and memory · 20 credits | 80.0% | 80.0% | 78.7% | 72.0% |

The primary top-1 difference versus the control was **+5.3 percentage points** with a paired 95% group bootstrap interval of **+1.3 to +10.7**. The exploratory difference versus logistic regression was +2.7 points (−2.7 to +9.3). These are grouped predictions within one system's training split, using known injection times. The models remain uncalibrated.

The temporal branch learns short patterns from 64 seconds of readings and masks. The control uses the same incident-level loss and summary features. The branch also adds model capacity. All four methods share the same acquisition in this experiment. At ten credits, returning points raised the average response from 3,369 to 18,452 bytes per incident. RE1-OB has no verified call graph, so each service uses the same encoder without edges.

[Sprint 04](SPRINT_04.md) · [Method and limitations](docs/adr/0005-temporal.md) · [Frozen settings](configs/temporal.json)

## Can learned models find the root service on the same budget?

With **10 credits**, logistic regression ranked the injected service first in **56 of 75 incidents**. XGBoost did so in **54**. The difference was two incidents, and the paired 95% interval included zero.

All four rankers used the same acquired evidence. These are **grouped cross-validation results inside the RE1 Online Boutique training split**. Five folds kept every repeat of a service and fault combination together. Each learned model trained on 60 incidents and scored 15 unseen incidents per fold. The replay uses the known injection time. Validation, calibration and test payloads remain sealed.

### Top-1 service accuracy

| Evidence schedule | Credits | Logistic regression | XGBoost | BARO score | Median-MAD |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU only | 10 | 74.7% | 72.0% | 72.0% | 62.7% |
| CPU then memory | 20 | 78.7% | 72.0% | 64.0% | 60.0% |
| CPU then random | 20 | 80.9% | 73.8% | 65.3% | 62.2% |
| Full catalogue | 50 | 89.3% | 84.0% | 76.0% | 66.7% |

![XGBoost minus logistic regression top-1 accuracy in percentage points. The primary ten-credit estimate is minus 2.7 points, with a grouped interval from minus 9.3 to plus 2.7.](docs/examples/tabular.svg)

The 10-credit comparison was specified before fitting. Other schedules are exploratory. Adding memory to the CPU queries raised logistic regression's correct first choices from 56 to 59, left XGBoost at 54 and reduced the BARO score's count from 54 to 48. These observations are specific to 15 configurations in one system. The intervals resample configurations while keeping the fitted predictions fixed.

Each credit buys one service-channel summary for 32 seconds before and 32 seconds after onset. Full catalogue means 50 slots across ten services. Missing requests still cost a credit. Random acquisition averages three seeds within each incident. The learned models use 42 features derived from acquired shifts, relative ranks and availability masks. Service names, group membership and timestamps are excluded.

[Model protocol](docs/adr/0004-tabular.md) · [Statistical references](docs/adr/0003-training-replay.md) · [Top-3, MRR and costs](docs/examples/tabular.json) · [Frozen folds](configs/tabular.json)

## Synthetic demo · one incident, eight credits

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

When upgrading from Sprint 02, install the updated lockfile and reinstall the package in the existing virtual environment. The CPU build of XGBoost is pinned alongside scikit-learn. Installation requires PyPI access or cached wheels. The demo and default tests run offline without API keys. Windows was tested with CPython 3.13.1. The Linux instructions have yet to be verified.

## Explore the evidence

Open `artifacts/demo/medians.svg` and `artifacts/demo/diagnosis.json`. Follow an observation's evidence ID into `trace.json` to inspect the time window, measurement units, availability and ledger entry. Each run also writes JSON and Parquet metrics, timing and a checksum manifest. Use separate output directories to keep comparisons.

| Experiment | Command | What to inspect |
| --- | --- | --- |
| Change the schedule | `faultlens demo --policy random --seed 7 --out artifacts/random` | CPU queries change after the same latency measurements |
| Buy all eight summaries | `faultlens demo --credits 12 --out artifacts/full` | S4 CPU is unavailable even after a paid query |
| Remove all telemetry | `faultlens demo --empty --out artifacts/empty` | Abstention and the cost of empty responses |

The [evidence broker](src/faultlens/replay.py) enforces incident scope, UTC cutoffs, query limits and credits. The [baseline](src/faultlens/baseline.py) ranks each service by its largest median shift, scaled by the reference median absolute deviation. Only the [evaluator](src/faultlens/evaluation.py) joins the synthetic ground truth after the controller finishes. See the [replay rules](docs/adr/0002-replay.md) for missingness, costs, caching and failure handling.

## Reproduce the RCAEval comparison

```sh
faultlens audit --fetch
faultlens benchmark
faultlens tabular
faultlens temporal
python -m pytest -q tests checks
```

The first command verifies the pinned 31 MB archive and audits the ten-case parser pilot. It downloads the file only if absent. The benchmark then reads the 75 training cases from that archive offline. The extra tests in `checks/` require the archive. Data by Luan Pham, [RCAEval on Zenodo](https://zenodo.org/records/14590730), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The tabular command verifies the ordered evidence digest and runs 40 fits. If the Sprint 02 traces are missing, it generates them from the verified archive. Open `artifacts/tabular/eval.json` and `artifacts/tabular/paired.svg` first. The same directory contains fold models in JSON, out-of-fold predictions, cost tables in Parquet, timings and a checksum manifest. The [data card](docs/DATA_CARD.md) explains the schema and limits. Only aggregate results and synthetic examples are included in Git.

The temporal command runs directly from the verified archive. It writes aggregate metrics to `artifacts/temporal/eval.json`, the inner and outer groups to `fits.json`, and per-seed weights to `models/`. The traces and per-incident predictions stay local. Use separate output directories for each experiment.

## Development and CI

```sh
ruff check src tests checks
ruff format --check src tests checks
mypy src tests checks
python -m pytest -q
```

[GitHub Actions CI](.github/workflows/ci.yml) runs on pull requests targeting `main` and pushes to `main`. It builds the package, checks dependencies, runs Ruff and mypy, executes the offline suite and compares the demo with the committed example. The manual workflow's `public_data` option adds four archive-backed checks, including a replay of the saved temporal ensemble. The default job needs no dataset or API keys.

Use a dedicated branch and open a PR for owner review. The [status report](docs/STATUS.md) records the measured results and [research blueprint](docs/RESEARCH_BLUEPRINT.md) covers planned work.

FaultLens is a working name. The project code has no public release license yet.
