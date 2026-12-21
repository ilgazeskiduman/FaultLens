# Sprint 01 · Reproducibility report

**Implemented and checked on Windows 11 x64 with CPython 3.13.1.** The sprint covers offline simulation and a limited public parser audit. No real benchmark accuracy, calibration, neural training, LLM, deployment or production-readiness claim. The [private repository](https://github.com/ilgazeskiduman/FaultLens) uses the `main` branch. Raw data, protected labels and local runs stay outside version control. The default synthetic example is included under [docs/examples](examples/).

## Results

| Check | Observed |
| --- | --- |
| Default offline tests | 63 passed, 0 failed |
| Installed wheel including public pilot | 64 passed, 0 failed, 0 skipped, 3.29 s |
| Ruff lint and formatting | Passed, 15 Python files |
| Strict mypy | Passed, 15 Python files |
| pip check | No broken requirements in either environment |
| Editable vs installed package | All six deterministic file hashes matched |
| Real-data ingestion | 125 case directories inventoried, ten training cases parsed, 20 member reads verified |
| Public holdout | No payload read, no model scoring |

The additional public integration test is included in the 64. See local JUnit output at `artifacts/tests.xml`. Tests exercise malformed and foreign requests, time/arrival order, cache and key conflicts, missing versus zero, provider faults, deadline discards, races, randomized budget prefixes, provenance, exposure boundaries, replay equivalence, claim checks, evaluator separation, split integrity, archive integrity and artifact readback.

### Synthetic fixture only

Each row reuses the **same single incident**. These rows cannot estimate generalization or distinguish policy quality. The empty variant removes every sample. Top-k hits measure localization. Strict verified diagnosis successes were zero throughout. Outputs are uncalibrated candidates or abstentions.

| Run | Output | Top-1 / top-3 hits | Queries | Credits | Input / summary bytes |
| --- | --- | --- | --- | --- | --- |
| [Fixed](examples/eval.json) | candidate set | 1 / 1 | 6 | 8 | 18,872 / 1,210 |
| Random, seed 7 | candidate set | 1 / 1 | 6 | 8 | 18,872 / 1,210 |
| Full catalogue | candidate set | 1 / 1 | 8 | 12 | 22,008 / 1,591 |
| Empty | abstain | 0 / 0 | 6 | 8 | 0 / 984 |

Spot check on the default [acquired medians](examples/medians.svg) and [trace](examples/trace.json) shows S3 moving from 20 to 45 ms with eight reference and six current samples. Fixed acquisition queried CPU for S1 and S2. Random queried S3 and S1. The full run marks S4 CPU unavailable. The default trace audit hash is `75e5a9c67f840f24e9e5b586bf2662f7be90d57f2b2ee09e5a2a33a9e93a0e9e`.

Each output directory contains eval.json, diagnosis.json, trace.json, medians.svg, per_case.parquet and metrics.parquet. `manifest.json` records hashes, source digest and versions. timing.json varies and has a separate checksum. Ledgers record logical retrieval volume. Credits are fixture prices. No claim of wall-time savings.

### RCAEval

See [data card](DATA_CARD.md), [frozen configuration](../configs/re1-ob.json) and the locally generated `artifacts/re1/audit.json` and `artifacts/re1/splits.json`. Ten training cases contained 21,130 rows, 1,074,304 numeric cells, 49–59 metrics, a one-second cadence and zero explicit missing cells. Four CSVs had matching duplicate time columns. The annotated service prefix appeared in 10/10. Missing whole channels remain possible. The audit file SHA-256 was `e6bad16d9a764a72e92b8c15a086b8da203b3f36d4282d200ea45ebd86e124a3`.

The 75/20/20/10 case assignment is a frozen pilot split. Test covers only two groups from one fault family. No test result is implied by the archive inventory. Unverified units and aliasing block meaningful real-data scoring.

## Reproduce

[README](../README.md) gives Windows and Linux setup. The commands below use the standard Python launcher. The original sandbox run invoked the Python 3.13.1 executable directly and used a project-local temporary directory to avoid braces in the setuptools build path. All commands run at the project root. The lock pins build, runtime, lint and test packages. The default CLI uses the checked-out fixture and configuration.

```powershell
py -3.13 -m venv .venv
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --only-binary=:all: -r requirements.lock
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
ruff check src tests checks
ruff format --check src tests checks
mypy src tests checks
python -m pytest -q
faultlens demo
faultlens demo --policy random --seed 7 --out artifacts/random
faultlens demo --empty --out artifacts/empty
faultlens demo --credits 12 --out artifacts/full
faultlens audit
```

The initial archive was fetched directly from the Zenodo API with the following command after verifying the record license. The equivalent CLI option is `faultlens audit --fetch`. Live download through the CLI was not separately repeated. Subsequent audit runs used the local verified file.

```powershell
New-Item -ItemType Directory -Force data/raw | Out-Null
curl.exe --max-filesize 30966778 --max-time 120 -fsSL https://zenodo.org/api/records/14590730/files/RE1-OB.zip/content -o data/raw/RE1-OB.zip
Get-FileHash data/raw/RE1-OB.zip -Algorithm MD5
Get-FileHash data/raw/RE1-OB.zip
```

Fresh-install check using a local Windows wheel cache. The final package was rebuilt in this environment after adding the SVG export.

```powershell
.\.venv\Scripts\python.exe -m pip download --disable-pip-version-check --only-binary=:all: -r requirements.lock -d .venv\wheelhouse
py -3.13 -m venv .venv-check
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --find-links .venv\wheelhouse -r requirements.lock
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
faultlens demo --out artifacts/clean
python -m pytest -q tests checks --junitxml=artifacts/tests.xml
python -c "import json;from pathlib import Path; m=lambda x: json.loads((Path('artifacts')/x/'manifest.json').read_bytes()); assert len(m('demo')['files'])==6 and m('demo')['files']==m('clean')['files'];print('six checksums match')"
```

## Implementation map and boundaries

- [Scope](adr/0001-scope.md) and [replay ADR](adr/0002-replay.md) specify the scope, accounting, decision and verification rules.
- [Contracts](../src/faultlens/contracts.py), [provider and broker](../src/faultlens/replay.py), [synthetic source](../src/faultlens/synthetic.py), [baseline](../src/faultlens/baseline.py) and [controller](../src/faultlens/controller.py) form the investigation path.
- [Evaluator](../src/faultlens/evaluation.py) joins a separate fixture truth after investigation. [Reports](../src/faultlens/report.py), [chart](../src/faultlens/plot.py), [CLI](../src/faultlens/cli.py) and [audit adapter](../src/faultlens/re1.py) provide the runnable interfaces.
- Tests live in tests/ with the explicit real-data check in checks/. Local outputs, raw archive, staging and protected evaluator files are Git-ignored.
- Limits include trusted in-process isolation, a synchronous deadline check without hard interruption, metrics-only summaries, no durable worker resume, no Linux execution and no release license selected. No user credentials or private telemetry are needed.

**Recommended Sprint 02, pending approval** — Validate units, aliases and missing-channel masks on training data. Freeze a broader grouped protocol and measured tariff before comparing the statistical baseline with a compatible published reference under separately reported full and masked retrieval. Keep the pilot holdout sealed.
