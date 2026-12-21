# FaultLens

**How much telemetry does it take to find a failing service?**

FaultLens replays a distributed-system incident under a fixed query budget. It ranks candidate services from the measurements it has acquired and records the evidence and cost behind each decision. The current research prototype runs on a CPU with Python 3.13.

[Training results](docs/examples/re1-training.json) · [Synthetic trace](docs/examples/trace.json) · [Reproducibility report](docs/STATUS.md) · [Data card](docs/DATA_CARD.md) · [Research blueprint](docs/RESEARCH_BLUEPRINT.md)

## Does collecting more evidence improve localization?

In **75 RCAEval Online Boutique training incidents**, adding memory measurements to the initial CPU queries reduced top-1 accuracy for both rankers. The BARO score adaptation went from 54 correct first choices to 48. Nine previously correct rankings became wrong and three mistakes were corrected. The full 50-query catalogue produced 57 correct first choices.

Both rankers used the same acquired evidence for each run. Each query covers 32 seconds before and 32 seconds after the known injection time. This measures retrospective localization with oracle onset. Validation, calibration and test data remain sealed.

| Schedule | Credits | Median-MAD top-1 | BARO score top-1 | Mean input per run |
| --- | ---: | ---: | ---: | ---: |
| CPU only | 10 | 62.7% | 72.0% | 155 kB |
| CPU then memory | 20 | 60.0% | 64.0% | 302 kB |
| CPU then random | 20 | 62.2% | 65.3% | 290 kB |
| Full catalogue | 50 | 66.7% | 76.0% | 700 kB |

Random acquisition averages three seeds within each incident. Input measures logical bytes delivered to the broker. Credits include missing queries. Full catalogue refers to five bounded slots across ten services.

![Paired top-1 differences on 15 training configuration groups. The 95% bootstrap interval crosses zero for each of the four schedules.](docs/examples/paired.svg)

Every paired interval includes zero. These training results leave the relative performance of the two rankers uncertain. The [protocol](docs/adr/0003-training-replay.md) documents the adaptation of [RCAEval's BARO score](https://github.com/phamquiluan/RCAEval/blob/3c3e25f3f50a511beb777117b63ead4acb8fdf5a/RCAEval/e2e/baro.py), timing assumptions and exclusions.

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

Installation requires PyPI access or cached wheels. The demo and default tests run offline without API keys. Windows was tested with CPython 3.13.1. The Linux instructions have yet to be verified.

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
python -m pytest -q tests checks
```

The first command verifies the pinned 31 MB archive and audits the ten-case parser pilot. It downloads the file only if absent. The benchmark then reads the 75 training cases from that archive offline. The extra tests in `checks/` require the archive. Data by Luan Pham, [RCAEval on Zenodo](https://zenodo.org/records/14590730), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Open `artifacts/re1-training/eval.json` for the results and `paired.svg` for the intervals. The command also writes per-incident and aggregate Parquet tables, evidence traces, timing and a checksum manifest. Only aggregate results are included in Git. The [data card](docs/DATA_CARD.md) explains service mapping, missing channels and the two time formats.

## Development

```sh
ruff check src tests checks
ruff format --check src tests checks
mypy src tests checks
python -m pytest -q
```

Sprint 02 includes 86 offline tests and two archive-backed checks. The integration suite checks the CPU-only BARO ranking independently from raw CSV for every training incident. See [the status report](docs/STATUS.md) for validation details and [the research blueprint](docs/RESEARCH_BLUEPRINT.md) for planned work. No neural model, LLM or live intervention is part of this release.

FaultLens is a working name. The project code has no public release license yet.
