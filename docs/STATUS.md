# FaultLens · Sprint 33 reproducibility report

**Version 0.33.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_33.md) · [Decision rules](adr/0035-resource.md) · [Settings](../configs/resource.json) · [Paired results](examples/resource.json) · [Data card](DATA_CARD.md)

## Where did the eight gains come from?

The comparison uses the [Sprint 32 relative CPU arm](examples/leaf-relative.json) as the control. Commit `cf72ced` pinned its protocol, results, 3,420 control views and the additional mask seeds before comparison. With 20% channel loss and ten credits, first-choice service accuracy rose from 279/300 to 287/300 (93.0% to 95.7%). All 279 previously correct answers were preserved. The affected service is the prediction target. The evaluator uses the fault category to group outcomes.

| Group | Sprint 32 | New purchases with old scoring | Memory withheld | Sprint 33 |
| --- | ---: | ---: | ---: | ---: |
| Auth memory | 11/15 | 11/15 | 13/15 | 15/15 |
| Route CPU | 11/15 | 14/15 | 15/15 | 15/15 |
| Other observations | 257/270 | 257/270 | 257/270 | 257/270 |
| All faults | 279/300 | 282/300 | 285/300 | 287/300 |

- **Auth.** All four misses lacked direct CPU evidence. Two had a sustained rise in the sparse service's span duration despite brief spikes in downstream call gaps. In two more, both CPU and span were missing. The final query measured memory and found that its median had more than doubled. The [policy](../src/faultlens/resource_policy.py) requires actual readings to raise a score.
- **Route.** Three misses lacked CPU evidence. Redirecting the final purchase to the downstream service's own span recovered those three with the previous scorer. The fourth had a CPU spike and a sustained gap increase on the same service. Combining them raised that service above the relay.
- **Cost.** The first nine purchases were unchanged. Eight downstream span requests and two sparse memory requests replaced other tenth purchases. Nine of these ten requests returned data. Both policies spent 2,846 credits. Unavailable replies fell from 593 to 592 and returned bytes from 867,479 to 867,439. The optional abstention check withheld four correct Train delay answers, leaving 283 correct and 13 wrong.

## Budget and stress comparisons

Entries show Sprint 32 → Sprint 33 forced first-choice hits. The two random channel conditions share acquisitions. Edge removal only changes the graph visible to the scorer.

| Condition | Observations | Cap 8 | Cap 9 | Cap 10 |
| --- | ---: | ---: | ---: | ---: |
| Recorded | 60 | 57 → 57 | 60 → 60 | 60 → 60 |
| No graph | 60 | 57 → 57 | 60 → 60 | 60 → 60 |
| 50% edge loss probability | 300 | 285 → 285 | 300 → 300 | 300 → 300 |
| No current traces or graph | 60 | 52 → 52 | 52 → 52 | 54 → 54 |
| Hub CPU missing | 60 | 50 → 50 | 55 → 56 | 55 → 56 |
| 20% channel loss probability | 300 | 241 → 243 | 262 → 265 | 279 → 287 |
| Channel and edge loss | 300 | 241 → 243 | 262 → 265 | 279 → 287 |

With channel loss, both policies spent 2,335, 2,591 and 2,846 credits at the three caps. The ninth query added 22 hits and the tenth added another 22. Neither transition spoiled a correct first choice. Auth memory reached 13, 13 and 15 hits out of 15 across the caps. Route CPU reached 11, 12 and 15.

At ten with channel loss, Train Ticket improved from 135/150 to 143/150 and Online Boutique stayed at 144/150. All eight gains were in the inspected calibration cohort, which rose from 137/150 to 145/150. Validation stayed at 142/150. The descriptive 95% paired group bootstrap interval for the calibration gain was 0 to 13.33 percentage points. The validation interval was 0 to 0. The evaluator averages masks and repeats within each service and fault group and resamples ten groups per split 2,000 times. Both intervals include zero.

## Additional Train Ticket masks and limits

The [supplementary experiment](examples/resource-masks.json) applied ten additional masks at ten credits to the same 30 Train Ticket incidents. No previously correct answer regressed. Each policy spent 2,761 credits. Nine draws improved and one stayed unchanged.

| Group | Sprint 32 | Sprint 33 | Gains | Losses |
| --- | ---: | ---: | ---: | ---: |
| Auth memory | 25/30 | 30/30 | 5 | 0 |
| Route CPU | 22/30 | 28/30 | 6 | 0 |
| Other faults | 207/240 | 210/240 | 3 | 0 |
| Train Ticket | 254/300 | 268/300 | 14 | 0 |

The main target groups repeat three inspected incidents each under five masks. Development pilots used both inspected cohorts. The ten additional draws test sensitivity to different outages on those same incidents. Two Route CPU misses remain there. The release test remains sealed. No training or calibration changed.

The four original channels retained their exact mask draws. Memory used recorded availability. A separate broker replay withheld both terminal memory replies, checked all nine preceding receipts and confirmed both predicted outcomes at the same 20-credit total. With memory unavailable, two primary Auth gains disappear. The [additional masks](../checks/resource_masks.py) also include one memory-dependent gain. Investigate the remaining Route misses under new outages and the three Product Catalog CPU and three Train delay misses in the main comparison.

## Reproduction and checks

Use the locked environment and 301 pinned files (2,126,469,467 bytes). See the [README](../README.md#reproduce-the-rcaeval-comparisons) for the download.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli resource | Out-Null
python -W error::RuntimeWarning -m checks.resource_masks
python -m pytest -q tests/test_resource.py -x --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint33-offline.xml
```

Ruff lint, formatting and mypy passed across 142 files. The [focused suite](../tests/test_resource.py) passed 39/39 in 5.49 s and the offline suite 622/622 in 26.31 s. The first run recorded 28,118.71 s of elapsed time across a long interruption. Use the separate wheel run below for timing.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\resource-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/resource-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_resource_public.py --tb=short --junitxml=artifacts/sprint33-wheel.xml
```

The installed wheel passed 623/623 tests in 283.66 s, including the public replay. The benchmark took 254.76 s including 251.09 s of replay. The dependency and demo checks passed. All 43 output hashes matched the source run. The evaluation SHA-256 was `3146c6559f3d133c0b1c63d235524bb9c1de523a1925f530e73e01c652c4f101`.

Each arm spent 12,122 credits across 1,440 paired acquisitions. Unavailable replies fell from 1,987 to 1,986. Every control trace and all 3,420 control predictions matched Sprint 32, including rankings and logits. Manual CI with `transfer_data` includes the [public audit](../checks/test_resource_public.py).

A separate seeded sweep checked 640 synthetic trajectories. The 27 memory and 27 span redirections preserved the first nine purchases. No trajectory exceeded its cap or repeated a channel.

```python
from random import Random
from tests.test_packet import run
from faultlens.contracts import RESOURCE_FEATURES
from collections import Counter
rng = Random(3307)
redirects = Counter()
for i in range(80):
    values = {(j,f):rng.choice([None,1,1,1,1,2,5,20,120])
              for j in range(7) for f in RESOURCE_FEATURES}
    peaks = {}
    if i % 3:
        for j in range(5):
            values[j,"re1_cpu"] = 1
        values[3,"call-gap"] = values[4,"call-gap"] = 1
        if i % 3 == 1:
            values[2,"re1_cpu"] = values[2,"span-p90"] = None
            peaks[3,"call-gap"] = 150
        else:
            values[3,"re1_cpu"] = None
            values[0,"span-p90"] = 3
    for hub in (True,False):
        old = run(values,hub=hub,offset=i*7,policy="leaf",peaks=peaks)
        previous = ()
        for cap in (8,9,10):
            e = run(values,hub=hub,cap=cap,offset=i*7,policy="resource",peaks=peaks)
            assert e.evidence[:len(previous)] == previous
            assert e.evidence[:9] == old.evidence[:min(cap,9)]
            assert len({(r.query.service_id,r.query.feature) for r in e.evidence}) == len(e.evidence)
            previous = e.evidence
        if e.evidence != old.evidence:
            assert not hub and len(e.evidence)==10
            redirects[e.evidence[-1].query.feature] += 1
print("640 trajectories checked",redirects)
```

# FaultLens · Sprint 32 reproducibility report

**Version 0.32.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_32.md) · [Locked protocol](../configs/leaf.json) · [Exploratory protocol](../configs/leaf-relative.json) · [Data card](DATA_CARD.md)

## Why did Email disappear from the first choice?

The first CPU probe for the low-traffic leaf was unavailable in all eight previous misses. The [locked rule](adr/0033-leaf.md) left the first nine purchases intact. It used a sustained rise in the median call gap to recover two socket cases. When the gap was inconclusive and relay latency quiet, it redirected the final query to measure the leaf's own span duration. That recovered five CPU cases. Service roles came from training histories. No service name, fault type or mask entered the [decision rules](../src/faultlens/leaf.py).

The [first experiment](examples/leaf.json) was frozen at `6980e21`. It reached **29/30** on Email. In the remaining socket miss, a different service's CPU peak rose from a baseline of 30.76 to 33.47. The original absolute change check blocked a 22.4-fold rise in the leaf's median gap. The [follow-up](adr/0034-relative-leaf.md), recorded at `0d3bffd` after seeing that miss, checks CPU change relative to baseline for sustained gaps. The [second experiment](examples/leaf-relative.json) used exactly the same purchases. Its result is exploratory.

| At ten queries with 20% channel loss | Sprint 31 | New purchases with old scores | Locked | Relative CPU |
| --- | ---: | ---: | ---: | ---: |
| Email CPU | 10/15 | 10/15 | 15/15 | 15/15 |
| Email socket | 12/15 | 12/15 | 14/15 | 15/15 |
| Checkout and Auth packet loss | 30/30 | 30/30 | 30/30 | 30/30 |
| All other faults outside Email, including packet loss | 249/270 | 249/270 | 249/270 | 249/270 |
| All faults | 271/300 | 271/300 | 278/300 | 279/300 |

## Paired service rankings

Each cell shows forced first-choice hits for Sprint 31 → locked Sprint 32 → exploratory Sprint 32. The 60 inspected validation and calibration incidents are reused in each condition. Random losses use five masks per incident. Joint loss reuses channel-loss purchases.

| Condition | Observations | Cap 8 | Cap 9 | Cap 10 |
| --- | ---: | ---: | ---: | ---: |
| Recorded | 60 | 57 → 57 → 57 | 60 → 60 → 60 | 60 → 60 → 60 |
| No graph | 60 | 57 → 57 → 57 | 60 → 60 → 60 | 60 → 60 → 60 |
| 50% edge loss probability | 300 | 285 → 285 → 285 | 300 → 300 → 300 | 300 → 300 → 300 |
| No current traces or graph | 60 | 52 → 52 → 52 | 52 → 52 → 52 | 54 → 54 → 54 |
| Hub CPU missing | 60 | 50 → 50 → 50 | 55 → 55 → 55 | 55 → 55 → 55 |
| 20% channel loss probability | 300 | 238 → 240 → 241 | 259 → 261 → 262 | 271 → 278 → 279 |
| Channel and edge loss | 300 | 238 → 240 → 241 | 259 → 261 → 262 | 271 → 278 → 279 |

At caps eight, nine and ten with channel loss, each arm spent 2,335, 2,591 and 2,846 credits respectively. Six tenth purchases changed. All six span requests returned evidence. At ten unavailable replies fell from 594 to 593 and returned bytes rose from 867,422 to 867,479. Keeping the charge but reverting to the nine-query decision for all six redirections gives 273/300 for the locked arm and 274/300 for the follow-up.

No correct first choice became wrong relative to Sprint 31 at any cap in the seven conditions. Under channel loss the follow-up gained 21 hits at nine and 17 more at ten without reversals. The optional conflict rule withheld four correct Train delay answers, leaving 275 correct, 21 wrong and four unanswered.

At ten with channel loss, Online Boutique rose from 136 to 143 and then 144 hits out of 150. Train Ticket stayed at 135/150. Validation rose from 139 to 141 and then 142 out of 150. Calibration rose from 132 to 137 and stayed there. For validation the descriptive 95% paired bootstrap intervals for gains over Sprint 31 were 0 to 4 percentage points for the locked arm and 0 to 6 for the follow-up. Calibration gave 0 to 10 points for both. We averaged repeats and masks within the ten service and fault groups per split and resampled groups 2,000 times. All intervals include zero.

## Additional outage draws

A separate [check](../checks/leaf_masks.py) sampled ten more 20% channel-loss masks (seeds 32001 through 32010, plus the usual offset for calibration) at ten credits on the 30 inspected Online Boutique incidents. The [locked](examples/leaf-masks.json) and [relative](examples/leaf-relative-masks.json) arms used 2,868 credits each, equal to Sprint 31. Neither lost a previously correct first choice.

| Additional draws | Sprint 31 | Locked | Relative CPU |
| --- | ---: | ---: | ---: |
| Email CPU | 27/30 | 28/30 | 28/30 |
| Email socket | 24/30 | 26/30 | 27/30 |
| Other services | 214/240 | 214/240 | 214/240 |
| Online Boutique | 265/300 | 268/300 | 269/300 |

These results describe repeated service localization on inspected incidents. The two Email groups each contain three incidents. The CPU incidents come from calibration and the socket incidents from validation. The 150-credit pilot used both cohorts. The additional masks change availability only. Five Email misses persist on these draws. Investigate those acquisition paths and check independent incidents before making generalization claims. No model was retrained. The release test remains sealed.

## Reproduction and verification

From the locked environment with 301 verified files (2,126,469,467 bytes), run the following commands. See the [README](../README.md#reproduce-the-rcaeval-comparisons) for the initial download.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli leaf | Out-Null
python -W error::RuntimeWarning -m faultlens.cli leaf --relative | Out-Null
python -m pytest -q tests/test_leaf.py --tb=short -x
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint32-final.xml
python -W error::RuntimeWarning -m checks.leaf_masks
python -W error::RuntimeWarning -m checks.leaf_masks --relative
```

The [focused tests](../tests/test_leaf.py) passed 41/41 in 6.93 s and the offline suite passed 583/583 in 21.65 s. Ruff lint, formatting and mypy passed on 137 files. The public audit is also available in the manual `transfer_data` workflow. The separate [mask check](../checks/leaf_masks.py) only requires Online Boutique after the initial download.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\leaf-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/leaf-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests "checks/test_leaf_public.py::test_leaf_public[locked]" --tb=short --junitxml=artifacts/sprint32-wheel.xml
```

The original wheel ran before the follow-up was added. It passed 580/580 tests in 293.00 s including the locked public audit (then named `test_leaf_public`). The command above selects the equivalent parameter in the final suite. The source replay took 259.37 s and the installed package took 267.52 s. All 43 manifest hashes matched. The evaluation SHA-256 was `8d1a696cdf6d01c903bd71939da0d0ce60b8052b1364aa2925457a7b1e860636`.

```powershell
$env:PYTHONPATH="$PWD\.venv-check\relative-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/relative-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests "checks/test_leaf_public.py::test_leaf_public[relative]" --tb=short --junitxml=artifacts/sprint32-relative-wheel.xml
```

The follow-up wheel passed 584/584 tests in 250.47 s including the exploratory public audit. The source replay took 248.76 s and the installed package took 227.47 s. All 43 hashes matched again. The evaluation SHA-256 was `e65b29bb2e262e42adff269892805e4ef0c670b1f42fc920839e392b882cba19`. Across both builds **585 distinct tests passed**. Both wheels passed the dependency and demo checks. Timings include concurrent local checks.

Each comparison used 1,440 paired acquisitions and 12,122 credits per arm. Unavailable responses fell from 1,988 to 1,987. The control reproduced all 3,420 stored Sprint 31 predictions including rankings, scores and audit hashes. The [public checks](../checks/test_leaf_public.py) reconstruct costs and verify that every changed action was a terminal span request after a CPU miss. A separate seeded sweep checked 640 synthetic trajectories, including 26 redirections. All preserved the first nine purchases and respected the cap.

```python
from random import Random
from tests.test_packet import run
from faultlens.contracts import PACKET_FEATURES
rng = Random(3207)
redirects = 0
for i in range(80):
    values = {(j,f): rng.choice([None,1,1,1,1,2,5,20,120])
              for j in range(7) for f in PACKET_FEATURES}
    if i % 2:
        for j in range(5):
            values[j,"re1_cpu"] = 1
        values[5,"re1_cpu"] = None
        values[1,"latency-90"] = 1
    for hub in (True,False):
        before = run(values,hub=hub,offset=i*7)
        previous = ()
        for cap in (8,9,10):
            e = run(values,hub=hub,cap=cap,offset=i*7,policy="leaf")
            assert e.evidence[:len(previous)] == previous
            assert e.evidence[:9] == before.evidence[:min(cap,9)]
            assert len({(r.query.service_id,r.query.feature) for r in e.evidence}) == len(e.evidence)
            previous = e.evidence
        if e.evidence != before.evidence:
            assert hub and len(e.evidence)==10 and e.evidence[-1].query.feature=="span-p90"
            redirects+=1
print("640 trajectories checked, redirects",redirects)
```

# FaultLens · Sprint 31 reproducibility report

**Version 0.31.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_31.md) · [ADR 0032](adr/0032-packet.md) · [Settings](../configs/packet.json) · [Results](examples/packet.json) · [Data card](DATA_CARD.md)

## Which packet-loss diagnoses changed?

At ten credits with 20% loss on the original four channels, Sprint 31 corrected the twelve previously missed Checkout and Auth first choices and preserved the eighteen correct ones. The endpoint is localization of the affected service. A rise in socket count or workload cannot establish the cause.

| Group | Sprint 30 | Changed queries with old scoring | New scoring with backups withheld | Sprint 31 as recorded |
| --- | ---: | ---: | ---: | ---: |
| Checkout packet loss | 9/15 | 13/15 | 14/15 | 15/15 |
| Auth packet loss | 9/15 | 9/15 | 13/15 | 15/15 |
| All packet loss | 18/30 | 22/30 | 27/30 | 30/30 |
| All faults | 257/300 | 263/300 | 268/300 | 271/300 |

The [policy](../src/faultlens/packet.py) keeps the first eight purchases and the Sprint 30 guard. With weak CPU changes and a paid miss, it can redirect query nine or ten. It can also use a span already bought by query eight. Four Checkout corrections came from checking the hub call gap, one from checking the hub span after a leaf burst and one from workload after both gap requests failed. Four Auth corrections used sparse-service spans when CPU was missing. The other two used socket increases after missing spans. Two Checkout memory diagnoses also improved. No correct first choice regressed at any tested cap or condition.

The [adapter](../src/faultlens/graph_data.py) offers two paid metrics to all services in the expanded catalogue. Availability follows the recordings for these two metrics in the primary run. The four existing channels keep their exact masks. Six socket and three workload requests replaced other tenth purchases in the primary comparison. Missing replies still cost one credit. With all backup responses withheld, 27/30 targets and 268/300 overall remain correct. With 20% independent additional backup loss, the **conditional expectation** is 29.4/30 and 270.4/300. Each path has at most one such purchase at its end, so a weighted average of the two observed outcomes suffices.

## Paired results by query cap

Each cell reports correct first choices for Sprint 30 → Sprint 31. The same 30 validation and 30 inspected calibration incidents appear in every condition. Random losses repeat each incident under five masks.

| Condition | Observations | Cap 8 | Cap 9 | Cap 10 |
| --- | ---: | ---: | ---: | ---: |
| Recorded | 60 | 57 → 57 | 60 → 60 | 60 → 60 |
| No graph | 60 | 57 → 57 | 60 → 60 | 60 → 60 |
| 50% edge loss probability | 300 | 285 → 285 | 300 → 300 | 300 → 300 |
| No current traces or graph | 60 | 52 → 52 | 52 → 52 | 52 → 54 |
| Hub CPU missing | 60 | 50 → 50 | 55 → 55 | 55 → 55 |
| 20% channel loss probability | 300 | 234 → 238 | 251 → 259 | 257 → 271 |
| Channel and edge loss | 300 | 234 → 238 | 251 → 259 | 257 → 271 |

With channel loss, the two arms spent 2,335, 2,591 and 2,846 credits each at the three caps. The ninth purchase added 21 hits and the tenth added 12, with zero reversals from correct to wrong. At ten, unavailable replies stayed at 594 and returned bytes fell from 867,982 to 867,422. The optional conflict check withheld four correct Train diagnoses, leaving 267 correct, 29 wrong and four unanswered.

At ten under channel loss, Online Boutique rose from 128/150 to 136/150 and Train Ticket from 129/150 to 135/150. The validation cohort rose from 127/150 to 139/150 and calibration from 130/150 to 132/150. The paired 95% bootstrap intervals for the gains were 0 to 20 and 0 to 4 percentage points respectively. The [evaluator](../src/faultlens/packet_eval.py) averages repeats and masks within each of ten service and fault groups per split and resamples groups 2,000 times. Both descriptive intervals include zero.

**Limits.** The target observations repeat six validation incidents under five masks. Development pilots informed these rules before the protocol was committed at `3b560ae`. Calibration contains different faults. The release test remains sealed. Under complete loss of current traces and graph, the two target groups improved from 2/6 to 4/6, still missing two Checkout incidents. Of 29 remaining errors under random channel loss, eight involve Email (five CPU and three socket). Investigate those misses and evaluate on independent groups before claiming generalization.

## Reproduction and verification

From the existing locked environment and 301 pinned files (2,126,469,467 bytes), run the following commands. For the first download see the [README](../README.md#reproduce-the-rcaeval-comparisons).

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli packet | Out-Null
python -m pytest -q tests/test_packet.py -x --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint31-offline.xml
python -m pytest -q checks/test_guard_public.py --tb=short --junitxml=artifacts/sprint31-prior.xml
```

The source benchmark took 181.91 s including 179.33 s of replay. It reproduced 3,420 Sprint 30 control views. Across 1,440 paired acquisitions per policy, 38 paths changed. Each arm spent 12,122 credits. Unavailable replies rose from 1,985 to 1,988. The expanded policy made 12 socket and six workload purchases. Replaying all 18 affected paths with both backups masked at the broker retained the first nine receipts and matched all 18 withheld outcomes at a cost of 180 credits in this separate check.

Ruff lint and formatting passed. mypy checked 131 files. The [focused tests](../tests/test_packet.py) passed 27/27 in 3.76 s, the offline suite 542/542 in 13.23 s and the Sprint 30 public regression 1/1 in 171.81 s.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\packet-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/packet-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_packet_public.py --tb=short --junitxml=artifacts/sprint31-wheel.xml
```

The isolated wheel passed the dependency and demo checks and 543/543 tests in 192.59 s, including the [public packet audit](../checks/test_packet_public.py). There were **544 distinct passing tests** across the runs. The wheel benchmark took 172.85 s. All 43 manifest file hashes matched between source and wheel. The evaluation SHA-256 was `81891e77cab7793c2e3cda7e2178ba05ac9a2ef67fc151a586500992f404b5e4`. Manual CI with `transfer_data` includes the public audit.

A separate seeded sweep verified matching prefixes and no duplicate purchases in 600 synthetic replays.

```python
from random import Random
from tests.test_packet import run
from faultlens.contracts import PACKET_FEATURES
rng = Random(3107)
for i in range(100):
    values = {(j,f): rng.choice([None,None,1,1,1,2,3,8,120])
              for j in range(7) for f in PACKET_FEATURES}
    for hub in (True, False):
        previous = ()
        for cap in (8,9,10):
            e = run(values, hub=hub, cap=cap, offset=i*7)
            assert e.evidence[:len(previous)] == previous
            assert len({(r.query.service_id,r.query.feature) for r in e.evidence}) == len(e.evidence)
            previous = e.evidence
print("600 replay checks passed")
```

# FaultLens · Sprint 30 reproducibility report

**Version 0.30.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_30.md) · [ADR 0031](adr/0031-guard.md) · [Settings](../configs/guard.json) · [Results](examples/guard.json) · [Data card](DATA_CARD.md)

## Did the tenth query spoil any correct first choices?

**None of the 251 correct first choices at nine credits under channel loss became wrong at ten.** Six wrong answers became correct. Sprint 29 had gained three and lost seven. Its 247/300 at ten improved to 257/300 (82.3% to 85.7%, a gain of 3.33 percentage points before rounding). The [guard](../src/faultlens/guard.py) left all three previous corrections intact. All seven conditions had zero correct-to-wrong transitions from nine to ten in this replay.

| Condition | Cases × masks | Sprint 30 at 8 | Sprint 30 at 9 | Sprint 29 at 10 | New purchases alone at 10 | Sprint 30 at 10 | Gains / losses from 9 to 10 in Sprint 29 → 30 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Recorded | 60 × 1 | 57 | 60 | 60 | 60 | 60 | 0 / 0 → 0 / 0 |
| No graph | 60 × 1 | 57 | 60 | 59 | 59 | 60 | 0 / 1 → 0 / 0 |
| 50% edge loss probability | 60 × 5 | 285 | 300 | 298 | 298 | 300 | 0 / 2 → 0 / 0 |
| No traces or graph | 60 × 1 | 52 | 52 | 52 | 52 | 52 | 0 / 0 → 0 / 0 |
| Hub CPU missing | 60 × 1 | 50 | 55 | 52 | 52 | 55 | 0 / 3 → 0 / 0 |
| 20% channel loss probability | 60 × 5 | 234 | 251 | 247 | 250 | 257 | 3 / 7 → 6 / 0 |
| Channel and edge loss | 60 × 5 | 234 | 251 | 245 | 248 | 257 | 3 / 9 → 6 / 0 |

Both policies had the same top-1 counts at eight and nine. The final candidate lost no correct first choices against Sprint 29 at any cap. Ties count as misses. The counts are forced rankings. The optional conflict check at ten under channel loss returned 253 correct, 43 wrong and four unanswered. With complete telemetry it returned 58 correct and two unanswered. The table counts each graph variant separately for scoring only.

## What happened to Order memory incidents?

The three validation incidents each appear under five channel masks. Order was the historical relay in these cases. At eight and nine credits both arms found 12/15. At ten Sprint 29 found 10/15, changing the purchases found 13/15 and adding the ranking check found **15/15**. All five previous misses had missing Order CPU.

| Draws | Evidence available under the new policy | Result at ten |
| --- | --- | --- |
| 2801 and 2819, first incident | Order span median grew from 6.32 to 49.56 ms. The latency ratio was 1.78. | Moving the span to query nine allowed a latency check at ten. Both runs recovered. |
| 2801 and 2819, second incident | The relay span rose nearly eightfold. The competing downstream gap peaked at 266 ms with a median of 3.05 ms. | Both runs retained the correct relay diagnosis. |
| 2833, third incident | The span purchase returned no data. The incoming gap then peaked at 600 ms from a 3.52 ms baseline. | The alternative tenth query found Order. |

In the primary condition the guard also prevented three Recommendation disk and two Checkout memory reversals. Each was driven by a competing gap peak. In the other scenarios a quiet caller reading helped distinguish a shared wait from a separate delay even without its edge. A weak competing span no longer displaced one Travel disk diagnosis under missing hub CPU. A real independent delay could still be suppressed. Service localization alone does not identify a memory failure mechanism.

## Cost, uncertainty and remaining errors

- The [runner](../src/faultlens/guard_eval.py) matched all 3,420 Sprint 29 control views pinned in commit `492ca81`. Each arm used 1,440 broker trajectories and 12,122 credits, including 1,984 versus 1,985 unavailable purchases. Twelve trajectories changed across the caps. The first eight purchases always matched. The two candidate rankings share every purchase.
- Under channel loss, both arms used 2,335, 2,591 and 2,846 queries at the three caps. The last step spent 255 extra credits for six net corrections. At ten both arms had 594 unavailable responses. Returned bytes increased from 867,818 to 867,982. Retaining a prior ranking never refunds the last purchase.
- Train Ticket improved from 124/150 to 129/150 and Online Boutique from 123/150 to 128/150. Validation improved from 122/150 to 127/150 and inspected calibration from 125/150 to 130/150. The paired 95% intervals for the gain were 0 to 10 and 0 to 8 percentage points respectively. Both include zero. Within each split we averaged repeated masks and repetitions within each of ten service/fault groups and resampled the groups 2,000 times.
- The five masks reuse 60 incidents. The exploratory six-trajectory validation pilot cost 60 separate credits and influenced the design before the comparison was locked. The release test remains sealed. No model or confidence estimates were refitted.
- Of 43 remaining misses at ten under channel loss, Checkout and Auth packet loss accounted for six each. A next experiment could compare alternative paid network evidence when direct timing channels are missing.

## Reproduction

Run from the repository root in the [locked environments](../README.md#reproduce-the-rcaeval-comparisons). The data cache contains 301 verified files totalling 2,126,469,467 bytes. The CI workflow runs the offline checks on pull requests. Its manual `transfer_data` option adds the public replays.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli guard | Out-Null
python -m pytest -q tests/test_guard.py --tb=short -x
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint30-offline.xml
python -m pytest -q checks/test_recovery_public.py --tb=short --junitxml=artifacts/sprint30-prior.xml
```

Ruff and formatting passed. Mypy checked 127 files. The 30 [focused tests](../tests/test_guard.py) passed in 4.67 s. All 515 offline tests passed in 16.31 s. The Sprint 29 public regression passed. A long interruption affected the source run and prior audit, which recorded 33,331.77 s and 33,345.36 s of elapsed time. Neither duration estimates active compute time.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\guard-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/guard-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_guard_public.py --tb=short --junitxml=artifacts/sprint30-wheel.xml
```

The first wheel run passed 515 offline tests before the public replay failed with incomplete temporal acquisition. Three history requests were rejected at the broker deadline. We repeated the tests using the same installed wheel and unchanged limits. The retry passed **516 tests in 174.52 s**. The uninterrupted cached benchmark itself took **156.60 s**, including 154.56 s for replay and histories. All 43 tracked output hashes matched between source and wheel. Both dependency checks and the demo passed. Across the runs **517 distinct tests passed**.

All 43 source manifest file hashes verified. The evaluation SHA-256 was `eb16fdb232c924539bfe69bd4ac2a2d6bf0b69b71ff241ff33078106a980bc35`. The [public audit](../checks/test_guard_public.py) verifies paid prefixes, masked channels, costs and transitions. For every retained ranking it checks the order and scores against the independently replayed nine-query run.

An additional deterministic sweep checked 600 synthetic trajectories across 200 sample combinations and three caps. All preserved their earlier purchases, charged exactly once per channel and stayed within budget. This sweep is separate from the pytest count.

```python
from io import BytesIO
from random import Random
from uuid import UUID
from tests.test_guard import broker
from faultlens import guard_eval, recovery
from faultlens.comparison import Schedule
from faultlens.contracts import RE2_FEATURES
cfg = guard_eval.protocol()
rng = Random(3007)
for i in range(200):
    sample = {(j, f): rng.choice([None, None, 1, 1, 2, 4, 7, 150]) for j in range(5) for f in RE2_FEATURES}
    previous = ()
    for cap in (8, 9, 10):
        b = broker(cap, sample, i * 5)
        schedule = Schedule(policy="guard", budget=cap, seed=7)
        e = recovery.acquire(b, UUID(int=6), 0, schedule, b.spec.allowed_service_ids, BytesIO(), cfg)
        assert e.evidence[:len(previous)] == previous
        assert len(e.evidence) == e.cost.queries == e.cost.credits <= cap
        assert len({(r.query.service_id, r.query.feature) for r in e.evidence}) == len(e.evidence)
        previous = e.evidence
print("600 synthetic trajectories verified")
```

# FaultLens · Sprint 29 reproducibility report

**Version 0.29.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_29.md) · [ADR 0030](adr/0030-recovery.md) · [Settings](../configs/recovery.json) · [Results](examples/recovery.json) · [Data card](DATA_CARD.md)

## What changed after a paid miss?

**At ten credits under 20% channel loss the [new policy](../src/faultlens/recovery.py) gained 33 correct first choices at unchanged query cost.** The [runner](../src/faultlens/recovery_eval.py) reproduced all 3,420 prior views pinned in commit `f4f79a5`. Both brokers acquired the same first six readings and matched through the first unavailable result. When measured CPU changes were weak the candidate could continue latency checks despite missing CPU, check the hub after a downstream burst or switch to metrics after repeated trace failures. Strong CPU paths, early stopping and forced ranking rules stayed fixed.

Each cell gives Sprint 28 → Sprint 29 forced top-1 hits. No first-place ties occurred. The five random masks repeat the same 60 inspected incidents. Graph-only changes reuse purchases within each policy.

| Condition | Cap 8 | Cap 9 | Cap 10 | Gains / losses at 10 | Queries per arm at 10 | Unavailable at 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recorded (60) | 57 → 57 | 60 → 60 | 60 → 60 | 0 / 0 | 460 | 0 → 0 |
| No graph (60) | 57 → 57 | 60 → 60 | 59 → 59 | 0 / 0 | 460 | 0 → 0 |
| Half the edges removed in expectation (300) | 285 → 285 | 300 → 300 | 298 → 298 | 0 / 0 | 2,300 | 0 → 0 |
| No traces or graph (60) | 50 → 52 | 50 → 52 | 50 → 52 | 2 / 0 | 490 | 90 → 72 |
| Hub CPU missing (60) | 41 → 50 | 45 → 55 | 47 → 52 | 6 / 1 | 600 | 60 → 60 |
| 20% channel loss (300) | 202 → 234 | 215 → 251 | 214 → 247 | 35 / 2 | 2,846 | 624 → 594 |
| Random channel and edge loss (300) | 202 → 234 | 215 → 251 | 215 → 245 | 34 / 4 | 2,846 | 624 → 594 |

## Why the primary result improved

At cap ten under channel loss, the two policies took different paths in 117/300 runs. Online Boutique improved from 106 to 123 hits out of 150. Train Ticket improved from 108 to 124. Bytes returned rose from 861,172 to 867,818. Query cost includes missing responses.

| Delay group under channel loss | Sprint 28 | Sprint 29 |
| --- | ---: | ---: |
| Travel | 1/15 | 14/15 |
| Recommendation | 3/15 | 14/15 |
| Product Catalog | 9/15 | 15/15 |
| Train | 10/15 | 12/15 |

Travel disk contributed three further gains. Both losses were one Order memory incident under masks 2801 and 2819. Order CPU was unavailable. The extra hub span displaced the relay latency check. Separately, under missing hub CPU, all three Travel delays and three Recommendation delays improved while one Train delay regressed.

**Nine queries did better than ten under channel loss.** The ninth purchase fixed 17 cases and lost none. The tenth cost 255 additional credits across the cohort and fixed two Currency memory observations and one Travel delay. Seven answers turned wrong after the last downstream gap probe, covering Order memory (two), Checkout memory (two) and Recommendation disk (three). Sprint 28 had gained 12 and lost 13 at the tenth step. A follow-up should test protecting the relay latency check when its CPU is missing and stopping before an unsupported gap probe. The primary cap remains ten.

## Uncertainty and selective decisions

Validation improved from 100/150 to 122/150 (+14.7 percentage points, descriptive 95% interval −2.7 to +39.3). The inspected calibration cohort improved from 114/150 to 125/150 (+7.3 points, 0.0 to +16.0). Each interval resamples ten system-specific service/fault groups 2,000 times after averaging repeats and masks within group. Every paired draw improved, but both intervals include zero. These are development results informed by previous errors. There was no refit or access to the sealed test.

The unchanged synthetic experiment charges six credits per fixture. With a visible edge the forced ranking missed nine local stalls. With the edge hidden it missed nine remote queues. The conflict check withheld both diagnoses in all 18 indistinguishable pairs, giving 54 correct, zero wrong and 36 unanswered (60% coverage). The 54 decisions cover local work and stalls with supporting CPU or latency. Forced ranking still gives 72 correct and 18 wrong. Withholding also suppressed 18 previously correct answers.

At cap ten the optional check withheld two correct Train delays on the recorded cohort (58 correct, zero wrong). Under channel loss it withheld four correct Train delays (243 correct, 53 wrong). With no graph it suppressed one wrong and one correct Train diagnosis. Keep the selective results separate from acquisition gains. In the JSON, unprefixed selective fields apply the same conflict check to control evidence as a diagnostic. Sprint 28 itself used the forced ranking.

## Reproduction

The cached comparison took 239.59 s including 235.52 s for replay and histories. Some checks ran concurrently. Across 1,440 matched acquisition pairs, 398 paths changed. Each arm spent 12,122 credits, with 2,100 versus 1,984 unavailable results. Synthetic fixtures spent 540 separate credits. All 44 manifest file hashes verified. Evaluation SHA-256 was `24466ca53c23dd85693bc1cb4aa2670e48b5f9d740886652326f816a32a383ee`.

Use the [setup instructions](../README.md#reproduce-the-rcaeval-comparisons) for the verified cache and locked environments. The local checks used PowerShell.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli recovery | Out-Null
python -m pytest -q tests/test_recovery.py --tb=short -x
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint29-offline.xml
python -m pytest -q checks/test_resilience_public.py --tb=short --junitxml=artifacts/sprint29-prior.xml
```

Ruff and formatting passed. Mypy checked 123 files. All 30 focused tests passed in 6.21 s. The 485 offline tests passed in 17.16 s and the previous public audit passed in 206.86 s. The [new public audit](../checks/test_recovery_public.py) checks both acquisition ledgers, paid prefixes, masking, coverage at early exit, scores, selective decisions and output hashes. It also runs under manual CI with `transfer_data`.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\recovery-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/recovery-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_recovery_public.py --tb=short --junitxml=artifacts/sprint29-wheel.xml
```

The installed wheel passed **486 tests in 253.44 s** including the full recovery audit. The two runs produced identical aggregate results. Demo and dependency checks passed. **487 distinct tests passed** across all runs.

To inspect the misses by service and fault after scoring, run this Python snippet from the repository root. The second snippet checks every CPU mask with traces present or withheld in the seven-service fixture.

```python
import json
from collections import Counter
from pathlib import Path
from faultlens.graph_data import opaque

labels = {}
for name in ("validation", "confidence"):
    for path in json.loads(Path(f"configs/{name}.json").read_bytes())["files"]:
        if path.endswith("/metrics.parquet"):
            case = path.split("/")[0]
            labels[str(opaque("case", case))] = tuple(case.split("_")[1:3])
rows = json.loads(Path("artifacts/recovery/per_case.json").read_bytes())
part = [r for r in rows if r["scenario"] == "channel-loss" and r["budget"] == 10]
for key in ("stable_top1", "new_stable_top1"):
    print(Counter(labels[r["incident_id"]] for r in part if not r[key]))
```

```python
from itertools import product
from tests.test_recovery import replay, study
cfg = study.protocol()
for leaves, mask in product(range(3), range(256)):
    e = replay(10, leaves, mask, cfg)
    assert e.cost.queries == 10
print('768 synthetic prefix checks passed')
```

All 768 additional mask checks passed. They are separate from the pytest count.

# FaultLens · Sprint 28 reproducibility report

**Version 0.28.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_28.md) · [ADR 0029](adr/0029-resilience.md) · [Settings](../configs/resilience.json) · [Results](examples/resilience.json) · [Data card](DATA_CARD.md)

## What failed under missing evidence?

**The greatest loss came from withholding complete service channels.** At ten credits, top-1 accuracy dropped from 100% to 71.3% across five draws. The new [audit](../src/faultlens/resilience.py) tested the frozen Sprint 26 and 27 rankings on the 30 validation and 30 inspected calibration incidents. All 180 unmasked case/cap controls matched their pinned evidence hashes, ranks and costs. No thresholds were tuned. Training supplied historical profiles only.

| Condition | Sprint 27 at 8 | Sprint 27 at 9 | Sprint 26 at 10 | Sprint 27 at 10 | Queries at 10 | Unavailable at 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recorded | 57/60 | 60/60 | 59/60 | 60/60 | 460 | 0 |
| Half the edges removed in expectation | 285/300 | 300/300 | 295/300 | 298/300 | 2,300 | 0 |
| All current edges hidden | 57/60 | 60/60 | 59/60 | 59/60 | 460 | 0 |
| Current traces and graph hidden | 50/60 | 50/60 | 50/60 | 50/60 | 490 | 90 |
| Hub CPU hidden | 41/60 | 45/60 | 47/60 | 47/60 | 600 | 60 |
| 20% channel loss probability | 202/300 | 215/300 | 216/300 | 214/300 | 2,846 | 624 |
| Random channel and edge loss | 202/300 | 215/300 | 216/300 | 215/300 | 2,846 | 624 |

At eight and nine both versions gave identical top-1 counts. Random rows cover five masks on the same 60 cases. Costs in graph-only rows refer to the underlying purchases, which are reused. Withholding hub CPU disabled early stopping and charged the full ten credits for every case. There were no first-place ties in the public runs. A tie counts as a miss.

## Failure mechanisms

- **Train delay** reverted to the Sprint 26 miss when the current graph was absent. The partial graph preserved the correction in three of five draws. The role history was unchanged.
- **Travel delay** accounted for both extra misses relative to Sprint 26 under channel loss. The same validation incident lost Route CPU in draws 2801 and 2819. Train's incoming gap reached a median of 202 ms. Travel's own span reached 410 ms. The rule penalized Travel and put Train first. One of the two penalties disappeared in the joint outage when the edge was absent. This single change explains 215 versus 214 hits. Dropping edges is not an established improvement.
- **No traces** lost all three Checkout packet losses, three Train delays, two Travel delays, one Auth packet loss and one Travel disk incident at ten. **Missing hub CPU** lost all three Recommendation delays, Travel delays and Travel disk cases, plus four other incidents.
- Under random channel loss, moving from eight to nine corrected 13 errors and lost no correct first choices. From nine to ten, 12 wrong answers became correct and 13 correct answers became wrong. The extra 255 requests reduced total hits by one. This is a comparison across repeated masks.

On the first validation draw (2207), channel masks matched Sprint 24 exactly. Sprint 24, 26 and 27 all gave 23/30 under channel loss at ten, 24/30 under the trace outage, 24/30 without hub CPU and 30/30 as recorded. Across the five draws, channel-loss validation hits ranged from 17 to 23. A single draw would conceal the variation.

## Paired uncertainty and calibration

| Condition at ten | Validation hits | Calibration hits | Calibration NLL | Errors / predictions at ≥90% confidence |
| --- | ---: | ---: | ---: | ---: |
| Recorded | 30/30 | 30/30 | 0.0553 | 0/29 |
| Random edge loss | 150/150 | 148/150 | 0.1333 | 2/143 |
| No graph | 30/30 | 29/30 | 0.2504 | 1/28 |
| No traces | 24/30 | 26/30 | 0.4827 | 1/26 |
| Missing hub CPU | 24/30 | 23/30 | 0.9693 | 2/23 |
| Random channel loss | 100/150 | 114/150 | 0.8070 | 6/111 |
| Both random losses | 101/150 | 114/150 | 0.8098 | 6/110 |

The runner uses Sprint 27's recorded validation temperatures and 5% uniform mixture. Under channel loss, paired changes in top-1 versus recorded were −33.3 percentage points on validation (descriptive 95% interval −52.7 to −16.7) and −24.0 points on calibration (−30.7 to −16.0). Each cohort has ten system-specific service/fault groups. Average the three repeats and five masks within each group and resample groups 2,000 times. Intervals hold the chosen masks and fitted temperatures fixed. Neither cohort is an independent release test.

## Independent delay fixtures

The [fixture generator](../src/faultlens/delay_stress.py) varied delay across 150, 300 and 600 ms and baseline caller span across 8, 12 and 16 ms. Each combination used six purchases. Every scenario ran with and without the directed edge. These are deterministic tests of the terminal ranker, separate from the adaptive policy benchmark.

| Delay source | Sprint 26 with edge | Sprint 27 with edge | Sprint 27 without edge |
| --- | ---: | ---: | ---: |
| Independent work outside outgoing call | 9/9 | 9/9 | 9/9 |
| Remote queue before child span | 0/9 | 9/9 | 0/9 |
| Local stall in outbound interval | 9/9 | 0/9 | 9/9 |
| Local stall with caller CPU rise | 9/9 | 9/9 | 9/9 |
| Local stall with caller latency rise | 9/9 | 9/9 | 9/9 |

The unsupported local stall and the remote queue produce identical observations by design. The visible edge changes which explanation wins. A direct call cannot resolve the ambiguity on its own. A next experiment should compare purchasing independent caller evidence with returning both candidates when the signals are ambiguous. The release test remains sealed.

## Reproduction

Commit `036cf8d` fixed the design before replay. The verified cache took 135.19 s, including 133.50 s for public acquisition and histories. The 1,440 broker trajectories cost 12,122 queries including 2,100 unavailable responses. There were 3,420 scoring views, each comparing both versions. Two passes also rebuilt 4,590 training CPU observations. The 90 synthetic runs consumed 540 separate fixture queries. Missing and failed requests cost their reservation. Cached repeats are free.

All 28 output file hashes verified. The evaluation SHA-256 was `020402bc50a77cd6dde0f37a98bc8070d7bc27268bcfe09387bbbd6c09679f07`. The following commands used existing locked environments. See the [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli resilience | Out-Null
python -m pytest -q tests/test_resilience.py --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint28-offline.xml
python -m pytest -q checks/test_stability_public.py --tb=short --junitxml=artifacts/sprint28-prior.xml
```

Ruff and formatting passed. Mypy checked 119 files. All 17 focused tests passed in 2.41 s. **455 offline tests passed in 8.71 s.** The Sprint 27 public audit passed in 120.77 s. The [Sprint 28 audit](../checks/test_resilience_public.py) recomputes masks, checks charges, missingness and nested evidence, reconstructs graph views and checks probabilities. Manual CI with `transfer_data` includes it.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\resilience-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/resilience-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_resilience_public.py --tb=short --junitxml=artifacts/sprint28-wheel.xml
```

The installed wheel passed **456 tests in 148.47 s** including the new public audit. The demo and dependency checks passed. Across all runs **457 distinct tests passed**. Some checks ran concurrently.

# FaultLens · Sprint 27 reproducibility report

**Version 0.27.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_27.md) · [ADR 0028](adr/0028-stability.md) · [Settings](../configs/stability.json) · [Results](examples/stability.json) · [Data card](DATA_CARD.md)

## What did each additional query change?

The [paired evaluation](../src/faultlens/stability_eval.py) reproduced all 450 Sprint 26 case/cap outcomes and trace hashes. The [scoring rule](../src/faultlens/stability.py) changed two scores in one previously inspected group. At cap ten, Train delay top-1 improved from 2/3 to 3/3. None of the 449 other first choices changed between versions.

| Cohort | Cap | Keep answer at eight | Sprint 26 | Sprint 27 | Queries | Returned bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Training | 8 | 85/90 | 85/90 | 85/90 | 637 | 210,239 |
| Training | 9 | 85/90 | 90/90 | 90/90 | 669 | 219,709 |
| Training | 10 | 85/90 | 90/90 | 90/90 | 700 | 229,532 |
| Validation | 8 | 27/30 | 27/30 | 27/30 | 213 | 70,471 |
| Validation | 9 | 27/30 | 30/30 | 30/30 | 225 | 74,150 |
| Validation | 10 | 27/30 | 30/30 | 30/30 | 237 | 77,900 |
| Calibration | 8 | 30/30 | 30/30 | 30/30 | 207 | 68,827 |
| Calibration | 9 | 30/30 | 30/30 | 30/30 | 215 | 71,178 |
| Calibration | 10 | 30/30 | 29/30 | 30/30 | 223 | 73,624 |

Each trace supplies both rankings. Keeping the answer at eight is a retrospective comparison. The cost columns cover the actual Sprint 26 and 27 acquisitions at each cap. The 150 incidents span different cohorts and recur at every cap.

| Cap change | Extra purchases | No new purchase | Useful changes retained | Correct answers lost, prior → revised |
| --- | ---: | ---: | ---: | ---: |
| 8 → 9 | 52 | 98 | 8/8 | 0 → 0 |
| 9 → 10 | 51 | 99 | 0 of 0 | 1 → 0 |

The eight recoveries include three Checkout delays, one Order delay and one Order loss on training, plus three Checkout losses on validation. Holding the first answer fixed at eight would miss all eight improvements. At nine the combined acquisition count was 1,109. Ten cost 1,160 and yielded the same revised answers. This replay gives no evidence of a benefit from the additional 51 requests.

## Why Train stayed first

In the reversal, the median incoming gap at Train rose from 3.70 to 202.99 ms. Train led at both eight and nine. Query ten measured a median span increase from 13.63 to 618.60 ms on Travel, an observed caller of Train. Travel's CPU median had fallen from 3.72 to 1.84. Its span can reflect time waiting on Train. The original score raised Travel from 1.058 to 4.874, overtaking Train at 3.430.

The rule recorded in `a63395a` allowed the span to close at most half the earlier deficit. Travel reached 2.244. Train stayed first with 94.29% smoothed confidence, replacing a 94.83% wrong prediction for Travel. In the other affected repeat, Train already led and remained first. No extra measurement or service-specific identifier enters the rule. The local decision log ties each adjustment to both evidence IDs.

The rule requires a persistent leader, a strong incoming gap, a pre-alert call edge, and no separate strong caller support. Missing edges, unavailable CPU, weak gap support and independent caller signals leave the original score unchanged. This is a heuristic. It may suppress a genuine caller slowdown in another system.

## Probability comparison

Both methods use validation-only temperatures fitted separately by system and cap with 5% uniform smoothing. At ten both temperatures were 0.25 on each system. The results below pool 30 inspected calibration cases.

| Cap | NLL, prior → revised | Brier, prior → revised | Accepted at 90%, prior → revised | Wrong among accepted, prior → revised |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 0.304725 → 0.304725 | 0.106532 → 0.106532 | 15 → 15 | 0 → 0 |
| 9 | 0.054880 → 0.054880 | 0.003338 → 0.003338 | 29 → 29 | 0 → 0 |
| 10 | 0.250351 → 0.055286 | 0.074806 → 0.003382 | 28 → 29 | 1 → 0 |

At ten, Train Ticket NLL changed by −0.390 (descriptive 95% interval −1.170 to 0.000). Its ten-bin ECE increased from 0.041 to 0.055. Online Boutique was unchanged. The interval resamples five groups 2,000 times with fixed predictions. All gains came from one group that motivated the rule. The release test remains sealed and the earlier conformal thresholds do not transfer. The next task is to test the rule under missing graph edges and independent caller slowdowns on fresh development cases.

## Reproduction

The cached benchmark took 127.63 s with 127.33 s for acquisition and histories. The two scorers shared 3,326 charged requests, including 14 unavailable results. Three passes rebuilt 6,885 historical CPU observations separately. Unavailable and failed requests cost their reservation. Cached repeats are free.

All 16 manifest file hashes verified. The evaluation SHA-256 was `be7eda123a10497d86100727ee7640170e5b6a7ca014d9ff85a03fbf58f377b6`. The following commands used existing locked environments. See the [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli stability | Out-Null
python -m pytest -q tests/test_stability.py --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint27-offline.xml
python -m pytest -q checks/test_corroboration_public.py --tb=short --junitxml=artifacts/sprint27-prior.xml
```

Ruff and formatting passed, and mypy checked 115 files. All 27 focused tests passed in 2.41 s. **438 offline tests passed in 8.38 s.** The Sprint 26 public audit passed in 180.41 s. The [new public audit](../checks/test_stability_public.py) checks the control traces, fit cohorts, evidence supporting each score reduction, costs and probability calculations. Manual CI with `transfer_data` includes this audit.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\stability-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/stability-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_stability_public.py --tb=short --junitxml=artifacts/sprint27-wheel.xml
```

The installed wheel passed **439 tests in 129.06 s** including the new audit. The dependency and demo checks passed. Across all runs **440 distinct tests passed**. Some runs overlapped.

# FaultLens · Sprint 26 reproducibility report

**Version 0.26.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_26.md) · [ADR 0027](adr/0027-corroboration.md) · [Settings](../configs/corroboration.json) · [Results](examples/corroboration.json) · [Data card](DATA_CARD.md)

## Paired localization results

**The new policy recovered all four targeted misses at cap nine.** The [runner](../src/faultlens/corroboration_eval.py) verified 450 prior case/cap controls against the digests recorded in `a0403f4`. Training and validation use the Sprint 24 policy that Sprint 25 retained. Calibration uses Sprint 25's predictions. The first seven purchases or earlier stop matched in every pair. No case lost a correct top-1 answer and no pair changed its query count.

| Cohort | Cap | Prior top-1 | Revised top-1 | Queries per policy | Changed purchases, cases | Returned bytes, prior → revised |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Calibration | 8 | 26/30 | 30/30 | 207 | 4 | 68,688 → 68,827 |
| Calibration | 9 | 26/30 | 30/30 | 215 | 4 | 71,109 → 71,178 |
| Calibration | 10 | 26/30 | 29/30 | 223 | 4 | 73,474 → 73,624 |
| Validation | 8 | 27/30 | 27/30 | 213 | 3 | 70,329 → 70,471 |
| Validation | 9 | 30/30 | 30/30 | 225 | 3 | 74,117 → 74,150 |
| Validation | 10 | 30/30 | 30/30 | 237 | 3 | 77,727 → 77,900 |
| Training | 8 | 85/90 | 85/90 | 637 | 0 | 210,239 → 210,239 |
| Training | 9 | 90/90 | 90/90 | 669 | 0 | 219,709 → 219,709 |
| Training | 10 | 90/90 | 90/90 | 700 | 0 | 229,532 → 229,532 |

The 11 gains across caps represent four distinct incidents. All 30 calibration roots appeared in the revised top three at each cap, up from 27/30. Caps share incidents and the historical roles come from the same two deployments. These are comparisons on previously inspected data with known onset.

## Evidence behind the changes

The [policy](../src/faultlens/corroboration.py) uses opaque historical roles and purchased records. Before changing the schedule, the exploratory pilot compared the target groups with earlier delays. Commit `a0403f4` recorded the rules **after** that inspection and before the paired replay.

- **Product Catalog delay** improved from 0/3 to 3/3 at every cap. If a relay's median latency grows at least 1.5 times and its peak reaches four times baseline, query the unique shared terminal callee. The previous packet-loss rule retains priority. For each Product Catalog delay its latency peak exceeded four times baseline, so the score uses the peak ratio instead of the smaller median ratio. Query nine measured an incoming median gap above 200 ms in each repeat. For the three Recommendation validation delays the child signal stayed weak and the policy checked the relay span instead. All three remained correct.
- **Travel disk** improved from 2/3 to 3/3 at eight and nine and retained 3/3 at ten. On the missed repeat the hub CPU median rose from 1.29 to 2.23 and the peak reached 2.80. The first downstream gap lacked a burst. The policy moved the hub span to query eight and measured a median increase from 12.14 to 36.36 ms. No disk channel or label was supplied to the ranker.
- **Train delay** still failed on one repeat at ten. The incoming median gap rose from 3.70 to 202.99 ms. Train led at eight and nine. Query ten observed Travel's median span grow from 13.63 to 618.60 ms and moved Travel ahead. Smoothing reduced the wrong prediction's confidence from 99.69% to 94.83%. The same ranking error existed in Sprint 25.

## Which change helped confidence?

Each policy fits one temperature on validation for each system and cap. The two policies share T = 0.25 at nine. The uniform mixture gives each of K candidates 0.05/K plus 95% of its scaled probability. Each probability comparison reuses its policy's complete paid ranking. The following figures pool 15 calibration incidents per system.

| Policy at nine | Top-1 | Mean confidence | NLL | Brier | Accepted at 90% | Wrong among accepted |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sprint 25 | 26/30 | 96.88% | 1.945510 | 0.211544 | 28 | 2 |
| Sprint 25 with smoothing | 26/30 | 92.34% | 0.563415 | 0.205677 | 27 | 2 |
| New probes and scoring | 30/30 | 99.33% | 0.006877 | 0.000394 | 30 | 0 |
| New probes, scoring and smoothing | 30/30 | 94.67% | 0.054880 | 0.003338 | 29 | 0 |

Smoothing bounds the loss of an extreme error but leaves the service order intact. It worsened NLL for the revised policy at all three caps. It also mechanically prevents any prediction from reaching 99% confidence. A zero error count at that threshold would hide zero acceptance. At nine the smoothed model is underconfident on these 30 cases. Keep both versions for comparison. There is no basis to promote one on these inspected outcomes.

| System at nine | NLL, prior → combined | ECE, prior → combined | Paired NLL difference and 95% interval |
| --- | ---: | ---: | ---: |
| Online Boutique | 3.780 → 0.054 | 0.167 → 0.052 | −3.726 [−11.270, +0.046] |
| Train Ticket | 0.111 → 0.056 | 0.042 → 0.054 | −0.055 [−0.265, +0.050] |

Intervals use 2,000 bootstrap draws of five service/fault groups per system with predictions fixed. Both include zero. The old conformal thresholds are inapplicable to revised trajectories. Additional independent groups are needed for new calibration and evaluation. The release test stays sealed. A next experiment should examine the Train reversal on development data and distinguish downstream delay from propagated caller latency.

## Reproduction

The cached benchmark took 174.01 s including 173.35 s for replay. Both policies together bought 6,652 measurements, including 28 unavailable responses. Each policy spent 3,326 credits. Three passes rebuilt the historical training snapshots separately, with 6,885 CPU purchases shared by the two policies. Cached repeats are free, and missing or failed requests consume their reservation. The pilot is outside these totals.

All 16 manifest hashes verified. The evaluation SHA-256 was `0d6a2b184158637bc13c1d3022244492001c4cdcbc91406a81b616305605cdef`. The following commands used existing locked environments. See the [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli corroborate | Out-Null
python -m pytest -q tests/test_corroboration.py --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint26-offline.xml
python -m pytest -q checks/test_loss_public.py checks/test_confidence_public.py --tb=short --junitxml=artifacts/sprint26-prior.xml
```

Ruff and formatting passed. Mypy checked 111 files. All 18 focused tests passed in 3.50 s. **411 offline tests passed in 11.25 s.** The Sprint 24 and Sprint 25 public audits passed in 249.68 s. The [new public audit](../checks/test_corroboration_public.py) regenerates the paired replay, checks validation-only temperatures, recalculates probabilities and verifies individual charges, predictions and evidence prefixes. Manual CI with `transfer_data` includes this audit.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\corroboration-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/corroboration-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_corroboration_public.py --tb=short --junitxml=artifacts/sprint26-wheel.xml
```

The installed wheel passed **412 tests in 158.63 s** including the Sprint 26 public audit. Dependency checks and demo comparison passed. Across all runs **414 distinct tests passed**. Some runs overlapped.

# FaultLens · Sprint 25 reproducibility report

**Version 0.25.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_25.md) · [ADR 0026](adr/0026-confidence.md) · [Settings](../configs/confidence.json) · [Results](examples/confidence.json) · [Reliability plot](examples/confidence.svg) · [Data card](DATA_CARD.md)

## What changed on new cases?

**Keep confidence advisory.** At nine, mean NLL increased from 1.382 to 1.946 on the 30 calibration incidents. Brier improved from 0.504 to 0.212. Mean top confidence rose from 44.44% to 96.88% while accuracy stayed at 86.67%. Two extremely confident mistakes explain why the primary measure worsened.

[The evaluation](../src/faultlens/confidence_eval.py) reproduced all 90 recorded validation controls from Sprint 24, including audit hashes, charges, top-1 and top-3. The original validation outcome at nine was 30/30 with 225 queries. The calibration cohort contains different service and fault combinations. Within the new cohort each pair uses the same observations and ordering. The 26/30 outcome applies equally to raw Sprint 24 and scaled Sprint 25.

| System | Cap | Temperature | Top-1 | Queries | NLL raw → scaled | Brier raw → scaled | ECE raw → scaled |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Online Boutique | 8 | 0.9013 | 12/15 | 109 | 1.687 → 1.697 | 0.593 → 0.547 | 0.578 → 0.537 |
| Online Boutique | 9 | 0.25 | 12/15 | 113 | 1.687 → 3.780 | 0.593 → 0.356 | 0.578 → 0.167 |
| Online Boutique | 10 | 0.25 | 12/15 | 117 | 1.688 → 3.781 | 0.593 → 0.356 | 0.578 → 0.166 |
| Train Ticket | 8 | 0.25 | 14/15 | 98 | 1.077 → 0.111 | 0.416 → 0.067 | 0.564 → 0.042 |
| Train Ticket | 9 | 0.25 | 14/15 | 102 | 1.077 → 0.111 | 0.416 → 0.067 | 0.564 → 0.042 |
| Train Ticket | 10 | 0.25 | 14/15 | 106 | 1.059 → 0.420 | 0.457 → 0.149 | 0.597 → 0.084 |

The [scaler](../src/faultlens/confidence.py) minimizes natural-log loss on the validation cohort separately by system and cap. Five temperatures reached the grid minimum. The multiclass Brier score sums squared probability errors over services before averaging incidents. ECE weights absolute gaps between accuracy and mean top confidence by bin count. Ten fixed bins are sparse with 15 incidents. The [plot](examples/confidence.svg) shows occupied bins only.

At nine, the scaled minus raw NLL change was **+2.093** for Online Boutique (95% interval −0.836 to +7.869) and **−0.966** for Train Ticket (−1.168 to −0.748). The Brier changes were −0.237 (−0.361 to −0.033) and −0.349 (−0.428 to −0.270). The descriptive intervals use 2,000 resamples of five service/fault groups with predictions fixed. They omit fit uncertainty. Caps repeat the same incidents.

## Failure analysis at nine

- **Product Catalog delay** accounted for all three Online Boutique misses. The policy bought Product Catalog CPU but no timing channel for it. Recommendation ranked first in every repeat. Two predictions already carried about 98.8% raw confidence. Both exceeded 99.99% after scaling and assigned the true service less than one part in a billion. Their individual log losses exceeded 26.
- **Travel disk** accounted for the Train Ticket miss. Auth ranked first with 59.8% scaled confidence. Travel was in the top three. All four missed cases used the full nine queries.

| Minimum scaled confidence | Cases accepted | Incorrect | Error among accepted |
| ---: | ---: | ---: | ---: |
| 0% | 30 | 4 | 13.33% |
| 90% | 28 | 2 | 7.14% |
| 95% | 27 | 2 | 7.41% |
| 99% | 26 | 2 | 7.69% |

These are retrospective operating points. The runner never stops early based on temperature or set size. No candidate is promoted to a verified diagnosis.

## Conformal prediction

Commit `9a8842c` locked alpha at 0.10 before calibration access. A held group contains all three repeats. For the primary grouped rule, the maximum nonconformity in each of the four fit groups gives rank 5 of 4. The final fit has rank 6 of 5 and resolution 1/6. Both return all candidates. Coverage was 100% in every group with mean sizes 10 and 41 and no empty or singleton sets. The fixed-outcome bootstrap interval collapses to 100% because inclusion is automatic. At least nine exchangeable groups per system would permit a finite threshold at 90%.

The **incident-level diagnostic** still holds out entire groups but fits the threshold on 12 individual scores. Rank 12 of 12 takes the maximum. The final fit uses rank 15 of 15 (resolution 1/16). Within-group dependence prevents a nominal coverage claim.

| System | Cap | Covered | 95% interval | Worst group | Mean size | Empty | Singletons |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Online Boutique | 8, 9, 10 each | 12/15 | 40–100% | 0/3 | 8.13 | 1 | 2 |
| Train Ticket | 8, 9 each | 14/15 | 80–100% | 2/3 | 0.93 | 1 | 14 |
| Train Ticket | 10 | 13/15 | 60–100% | 1/3 | 1.13 | 1 | 11 |

The held-group fits overlap. Only the out-of-fold predictions contributed to those diagnostics. Final thresholds in `bundle.json` have no independent evaluation. The calibration cases have now been inspected. The release test remains sealed. The next step is to investigate the two failure modes on development data and obtain additional independent calibration groups before relying on a rejection threshold.

## Reproduction

The verified local cache took 137.39 s to replay and evaluate, including 137.00 s for histories and acquisition. The two replays rebuilt 4,590 historical CPU observations. Validation consumed 675 credits and calibration 645 across all three caps. All 1,320 requests returned observations. At nine, calibration cost 215 credits and returned 71,109 bytes. Cached repeats are free. Unavailable and failed requests consume their reserved credit.

All 16 manifest file hashes verified. Evaluation SHA-256 was `8050c375786c9410350c3a8ea5854c382f9065b716b802d63b22224a92d5c504`. The following commands used existing locked environments. See the [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli confidence | Out-Null
python -m pytest -q tests/test_confidence.py --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint25-offline.xml
python -m pytest -q checks/test_loss_public.py --tb=short --junitxml=artifacts/sprint25-prior.xml
```

Ruff and formatting passed. Mypy checked 107 files. All 15 focused tests passed in 3.83 s and **393 offline tests passed in 16.18 s**. The Sprint 24 public audit passed in 257.22 s. The package installation, dependency checks and demo comparison passed. The [public audit](../checks/test_confidence_public.py) rebuilds the experiment from the wheel, verifies disjoint groups and training profiles and checks scores, thresholds, charges, evidence hashes and per-case decisions. Manual CI with `transfer_data` includes this audit.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\confidence-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/confidence-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_confidence_public.py --tb=short --junitxml=artifacts/sprint25-wheel.xml
```

The installed wheel passed **394 tests in 153.02 s** including the Sprint 25 public audit. Across all runs **395 distinct tests passed**. Some runs overlapped. An independent grid calculation using the stored Sprint 24 validation logits reproduced all six temperatures.

# FaultLens · Sprint 24 reproducibility report

**Version 0.24.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_24.md) · [ADR 0025](adr/0025-loss.md) · [Settings](../configs/loss.json) · [Results](examples/loss.json) · [Data card](DATA_CARD.md)

## Both targeted diagnoses recovered

- **Auth, validation at nine** improved from 2/3 to 3/3 on packet loss. The missed incident had a pre-alert median span duration of 191 ms, a post-alert median of 209 ms and a peak of 1,210 ms. With weak scores, the [bounded adjustment](../src/faultlens/loss.py) raised Auth from 0.772 to 0.963, ahead of Travel at 0.782. No new observation was required.
- **Product Catalog, training at ten** improved from 2/3 to 3/3 on packet loss, restoring the Sprint 21 result. The new order also bought the incoming gap by query eight in all three cases. The previous strategy reached none of these diagnoses at eight or nine. In the regressed case, the relay's latency peak was more than four times its post-alert median. The shared callee's measured incoming gap peaked at 13.8 seconds.

These service and fault groups were inspected before the experiment. The 30/30 result on recorded validation data is retrospective. Calibration and test telemetry remain sealed. The outcome is the rank of the injected service. The time measurements are indirect indicators and do not prove a network cause.

## What changed the ranking?

Commit `89c92ff` fixed both interventions before the comparison. The [runner](../src/faultlens/loss_eval.py) verified the digest of all 630 previous cases by condition and cap, including acquisition hashes. It scored both query orders twice per incident. The span adjustment uses only observed CPU and sufficiently populated span records. It applies below ln(3) and is bounded by ln(2). The new order uses a unique shared callee from the training profile and paid measurements. The first seven purchases, or the entire shorter prefix, match the control.

| Cohort | Cap | Sprint 23 | Span adjustment only | Query order only | Both | Queries per policy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Validation | 8 | 26/30 | 27/30 | 26/30 | 27/30 | 213 |
| Validation | 9 | 29/30 | 30/30 | 29/30 | 30/30 | 225 |
| Validation | 10 | 29/30 | 30/30 | 29/30 | 30/30 | 237 |
| Training | 8 | 82/90 | 82/90 | 85/90 | 85/90 | 637 |
| Training | 9 | 87/90 | 87/90 | 90/90 | 90/90 | 669 |
| Training | 10 | 89/90 | 89/90 | 90/90 | 90/90 | 700 |

At nine, Train Ticket validation gained 6.67 percentage points [0.00, 20.00] and Online Boutique validation was unchanged. Online Boutique training gained 6.67 points [0.00, 20.00] and Train Ticket training was unchanged. These descriptive 95% intervals resample just five groups per system. All prior correct first choices were preserved, including the six delay corrections from Sprint 23. No pair lost root query coverage or changed the number of purchases.

At nine, the validation run used 225 of 270 possible credits, with 18 correct early exits and 74,117 returned bytes under both policies. This preserves the 16.67% saving relative to fixed nine. Training returned 219,709 bytes under the new policy versus 219,717 before.

## Missing telemetry

Each cell gives Sprint 23 → Sprint 24 correct first choices out of the same 30 validation incidents. Each mask is held constant across the two policies.

| Condition | Cap 8 | Cap 9 | Cap 10 | Queries at nine |
| --- | ---: | ---: | ---: | ---: |
| No current traces | 24 → 24 | 24 → 24 | 24 → 24 | 237 |
| Hub CPU missing | 21 → 21 | 24 → 24 | 24 → 24 | 270 |
| Random channel loss | 20 → 21 | 22 → 23 | 22 → 23 | 257 |

The random mask retained enough evidence to correct one more Auth loss. This is one realization per incident. Without traces the new span score has no observations. Removing hub CPU disables early stopping. No result under these outages establishes robustness to other patterns of missing data.

## Reproduction

The cached comparison took 149.38 s including 148.17 s for histories and acquisition. Two acquisition policies produced 1,260 trajectories and 2,520 terminal predictions. Evaluation cost 9,946 queries (4,973 per policy) plus 4,590 history purchases. Unavailable results consumed 822 credits. There were no provider failures or abstentions. Cached repeats are free and provider failures consume their reservation. These are offline retrieval costs at known onset.

All 19 output hashes verified. Evaluation SHA-256 was `d37a5fee408ce58ba33346e22bae2b46beee2115d410fb7ed851fe77ee49f7f7`. The following commands used existing locked environments and the verified cache. See the [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli loss | Out-Null
python -m pytest -q tests/test_loss.py --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint24-offline.xml
python -m pytest -q checks/test_validation_public.py checks/test_latency_public.py --tb=short --junitxml=artifacts/sprint24-prior.xml
```

All 14 focused tests passed in 2.77 s. Ruff passed, 103 files were already formatted, mypy checked 103 files and **378 offline tests passed in 9.00 s**. The Sprint 22 and 23 public audits passed in 292.75 s. The installed wheel matched the source files and the demo reference. Its [public audit](../checks/test_loss_public.py) reproduced the aggregate, checked historical links, evidence prefixes, costs, stop decisions and both rankings. Including that audit, **379 tests passed in 164.59 s** on the wheel. There were **381 distinct passing tests** across runs. Some checks ran concurrently. The manual CI option `transfer_data` includes the new public audit.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\loss-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/loss-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_loss_public.py --tb=short --junitxml=artifacts/sprint24-wheel.xml
```

**Next step** — Freeze a candidate policy and define the uncertainty evaluation before accessing calibration. The two small, inspected failure groups cannot establish reliability on new incidents.

# FaultLens · Sprint 23 reproducibility report

**Version 0.23.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_23.md) · [ADR 0024](adr/0024-latency.md) · [Settings](../configs/latency.json) · [Results](examples/latency.json) · [Data card](DATA_CARD.md)

## Earlier latency checks recovered all six target delays

**At a cap of nine the earlier probes recovered three Recommendation delays and three Travel delays.** Online Boutique improved from 12/15 to 15/15 and Train Ticket from 11/15 to 14/15. The only remaining miss on recorded validation telemetry was an Auth packet loss. Auth ranked second. Top-3 increased from 27/30 to 30/30.

Both arms used 225 queries (7.5 per incident), saving 16.67% against a fixed nine. The 18 early exits were correct in both arms. Returned data increased from 73,803 to 74,117 bytes. Broker input rose from 3,290,188 to 3,326,977 bytes. The top-1 gain in each system was 20 percentage points with a descriptive 95% interval of [0, 60] from resampling five groups. All three gains per system belong to one configuration.

The six validation delays and their previously missed signals **informed the design**. The exploratory pilot first paid for 1,080 training observations and then 360 validation observations. It used prior training histories. Commit `fcff235` recorded the policy after this inspection and before the matched replay. These results do not estimate accuracy on unseen cases. Calibration and test remain sealed.

## Which purchases changed?

The [selector](../src/faultlens/latency.py) uses the first six acquired observations. Missing initial CPU evidence or a direct CPU score at least ln(3) leaves the old order intact. The ranking and stopping rules are unchanged.

- In Online Boutique the relay's latency-90 moved to slot seven on weak evidence. A doubling or missing value triggered a completed-span check at eight. The second extra leaf CPU can move to nine or ten. Three recorded validation incidents had only six CPU channels by nine, compared with seven before. No injected root lost coverage in this sample. An unmeasured leaf could still matter in another incident.
- In Train Ticket a sustained downstream call gap and a burst triggered a hub gap check at eight. A shared burst led to hub latency at nine and a span at ten. The existing score already discounts the first burst when the hub also shows one. These are delay indicators, not causal proof.

## Matched cost and accuracy

The [runner](../src/faultlens/latency_eval.py) reproduced all 270 Sprint 21 training controls and 360 Sprint 22 validation controls including audit hashes. Each of the 630 pairs used the same query count in both arms. The table compares correct first choices at each cap. Parentheses give total queries per arm.

| Cohort and condition | Cap 8 | Cap 9 | Cap 10 |
| --- | ---: | ---: | ---: |
| Training, 90 incidents | 82 → 82 (637) | 87 → 87 (669) | 90 → 89 (700) |
| Validation, 30 incidents | 20 → 26 (213) | 23 → 29 (225) | 24 → 29 (237) |
| Validation without traces | 21 → 24 (225) | 21 → 24 (237) | 21 → 24 (249) |
| Validation without hub CPU | 21 → 21 (240) | 24 → 24 (270) | 24 → 24 (300) |
| Validation with 20% channel loss probability | 19 → 20 (232) | 21 → 22 (257) | 21 → 22 (282) |

All previously correct validation diagnoses survived. Without traces the three Recommendation corrections remained. With random channel loss only one remained. Without hub CPU the policy kept the original order. Masks reuse the same incidents and one seeded random realization.

**Training regression** — One Product Catalog packet loss moved out of first place at ten. A large relay latency rise triggered the span check. The last slot went to the quiet leaf instead of Product Catalog's incoming gap. Training top-3 declined by one at each cap. This trade-off warrants checking downstream delays before adopting the change.

## Reproduction

The cached run took 146.81 s including 146.05 s for history and acquisition. The 1,260 trajectories used 9,946 purchases, split evenly between arms. Within each arm, training cost 2,006 and validation cost 2,967 across all caps and conditions. Rebuilding both sets of training histories used 4,590 additional requests. Neither comparison arm had access to the pilot. Unavailable results cost one credit each (830 purchases). There were no failed calls or abstentions. Failed provider calls consume their reservation and cached repeats are free. These counts exclude instrumentation and offline file reads.

All 19 manifest file hashes verified. The evaluation SHA-256 was `a351d705085ba9186d64b06c13c5ff8533bc666f9b31acffa04409f3e93c2c33`. The commands below used the existing locked environments and cache. See the [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli latency | Out-Null
python -m pytest -q tests/test_latency.py --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint23-offline.xml
python -m pytest -q checks/test_validation_public.py checks/test_stopping_public.py --tb=short --junitxml=artifacts/sprint23-prior.xml
```

All 11 focused tests passed in 2.92 s. Ruff passed, 99 files were already formatted, mypy checked 99 files and **364 offline tests passed in 8.73 s**. Both prior public audits passed in 154.42 s. The installed wheel matched the sources and demo reference. Its [public audit](../checks/test_latency_public.py) reproduced the aggregate byte for byte in a 152.44 s replay and checked the separate pilot digests, action ordering, ledgers, scores and stopping decisions. Including that audit, **365 tests passed in 234.41 s** on the wheel. There were **367 distinct passing tests** across runs. Timings include concurrent work. The manual CI option `transfer_data` includes the public audits.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\latency-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/latency-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_latency_public.py --tb=short --junitxml=artifacts/sprint23-wheel.xml
```

### Cross-platform boundary check

The first Linux CI run exposed a rounding difference between ln(3) and log1p(2) at exactly two units of CPU change. The new selector now uses log1p on both sides of that comparison. The threshold is unchanged. The synthetic test covers equality and a value just below it. We rechecked all 630 candidate prefixes. The 474 with complete initial CPU evidence contained no exact boundary and both formulas selected the same branches. The other 156 had missing initial CPU evidence. All 364 local offline tests passed again in 8.63 s, along with Ruff and mypy.

```powershell
python -m pytest -q --tb=short --junitxml=artifacts/sprint23-boundary.xml
python -W error::RuntimeWarning -m faultlens.cli latency --out artifacts/latency-boundary | Out-Null
if ((Get-FileHash artifacts/latency-boundary/eval.json).Hash -ne (Get-FileHash docs/examples/latency.json).Hash) {throw 'aggregate mismatch'}
```

**Next step** — Check how to distinguish relay delays from slow downstream calls in training and investigate the Auth packet loss. Keep future assessments on this validation cohort explicitly exploratory.

# FaultLens · Sprint 22 reproducibility report

**Version 0.22.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_22.md) · [ADR 0023](adr/0023-validation.md) · [Settings and file pins](../configs/validation.json) · [Results](examples/validation.json) · [Data card](DATA_CARD.md)

## Did early stopping lose a correct diagnosis?

**No matched top-1 losses occurred in the 30 validation cases under any of the four conditions or three caps.** At the prespecified cap of nine on recorded telemetry, the policy saved 45 of 270 requests (16.67%). All 18 early diagnoses were correct. Seven of the twelve cases that used all nine queries were wrong under both policies. The faulty service was queried in all 30 cases. Returned bytes fell from 87,125 to 73,803 (15.29%). Broker input fell from 3,803,854 to 3,290,188 bytes.

Both [prespecified checks](adr/0023-validation.md) passed. The primary check required lower total cost with zero matched losses. The stress check required no incremental losses at nine and no premature stops without the mandatory CPU data. Neither check sets an absolute accuracy floor.

| System at nine | Fixed → adaptive queries | Mean change [95%] | Fixed → adaptive top-1 | Adaptive top-3 | Early stops |
| --- | ---: | ---: | ---: | ---: | ---: |
| Online Boutique | 135 → 117 | −1.20 [−2.00, −0.40] | 12 → 12 | 15/15 | 9 |
| Train Ticket | 135 → 108 | −1.80 [−3.00, −0.60] | 11 → 11 | 12/15 | 9 |

Each interval resamples five service and fault groups within one system. The observed paired top-1 differences were all zero. These few groups cannot rule out harm on future incidents.

## Where accuracy fell

Sprint 21 training scored 87/90 at nine with 17.41% fewer purchases. Validation scored 23/30 at nine with 16.67% fewer purchases. At ten, the earlier 90/90 became 24/30. Service and fault combinations differ, and every validation incident uses a common profile from all 45 training snapshots in its system. The training study had 36 snapshots per held-root profile. The comparison across splits is descriptive.

At nine, the three Recommendation delays and three Travel delays received only CPU queries on the injected service. Recommendation ranked second or third and Travel fourth or fifth. The other miss was an Auth packet loss. Auth ranked second behind Travel despite CPU and span purchases. Moving from eight to nine corrected three Checkout packet losses. Ten recovered one Travel delay. Neither change came from early stopping.

## Missing telemetry

Each row reuses the same 30 cases. Both arms had identical top-1 correctness per case at the matched cap. Top-3, mean reciprocal rank (MRR), early stops and unavailable purchases refer to the adaptive arm. All unavailable purchases cost one credit. Fixed cost equals 30 times the cap.

| Condition | Cap | Queries | Saved | Early | Unavailable | Top-1 | Top-3 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| As recorded | 8 | 213 | 11.25% | 18 | 0 | 20 | 25 | 0.771 |
| As recorded | 9 | 225 | 16.67% | 18 | 0 | 23 | 27 | 0.851 |
| As recorded | 10 | 237 | 21.00% | 18 | 0 | 24 | 29 | 0.869 |
| No traces | 8 | 225 | 6.25% | 12 | 38 | 21 | 27 | 0.809 |
| No traces | 9 | 237 | 12.22% | 18 | 50 | 21 | 27 | 0.809 |
| No traces | 10 | 249 | 17.00% | 18 | 57 | 21 | 27 | 0.809 |
| Hub CPU missing | 8 | 240 | 0.00% | 0 | 30 | 21 | 24 | 0.760 |
| Hub CPU missing | 9 | 270 | 0.00% | 0 | 30 | 24 | 27 | 0.847 |
| Hub CPU missing | 10 | 300 | 0.00% | 0 | 30 | 24 | 26 | 0.833 |
| Random channel loss | 8 | 232 | 3.33% | 5 | 51 | 19 | 25 | 0.745 |
| Random channel loss | 9 | 257 | 4.81% | 5 | 56 | 21 | 27 | 0.791 |
| Random channel loss | 10 | 282 | 6.00% | 5 | 63 | 21 | 25 | 0.780 |

At nine, removing traces cost three Checkout loss diagnoses and recovered a Travel delay. Suppressing the hub CPU disabled stopping and corrected one Auth loss. That single reversal gives little evidence about the value of the channel. Random loss cost one Checkout and one Auth diagnosis. Only one mask was sampled per incident.

## Reproduction

Commit `48d5f2c` locked the protocol and checksums before the first validation telemetry download. The [runner](../src/faultlens/validation.py) verifies the frozen policy files, Sprint 21 settings, published aggregate and training histories. The broker removes masked samples before serving either arm. The [public audit](../checks/test_validation_public.py) checks group rotation, fit membership, medians, random masks, costs, raw evidence hashes for missing channels, scores, labels and every stopping decision.

One run used 2,295 training history purchases and 6,207 validation purchases across 720 trajectories (3,240 fixed and 2,967 adaptive). Of these validation purchases, 907 returned unavailable evidence. There were no failed calls or abstentions. Cached repeats are free and failures consume their reservation. These are retrieval counts in offline replay with known onset. Reading files, collecting telemetry and constructing histories are separate costs.

Two cached runs took 66.54 s and 69.35 s (66.02 s and 68.73 s for history and replay). Other checks ran concurrently. Both produced the same aggregate SHA-256 `a2614643e3d7d5291d9b9a131929296db166f67f258522b1ff5b4b5e30760357`. All 15 output checksums verified.

The following commands used existing locked environments and the verified cache. For a fresh checkout use the [download instructions](../README.md#reproduce-the-rcaeval-comparisons).

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli validation | Out-Null
python -m pytest -q tests/test_validation.py --tb=short
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint22-offline.xml
```

Ten focused tests passed in 2.71 s. Ruff passed, 95 files were already formatted, mypy checked 95 files and **353 offline tests passed in 7.38 s**. The installed wheel matched the Python sources and its demo matched the committed example. **355 tests passed in 161.26 s** including the Sprint 21 and 22 public audits. The manual CI option `transfer_data` now includes validation. Default PR checks stay offline.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
$env:PYTHONPATH="$PWD\.venv-check\validation-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/validation-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_validation_public.py checks/test_stopping_public.py --tb=short --junitxml=artifacts/sprint22-wheel.xml
```

**Next step** — Investigate how to allocate latency probes when CPU evidence is weak. Develop alternatives on training data. Any follow-up on these 30 validation incidents is exploratory because their outcomes have been inspected. Keep calibration and test sealed.

# FaultLens · Sprint 21 reproducibility report

**Version 0.21.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_21.md) · [ADR 0022](adr/0022-stopping.md) · [Settings](../configs/stopping.json) · [Results](examples/stopping.json) · [Chart](examples/stopping.svg)

## Primary comparison against Sprint 20

**At a cap of nine, the policy skipped 141 of 810 purchases (17.41%) and preserved all 87 correct first diagnoses.** It stopped early in 58 of 90 incidents. The other three cases remained incorrect. Broker input fell from 11,109,686 to 9,658,642 bytes and returned data from 260,765 to 219,546 bytes (15.81% less).

The [rule](../src/faultlens/stopping.py) checks each new paid record before another purchase. It waits for at least six purchases and the required CPU observations. A unique leader with a CPU score of at least ln(6) needs either a lead of ln(2) or three successive qualifying checks. Missing evidence, ties or weak CPU support reset persistence. Each trace records the checks, reason and unused credits. The [runner](../src/faultlens/stopping_eval.py) verifies that the evidence matches the beginning of a separate fixed run and reproduces the pinned digest of all 270 Sprint 20 controls.

Each row covers 45 incidents. The intervals describe paired changes in queries per incident, resampling five held services per system. Negative changes indicate fewer purchases.

| System | Cap | Fixed → adaptive queries | Adaptive mean | Early stops | Query change [95%] | Fixed → adaptive top-1 | Gains / losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Online Boutique | 8 | 360 → 333 | 7.40 | 27 | −0.60 [−0.80, −0.33] | 39 → 39 | 0 / 0 |
| Online Boutique | 9 | 405 → 351 | 7.80 | 27 | −1.20 [−1.60, −0.67] | 42 → 42 | 0 / 0 |
| Online Boutique | 10 | 450 → 368 | 8.18 | 28 | −1.82 [−2.47, −1.00] | 41 → 45 | 4 / 0 |
| Train Ticket | 8 | 360 → 304 | 6.76 | 28 | −1.24 [−1.56, −0.93] | 43 → 43 | 0 / 0 |
| Train Ticket | 9 | 405 → 318 | 7.07 | 31 | −1.93 [−2.44, −1.40] | 45 → 45 | 0 / 0 |
| Train Ticket | 10 | 450 → 332 | 7.38 | 31 | −2.62 [−3.33, −1.87] | 44 → 45 | 1 / 0 |

## What happened to the tenth query?

With a cap of ten, 57 incidents stopped on the margin and two on persistence. The other 31 used all ten queries. This protected all five correct diagnoses that fixed ten lost relative to fixed nine (two recommendation memory faults, two recommendation socket faults and one Travel memory fault). It retained all three product catalog packet-loss corrections. The top-1 change against fixed ten was +8.89 percentage points [0.00, 26.67] for Online Boutique and +2.22 [0.00, 6.67] for Train Ticket. At eight and nine all paired top-1 changes were zero.

Compared with fixed nine, adaptive ten made three more correct diagnoses with 110 fewer queries (13.58%). Compared with adaptive nine, those three corrections cost 31 extra queries. At ten, returned bytes fell from 287,178 to 228,795 relative to fixed ten.

## Verification and limits

The 540 trajectories and predictions used 2,430 fixed purchases and 2,006 adaptive purchases. Unavailable measurements cost one credit each (26 fixed, 14 adaptive). There were no provider failures or abstentions. Cached repeats are free and failed provider calls consume their reservation. Historical profiles used another 2,295 CPU queries. The offline adapter still reads the files. These savings measure broker traffic and exclude instrumentation, history and benchmark overhead.

The cached comparison took 79.43 s including 79.00 s for histories and replay. The first run took 79.67 s. Other checks ran concurrently. Both aggregates and charts matched byte for byte and all ten final manifest hashes verified. Evaluation SHA-256 was `20b51711f54f4829e2590cfb4005e396d57e92892af3595d0fc02fc9495febbb`.

The following commands used existing locked environments and a verified cache. See [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli stopping | Out-Null
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint21-offline.xml
```

Ruff passed, 92 files were formatted, mypy checked 92 files and **343 offline tests passed in 7.39 s**. The first wheel ran 342 offline tests and the Sprint 20 public audit (343 passed in 93.64 s). We then restricted the rule settings to numeric fields and added a boundary test. The final wheel used a fresh target directory. Its demo matched the committed example and **344 tests passed in 88.80 s** including the [Sprint 21 public audit](../checks/test_stopping_public.py). That audit independently reconstructs the stopping checks, charges and outcomes. The separate Sprint 20 public audit passed again on the final wheel in 97.74 s, bringing the final total to **345 distinct tests**. The manual CI input `transfer_data` enables both public audits.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_coverage_public.py --tb=short --junitxml=artifacts/sprint21-wheel.xml
$env:PYTHONPATH="$PWD\.venv-check\stop-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/stop-wheel .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
python -m faultlens.cli demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_stopping_public.py --tb=short --junitxml=artifacts/sprint21-final.xml
python -m pytest -q checks/test_coverage_public.py --tb=short --junitxml=artifacts/sprint21-control.xml
```

**Next step** — Freeze the rule and acceptance criteria for an independent validation study, including premature stops under missing telemetry. The 90 training cases were previously inspected, each cap reuses them, and the score is uncalibrated. Five service groups per system give limited evidence of generalization. Validation, calibration and test remain sealed. See the [data card](DATA_CARD.md).

# FaultLens · Sprint 20 reproducibility report

**Version 0.20.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_20.md) · [ADR 0021](adr/0021-coverage.md) · [Settings](../configs/coverage.json) · [Results](examples/coverage.json) · [Chart](examples/coverage.svg)

## Email coverage at eight credits

**All nine email incidents were queried and diagnosed correctly.** Sprint 19 Network reached none. Coverage means that the broker accepted a query for the injected service. Top-1 means that service ranked first among all candidates. With the new purchases and the old score, all three disk and all three memory incidents were correct. Scoring short bursts recovered the three loss cases.

The [policy](../src/faultlens/coverage.py) checks for regular terminal callees of the historical hub beyond its first five CPU candidates. In Online Boutique it measured CPU for email and payment in slots six and seven. Slot eight bought the incoming call gap for the lower-load service. Email was selected from historical measurements in every fold. There is no service-name condition. Train Ticket already covered its two regular terminal callees and retained the Network action sequence.

The gap is caller duration outside one nested remote child. A spike requires at least four populated pre-alert seconds and three after onset, a peak above 100 ms and a ratio of at least 32 to the pre-alert median with a 1 ms floor. A spike triggers a check of the hub's incoming gap. If both show spikes, the hub gets priority for the new bonus. The original median-based score remains in place. See the [data card](DATA_CARD.md) for interpretation and limits.

## Equal-cost comparison

The [runner](../src/faultlens/coverage_eval.py) verified the digest of all 270 Sprint 19 Network control rows, including the broker trace hashes and ranking outcomes. The two new scoring runs share the same purchases. The selection column keeps the Sprint 19 score. All hit counts are out of 45. Gains and losses compare the new burst score and policy with Network, paired by incident at the same cost. The 95% intervals resample five held services within each system.

| System | Credits | Network | Selection | Burst | Gains / losses | Top-1 change [95%] in points | Burst top-3 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Online Boutique | 8 | 26 | 36 | 39 | 14 / 1 | +28.89 [0.00, 68.89] | 42 | 0.909 |
| Online Boutique | 9 | 26 | 39 | 42 | 17 / 1 | +35.56 [6.67, 68.89] | 45 | 0.963 |
| Online Boutique | 10 | 29 | 39 | 41 | 16 / 4 | +26.67 [−17.78, 66.67] | 45 | 0.956 |
| Train Ticket | 8 | 43 | 43 | 43 | 0 / 0 | 0.00 [0.00, 0.00] | 45 | 0.970 |
| Train Ticket | 9 | 45 | 45 | 45 | 0 / 0 | 0.00 [0.00, 0.00] | 45 | 1.000 |
| Train Ticket | 10 | 45 | 45 | 44 | 0 / 1 | −2.22 [−6.67, 0.00] | 45 | 0.989 |

At eight and nine, the one regression against Network was a product catalog loss. Query nine recovered three checkout delays relative to eight by checking whether the hub also showed a burst. Query ten recovered all three product catalog losses but displaced four correct recommendation diagnoses (two memory and two socket faults). The ten-credit burst score also displaced one Travel memory diagnosis. Nine was the best observed budget in this grid. The experiment did not test an online stopping rule.

## Selection under incomplete histories

Each of five folds excludes all nine incidents whose injected root is held out. Historical profiles use the other 36 charged pre-alert CPU snapshots and pre-alert call graphs. The benchmark uses seed 7, all 10 Online Boutique and 41 Train Ticket candidates, and 32 seconds on each side of known onset. Both applications' prior training results informed this study. Validation, calibration and test remain sealed.

The sensitivity check independently dropped each directed edge in each historical snapshot with 20% probability and rebuilt the role profiles for 20 seeds. CPU history stayed fixed. The following averages measure how many roots the selected CPU sets would cover. No additional observations were purchased or scored.

| Cohort | Network, intact | Coverage, intact | Network, thinned mean | Coverage, thinned mean |
| --- | ---: | ---: | ---: | ---: |
| Email | 0/9 | 9/9 | 0.0/9 | 8.1/9 |
| Online Boutique | 36/45 | 45/45 | 35.1/45 | 43.2/45 |
| Train Ticket | 45/45 | 45/45 | 38.7/45 | 38.7/45 |

Email stayed in the selected CPU set for all nine failures in 18 runs and disappeared in two. These runs reuse incidents. They do not establish out-of-sample performance. Stable service roles can identify particular services on a known deployment.

## Cost and local verification

The final cached run took 95.75 s including 92.19 s for histories and acquisition. The initial run took 92.66 s. Both produced the same aggregate and chart. Timing excludes interpreter startup and final manifest creation. Other checks ran concurrently. Each run used 2,295 historical CPU queries plus 4,860 evaluation queries for 540 trajectories and 810 predictions. There were no provider failures or abstentions. Missing results cost one credit. Cached repeats are free and failed provider calls consume their reservation.

| System | Credits | Distinct services per replay | Gap queries | Unavailable purchases | Returned bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Online Boutique | 8 | 7 | 45 | 1 | 119,526 |
| Online Boutique | 9 | 7 | 90 | 2 | 132,935 |
| Online Boutique | 10 | 7 | 132 | 3 | 146,108 |
| Train Ticket | 8 | 5 | 20 | 5 | 114,842 |
| Train Ticket | 9 | 5 | 55 | 7 | 127,830 |
| Train Ticket | 10 | 5 | 90 | 8 | 141,070 |

The table counts purchases once for the new policy. All ten manifest entries verified. The evaluation SHA-256 was `d9b4581621563f41a1fc4abf2debbee3f0a5fe4dad1c0a05c285378451424cb1`. Use the [download instructions](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout. The following commands used existing locked environments and the verified cache.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli coverage | Out-Null
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint20-offline.xml
```

Ruff checks and formatting passed. Mypy passed on 88 files. The editable suite passed 329 offline tests in 9.84 s. The installed wheel passed dependency checks, the demo comparison and 330 tests in 111.65 s, including the Sprint 19 public replay. The [Sprint 20 public audit](../checks/test_coverage_public.py) passed in 96.28 s. It reconstructed the historical roles, checked paid actions, verified gap statistics for the email loss incidents against raw spans and recomputed both scoring variants. There were 331 distinct passing tests across runs. Other public suites were not rerun.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_network_public.py --tb=short --junitxml=artifacts/sprint20-wheel.xml
python -m pytest -q checks/test_coverage_public.py --tb=short --junitxml=artifacts/sprint20-coverage.xml
```

**Next experiment.** Test a stopping rule using paid evidence to avoid displacing correct diagnoses. Evaluate coverage of services missing from the historical graph before opening an independent partition.

# FaultLens · Sprint 19 reproducibility report

**Version 0.19.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_19.md) · [ADR 0020](adr/0020-network.md) · [Protocol](../configs/network.json) · [Results](examples/network.json) · [Chart](examples/network.svg)

## Four recovered packet-loss diagnoses

At eight credits, the [Network policy](../src/faultlens/network.py) ranked the failing service first in **6/6 Route and Train loss incidents**, up from 2/6 with Sprint 18 Relay. Both reached the faulty service in all six. Both policies ranked Travel and Auth first in all nine of their respective incidents. Network lost two Order diagnoses (delay and loss), reducing Order from 9/9 to 7/9. At nine credits, buying the missing relay span restored both. The overall 45/45 at nine and ten is exploratory. Inspection of the Train Ticket loss traces informed the policy.

The metrics contained socket counts but no direct packet-loss counter. A trace query measures the difference between a completed caller span and its single nested remote child. Larger gaps can also reflect queuing, serialization, client work and instrumentation overhead. Each receiving service's per-second maximum becomes available at the end of that second. See the [data card](DATA_CARD.md) for filters and missingness.

| Injected service | Repetition | Median before (ms) | Median after (ms) | Peak after (ms) |
| --- | ---: | ---: | ---: | ---: |
| Route | 1 | 3.852 | 11.446 | 1,008.437 |
| Route | 2 | 2.529 | 15.288 | 1,033.410 |
| Route | 3 | 3.230 | 20.917 | 1,062.614 |
| Train | 1 | 3.4505 | 19.626 | 1,020.440 |
| Train | 2 | 3.3625 | 6.338 | 1,024.979 |
| Train | 3 | 3.7555 | 19.734 | 1,237.204 |

These summaries come from the ten-credit purchases. Train repetition one already ranked first at eight without a gap query. The other five target incidents bought both gaps early. The [public audit](../checks/test_network_public.py) independently joined the raw spans in Python for all six cases.

## Matched controls and transfer

The [runner](../src/faultlens/network_eval.py) recreated both charged CPU histories from pinned RE2 training data. Five local role profiles per system each exclude all nine incidents with one held root. Each uses only the other 36 pre-alert graphs and pre-alert CPU medians. The held service remains a candidate throughout. The policy receives roles and paid evidence. The evaluator uses labels to form groups and measure outcomes. All 41 Train Ticket and 10 Online Boutique services remain eligible. Each replay uses seed 7, known onset and 32 seconds on each side. Validation, calibration and test remain sealed.

For Train Ticket the eight-query control matched the Sprint 18 digest of the 45 sorted tuples of incident ID, audit hash, top-1, top-3 and reciprocal rank from the seed-7 Relay rows. The other controls use Relay's rule with additional adaptive purchases or a different deployment. Both policies share their first six purchases. When CPU and sparse span evidence are weak, Network moves gap probes for roles four and five into slots seven and eight. Otherwise they follow the two Relay purchases. This happened early in 10/45 Train Ticket and 18/45 Online Boutique cases.

Each count is out of 45. The ablation uses the Network purchases with gap scoring disabled. For each policy pair, gains and losses compare Network with Relay. Percentage-point changes use descriptive 95% bootstrap intervals across five held services. Each incident appears once at each budget per policy.

| System | Credits | Relay | Ablation | Network | Gains / losses | Change [95%] | Network top-3 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Train Ticket | 8 | 41 | 38 | 43 | 4 / 2 | +4.44 [−8.89, 17.78] | 45 | 0.970 |
| Train Ticket | 9 | 42 | 40 | 45 | 3 / 0 | +6.67 [0.00, 15.56] | 45 | 1.000 |
| Train Ticket | 10 | 43 | 41 | 45 | 2 / 0 | +4.44 [0.00, 8.89] | 45 | 1.000 |
| Online Boutique | 8 | 25 | 25 | 26 | 1 / 0 | +2.22 [0.00, 6.67] | 33 | 0.692 |
| Online Boutique | 9 | 24 | 25 | 26 | 3 / 1 | +4.44 [−4.44, 13.33] | 33 | 0.692 |
| Online Boutique | 10 | 23 | 25 | 29 | 9 / 3 | +13.33 [−13.33, 40.00] | 33 | 0.733 |

Across all nine packet-loss incidents per system, the eight-query comparison was 5 to 8 correct on Train Ticket and 3 to 4 on Online Boutique. The unchanged rule transferred with local history. On Online Boutique neither policy queried the email service during its nine failures. The eight-query gain came from one product catalog loss. At ten, the policy lost three checkout delays. The transfer evidence is limited by coverage, prior use of these training cohorts and the small number of held services.

## Costs and checks

The cached run took 86.77 s including 86.40 s for histories and acquisition, excluding startup and final manifest creation. The histories used 2,295 CPU queries. The 540 evaluation trajectories used 4,860 additional queries and produced 810 predictions, sharing the Network traces with the ablation. No failed queries or abstentions occurred. Missing results still cost one credit. The broker retains free cached repeats and charges failed provider requests once.

| System | Credits | Network gap purchases | Insufficient gap support | All unavailable purchases | Network returned bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train Ticket | 8 | 20 | 3 | 5 | 114,842 |
| Train Ticket | 9 | 55 | 4 | 7 | 127,830 |
| Train Ticket | 10 | 90 | 5 | 8 | 141,070 |
| Online Boutique | 8 | 36 | 0 | 46 | 113,580 |
| Online Boutique | 9 | 63 | 1 | 47 | 126,989 |
| Online Boutique | 10 | 90 | 2 | 48 | 140,250 |

All ten manifest entries verified. Evaluation SHA-256 was `afaa2f1146dde476896c4465c02bbfd4f8099be719b743473e0464809afe73eb`. The [reproduction instructions](../README.md#reproduce-the-rcaeval-comparisons) cover the initial download. Below are the commands used with existing locked environments and verified local files.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli network | Out-Null
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short --junitxml=artifacts/sprint19-offline.xml
```

Ruff checks and formatting passed. Mypy passed on 84 source files. The editable suite passed 307 offline tests in 8.70 s. The installed wheel passed dependency and demo checks. It passed 309 tests including GraphSAGE and transfer in 63.92 s and the new cross-system audit in 96.10 s. The two Sprint 18 public replays passed in 145.02 s. Across these runs 312 distinct tests passed, including five public checks. Other public suites were not rerun.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
if ($LASTEXITCODE){throw 'build failed'}
python -m pip check
python -c "import faultlens;print(faultlens.__file__)"
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q tests checks/test_graph_public.py checks/test_transfer_public.py --tb=short --junitxml=artifacts/sprint19-wheel.xml
python -m pytest -q checks/test_network_public.py --tb=short --junitxml=artifacts/sprint19-network.xml
python -m pytest -q checks/test_tt_adaptive_public.py --tb=short --junitxml=artifacts/sprint19-adaptive.xml
```

**Next experiment.** Compare role-based selection with a coverage rule that rotates unmeasured services. Track email coverage and checkout delay regressions before using an independent partition.

# FaultLens · Sprint 18 reproducibility report

**Version 0.18.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_18.md) · [ADR 0019](adr/0019-tt-adaptive.md) · [Protocol](../configs/tt-adaptive.json) · [Results](examples/tt-adaptive.json) · [Chart](examples/tt-adaptive.svg)

## Travel and Order at eight credits

**Adaptive recovered 16 of the 18 target incidents. Sprint 17 missed all 18.** Both new policies queried the failing service in every target case at every budget. The fixed Roles policy recovered all 18 at eight credits. Adaptive tied Roles overall, exchanging two Order successes for one Route and one Train success. All three Auth delay incidents stayed correct under Adaptive at every budget.

The [policy](../src/faultlens/adaptive.py) uses historical service roles to decide where to begin. Each profile uses 36 pre-alert graphs and paid CPU medians from Sprint 13, excluding all nine incidents where the held service failed. The service still appears as a candidate in those histories. The [runner](../src/faultlens/tt_adaptive.py) replays the same 45 training cases at known onset with the same 32 seconds on each side, 41 candidates, broker costs and additive score as Sprint 17. No ranker was refit. Labels enter the evaluator after acquisition. Validation, calibration and test remain sealed.

Roles measures CPU for the first five services, then buys their spans in order. Adaptive can advance the sparse service's trace when the two largest CPU changes are close. The first trace came at query four in 23 incidents and query six in 22. Later probes follow CPU changes, with latency checks for poorly supported or sharply slower spans. At five credits this protected Auth but left Train unmeasured in seven of nine incidents. At ten, Adaptive and Roles both found all 18 targets. At 30 and 41, Adaptive missed one Order packet-loss incident.

### Equal-cost comparison

Each row includes 135 replays, with 54 for Travel and Order combined. The target column lists correct counts in Sprint 17 / Roles / Adaptive order. Changes are paired overall top-1 differences against Sprint 17 in percentage points. The 95% bootstrap intervals resample five held services after averaging within each. Gains and losses count matched replays.

| Queries | Sprint 17 hits | Roles hits | Adaptive hits | Target hits | Adaptive change [95%] | Gains / losses |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 50 | 105 | 96 | 0 / 45 / 45 | +34.07 [−9.00, 79.26] | 58 / 12 |
| 8 | 63 | 117 | 117 | 0 / 54 / 48 | +40.00 [6.67, 77.78] | 54 / 0 |
| 10 | 74 | 132 | 129 | 11 / 54 / 54 | +40.74 [13.33, 75.57] | 55 / 0 |
| 20 | 81 | 129 | 129 | 17 / 51 / 54 | +35.56 [11.85, 62.22] | 48 / 0 |
| 24 | 87 | 129 | 132 | 12 / 51 / 54 | +33.33 [2.22, 69.63] | 45 / 0 |
| 30 | 90 | 126 | 129 | 29 / 48 / 51 | +28.89 [17.04, 44.44] | 39 / 0 |
| 41 | 105 | 123 | 126 | 40 / 48 / 51 | +15.56 [2.22, 29.63] | 21 / 0 |

The prespecified target change was +88.89 points at eight credits. Only two services contribute to it. The three seeds (7, 17, 27) produced identical paths for each new policy within every incident and budget. Historical loads were distinct. The roles selected Travel, Order, Auth, Route and Train first in all five folds, exactly the five injected services. Earlier inspection of this deployment informed the rules. This specificity and reuse of training cases limit generalization.

### Separate relay follow-up

After inspecting the two Order misses (delay and loss), we saw that both had CPU data for Order but no span purchase for it. Travel ranked first in both. The [follow-up](examples/tt-relay.json) reserved query seven for the relay's trace, then adapted query eight to the new evidence. Both original controls reproduced their eight-credit results. Relay recovered the two Order cases without losing any others, a gain of 4.44 points over Adaptive [0.00, 13.33]. Two loss incidents each on Route and Train remained incorrect. This [comparison](examples/tt-relay.svg) is post-hoc.

| Eight credits | Travel | Order | Auth | Route | Train | Overall top-1 | Top-3 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sprint 17 | 0/27 | 0/27 | 27/27 | 18/27 | 18/27 | 46.67% | 51.11% | 0.509 |
| Roles | 27/27 | 27/27 | 27/27 | 18/27 | 18/27 | 86.67% | 93.33% | 0.916 |
| Adaptive | 27/27 | 21/27 | 27/27 | 21/27 | 21/27 | 86.67% | 93.33% | 0.908 |
| Relay | 27/27 | 27/27 | 27/27 | 21/27 | 21/27 | 91.11% | 93.33% | 0.938 |

## Costs and reproducibility

Each new channel purchase costs one credit, including unavailable summaries. No failures, repeats or abstentions occurred. Adaptive reached 114/135 roots at five and all 135 from eight onward. At eight the CPU / span / latency counts were 675 / 405 / 0 for Roles, 675 / 303 / 102 for Adaptive and 675 / 384 / 21 for Relay.

| Policy and scope | CPU | Spans | Latency | Unavailable | Returned bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Roles across seven budgets | 9,855 | 8,775 | 0 | 564 | 5,859,054 |
| Adaptive across seven budgets | 9,786 | 7,416 | 1,428 | 306 | 5,932,761 |
| Relay at eight only | 675 | 384 | 21 | 12 | 345,450 |

With cached inputs the primary run recorded 1,890 predictions and 37,260 purchases in 300.05 s (295.91 s replay). The separate replay of all three arms at eight recorded 405 predictions and 3,240 purchases in 70.51 s (69.83 s replay). These timings exclude prerequisite builds and process startup. Other checks ran concurrently. Both eight-file manifests verified. The primary and follow-up evaluation SHA-256 values are `bdbe53d277901c0db1fc3f9dfdccb06aff2854e1a1ef5ef28ca6051e0f1f8838` and `89dda3365b9dfaa63a68463450fe424d4772c6e1fbccc8ad143152547a683f2c`.

### Local validation

Use the [setup and fetch commands](../README.md#reproduce-the-rcaeval-comparisons) for a clean checkout. The commands below used existing locked environments and a verified cache.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli tt-adaptive | Out-Null
python -W error::RuntimeWarning -m faultlens.cli tt-adaptive --relay-check | Out-Null
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short
```

Ruff checks and formatting passed. Mypy passed across 80 files. The editable suite passed 299 tests in 14.61 s. The [public audit](../checks/test_tt_adaptive_public.py) reconstructed the historical profiles, action order, broker charges, budget prefixes, scores and paired gains. The manual CI option `tt_held_root_data` also audits the earlier artifacts.

**318 distinct tests passed across installed builds** after deduplicating JUnit cases (299 offline and 19 public). Before the relay addition, the first wheel passed 306 tests in 461.28 s plus ten individual public checks. The final isolated wheel passed 301 tests in 260.95 s, including all 299 offline tests and both new public replays. No failures, errors or skips appeared in the XML reports. Dependency checks, the historical audit and the demo comparison passed. The commands below group the checks by suite. On the final revision the earlier adaptive test command also includes the relay check.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --ignore=checks/test_tt_utility_public.py --ignore=checks/test_tt_held_root_public.py --ignore=checks/test_tt_explore_public.py --ignore=checks/test_tt_sparse_public.py --ignore=checks/test_tt_fusion_public.py --ignore=checks/test_tt_multimodal_public.py --ignore=checks/test_tt_adaptive_public.py --junitxml=artifacts/sprint18-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint18-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint18-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint18-retrain.xml
python -m pytest -q checks/test_tt_utility_public.py --tb=short --junitxml=artifacts/sprint18-utility.xml
python -m pytest -q checks/test_tt_held_root_public.py --tb=short --junitxml=artifacts/sprint18-held_root.xml
python -m pytest -q checks/test_tt_explore_public.py --tb=short --junitxml=artifacts/sprint18-explore.xml
python -m pytest -q checks/test_tt_sparse_public.py --tb=short --junitxml=artifacts/sprint18-sparse.xml
python -m pytest -q checks/test_tt_fusion_public.py --tb=short --junitxml=artifacts/sprint18-fusion.xml
python -m pytest -q checks/test_tt_multimodal_public.py --tb=short --junitxml=artifacts/sprint18-multimodal.xml
python -m pytest -q checks/test_tt_adaptive_public.py --tb=short --junitxml=artifacts/sprint18-adaptive.xml
python -W error::RuntimeWarning -c "from checks.test_tt_adaptive_public import audit_history; audit_history()"
$env:PYTHONPATH="$PWD\.venv-check\adaptive-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/adaptive-wheel .
if ($LASTEXITCODE) {throw 'wheel failed'}
python -c "import faultlens;print(faultlens.__file__)"
python -m pip check
python -m pytest -q tests checks/test_tt_adaptive_public.py --tb=short --junitxml=artifacts/sprint18-final.xml
```

**Next experiment.** Lock the role and relay rules before evaluating a different topology or new fault sources. Check how much of the gain survives when role selection no longer identifies the entire injection set. Investigate the four packet-loss misses separately.

# FaultLens · Sprint 17 reproducibility report

**Version 0.17.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_17.md) · [ADR 0018](adr/0018-tt-multimodal.md) · [Settings](../configs/tt-multimodal.json) · [Results](examples/tt-multimodal.json) · [Chart](examples/tt-multimodal.svg)

## Auth delay at eight total purchases

**The multimodal ranker placed Auth first in 9/9 delay replays, compared with 0/9 for Sprint 16 Local-SAGE.** The nine replays use three training incidents in three seeded orders. The effect is descriptive. Prior inspection of these incidents informed the experiment. Root identity and fault type enter evaluation after scoring. The policies contain no Auth-specific conditions. Validation, calibration and test remain sealed.

The [adapter](../src/faultlens/multimodal.py) groups completed spans by service and completion second. This retains within-service activity when no observed cross-service edge exists. The trace channel uses a discrete p90 duration in milliseconds for each populated second. The source latency-90 metric stays in its recorded units. The table shows medians over each 32-second half of the three Auth delay cases. See the [data card](DATA_CARD.md) for support and arrival assumptions.

| Incident | Latency before | Latency after | Span p90 before (ms) | Span p90 after (ms) |
| --- | ---: | ---: | ---: | ---: |
| 1 | 0.243 | 0.504 | 120.73 | 503.95 |
| 2 | 0.692 | 0.714 | 212.42 | 595.45 |
| 3 | 0.557 | 0.832 | 195.37 | 594.53 |

At eight credits, Sparse selects six CPU candidates. The first low-degree exploration slot at step four gets a trace query and a latency query. At larger budgets, remaining probes follow descending direct CPU change with purchase order breaking ties. The [runner](../src/faultlens/tt_multimodal.py) projects only the action order from the pinned Sparse history and purchases each window through a fresh broker. The pre-alert graph is available separately. Each query costs one credit, including unavailable results. Cached repeats are free and provider failures consume their reservation.

## Ranking and coverage

The multimodal score adds the positive log changes in median latency and span duration to the log-transformed direct CPU change from Sprint 16. The logistic alternative adds log positive rises and support flags. Each of five fits uses the 36 complete training incidents involving the other four root services. The nine held incidents never enter that fold's optimization. All 41 candidates remain eligible. The model uses no service identifiers as numeric features. Ranking scores are uncalibrated.

| Ranker at 8 | Auth delay | All Auth | Overall top-1 | Top-3 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Local-SAGE · Sprint 16 | 0/9 | 18/27 | 65/135 | 55.56% | 0.551 |
| Direct CPU | 3/9 | 21/27 | 57/135 | 51.11% | 0.487 |
| CPU + latency | 9/9 | 27/27 | 63/135 | 51.11% | 0.509 |
| CPU + spans | 9/9 | 27/27 | 63/135 | 51.11% | 0.513 |
| Multimodal | 9/9 | 27/27 | 63/135 | 51.11% | 0.509 |
| Logistic regression | 9/9 | 27/27 | 63/135 | 51.11% | 0.513 |

Within Sprint 17 all rankers share the same paid inputs. The channel comparisons remove features only during scoring. Relative to Local-SAGE, the new policy reached 78/135 roots instead of 90/135. Auth gained nine correct diagnoses and Travel lost 11. Route and Train each retained 18 correct rankings. Order and Travel were never queried. At ten credits all eight original CPU candidates fit alongside two probes, recovering the 11 Travel hits. Both budgets still missed every Order diagnosis.

| Total queries | CPU / span / latency | Local-SAGE top-1 at equal cost | Multimodal top-1 | Logistic top-1 | Auth delay · multimodal | Paired change vs Local-SAGE in pp [95% interval] |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 4 / 1 / 0 | 40.00% | 37.04% | 37.04% | 9/9 | −2.96 [−22.22, +13.33] |
| 8 | 6 / 1 / 1 | 48.15% | 46.67% | 46.67% | 9/9 | −1.48 [−24.44, +20.00] |
| 10 | 8 / 1 / 1 | 50.37% | 54.81% | 54.81% | 9/9 | +4.44 [−6.67, +20.00] |
| 20 | 14 / 3 / 3 | 60.74% | 60.00% | 58.52% | 9/9 | −0.74 [−22.22, +20.00] |
| 30 | 20 / 5 / 5 | 66.67% | 66.67% | 65.19% | 6/9 | 0.00 [−13.33, +13.33] |
| 41 | 29 / 6 / 6 | 68.89% | 77.78% | 76.30% | 6/9 | +8.89 [+0.74, +17.04] |

At 30 and 41 queries the multimodal score put Order ahead of Auth in one delay incident across all three orders. CPU + spans alone retained 9/9 and reached 106/135 overall at 41. At five purchases the direct CPU score already gets all nine delay rankings correct. This illustrates sensitivity to the candidate measurements included in the comparison.

Pair by incident and acquisition order, then average within each held service before 2,000 bootstrap draws over the five services. At 41 the original full CPU result is shared across all three new orders for that incident. Intervals are descriptive given the small sample, multiple comparisons and overlapping training sets.

## Matched services at additional cost

- At 24 queries, the same eight services as Sprint 16 receive three channels each. Multimodal achieved 87/135 (64.44%) versus 65/135 (48.15%) for eight CPU purchases. The direct CPU score on those services got 68/135.
- At 123 queries, all 41 services receive all three channels. Multimodal achieved 40/45 (88.89%) and CPU + spans achieved 41/45 (91.11%). The 41-query Local-SAGE reference scored 31/45. These complete trajectories also supply training data for the other folds.

Across 990 trajectories, 24,165 paid requests produced 4,950 rankings. There were 13,860 observed CPU windows, 4,303 observed latency windows and 4,196 observed trace windows. Of those trace windows, 3,683 met the four-second support threshold in both halves. There were 782 unavailable latency and 1,024 unavailable span responses, zero provider failures and zero abstentions. Returned summaries totaled 7,783,048 bytes. The broker counts aggregated input samples as raw bytes. Parquet scans and the pre-alert graph are outside this measure. CPU queries return summaries, whereas Sprint 16 also returned series. Equal credits do not imply equal payload sizes.

Next, evaluate how to allocate the two probes without losing Travel coverage at eight credits. Include a CPU + spans control and a check for competing Order slowdowns. Keep the independent splits sealed until that design is locked.

## Reproduction and checks

The cached benchmark took **96.19 s**, including 91.24 s for verification and replay. This excludes prerequisite experiments, interpreter startup and final manifest writing. Other checks ran concurrently. The [public audit](../checks/test_tt_multimodal_public.py) independently reconstructs Auth latency and span medians from the source files, verifies every CPU prefix and follow-up, and reconstructs all five rankings. All eight manifest files verified. Aggregate SHA-256 `5382ee9254c7ef6eb06e5bb2bccfa70c077244ba20dc1475258f44e878e8c931`.

Use the [locked setup](../README.md). On a clean checkout `faultlens tt-multimodal --fetch` builds missing Sprint 12–16 references. The following commands used the verified cache.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli tt-multimodal | Out-Null
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short
```

Ruff, formatting, strict mypy (76 files) and dependency checks passed. All 285 offline tests passed in 13.82 s in the editable installation. The 18 new offline tests cover completion boundaries, duplicated span IDs, late buckets, masks, cache charges, partial training inputs and purchase plans. The installed wheel passed **302 tests**, including 17 public checks, with zero failures, errors or skips. The first batch passed 293/293 in 290.43 s. The demo matched byte for byte.

Separate public checks passed for budgets (212.44 s), policies (283.63 s), retraining (364.30 s), Utility (398.46 s), held roots (379.70 s), exploration (249.18 s), Sparse (245.29 s), fusion (202.28 s) and multimodal ranking (132.91 s). The manual CI reference audit passed locally.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --ignore=checks/test_tt_utility_public.py --ignore=checks/test_tt_held_root_public.py --ignore=checks/test_tt_explore_public.py --ignore=checks/test_tt_sparse_public.py --ignore=checks/test_tt_fusion_public.py --ignore=checks/test_tt_multimodal_public.py --junitxml=artifacts/sprint17-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint17-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint17-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint17-retrain.xml
python -m pytest -q checks/test_tt_utility_public.py --tb=short --junitxml=artifacts/sprint17-utility.xml
python -m pytest -q checks/test_tt_held_root_public.py --tb=short --junitxml=artifacts/sprint17-held_root.xml
python -m pytest -q checks/test_tt_explore_public.py --tb=short --junitxml=artifacts/sprint17-explore.xml
python -m pytest -q checks/test_tt_sparse_public.py --tb=short --junitxml=artifacts/sprint17-sparse.xml
python -m pytest -q checks/test_tt_fusion_public.py --tb=short --junitxml=artifacts/sprint17-fusion.xml
python -m pytest -q checks/test_tt_multimodal_public.py --tb=short --junitxml=artifacts/sprint17-multimodal.xml
python -W error::RuntimeWarning -c "from checks.test_tt_multimodal_public import audit_history; audit_history()"
```

# FaultLens · Sprint 16 reproducibility report

**Version 0.16.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_16.md) · [ADR 0017](adr/0017-tt-fusion.md) · [Settings](../configs/tt-fusion.json) · [Results](examples/tt-fusion.json) · [Chart](examples/tt-fusion.svg)

## Diagnosing isolated roots on the same evidence

**The primary comparison at eight queries was Fusion minus Sprint 15 GraphSAGE on isolated roots.** Fusion ranked the injected service first in 7/33 replays versus 0/33, a gain of 21.21 percentage points. BARO score alone got 15/33. The direct CPU blend Local-SAGE got 18/33. All these hits were on Auth. These 33 replays represent just 11 incidents, including nine Auth, one Order and one Train. We report raw subgroup counts. Each partial result repeats each incident in three orders.

The [runner](../src/faultlens/tt_fusion.py) verifies the existing paid trajectories. Every partial evaluation uses the same Sparse purchases as Sprint 15. The 41-query endpoint uses the fixed acquisition. Isolation means zero incoming and outgoing calls observed in the pre-alert graph. The evaluator joins root identity and degree after ranking all 41 candidates. All models had the same coverage at eight queries, reaching 28/33 isolated and 62/102 connected roots.

| Top-1 at 8 | Auth | Order | Route | Train | Travel | Overall | Top-3 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GraphSAGE | 0 | 0 | 0 | 3 | 2 | 5/135 | 14.07% | 0.151 |
| Node-SAGE | 0 | 0 | 6 | 6 | 5 | 17/135 | 24.44% | 0.236 |
| Local-SAGE | 18 | 0 | 18 | 18 | 11 | 65/135 | 55.56% | 0.551 |
| Fusion | 7 | 0 | 21 | 10 | 8 | 46/135 | 51.85% | 0.463 |
| BARO score | 15 | 0 | 21 | 11 | 8 | 55/135 | 57.04% | 0.505 |

Each service column is out of 27. Sparse bought Order just once. On Auth, Local-SAGE got 9/9 CPU, 9/9 disk and 0/9 delay. Fusion got 6/9 CPU, 1/9 disk and 0/9 delay. BARO score got 6/9 CPU, 6/9 disk and 3/9 delay. Each fault family contains three incidents. Six first-place ties for Node-SAGE and five for GraphSAGE give 12.64% and 3.75% top-1 with fractional credit. The two blends and BARO had no first-place ties at eight.

| Paired top-1 at 8 across all roots | Gains / losses | Change in percentage points [95% interval] |
| --- | ---: | ---: |
| Node-SAGE vs GraphSAGE | 13 / 1 | +8.89 [+2.22, +15.56] |
| Local-SAGE vs GraphSAGE | 61 / 1 | +44.44 [+20.00, +64.44] |
| Fusion vs GraphSAGE | 42 / 1 | +30.37 [+10.37, +56.30] |
| Local-SAGE vs BARO | 16 / 6 | +7.41 [−2.22, +17.78] |
| Fusion vs BARO | 0 / 9 | −6.67 [−18.52, 0.00] |

Each difference pairs the same incident and order by the broker trace hash. Equal counts give each incident the same weight within a root. Intervals use 2,000 paired bootstrap draws across five held services. These are descriptive, with overlapping training folds and no multiple-comparison adjustment. Prior analysis of Auth informed the protocol. Validation, calibration and test remain sealed.

## Accuracy across budgets

| CPU queries | GraphSAGE | Node-SAGE | Local-SAGE | Fusion | BARO score |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 0.74% | 5.19% | 40.00% | 30.37% | 34.81% |
| 8 | 3.70% | 12.59% | 48.15% | 34.07% | 40.74% |
| 10 | 4.44% | 10.37% | 50.37% | 34.07% | 35.56% |
| 20 | 16.30% | 30.37% | 60.74% | 36.30% | 31.11% |
| 30 | 19.26% | 40.00% | 66.67% | 40.00% | 27.41% |
| 41 | 24.44% | 46.67% | 68.89% | 44.44% | 28.89% |
| Normalized top-1 area | 14.91% | 30.05% | 60.25% | 37.85% | 31.26% |

The area integrates the six points with trapezoids and divides by 36. The full endpoint uses 45 incidents once each. Local-SAGE ranked Auth first in 6/9 full replays and Fusion in 1/9. Both GraphSAGE and Node-SAGE missed all nine.

## What drove the improvement?

[Node features](../src/faultlens/fusion.py) add log peak rise, log absolute median change, signed log IQR-scaled peak shift, change in log-transformed IQR and the fractions above and below the reference median by more than one IQR. Temporal inputs, observation masks and the directed GraphSAGE layers stay unchanged. Local-SAGE combines normalized Node-SAGE logits (25%) with the larger of the first two local features (75%). Fusion substitutes the existing BARO score for the local feature. Normalization uses each replay separately. These scores are uncalibrated.

A [post-hoc check](examples/tt-direct.json) removed the graph contribution altogether. The direct CPU score alone achieved 54, 68, 71, 82 and 90 correct first choices out of 135 at the five partial budgets and 32/45 at full coverage. It got 21/27 on Auth at eight. Adding the learned score lost three hits at eight, three at ten and one at 41, with no gains at any budget. Absolute shifts can favor high-load services. Freeze this simple rule as a control in a subsequent independent evaluation before attributing gains to graph learning. Delay faults and Order coverage remain open.

## Fitting, cost and verification

Use the original Sprint 13 random training masks at each partial budget to avoid dependence on selectors fitted across other folds. Each outer fit excludes all nine failures of a service. Use 27 incidents for learning and nine from the next service for stopping, then refit on all 36 for the chosen epoch count. The 80 fitted bundles cover five folds, 15 partial schedules and one full schedule with model seeds 7, 17 and 27. The two blends require no additional fitting.

Across 675 partial and 45 complete evaluations, all five rankers shared the same 11,700 paid CPU windows and produced 3,600 rankings. All 1,440 GraphSAGE and BARO control rows matched exactly. No failures, unavailable responses or abstentions occurred. The [public check](../checks/test_tt_fusion_public.py) verifies all 87 manifest entries, reconstructs both blends for all 41 candidates, checks splits against the incident inventory and recounts paired effects and isolation from the original traces.

The first cached CPU run took **154.58 s** including 10.68 s for input verification and replay loading. A repeat after correcting the chart subtitle took 163.17 s including 17.50 s for inputs. Both produced aggregate SHA-256 `733e8ccf0c253914484775f06fbd8e439715f7b263addeeca2fa77419f07c400`. Timings exclude earlier experiments, interpreter startup and final manifest writing. Other checks ran concurrently.

Use the [locked setup](../README.md). From a clean checkout, `faultlens tt-fusion --fetch` builds missing references. The following commands used the verified cache. Setting the local temporary directory resolved a setuptools path expansion error during installation.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli tt-fusion | Out-Null
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short
python -W error::RuntimeWarning -m checks.test_tt_fusion_public
```

Ruff, formatting, strict mypy (72 files) and dependency checks passed. The editable installation passed 267 offline tests in 9.77 s. The installed package passed **283 tests** including all 16 public checks, with zero failures, errors or skips. The offline suite and eight public checks passed 275/275 in 268.29 s. The demo matched byte for byte. Separate public checks passed for budgets (195.42 s), policies (261.16 s), retraining (348.69 s), Utility (372.46 s), held roots (355.13 s), exploration (222.34 s), Sparse (221.10 s) and fusion (130.84 s). The manual CI history audit passed locally. The fusion test used a separate wheel target for the corrected chart while the prior tests were running.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --ignore=checks/test_tt_utility_public.py --ignore=checks/test_tt_held_root_public.py --ignore=checks/test_tt_explore_public.py --ignore=checks/test_tt_sparse_public.py --ignore=checks/test_tt_fusion_public.py --junitxml=artifacts/sprint16-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint16-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint16-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint16-retrain.xml
python -m pytest -q checks/test_tt_utility_public.py --tb=short --junitxml=artifacts/sprint16-utility.xml
python -m pytest -q checks/test_tt_held_root_public.py --tb=short --junitxml=artifacts/sprint16-held_root.xml
python -m pytest -q checks/test_tt_explore_public.py --tb=short --junitxml=artifacts/sprint16-explore.xml
python -m pytest -q checks/test_tt_sparse_public.py --tb=short --junitxml=artifacts/sprint16-sparse.xml
python -W error::RuntimeWarning -c "from checks.test_tt_fusion_public import audit_history; audit_history()"
$env:PYTHONPATH="$PWD\.venv-check\fusion-wheel"
python -m pip install --no-index --no-deps --no-build-isolation --target .venv-check/fusion-wheel .
if ($LASTEXITCODE) {throw 'wheel failed'}
python -c "import faultlens;print(faultlens.__file__)"
python -m pip check
python -m pytest -q checks/test_tt_fusion_public.py --tb=short --junitxml=artifacts/sprint16-fusion.xml
```

# FaultLens · Sprint 15 reproducibility report

**Version 0.15.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_15.md) · [ADR 0016](adr/0016-tt-sparse.md) · [Settings](../configs/tt-sparse.json) · [Aggregate](examples/tt-sparse.json) · [Curves](examples/tt-sparse.svg)

## Reaching isolated services

**At eight queries, Sparse reached Auth in 27/27 replays, up from 0/27 with Sprint 14 Hybrid.** The matched Lottery control reached it in 2/27. Sparse bought Auth at step four every time. The primary change was +100 percentage points on nine incidents repeated in three orders. This is one held service, so we report the counts without a confidence interval. Prior inspection of Auth's isolation and CPU activity informed the design.

The [runner](../src/faultlens/tt_sparse.py) builds a historical CPU profile per held service. From the 1,845 charged training windows in the pinned Sprint 13 replay it excludes the nine incidents of the held service in each fold. Each candidate's score is the median of 36 pre-alert medians. The profile uses the existing inventory. Each fold freezes its selector and rankers before replay. Validation, calibration and test stay sealed.

At steps 4, 12, 20 and 28, Sparse chooses the highest historical load among unqueried services with at most one distinct undirected neighbor in the pre-alert graph. Lottery takes the first eligible service in a seeded permutation. Both use that order for fallback and Sparse uses it to break ties. Both buy the highest remaining degree at steps 8, 16 and 24. Utility chooses at all other steps. Hybrid alternates high degree then unrestricted random selection. Only Lottery holds the exploration order and filtering fixed relative to Sparse. The order seeds are 7, 17 and 27, with a +1,000 offset for exploration.

## Eight-query comparison

| Outcome out of 135 | Hybrid | Lottery | Sparse | Sparse gains / losses vs Hybrid | Change in pp [95% interval] |
| --- | ---: | ---: | ---: | ---: | ---: |
| Root queried | 66 | 65 | 90 | 27 / 3 | +17.78 [−5.19, +59.26] |
| GraphSAGE top-1 | 6 | 5 | 5 | 1 / 2 | −0.74 [−4.44, +2.22] |
| XGBoost | 14 | 11 | 23 | 11 / 2 | +6.67 [−2.96, +22.22] |
| Logistic regression | 38 | 34 | 42 | 7 / 3 | +2.96 [−3.70, +14.81] |
| BARO score | 42 | 42 | 55 | 15 / 2 | +9.63 [−2.96, +32.59] |
| Median-MAD | 35 | 33 | 40 | 6 / 1 | +3.70 [−2.22, +13.33] |

All 27 new root purchases were on Auth. Order dropped from 3/27 to 1/27, Travel from 12/27 to 11/27. Route stayed at 27/27 and Train at 24/27. First-place ties were frequent for XGBoost (85/135 with Sparse). Sharing top credit among tied leaders gives XGBoost 16.14% versus 17.04% under the seeded tie break. BARO score had no ties.

| Auth top-1 with Sparse | CPU / 9 | Delay / 9 | Disk / 9 | Total / 27 |
| --- | ---: | ---: | ---: | ---: |
| GraphSAGE | 0 | 0 | 0 | 0 |
| XGBoost | 5 | 1 | 4 | 10 |
| Logistic regression | 4 | 0 | 3 | 7 |
| BARO score | 6 | 3 | 6 | 15 |
| Median-MAD | 3 | 0 | 3 | 6 |

This post-hoc breakdown joins incident IDs to fault families after scoring. Each family contains three incidents with three orders each. Hybrid had zero Auth top-1 hits for all five rankers at eight queries. GraphSAGE also missed Auth in all nine full-budget predictions. With Sparse, BARO score ranked Auth first 18, 15, 12, 8 and 6 times at the five partial budgets even though coverage stayed perfect.

## Cost and trade-offs

| Queries | Overall coverage % · Hybrid / Lottery / Sparse | Auth hits · Hybrid / Sparse | Travel hits · Hybrid / Sparse |
| ---: | ---: | ---: | ---: |
| 5 | 41.48 / 34.81 / 53.33 | 0 / 27 | 11 / 0 |
| 8 | 48.89 / 48.15 / 66.67 | 0 / 27 | 12 / 11 |
| 10 | 53.33 / 51.85 / 70.37 | 0 / 27 | 12 / 11 |
| 20 | 72.59 / 69.63 / 82.22 | 6 / 27 | 27 / 21 |
| 30 | 86.67 / 82.22 / 88.89 | 20 / 27 | 27 / 27 |

At 41 queries all arms use the same complete evidence and cover all roots. The normalized top-1 area integrates all six points by trapezoids and divides by 36.

| Ranker | Hybrid | Lottery | Sparse |
| --- | ---: | ---: | ---: |
| GraphSAGE | 15.87% | 15.12% | 14.91% |
| XGBoost | 25.47% | 24.93% | 29.03% |
| Logistic regression | 30.95% | 29.65% | 33.71% |
| BARO score | 28.61% | 27.55% | 31.26% |
| Median-MAD | 18.68% | 19.45% | 21.09% |

Pair by incident and order, average within held service, then resample five services 2,000 times. All Sparse area intervals versus Hybrid include zero. Five roots, overlapping training folds and the choice of Auth after Sprint 14 limit interpretation. The intervals are descriptive, without multiplicity adjustment. A next experiment could test a ranking rule for isolated services with particular attention to delay faults, while tracking Travel coverage at five queries.

The cached run took **150.71 s**, including 130.40 s for verification and replay. This excludes prerequisite experiments, interpreter startup and final manifest writing. Other checks ran concurrently. Each arm used 9,855 charged CPU windows over 675 trajectories with 2,295 exploration slots. Sparse and Lottery reserved 1,350 for low degree and 945 for high degree. Hybrid used 1,350 high-degree and 945 random choices. Mean response sizes at eight queries were 14,841 bytes for Hybrid, 14,864 for Lottery and 14,794 for Sparse. No failures, unavailable responses or abstentions occurred.

The [public check](../checks/test_tt_sparse_public.py) reconstructs each fold's historical load from raw pre-alert samples, audits purchases, payments and rankings and recounts per-service effects. The experiment reused five selectors and 75 ranker bundles. All 3,375 Hybrid rows matched Sprint 14 exactly. Across arms, 29,565 purchases yielded 10,125 partial rankings plus 225 reused full-budget rankings. All ten manifest entries verified. Aggregate SHA-256 `41dc93e69b9044e0f4a5681dca28646d70047a31bcc9bdf30eeee10a4b54150c`.

## Reproduction and checks

Use the [locked setup](../README.md). Run `faultlens tt-sparse --fetch` to build missing references on a clean checkout. These commands used the verified cache and existing references.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli tt-sparse | Out-Null
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short
```

Ruff, formatting, strict mypy (68 files) and dependency checks passed. An initial synthetic test assumed that raising the largest observations must move a median. The corrected fixture moves values across the median. No policy or benchmark settings changed. The editable installation passed 255 offline tests in 11.66 s.

The installed wheel passed **270 tests** with zero skips, failures or errors. The offline suite and eight public checks passed 263/263 in 252.02 s and the demo matched byte for byte. The seven remaining public checks passed separately for budgets (199.15 s), graph policies (275.72 s), retraining (368.93 s), Utility (399.14 s), held services (378.14 s), controlled exploration (234.60 s) and low-degree selection (232.27 s). The manual CI reference audit also passed locally.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --ignore=checks/test_tt_utility_public.py --ignore=checks/test_tt_held_root_public.py --ignore=checks/test_tt_explore_public.py --ignore=checks/test_tt_sparse_public.py --junitxml=artifacts/sprint15-verified.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint15-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint15-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint15-retrain.xml
python -m pytest -q checks/test_tt_utility_public.py --tb=short --junitxml=artifacts/sprint15-utility.xml
python -m pytest -q checks/test_tt_held_root_public.py --tb=short --junitxml=artifacts/sprint15-held_root.xml
python -m pytest -q checks/test_tt_explore_public.py --tb=short --junitxml=artifacts/sprint15-explore.xml
python -m pytest -q checks/test_tt_sparse_public.py --tb=short --junitxml=artifacts/sprint15-sparse.xml
python -W error::RuntimeWarning -c "from checks.test_tt_sparse_public import audit_references; audit_references()"
```

# FaultLens · Sprint 14 reproducibility report

**Version 0.14.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_14.md) · [ADR 0015](adr/0015-tt-explore.md) · [Settings](../configs/tt-explore.json) · [Aggregate](examples/tt-explore.json) · [Curves](examples/tt-explore.svg)

## Controlled exploration on held root services

The primary comparison is GraphSAGE top-1 at eight queries with Explore minus greedy Utility. Explore ranked the injected service first in 6/135 replays, compared with 4/135 for Utility. Five gains and three losses give **+1.48 percentage points [−4.44, +6.67]**. The interval includes zero. Five first-place ties occurred in each arm at this budget. Sharing credit among tied leaders gives 4.49% for Explore and 3.01% for Utility.

The [runner](../src/faultlens/tt_explore.py) freezes Sprint 13’s five selectors and 75 partial-budget ranker bundles. Each fold excludes all nine failures of one injected root from fitting. The same service can still occur during other failures. No additional labels enter the selector. The test uses the same 45 training incidents, known onset and pre-alert graph, with order seeds 7, 17 and 27. Validation, calibration and test telemetry remain sealed.

Explore draws an unpurchased service at every fourth step from an independent permutation. Hybrid takes the highest remaining distinct undirected degree at steps 4, 12, 20 and 28 and draws from the same exploration permutation at steps 8, 16 and 24. All remaining choices use the original frozen Utility model on the currently paid prefix. A forced choice can match the greedy pick. Because future selections see different evidence, the measured effects cover the whole acquisition trajectory.

## Eight queries per replay

| Outcome | Utility | Explore | Explore change (pp) [95% interval] | Hybrid | Hybrid change (pp) [95% interval] |
| --- | ---: | ---: | ---: | ---: | ---: |
| Root queried | 57 | 56 | −0.74 [−6.67, +4.44] | 66 | +6.67 [−6.67, +26.67] |
| GraphSAGE | 4 | 6 | +1.48 [−4.44, +6.67] | 6 | +1.48 [−5.19, +6.67] |
| XGBoost | 13 | 14 | +0.74 [−1.48, +2.96] | 14 | +0.74 [−4.44, +6.67] |
| Logistic regression | 28 | 33 | +3.70 [+0.74, +6.67] | 38 | +7.41 [0.00, +19.26] |
| BARO score | 30 | 34 | +2.96 [−2.96, +7.41] | 42 | +8.89 [−1.48, +22.22] |
| Median-MAD | 31 | 33 | +1.48 [0.00, +2.96] | 35 | +2.96 [−5.19, +13.33] |

Ranker rows count correct first choices out of 135. Hybrid with BARO score recorded 15 gains and three losses against Utility. Of the net 12 additional hits, nine came from Travel. Logistic regression gained ten hits overall, eight from Travel. XGBoost had 90 tied leaders with Hybrid. Its uniform tie score was 13.25% versus 10.37% under deterministic tie breaking.

| Held service | Root queried at 8 | GraphSAGE top-1 at 8 | Root queried at 30 |
| --- | ---: | ---: | ---: |
| ts-auth-service | 0 / 0 / 0 | 0 / 0 / 0 | 21 / 22 / 20 |
| ts-order-service | 6 / 3 / 3 | 0 / 1 / 2 | 11 / 14 / 17 |
| ts-route-service | 27 / 27 / 27 | 3 / 0 / 0 | 27 / 27 / 27 |
| ts-train-service | 24 / 24 / 24 | 1 / 3 / 2 | 25 / 27 / 26 |
| ts-travel-service | 0 / 2 / 12 | 0 / 2 / 2 | 0 / 7 / 27 |

Entries use Utility / Explore / Hybrid, each out of 27 replays per service. Hybrid recovered Travel but missed Auth at eight and gave up three Order purchases. On Route, all policies bought the root every time, yet both exploration variants lost all three GraphSAGE hits. Coverage alone does not determine ranking quality.

## Across the budget grid

| Queries | Root coverage % · Utility / Explore / Hybrid | GraphSAGE top-1 % · Utility / Explore / Hybrid |
| ---: | ---: | ---: |
| 5 | 37.78 / 35.56 / 41.48 | 1.48 / 1.48 / 2.22 |
| 8 | 42.22 / 41.48 / 48.89 | 2.96 / 4.44 / 4.44 |
| 10 | 42.96 / 45.93 / 53.33 | 2.22 / 3.70 / 4.44 |
| 20 | 51.11 / 59.26 / 72.59 | 14.07 / 14.81 / 17.04 |
| 30 | 62.22 / 71.85 / 86.67 | 18.52 / 22.22 / 21.48 |
| 41 | 100 / 100 / 100 | 24.44 / 24.44 / 24.44 |

| Normalized top-1 area | Utility | Explore | Hybrid |
| --- | ---: | ---: | ---: |
| GraphSAGE | 13.68% | 15.32% | 15.87% |
| XGBoost | 19.90% | 22.49% | 25.47% |
| Logistic regression | 23.40% | 26.55% | 30.95% |
| BARO score | 21.85% | 25.78% | 28.61% |
| Median-MAD | 16.16% | 17.98% | 18.68% |

Areas integrate the six measured points with trapezoids and divide by 36. Shared full-budget predictions contribute zero paired difference. For GraphSAGE the area gain was +1.64 points [−0.11, +3.49] with Explore and +2.19 [−0.71, +6.31] with Hybrid. Each comparison pairs incidents and order seeds, averages within service, then draws 2,000 bootstrap samples over five services. The small number of services and overlapping training sets limit precision. Hybrid and the other secondary comparisons are exploratory. Intervals have no multiplicity correction. Next, test whether reserving a query for a low-degree or isolated candidate helps Auth without losing the Travel gains.

## Cost and reproducibility

The cached CPU run took **211.59 s**, including 185.70 s for verification and replay. The measurement excludes building Sprint 13, interpreter startup and final manifest writing. Other checks ran concurrently. Each arm bought 9,855 CPU windows across 675 trajectories. Explore forced 2,295 draws. Hybrid used 1,350 degree choices and 945 random draws. At eight queries mean response bytes were 14,788 for Utility, 14,874 for Explore and 14,841 for Hybrid. No failures, unavailable responses or abstentions occurred.

The three arms produced 10,125 new rankings from 29,565 paid queries. All 3,375 greedy rows matched the pinned Sprint 13 per-case table exactly. The shared full endpoint reused 225 rankings. The [public check](../checks/test_tt_explore_public.py) reconstructs actions in canonical node order, applies seeded tie breaks, checks payment and prefix consistency, validates fold membership and recounts paired gains and losses. All nine manifest entries and timing were verified. The SVG has 18 curves and 108 points. Aggregate SHA-256 `fe6e41d26550969f0e497b1835f6b916a0d6b0b8d308143873e8440b372bc733`.

Use the [locked setup](../README.md). To build missing references from an empty cache use `faultlens tt-explore --fetch`. The following commands used the existing verified cache and completed Sprint 13 models.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
$env:OMP_NUM_THREADS="1"
$env:OPENBLAS_NUM_THREADS="1"
$env:MKL_NUM_THREADS="1"
python -W error::RuntimeWarning -m faultlens.cli tt-explore
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short
```

Ruff, formatting, strict mypy (65 files) and dependency checks passed. The editable installation passed 241 offline tests in 10.69 s. The installed wheel passed **255 tests** with no failures or skips. The offline suite and eight public checks passed 249/249 in 362.08 s. The six remaining checks passed separately for budgets (260.76 s), graph policies (352.72 s), retraining (457.81 s), Utility (507.97 s), held services (482.61 s) and exploration (294.76 s). The demo matched byte for byte.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --ignore=checks/test_tt_utility_public.py --ignore=checks/test_tt_held_root_public.py --ignore=checks/test_tt_explore_public.py --junitxml=artifacts/sprint14-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint14-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint14-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint14-retrain.xml
python -m pytest -q checks/test_tt_utility_public.py --tb=short --junitxml=artifacts/sprint14-utility.xml
python -m pytest -q checks/test_tt_held_root_public.py --tb=short --junitxml=artifacts/sprint14-held_root.xml
python -m pytest -q checks/test_tt_explore_public.py --tb=short --junitxml=artifacts/sprint14-explore.xml
```

The [workflow](../.github/workflows/ci.yml) runs offline checks on every PR and includes exploration in the manual `tt_held_root_data` option.

# FaultLens · Sprint 13 reproducibility report

**Version 0.13.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_13.md) · [ADR 0014](adr/0014-tt-held-root.md) · [Settings](../configs/tt-held-root.json) · [Aggregate](examples/tt-held-root.json) · [Paired changes](examples/tt-held-root.svg) · [Curves](examples/tt-held-root-curves.svg)

## Can the ranker identify a service it has never seen fail?

At eight CPU queries, GraphSAGE with Utility put the root first in **4/135 replays (2.96%)**, compared with **18/135 (13.33%)** under the Sprint 12 configuration split. The primary paired change was −10.37 percentage points [−22.96, −2.22]. The service appeared in the top three in 11.85% of replays. MRR was 0.136. Splitting credit equally among tied leaders gives 3.01% top-1. Correct first choices by acquisition seed were 3, 1 and 0 for seeds 7, 17 and 27. Each partial point uses 45 incidents, with three repeated orders per incident.

| Ranker with Utility | Sprint 12 top-1 at 8 | Held root top-1 at 8 | Change (pp) [95% interval] | Sprint 12 at 41 | Held root at 41 |
| --- | ---: | ---: | ---: | ---: | ---: |
| GraphSAGE | 13.33% | 2.96% | −10.37 [−22.96, −2.22] | 37.78% | 24.44% |
| XGBoost | 14.07% | 9.63% | −4.44 [−11.85, +2.96] | 33.33% | 31.11% |
| Logistic regression | 32.59% | 20.74% | −11.85 [−38.52, +5.19] | 33.33% | 33.33% |
| BARO score | 34.07% | 22.22% | −11.85 [−40.00, +5.19] | 28.89% | 28.89% |
| Median-MAD | 28.89% | 22.96% | −5.93 [−26.67, +8.89] | 15.56% | 15.56% |

At 41 queries every service is covered. GraphSAGE fell from 17 to 11 correct first choices across 45 incidents, a paired difference of −13.33 points [−24.44, −4.44]. This comparison holds the evidence fixed and shows a ranking loss even with full access. Logistic regression had 15 correct first choices under both splits. The two statistical baselines have no learned parameters. Their full-budget differences are exactly zero.

| Held service | GraphSAGE + Utility at 8, before → after | GraphSAGE at 41, before → after | Median-MAD + Utility at 8, after |
| --- | ---: | ---: | ---: |
| ts-auth-service | 0 → 0 | 1 → 0 | 0 |
| ts-order-service | 1 → 0 | 1 → 0 | 1 |
| ts-route-service | 6 → 3 | 6 → 6 | 21 |
| ts-train-service | 2 → 1 | 5 → 4 | 9 |
| ts-travel-service | 9 → 0 | 4 → 1 | 0 |

The service rows count top-1 hits out of 27 at eight queries and out of nine at 41. At eight queries, 21 of Median-MAD’s 31 hits came from Route alone. Its one-hit lead over BARO score does not establish superiority across services.

## Policy comparisons with held roots

| At 8 queries | Root queried | GraphSAGE | XGBoost | Logistic regression | BARO score | Median-MAD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Random | 14.81% | 0.74% | 2.22% | 4.44% | 11.11% | 5.93% |
| Centrality | 29.63% | 1.48% | 5.93% | 14.07% | 17.78% | 8.89% |
| Neighborhood | 30.37% | 5.19% | 5.93% | 16.30% | 17.78% | 11.11% |
| Utility | 42.22% | 2.96% | 9.63% | 20.74% | 22.22% | 22.96% |

| Normalized top-1 area, 5–41 queries | Random | Centrality | Neighborhood | Utility |
| --- | ---: | ---: | ---: | ---: |
| GraphSAGE | 13.77% | 16.83% | 15.70% | 13.68% |
| XGBoost | 20.47% | 22.20% | 21.79% | 19.90% |
| Logistic regression | 20.81% | 26.51% | 26.17% | 23.40% |
| BARO score | 19.29% | 26.98% | 25.77% | 21.85% |
| Median-MAD | 12.49% | 12.67% | 12.91% | 16.16% |

Areas use trapezoids at 5, 8, 10, 20, 30 and 41 queries divided by 36. For GraphSAGE the Utility advantage over Random at eight was +2.22 points [−1.48, +6.67]. Over the curve it was −0.08 points [−2.85, +1.79]. The observed policy ranking depends on the query budget and the downstream ranker.

## Where Utility spends its queries

At eight queries, the learned policy reached the injected root in 57/135 replays (42.22%), down from 88/135 (65.19%). The table counts purchases of the actual root. Each row has nine incidents and three acquisition orders per budget. Columns for 5–30 queries use Sprint 13. The shared 41-query endpoint always reaches every service.

| Held service | Fault types in these nine cases | Sprint 12 at 8 | 5 | 8 | 10 | 20 | 30 | Centrality at 8 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ts-auth-service | CPU, delay, disk | 1 | 0 | 0 | 0 | 9 | 21 | 0 |
| ts-order-service | delay, disk, loss | 15 | 0 | 6 | 7 | 8 | 11 | 11 |
| ts-route-service | disk, loss, memory | 24 | 27 | 27 | 27 | 27 | 27 | 2 |
| ts-train-service | loss, memory, socket | 21 | 24 | 24 | 24 | 25 | 25 | 0 |
| ts-travel-service | CPU, memory, socket | 27 | 0 | 0 | 0 | 0 | 0 | 27 |

The absence of a measured edge cannot explain both zero-coverage services. Auth had no observed neighbors in its nine snapshots. Travel had five to eight distinct neighbors. Centrality reached Travel on every eight-query replay. Utility failed to buy Travel even at 30 queries. The reverse pattern appeared for Train at eight queries. This motivates testing whether a small fixed exploration budget can protect against service-specific blind spots. No policy was tuned on these observations.

An additional ledger check counted queries to the other four injected services, which were all eligible training roots in each Sprint 13 fold. Utility spent 298 of 1,080 eight-query purchases there, compared with 280 in Sprint 12. The corresponding counts were 87 for Random, 216 for Centrality and 229 for Neighborhood. To reproduce these counts, join the training inventory to `partial.jsonl` and `guided.jsonl` by incident after prediction. At budget eight, intersect purchased service IDs with the five training roots excluding the current injection. For degree, count unique callers and callees of that root in the supplied pre-alert graph.

## What was held out

The [runner](../src/faultlens/tt_held_root.py) keeps all 41 candidates in every replay and uses the same 45 known-onset Train Ticket training cases as Sprint 12. Each root contributes three configurations with three repetitions each. All fault types in each held fold occur on at least one other training root. The prior split could use other failures of each service during training. The new split reserves all nine failures for that service. Its regular telemetry can still appear in other incidents. This experiment measures transfer to an unseen root label within the same system. It cannot establish transfer to a new graph or a new fault type.

For each outer fold the four inner logistic teachers fit on three training roots (27 cases) and label actions on the fourth (nine cases). The policy learns from the 36 training cases. GraphSAGE selects epochs on a separate training root before refitting on all four. The random-mask rankers are shared across policies. All fits, including the 41-query reference, use the new folds. The learning settings and seeded replay orders are unchanged.

The comparison pairs prior and current outcomes by incident, acquisition seed, budget, policy and ranker. Every schedule except Utility must reproduce identical evidence. For these unchanged schedules the two statistical controls must reproduce top-1, top-3, reciprocal rank and tie-adjusted top-1. Utility can change its purchases, so its paired effect combines changes to selection and ranking. All intervals resample the five services 2,000 times with fixed predictions. There are only five clusters with overlapping training sets. Interpret the intervals as descriptive and unadjusted for multiple comparisons. Validation, calibration and test telemetry remain sealed.

## Cost and replay audit

The cached CPU benchmark took **445.24 s**, including 26.54 s for policy training with its replay and 205.58 s for evaluation replay. Selection took 15.81 s within replay (1.60 ms per Utility choice). Other verification runs were active concurrently. These times exclude interpreter startup, generation of the prior reference and final manifest writing.

The run used 1,845 teacher replay queries and 41,265 evaluation queries, with one credit per query. The 426,754 encoded bytes of pre-alert snapshots were supplied separately. Across 2,745 complete acquisitions and 13,725 rankings there were no failed queries, unavailable responses or abstentions. All 9,855 Utility choices had nonnegative predicted gains. The [public check](../checks/test_tt_held_root_public.py) reloads the five regressors, verifies predictions from paid prefixes, checks all 80 ranker bundles and 20 teacher splits, and reconstructs service-level comparisons from both result sets. The JSON aggregate SHA-256 is `43ea95fa30de2f267beade9bc2cd727566057eaed1c516d312d9be555b30d184`.

## Reproduction and checks

Use the [locked setup](../README.md). From an empty cache run `faultlens tt-held-root --fetch`. It builds the Sprint 12 reference when absent. A changed reference fails closed. This run used the verified cache and the Sprint 12 per-case file with SHA-256 `df25f880e2f56d045f8f617d04668e7ee5741e41fa388725d8be0d30c6910a7b`.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli tt-held-root
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short
```

Ruff, formatting, strict mypy (62 files) and dependency checks passed. The editable installation passed 222 tests in 10.23 s. The 16 new offline checks include shuffled inventories, incomplete or overlapping service partitions, changed controls, signed differences, averaging over seeds and reference isolation. An initial run was stopped when static checks caught an undefined timer. All reported measurements use the corrected code from a complete restart.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --ignore=checks/test_tt_utility_public.py --ignore=checks/test_tt_held_root_public.py --junitxml=artifacts/sprint13-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint13-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint13-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint13-retrain.xml
python -m pytest -q checks/test_tt_utility_public.py --tb=short --junitxml=artifacts/sprint13-utility.xml
python -m pytest -q checks/test_tt_held_root_public.py --tb=short --junitxml=artifacts/sprint13-held_root.xml
```

The installed wheel passed **235 tests** across six runs with zero failures or skips. The offline suite plus eight public checks passed 230/230 in 387.57 s. The separate Train Ticket checks passed for budgets (256.14 s), graph policies (355.59 s), retraining (488.47 s), learned acquisition (543.18 s) and held services (505.26 s). The demo matched byte for byte. The independent held-service run reproduced the aggregate and plots. All 100 manifest entries and the timing digest were verified. The plots contain five paired changes and 144 curve points.

The published interval chart uses a corrected dataset title. Its plotted values are identical to the verified run. A subsequent replay interrupted during graph acquisition produced no complete manifest and contributes no measurements. The [workflow](../.github/workflows/ci.yml) keeps ordinary PR checks offline and offers `tt_held_root_data` for the public comparison.

# FaultLens · Sprint 12 reproducibility report

**Version 0.12.0** · Windows x64, CPython 3.13.1, CPU only. [Scope](../SPRINT_12.md) · [ADR 0013](adr/0013-tt-utility.md) · [Configuration](../configs/tt-utility.json) · [Results](examples/tt-utility.json) · [Curves](examples/tt-utility.svg)

## Eight queries out of 41

Utility bought the injected service’s CPU window 88 times in 135 replays. GraphSAGE ranked it first 18 times. The corresponding counts for Random were 20 and 10. The planned difference in GraphSAGE top-1 was +5.93 percentage points [−2.96, +15.56]. The primary comparison is inconclusive. The best observed top-1 at eight queries was BARO score with Utility (46/135), followed by logistic regression with Utility (44/135). Both are exploratory comparisons.

| Query rule | Root queried | GraphSAGE top-1 | Top-3 | MRR | Top-1 with shared tie credit | Mean bytes returned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Random | 14.81% | 7.41% | 18.52% | 0.198 | 7.82% | 15,175 |
| Centrality | 29.63% | 6.67% | 16.30% | 0.184 | 7.08% | 14,776 |
| Neighborhood | 30.37% | 8.15% | 20.74% | 0.213 | 9.30% | 14,818 |
| Utility | 65.19% | 13.33% | 22.96% | 0.250 | 13.38% | 14,768 |

All rankers can rank unqueried candidates. GraphSAGE selected the correct service without buying its CPU window in four Random replays and zero Utility replays. Mean overlap at eight queries was 4.03 services between Utility and Centrality, 3.82 with Neighborhood and 2.16 with Random. The average undirected degree of purchased services was 3.96 for Utility, 5.60 for Centrality, 4.96 for Neighborhood and 1.90 for Random.

## How the comparison changes with budget

| CPU queries | GraphSAGE with Random | Centrality | Neighborhood | Utility | Root queried by Utility |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 4.44% | 7.41% | 3.70% | 11.11% | 60.74% |
| 8 | 7.41% | 6.67% | 8.15% | 13.33% | 65.19% |
| 10 | 7.41% | 10.37% | 12.59% | 22.22% | 66.67% |
| 20 | 20.74% | 32.59% | 31.11% | 26.67% | 78.52% |
| 30 | 27.41% | 34.07% | 34.07% | 32.59% | 85.19% |
| 41 | 37.78% | 37.78% | 37.78% | 37.78% | 100% |

| Normalized top-1 area | Random | Centrality | Neighborhood | Utility | Utility minus Random in points [95% interval] |
| --- | ---: | ---: | ---: | ---: | ---: |
| GraphSAGE | 21.46% | 27.26% | 27.17% | 27.78% | +6.32 [+2.90, +10.26] |
| XGBoost | 20.55% | 20.73% | 20.25% | 26.71% | +6.16 [+1.22, +10.96] |
| Logistic regression | 21.37% | 27.12% | 26.17% | 32.85% | +11.48 [+4.82, +17.91] |
| BARO score | 19.29% | 26.98% | 25.77% | 27.77% | +8.48 [+3.18, +13.65] |
| Median-MAD | 12.49% | 12.67% | 12.91% | 20.91% | +8.42 [+3.08, +14.45] |

For GraphSAGE, Utility minus Centrality was +6.67 points [+2.22, +11.11] at eight and +0.51 [−3.15, +4.13] across the curve. Utility minus Neighborhood was +5.19 [−0.74, +12.59] at eight and +0.61 [−3.67, +5.18] across the curve. The areas use trapezoids on the six measured budgets divided by 36. The new point changes the integration grid. All 75 control rows on the original grid matched Sprint 10 exactly. Sprint 11 used policy-specific training, so its results are separate.

Each partial point uses three seeded orders per incident (7, 17 and 27). The shared full point has 45 observations. Paired 95% intervals use 2,000 bootstrap draws over 15 configuration groups after averaging order seeds and repetitions. Predictions stay fixed and intervals are unadjusted for multiplicity. The 135 replays per partial budget represent 45 incidents. All five injected service identities recur in every outer training partition. The graph alone can carry information about service roles. No claim of transfer to unseen roots follows.

## Training, inference and cost

The [runner](../src/faultlens/tt_utility.py) replays the 45 training incidents at known onset with 32 seconds of CPU measurements on each side. For each outer fold the [learner](../src/faultlens/utility.py) uses 36 incidents. Four inner logistic teachers each train on 27 and label the other nine. The signed reduction in true-service log loss trains a shallow XGBoost regressor using only observable action descriptors. Each regressor sees 972 prefixes and 28,296 action targets. Across five fits, 32,112 of 141,480 correlated targets were negative. Ranking uses the original random-mask training scheme with 80 fold bundles shared by all four policies.

A post-run diagnostic summed predicted gains for the first eight purchases and compared them with realized changes in true-service log probability. For each trajectory we averaged log probability changes from the four inner teachers in its outer fold, relative to the uniform empty state. Mean predicted / realized totals in natural log units were 0.123 / 0.132 for Random, 0.278 / 0.302 for Centrality, 0.321 / 0.333 for Neighborhood and 0.761 / 0.711 for Utility. These teachers optimize a different objective from GraphSAGE top-1. The diagnostic uses evaluation labels after selection and supplies no signal to the selector.

There were 1,845 offline training queries and 41,265 evaluation queries across 2,745 acquisitions, producing 13,725 rankings. No failed requests, unavailable results or abstentions. At 66 of 9,855 Utility decisions even the largest predicted gain was negative. Acquisition continued under the fixed budget. Each query cost one credit. Pre-alert snapshots totaled 426,754 encoded bytes across 45 cases outside the tariff. Equal query counts do not imply equal bytes or elapsed time.

The CPU command took **308.62 s** from a verified cache, including 18.46 s for policy training with its replay and 112.76 s for evaluation replay. Selection took 8.26 s within replay (0.84 ms per Utility choice). Timings exclude interpreter startup and final manifest writing. Other checks ran concurrently. Validation, calibration and test telemetry remain sealed. A useful next check is to hold out entire root services and compare Utility against a graph-only version on the same training inventory.

## Reproduction and checks

Use the [locked setup](../README.md). With an empty cache run `faultlens tt-utility --fetch`. The commands below used the verified local cache.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli tt-utility
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q --tb=short
```

Ruff, formatting, strict mypy (58 files) and pip check passed. The editable installation passed 206 offline tests in 8.22 s. New tests cover the broker boundary, all 128 masks on a seven-service fixture, signed action gains, fold isolation, graph permutation and control drift.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --ignore=checks/test_tt_utility_public.py --junitxml=artifacts/sprint12-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint12-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint12-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint12-retrain.xml
python -m pytest -q checks/test_tt_utility_public.py --tb=short --junitxml=artifacts/sprint12-utility.xml
```

The installed wheel passed **218 tests** across five runs. The offline suite and eight public checks passed 214/214 in 242.60 s. The separate public checks passed for Sprint 09 (187.86 s), Sprint 10 (249.84 s), Sprint 11 (333.88 s) and [Sprint 12](../checks/test_tt_utility_public.py) (331.19 s). Zero failures or skips. The synthetic demo matched byte for byte. The independent rerun reproduced the aggregate and SVG, verified all 9,855 Utility choices from paid prefixes, audited folds and checked rankings against the ledgers. Verified 99 manifest entries plus timing and 144 chart points on 24 curves. Aggregate SHA-256 `392c701e1e7c13617ce7d3bbffe885ef11479e31742ce707ba006c558e5f721e`. The [workflow](../.github/workflows/ci.yml) adds manual `tt_utility_data` verification. Ordinary pull requests remain offline.

# FaultLens · Sprint 11 reproducibility report

**Version 0.11.0** · Windows x64, CPython 3.13.1, CPU only. [Sprint scope](../SPRINT_11.md) · [Protocol](adr/0012-tt-retrain.md) · [Settings](../configs/tt-retrain.json) · [Aggregate](examples/tt-retrain.json) · [Paired intervals](examples/tt-retrain.svg)

## Training on Centrality and Neighborhood purchases

The evaluation evidence stays fixed within each policy. Sprint 10 trained on uniformly random CPU queries. Sprint 11 trains on the same policy used for evaluation. Across the six learned comparisons, the normalized area under the top-1 accuracy curve improved by 2.84–5.90 percentage points. Five paired intervals exclude zero. The largest point estimate, GraphSAGE with Centrality, also has the widest interval.

| Ranker | Query policy | Sprint 10 area | Sprint 11 area | Gain (pp) | Paired 95% interval (pp) |
| --- | --- | ---: | ---: | ---: | ---: |
| GraphSAGE | Centrality | 27.44% | 33.33% | +5.90 | [−0.12, +12.59] |
| GraphSAGE | Neighborhood | 27.23% | 32.92% | +5.69 | [+0.98, +11.45] |
| XGBoost | Centrality | 20.75% | 24.58% | +3.83 | [+1.15, +6.82] |
| XGBoost | Neighborhood | 20.19% | 24.63% | +4.44 | [+1.93, +6.99] |
| Logistic regression | Centrality | 27.16% | 30.00% | +2.84 | [+1.11, +5.08] |
| Logistic regression | Neighborhood | 26.13% | 29.74% | +3.61 | [+1.28, +6.41] |
| BARO score | Centrality | 27.02% | 27.02% | +0.00 | [+0.00, +0.00] |
| BARO score | Neighborhood | 25.63% | 25.63% | +0.00 | [+0.00, +0.00] |
| Median-MAD | Centrality | 12.64% | 12.64% | +0.00 | [+0.00, +0.00] |
| Median-MAD | Neighborhood | 12.85% | 12.85% | +0.00 | [+0.00, +0.00] |

The primary summary integrates the five measured top-1 points by trapezoids over 5–41 paid CPU queries and divides by 36. Changes use unrounded values. Statistical controls are recomputed without fitting. At 41 every service is observed, so both versions use the original full-budget predictions. The 41-query point contributes no training difference.

All six area gains remain positive if tied leaders share the top-1 credit equally. Under that sensitivity check, GraphSAGE gains 5.88 points for Centrality and 5.62 for Neighborhood. XGBoost gains 3.27 and 3.50, and logistic regression gains 2.74 and 3.54 respectively.

## GraphSAGE by query budget

| Policy | Queries | Previous top-1 | Refit top-1 | Gain (pp) | Paired 95% interval (pp) | Refit top-3 | Refit MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Centrality | 5 | 7.41% | 12.59% | +5.19 | [−3.72, +14.81] | 22.22% | 0.251 |
| Centrality | 10 | 10.37% | 15.56% | +5.19 | [−3.70, +15.56] | 30.37% | 0.284 |
| Centrality | 20 | 32.59% | 38.52% | +5.93 | [−3.70, +16.30] | 54.07% | 0.488 |
| Centrality | 30 | 34.07% | 43.70% | +9.63 | [−0.74, +21.48] | 54.81% | 0.524 |
| Centrality | 41 | 37.78% | 37.78% | +0.00 | [+0.00, +0.00] | 57.78% | 0.505 |
| Neighborhood | 5 | 3.70% | 8.89% | +5.19 | [−0.74, +11.85] | 20.00% | 0.214 |
| Neighborhood | 10 | 12.59% | 17.78% | +5.19 | [−0.74, +12.59] | 30.37% | 0.294 |
| Neighborhood | 20 | 31.11% | 36.30% | +5.19 | [−4.44, +17.04] | 53.33% | 0.474 |
| Neighborhood | 30 | 34.07% | 43.70% | +9.63 | [−0.74, +21.48] | 54.81% | 0.524 |
| Neighborhood | 41 | 37.78% | 37.78% | +0.00 | [+0.00, +0.00] | 57.78% | 0.505 |

At 30 queries GraphSAGE gained 17 correct first choices and lost four across 135 paired replays. Its new totals by acquisition seed were 19, 21 and 19 of 45. Both policies purchased identical service sets at 30 and produced 15 identical fold bundles. The 30-query result is higher than the full reference on top-1 and lower on top-3. An exploratory paired comparison against 41 gives +5.93 top-1 points [−1.48, +13.33]. This does not establish an advantage for fewer queries. At 20 queries Centrality moved from 44 to 52 correct first choices across 135 replays.

The [runner](../src/faultlens/tt_retrain.py) verifies the Sprint 10 aggregate and guided ledger before fitting and checks the prior per-case results before pairing. Each of 120 bundles uses one policy, partial budget, acquisition seed and fold. Thirty-six training incidents supply 1,476 candidate rows per fit. Nine incidents from three held configurations remain outside fitting, scaling and stopping. GraphSAGE selects epochs on a grouped 27/9 split and refits on 36 for each of three model seeds. The original CPU windows, sample masks, pre-alert call graph and 41 candidates are unchanged. No new telemetry was purchased. The pre-alert graphs remain outside the CPU query budget.

Replaying 1,080 acquisitions representing 17,550 charged queries produced 5,400 rankings, with no acquisition failures, unavailable responses or abstentions. The aggregate includes top-3, MRR, uniform tie sensitivity, root query coverage and byte counts. Prior results were known. The paired intervals resample 15 configurations 2,000 times with fixed predictions, equal seed counts within cases and no multiplicity correction. The 135 replays at each partial budget describe 45 incidents. All results use the training split at known onset. Validation, calibration and test telemetry remain sealed.

Next, evaluate a learned acquisition rule against both policy-specific baselines using common budgets, including an explicit 8-query point for the roughly 20% retrieval target. Freeze that comparison before scoring.

## Reproduction and checks

Use the [locked setup](../README.md). From an empty cache run `faultlens tt-retrain --fetch`. The command builds the Sprint 10 reference if its directory is absent. If a prior run was interrupted or the reference pins fail, inspect the local files before rebuilding with `faultlens tt-policies`. The measured CPU run reused the pinned reference and took 293.79 s, including 8.24 s for verification and replay loading. Startup and final manifest writing are excluded. Other local checks ran concurrently.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli tt-retrain
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
```

Ruff, formatting, strict mypy (54 files) and pip check passed. **193 offline tests passed in 8.47 s**. The [14 new offline tests](../tests/test_tt_retrain.py) cover signed effects, interpolation, control invariance, mismatched pairs, reference integrity and output isolation. The [public check](../checks/test_tt_retrain_public.py) repeats the 120 fits, reconstructs training matrices from paid records, checks scaling and fold membership, and computes paired top-1 changes and areas from the saved decisions.

The installed wheel passed **204 tests** across four runs. The offline suite plus eight earlier public checks passed 201/201 in 246.37 s. Separate public checks passed for Sprint 09 (186.72 s), Sprint 10 (243.78 s) and Sprint 11 (215.61 s). The initial Sprint 11 check ran before the example JSON was available. The complete rerun used the published aggregate and SVG. No failures or skips in the final runs. The demo matched byte for byte.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
if ($LASTEXITCODE) {throw "build failed"}
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_retrain_public.py --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --junitxml=artifacts/sprint11-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint11-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint11-policies.xml
python -m pytest -q checks/test_tt_retrain_public.py --tb=short --junitxml=artifacts/sprint11-retrain.xml
```

A separate local audit verified all 221,400 service logits by reloading learned parameters and reconstructing statistical scores from raw purchased samples. All 2,160 statistical control decisions matched Sprint 10 exactly. Verified all 128 manifest entries, timing and the six plotted differences. Aggregate SHA-256 `15b0f0cff1e781485b461496ce536185d092b57d421a05688e9b58a7aed4ab07`. The [CI workflow](../.github/workflows/ci.yml) offers manual `tt_retrain_data` verification and keeps ordinary pull requests offline.

# FaultLens · Sprint 10 reproducibility report

**Version 0.10.0** · Windows x64, CPython 3.13.1, CPU only. [Sprint scope](../SPRINT_10.md) · [Protocol](adr/0011-tt-policies.md) · [Settings](../configs/tt-policies.json) · [Aggregate](examples/tt-policies.json) · [Policy curves](examples/tt-policies.svg)

## Does graph-guided acquisition help?

With 20 CPU queries, centrality reached the injected service in 105 of 135 replays, neighborhood expansion in 104 and random selection in 67. GraphSAGE placed it first in 44, 42 and 28 replays respectively. Its paired top-1 gains over random were 11.9 percentage points [5.9, 19.3] for centrality and 10.4 [4.4, 16.3] for neighborhood expansion. The highest observed top-1 at 20 was BARO score with centrality (33.3%).

| Queries | Random root coverage | Centrality | Neighborhood | Mean CPU bytes returned, random / centrality / neighborhood |
| ---: | ---: | ---: | ---: | ---: |
| 5 | 9.6% | 20.0% | 17.8% | 9,502 / 9,253 / 9,245 |
| 10 | 20.7% | 36.3% | 38.5% | 18,961 / 18,461 / 18,545 |
| 20 | 49.6% | 77.8% | 77.0% | 37,952 / 37,225 / 37,250 |
| 30 | 74.1% | 84.4% | 84.4% | 56,942 / 56,470 / 56,470 |
| 41 | 100% | 100% | 100% | 77,805 / 77,805 / 77,805 |

The two [graph policies](../src/faultlens/graph_policy.py) selected identical service sets in 24, 7, 41 and 135 of 135 paired replays at 5, 10, 20 and 30 queries respectively. Every snapshot touched at most 26 candidates. Once both policies had queried all connected services, they selected isolates in the same seeded order. Two incidents had no eligible links and used the random order throughout. Call edges represent observed traffic.

## Normalized area under the top-1 accuracy curve

The [comparison](../src/faultlens/tt_policies.py) integrates accuracy between 5 and 41 queries using trapezoids and divides by the 36-query span. Higher values indicate greater average accuracy over that range. The last two columns show percentage-point changes against random with paired 95% group bootstrap intervals.

| Ranker | Random | Centrality | Neighborhood | Centrality gain | Neighborhood gain |
| --- | ---: | ---: | ---: | ---: | ---: |
| GraphSAGE | 21.38% | 27.44% | 27.23% | +6.06 [+3.14, +8.82] | +5.85 [+2.72, +8.92] |
| XGBoost | 20.71% | 20.75% | 20.19% | +0.04 [−5.41, +5.05] | −0.52 [−4.80, +3.36] |
| Logistic regression | 21.41% | 27.16% | 26.13% | +5.75 [−0.21, +12.35] | +4.72 [−0.34, +9.51] |
| BARO score | 19.16% | 27.02% | 25.63% | +7.86 [+1.68, +14.15] | +6.47 [+1.33, +11.63] |
| Median-MAD | 12.40% | 12.64% | 12.85% | +0.25 [−2.90, +3.06] | +0.45 [−2.08, +2.97] |

GraphSAGE and BARO score had positive area differences with both intervals above zero. For the other three rankers, the intervals include zero. The comparisons use 2,000 draws of whole configuration groups with fixed predictions. No multiple-comparison adjustment or direct test of centrality against neighborhood expansion. The graph policies receive a supplied pre-alert snapshot, totaling 426,754 bytes over the 45 cases outside the query tariff. Known onset makes BARO a localization score only.

The experiment reuses 45 training incidents in 15 configurations with five held-out folds. At each partial budget the three acquisition seeds supply three paired orders per incident. Each order has its own capped broker. The full reference runs once per incident. There were 1,665 acquisitions, 28,170 paid queries and 8,325 rankings with zero failed acquisitions, unavailable responses or abstentions. The table and chart repeat the common 41-query reference for clarity. The 65 model bundles use only random training acquisitions at partial budgets. Holding weights fixed isolates the change in the observed services. The distribution shift may affect learned rankers. Scores use the original inventory-order tie rule. Expected top-1 with uniform ties is in the aggregate.

These are exploratory training results with a previously known random baseline. No validation, calibration or test telemetry was opened. Next, compare policy-specific retraining against these fixed rankers on identical purchases, then evaluate learned acquisition against the same reference grid.

## Reproduction and checks

Use the [locked setup](../README.md). For an empty cache run `faultlens tt-policies --fetch`. The final cached run took 179.39 s including 71.38 s for verification and acquisition, with other local checks running concurrently, excluding startup and final manifest writing.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli tt-policies
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
```

Ruff, formatting, strict mypy (51 files) and pip check passed. **179 offline tests passed in 5.01 s**. The [14 new tests](../tests/test_tt_policies.py) cover distinct degree, fallback on empty graphs, evidence isolation, shifts and ties, query order, inference batch boundaries, pairing, area and chart geometry. The [public check](../checks/test_tt_policies_public.py) reconstructs every partial purchase, checks budget ledgers, held groups and baseline parity, and recomputes coverage, top-1 and normalized areas.

An initial run combined multiple policies in a single logistic regression prediction batch. Sub-1e-15 rounding differences shifted a tie and changed the 20-query reference MRR. The correction preserves the original prediction batch size per policy. All 65 fitted bundles and 2,925 reference decisions now match the prior local Sprint 09 artifacts exactly. The 90 plotted coordinates were checked against the measured values.

The final wheel passed **189 tests** in three concurrent invocations. The offline suite plus eight previous public checks passed 187/187 in 194.15 s. The Sprint 09 budget check passed 1/1 in 144.38 s. The new policy reproduction passed 1/1 in 190.19 s. No failures or skips. The synthetic demo matched byte for byte. An independent local audit reconstructed all 341,325 service logits from the saved parameters and acquired samples within absolute and relative tolerances of 1e-10.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_policies_public.py --ignore=checks/test_tt_budgets_public.py --junitxml=artifacts/sprint10-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint10-budgets.xml
python -m pytest -q checks/test_tt_policies_public.py --tb=short --junitxml=artifacts/sprint10-policies.xml
```

Verified all 76 artifact checksums plus timing. Aggregate SHA-256 `e7a59ba41c3e998488a431bec71efc981ae806e37e413e0ca5ad71027b1b5f3a`. Only the aggregate and plot are published. The [workflow](../.github/workflows/ci.yml) adds manual `tt_policies_data` reproduction. Pull requests still run the offline checks.

# FaultLens · Sprint 09 reproducibility report

**Version 0.9.0** · Windows x64, CPython 3.13.1, CPU only. [Sprint scope](../SPRINT_09.md) · [Protocol](adr/0010-tt-budgets.md) · [Settings](../configs/tt-budgets.json) · [Aggregate](examples/tt-budgets.json) · [Accuracy–cost curve](examples/tt-budgets.svg)

## Train Ticket accuracy at five CPU budgets

Reducing the budget from 41 to 30 cut paid queries by 26.8%. Logistic regression had the highest observed top-1 at 30, down 3.0 percentage points from its own full-budget result. The paired 95% interval [−11.1, +4.4] includes substantial losses. GraphSAGE lost 10.4 points [−17.0, −4.4]. At 20 queries, GraphSAGE led XGBoost by just one first-place hit across 135 replays. BARO score led on top-3 at that budget (35.6%).

| Paid queries | GraphSAGE top-1 | XGBoost | Logistic regression | BARO score | Median-MAD |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 4.4% | 0.0% | 5.9% | 7.4% | 3.7% |
| 10 | 7.4% | 8.9% | 8.1% | 10.4% | 5.2% |
| 20 | 20.7% | 20.0% | 19.3% | 17.8% | 12.6% |
| 30 | 27.4% | 28.1% | 30.4% | 24.4% | 17.8% |
| 41 | 37.8% | 33.3% | 33.3% | 28.9% | 15.6% |

| Paid queries | Replays reaching the root | Mean logical bytes scanned | Mean bytes returned |
| ---: | ---: | ---: | ---: |
| 5 | 13/135 (9.6%) | 77,874 | 9,502 |
| 10 | 28/135 (20.7%) | 155,699 | 18,961 |
| 20 | 67/135 (49.6%) | 311,414 | 37,952 |
| 30 | 100/135 (74.1%) | 467,145 | 56,942 |
| 41 | 45/45 (100%) | 638,418 | 77,805 |

The [runner](../src/faultlens/tt_budgets.py) replayed 45 training incidents in 15 service and fault groups. Acquisition seeds 7, 17 and 27 each generate one random order per incident. Each order supplies four nested prefixes. The full reference runs once in the original order. Each replay starts with a fresh broker and all 41 candidates. The pre-alert graphs totaled 426,754 bytes across the 45 incidents, supplied outside the CPU tariff. Only GraphSAGE uses their edges. BARO uses its localization score with onset supplied. There were 585 acquisitions, 10,620 paid queries and 2,925 decisions, with zero failures, unavailable responses or abstentions.

The 13 schedules each use five grouped folds. Each fit uses 36 cases with nine held out and retains Sprint 08 graph stopping and refitting. Outcomes are averaged over order seeds within each incident. The aggregate fields `delta_vs_full`, `low` and `high` give the difference in top-1 probability from the same model at 41 and its paired 95% interval. The intervals use 2,000 resamples of whole configurations with predictions fixed, without multiplicity adjustment. They do not establish equivalence or superiority between methods.

Five-query XGBoost had 124 first-place ties across 135 replays. All 36 unqueried services tied for first in 87 replays, with identical zero feature rows. The root was among the leaders in 78 replays, but inventory order never put it first. Uniform tie breaking gives 1.9% expected top-1. At 20 queries, it raises XGBoost from 20.0% to 21.5%, enough to change the point estimate ordering with GraphSAGE. Treat small gaps cautiously.

The full reference was known. This experiment measures random acquisition and matched retraining at known onset. It does not evaluate an adaptive policy or an exact 20% budget. Validation, calibration and test telemetry remain sealed. Next, compare an acquisition policy using only pre-alert information against these same budgets, tracking root query coverage separately from ranking accuracy.

## Reproduction and checks

Follow the [locked setup](../README.md). Run `faultlens tt-budgets --fetch` for a fresh cache. The cached CPU run took **134.89 s** including **29.12 s** for verification and replay, excluding interpreter startup and final manifest work.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli tt-budgets
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
```

Ruff, formatting, strict mypy (47 files) and pip check passed. **165 offline tests passed in 4.57 s**. The [13 new offline tests](../tests/test_tt_budgets.py) cover hidden samples, broker limits, reproducible orders, mismatched evidence, paired differences and chart geometry. The [public check](../checks/test_tt_budgets_public.py) rebuilds all 65 fold bundles, verifies the purchased prefixes against the full trace, checks held groups and recomputes accuracy, MRR and root coverage from the decisions.

The installed wheel passed **174 tests** in two separate invocations. The offline suite and eight existing public checks passed 173/173 in 167.94 s. The new budget reproduction passed 1/1 in 128.15 s. No failures or skips in these final runs. The demo matched byte for byte. An earlier check caught a text encoding regression in the Sprint 08 SVG subtitle. The corrected build reproduces the original chart.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --ignore=checks/test_tt_budgets_public.py --junitxml=artifacts/sprint09-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
python -m pytest -q checks/test_tt_budgets_public.py --tb=short --junitxml=artifacts/sprint09-budgets.xml
```

All 225 full-budget decisions matched the prior local Sprint 08 run. A separate local audit reloaded the learned weights, recomputed the statistical scores from acquired samples and matched all 119,925 service logits within absolute and relative tolerances of 1e-10. Verified 75 manifest entries plus timing. Aggregate SHA-256 `ba374afac3d13199ceca537dfd455093e5e2a468f43f45c91fb3f5b71eda17af`. Only the aggregate and SVG are published. The [CI workflow](../.github/workflows/ci.yml) includes a manual `tt_budgets_data` option and keeps default pull requests offline.

# FaultLens · Sprint 08 reproducibility report

**Version 0.8.0** · Windows x64, CPython 3.13.1, CPU only. [Sprint scope](../SPRINT_08.md) · [Protocol](adr/0009-tt-baselines.md) · [Settings](../configs/tt-baselines.json) · [Aggregate](examples/tt-baselines.json) · [Paired intervals](examples/tt-baselines.svg)

## Five rankers on Train Ticket

GraphSAGE placed the injected service first in two more incidents than each tabular model. It gained seven cases and lost five against XGBoost. The difference is uncertain across configurations. Only the interval against Median-MAD excludes zero.

| Ranker | Top-1 | Top-3 | MRR | Tied first | Expected top-1 with uniform ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| GraphSAGE | 17/45 (37.8%) | 26/45 (57.8%) | .505 | 0 | 37.8% |
| XGBoost | 15/45 (33.3%) | 24/45 (53.3%) | .471 | 8 | 34.4% |
| Logistic regression | 15/45 (33.3%) | 23/45 (51.1%) | .473 | 0 | 33.3% |
| BARO score | 13/45 (28.9%) | 21/45 (46.7%) | .441 | 0 | 28.9% |
| Median-MAD | 7/45 (15.6%) | 13/45 (28.9%) | .282 | 0 | 15.6% |

| GraphSAGE minus baseline | Gained / lost / unchanged | Top-1 difference in percentage points | Paired 95% interval |
| --- | ---: | ---: | ---: |
| XGBoost | 7 / 5 / 33 | +4.4 | [−11.1, +20.0] |
| Logistic regression | 6 / 4 / 35 | +4.4 | [−6.7, +15.6] |
| BARO score | 8 / 4 / 33 | +8.9 | [−2.2, +20.0] |
| Median-MAD | 13 / 3 / 29 | +22.2 | [+6.7, +35.6] |

The [runner](../src/faultlens/tt_baselines.py) verified the Sprint 07 trace before fitting. The five methods shared 1,845 paid CPU queries with 118,066 readings and 14 missing positions across 45 incidents. Mean scanned and returned bytes per case were 638,418 and 77,805. The up-front graph snapshots totaled 426,754 additional bytes. Two cases had no eligible links. All 225 rankings covered 41 services with zero failed acquisitions, unavailable responses or abstentions. The primary ranking breaks ties by inventory order. The final column estimates sensitivity to that choice.

Each of five folds held out nine cases across three configurations. The tabular estimators used 1,476 service rows per fit with 36 positives. Only the six CPU fields can be nonzero. Logistic regression standardized on those training rows. XGBoost used unscaled features. GraphSAGE used ordered samples and call edges, selected epochs on a grouped 27/9 split and refit on all 36 cases for each of three seeds. The aggregate field `seeds` counts acquisition schedules. All 45 GraphSAGE rankings, including scores, matched the Sprint 07 local run exactly. BARO used the peak-over-IQR localization score at known onset. This experiment does not measure detection or isolate the effect of topology.

The paired intervals use 2,000 bootstrap draws of 15 configurations with fixed predictions and no multiple-comparison adjustment. The earlier GraphSAGE results were known. Only five services were injected. These findings are exploratory and cover the training partition only. Validation, calibration and test telemetry stayed sealed. Next, compare query budgets on the same folds, including a check for how often the failing service receives a query.

## Reproduction and checks

Use the [locked setup](../README.md) from the repository root. For an empty cache, run `faultlens tt-baselines --fetch` to obtain the pinned Train Ticket subset. The measured run below used the existing cache and took 24.20 s including 13.88 s for acquisition and verification, excluding startup and final manifest writing.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli tt-baselines
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
python -m pytest -q checks/test_tt_baselines_public.py --tb=short
```

Ruff, formatting, strict mypy (44 files) and pip check passed. **152 offline tests passed in 5.10 s** including [seven new tests](../tests/test_tt_baselines.py) covering candidate labels, training scope, tie handling, the chart and trace integrity. The [public check](../checks/test_tt_baselines_public.py) passed in 25.47 s. It reloads every learned model and recomputes statistical scores from individual measurements. It checks all 225 predictions, group membership, query costs, published metrics, chart and output checksums.

The independent wheel installation passed **160 tests in 177.72 s** including eight public-data checks. No failures or skips. The synthetic demo matched the committed example byte for byte.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --junitxml=artifacts/sprint08-tests.xml
faultlens demo | Out-Null
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
```

Verified all 14 files plus timing under `artifacts/tt-baselines/`. The aggregate SHA-256 is `1ade44c20c9afd50f0137402366b04f0b987f833dfdf537bff62c36002502294`. Only the aggregate and chart are published. The [CI workflow](../.github/workflows/ci.yml) keeps pull requests offline and exposes the Train Ticket run through the manual `tt_baselines_data` option.

# FaultLens · Sprint 07 reproducibility report

**Version 0.7.0** · Windows x64, CPython 3.13.1, CPU only. [Sprint scope](../SPRINT_07.md) · [Protocol](adr/0008-in-domain.md) · [Settings](../configs/in-domain.json) · [Measured aggregate](examples/in-domain.json)

## Training system comparison on fixed Train Ticket incidents

Local GraphSAGE improved from 10 to 17 correct first choices against a size-matched transfer ensemble. It gained ten incidents and lost three. Across 15 configurations, seven improved, two declined and six had unchanged top-1 counts. The paired 95% interval reaches zero. Local training looks promising on this sample. It leaves 28 first-choice errors, and the comparison cannot separate the effects of data distribution, topology, task difficulty and model limitations.

| Training system | Architecture | Models per prediction | Top-1 | Top-3 | MRR |
| --- | --- | ---: | ---: | ---: | ---: |
| Train Ticket | GraphSAGE | 3 | 17/45 (37.8%) | 26/45 (57.8%) | .505 |
| Train Ticket | No edges | 3 | 14/45 (31.1%) | 20/45 (44.4%) | .438 |
| Online Boutique | GraphSAGE | 3 | 10/45 (22.2%) | 20/45 (44.4%) | .372 |
| Online Boutique | No edges | 3 | 12/45 (26.7%) | 23/45 (51.1%) | .429 |
| Online Boutique | GraphSAGE | 15 | 8/45 (17.8%) | 20/45 (44.4%) | .356 |
| Online Boutique | No edges | 15 | 13/45 (28.9%) | 23/45 (51.1%) | .442 |

| Paired top-1 difference | Gained / lost | Percentage points | 95% interval |
| --- | ---: | ---: | ---: |
| Local minus matched transfer, GraphSAGE (primary) | 10 / 3 | +15.6 | [0.0, +31.1] |
| Local minus matched transfer, no edges | 3 / 1 | +4.4 | [−4.4, +13.3] |
| Local GraphSAGE minus local no edges | 6 / 3 | +6.7 | [−4.4, +17.8] |
| Local minus full transfer, GraphSAGE | 10 / 1 | +20.0 | [+8.9, +33.3] |
| Local minus full transfer, no edges | 4 / 3 | +2.2 | [−8.9, +15.6] |

The [runner](../src/faultlens/in_domain.py) rebuilt the frozen Online Boutique checkpoints, then scored the same Train Ticket incidents with those checkpoints and local models. Each local fold held out three service and fault groups (nine cases). The remaining 36 cases supplied 27 for optimization and nine for early stopping, followed by a fresh 36-case fit. The matched reference uses the same fold index and seeds from Online Boutique. Both sides average three logits per candidate. The 15-model reference uses all five source folds. Its 90 rankings and logits exactly matched the prior Sprint 06 run.

All six arms shared 45 incident traces and 1,845 paid CPU queries. The trace SHA-256 matched the previous run before any target fitting. All 270 rankings used 41 candidates. There were 118,066 readings, 14 missing sample positions, no failed acquisitions and no abstentions. Mean scanned and returned bytes were 638,418 and 77,805 per incident. Initial graph snapshots totaled 426,754 additional bytes outside the query tariff. Cases without supported edges remained in the cohort.

The intervals use 2,000 resamples of 15 target configurations, holding predictions fixed. The matched source fold assignment is deterministic and does not align service roles. Model count, source mix and training-system effects can interact. No multiplicity adjustment, refitting per draw or calibration. Previous transfer results were known when designing this training-only comparison. Validation, calibration and test telemetry stayed sealed. Next, compare simple statistical and tabular baselines on the same 41-service replay before considering a more complex ranker.

## Reproduction and checks

Use the [locked setup](../README.md) at the repository root. To populate an empty cache run `faultlens in-domain --fetch`. Both training subsets were already cached locally. The timed invocation took 49.59 s, including 14.11 s for source preparation and 14.24 s for target replay, excluding startup and final manifest writing.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli in-domain
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
```

Ruff, formatting, strict mypy (41 files) and pip check passed. **145 offline tests passed in 5.36 s**. [New tests](../tests/test_in_domain.py) cover source fold selection, label scope, configuration isolation, evidence drift and paired counts. The [public reproduction](../checks/test_in_domain_public.py) checks each fold, the prior transfer metrics and the saved predictions for all six arms.

The independent wheel environment used the same dependency lock. **152 passed, 0 failed, 0 skipped in 161.08 s**, including seven public-data checks. The synthetic demo matched byte for byte.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --junitxml=artifacts/sprint07-tests.xml
faultlens demo
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
```

Verified 14 local and 14 source manifest entries under `artifacts/in-domain/`. Aggregate SHA-256 `03f7ded158345d30f02bfae98238a8b28c63f6738a8b1f6d1b663e8a7fa69e51`. The [workflow](../.github/workflows/ci.yml) supports manual `in_domain_data` reproduction while keeping default PR checks offline.

# FaultLens · Sprint 06 reproducibility report

**Version 0.6.0** · CPython 3.13.1 on Windows x64, CPU only. [Sprint scope](../SPRINT_06.md) · [Protocol](adr/0007-transfer.md) · [Target pins](../configs/transfer.json) · [Measured aggregate](examples/transfer.json)

## Frozen Online Boutique models on Train Ticket

The [transfer runner](../src/faultlens/transfer.py) rebuilt five grouped source folds for both architectures with three seeds each. It verified the saved weights and made their arrays read-only. Each target prediction averages 15 source models per architecture. No Train Ticket case contributed to fitting or stopping. The [adapter](../src/faultlens/graph_data.py) maps each system independently. Both sides used only their training partitions. This pilot covers one transfer direction with known injection time. The validation, calibration and test telemetry stayed sealed.

| Train Ticket | Top-1 | Top-3 | MRR |
| --- | ---: | ---: | ---: |
| Observed GraphSAGE | 8/45 (17.8%) | 20/45 (44.4%) | .356 |
| No-edge control | 13/45 (28.9%) | 23/45 (51.1%) | .442 |
| Randomized neighbors | 9/45 (20.0%) | 23/45 (51.1%) | .392 |

The control alone succeeded in five incidents. Both succeeded in eight and missed in 32. GraphSAGE minus control was −11.1 percentage points with a paired 95% interval of [−20.0, −4.4]. The 2,000 bootstrap draws resampled 15 target configurations and held the fitted ensembles fixed. This interval excludes variation from retraining and system choice.

The exploratory perturbation replaced 66.5% of the directed pairs across three seeds while preserving incoming and outgoing degrees. Observed minus randomized top-1 was −2.2 points [−8.9, +4.4]. The incoming weight distribution can change. These results give no evidence of a benefit from the original neighbor assignments on this target. They do not explain the performance gap.

- Of 45 target cases, 43 had eligible pre-alert edges. The observed graph model ranked the root first in 7/43 and the no-edge control in 12/43. Both scored 1/2 on the two cases with unknown topology. These strata are descriptive.
- The training span audit found 27 mapped trace names across 41 candidates. The 32-second snapshots contained 108,728 cross-service associations and totaled 426,754 encoded bytes. Snapshot acquisition costs remain outside the query budget.
- The three arms shared 1,845 CPU queries yielding 118,066 readings. Fourteen sample positions stayed masked. Mean scanned and returned bytes per incident were 638,418 and 77,805. No unavailable channels, failed episodes or abstentions. The denominator remains 45 incidents across 135 rankings.
- Candidate count and total credits change from ten to 41 across systems. Do not interpret the cross-dataset accuracy difference as a pure transfer penalty. Retain the no-edge control. The next research task is a matched within-Train-Ticket baseline to separate task difficulty from the cost of transfer, with the same candidate set and grouped folds.

## Reproduction and verification

Use the [locked setup](../README.md). Missing files come from the pinned release described in the [data card](DATA_CARD.md). With both datasets cached, the verification run took 44.67 s including 18.19 s for source preparation and 21.83 s for target verification and replay. This excludes startup and final manifest writing.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli transfer --fetch --out artifacts/transfer-verify
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
```

Ruff, formatting, strict mypy (38 files) and pip check passed. **137 offline tests passed in 7.60 s**. [Transfer tests](../tests/test_transfer.py) check degree and count preservation, deterministic swaps, service inventory isolation, missing graph fallback and rejection of modified source bundles. The [public check](../checks/test_transfer_public.py) verifies both published aggregates, disjoint groups and incidents, timing, charged evidence and per-service scores for both unperturbed arms.

The separate installed wheel used the same dependency lock. **143 passed, 0 failed, 0 skipped in 161.36 s** including six public data checks. The synthetic demo matched byte for byte. Both local runs produced identical target acquisition traces, predictions and case tables. All eight target and 14 source manifest entries verified.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --junitxml=artifacts/sprint06-tests.xml
faultlens demo
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
```

Local output includes the source models, acquisition traces, target predictions, per-case tables, metrics, timings and manifests. Aggregate SHA-256 `3776f85754651ad5af5e2330b503492cbd0a886155561da46c81ea9b206ed795`. The [manual workflow](../.github/workflows/ci.yml) adds an independent `transfer_data` option. Default PR checks stay offline.

# FaultLens · Sprint 05 reproducibility report

**Version 0.5.0** · CPython 3.13.1 on Windows x64. CPU-only fitting, same locked dependencies. [Sprint scope](../SPRINT_05.md) · [Observed graph protocol](adr/0006-graph.md) · [Inventory](examples/graph-inventory.json) · [Measured aggregate](examples/graph.json)

## Directed GraphSAGE on RE2-OB

The [inventory adapter](../src/faultlens/graph_data.py) counted 240 traced cases in four of the nine RCAEval datasets. The [data card](DATA_CARD.md) describes the 735-case index, license, selection and trace assumptions. The local run verified 91 pinned Parquet files totaling 436,368,649 bytes. Only 45 training cases supplied metric and trace payloads. The remaining RE2-OB partitions each contain 15 cases. Their telemetry and the previous RE1 holdouts stayed sealed.

| Model | Top-1 | Top-3 | MRR |
| --- | ---: | ---: | ---: |
| Temporal GraphSAGE | 33/45 (73.3%) | 38/45 (84.4%) | .814 |
| Same network without messages | 32/45 (71.1%) | 40/45 (88.9%) | .799 |

Both models ranked the root first in 30 cases and missed it in ten. GraphSAGE alone succeeded in three and the control alone in two. The paired top-1 difference was +2.2 percentage points with a 95% bootstrap interval of [−8.9, +11.2]. The 2,000 draws resampled 15 configurations with predictions fixed. The control had better top-3 accuracy. There is insufficient evidence to select GraphSAGE over the control.

- The [graph builder](../src/faultlens/graph_data.py) counted 168,216 eligible cross-service parent-child associations in the 32 seconds before known onset. In 44 cases nine directed edges connected seven services. In one case two edges connected three. All ten candidates remained eligible. The snapshots totaled 95,861 encoded bytes and were provided as initial context outside the CPU budget. Trace collection overhead is unpriced.
- Ten one-credit CPU queries per case yielded 28,799 of 28,800 possible readings. The missing sample stayed masked. Average scanned and returned CPU bytes were 155,377 and 18,607 per incident. No failed queries, unavailable windows or abstentions.
- The [model](../src/faultlens/graphsage.py) learns a temporal convolution and two directed message layers. The [evaluator](../src/faultlens/graph_eval.py) disables both directions in the control. Each fold uses 27 cases for optimization, nine for stopping and 36 for the fresh refit. The remaining nine supply outer predictions. Three seeds were averaged before ranking. The five folds produced 90 ensemble rankings from 45 distinct incidents.
- These are uncalibrated rankings at known onset on one system. The graph can reveal structural roles. Counts reflect instrumentation and the assumption that completed spans were immediately available. The experiment does not establish causality or transfer. Next, audit Train Ticket service mapping and trace clocks and test whether the observed structure helps beyond service role and degree.

## Commands and verification

Use the [locked setup](../README.md) at the repository root. The index and training payloads were fetched once with the pinned downloader. Subsequent runs can omit `--fetch`. The timed offline invocation took 13.08 s, including 7.87 s for inventory, verification and replay, excluding interpreter startup and final manifest writing.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
faultlens graph --inventory --fetch
faultlens graph --fetch --out artifacts/graph-verify
python -W error::RuntimeWarning -m faultlens.cli graph
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
python -m pytest -q checks/test_graph_public.py
```

Ruff, formatting, strict mypy (35 files) and pip check passed. **124 offline tests passed in 8.22 s**. The [graph tests](../tests/test_graph.py) cover trace isolation, completed spans, missing edges, message direction, permutations, gradients and checksums. The [public reproduction](../checks/test_graph_public.py) independently reloaded both saved ensembles and checked the scores, acquisition hashes, timing boundaries, split membership and aggregate. Its standalone rerun passed in 24.48 s.

The independent wheel environment used the same lockfile. **129 passed, 0 failed, 0 skipped in 123.28 s**, including four RE1 checks and one RE2 check. The synthetic demo matched byte for byte.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --junitxml=artifacts/sprint05-tests.xml
faultlens demo
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
```

Verified all 14 manifest entries under `artifacts/graph/`, including local fold models, predictions, acquisition traces, JSON and Parquet tables. Aggregate SHA-256 `64ba0555c7ed91c965b1862e4102d2f06fa1687e9e6af91592d0cedf877f80ef`. The [workflow](../.github/workflows/ci.yml) keeps PR checks offline and adds a separate manual `graph_data` option for the full reproduction.

# FaultLens · Sprint 04 reproducibility report

**Version 0.4.0** · Windows x64, CPython 3.13.1, single-threaded CPU fitting with the existing locked dependencies. [Sprint scope](../SPRINT_04.md) · [Protocol](adr/0005-temporal.md) · [Settings](../configs/temporal.json) · [Measured aggregate](examples/temporal.json)

## Does the temporal branch help?

On the primary ten-credit schedule, four additional incidents ranked first correctly and none switched from correct to incorrect. Against the summary control the paired difference was +5.3 percentage points, with a 95% group bootstrap interval of [+1.3, +10.7]. Against logistic regression it was +2.7 points [−2.7, +9.3]. At twenty credits the temporal and summary models got exactly the same cases right. Their observed paired difference and both interval endpoints were zero. That result does not establish equivalence outside this sample.

| Credits | Method | Correct first | Top-1 | Top-3 | MRR |
| ---: | --- | ---: | ---: | ---: | ---: |
| 10 | Temporal Conv1D | 58/75 | 77.3% | 85.3% | .835 |
| 10 | Summary control | 54/75 | 72.0% | 84.0% | .805 |
| 10 | Logistic regression | 56/75 | 74.7% | 82.7% | .808 |
| 10 | XGBoost | 54/75 | 72.0% | 82.7% | .801 |
| 20 | Temporal Conv1D | 60/75 | 80.0% | 84.0% | .843 |
| 20 | Summary control | 60/75 | 80.0% | 84.0% | .844 |
| 20 | Logistic regression | 59/75 | 78.7% | 84.0% | .832 |
| 20 | XGBoost | 54/75 | 72.0% | 84.0% | .797 |

The [broker](../src/faultlens/replay.py) returned 64 points per charged slot. Mean scanned / returned bytes were 155,233 / 18,452 at ten credits and 302,163 / 30,720 at twenty. All four rankers shared the responses. The summary control and both tabular models ignored the points. The two tabular references matched their Sprint 03 ranking metrics exactly. Across 150 trajectories and 600 predictions there were no failed acquisitions, unavailable slots or abstentions.

The [ranker](../src/faultlens/temporal.py) learns shared filters, with no graph or service identifiers. [Nested evaluation](../src/faultlens/temporal_eval.py) used 45 incidents for optimization, 15 for early stopping and a fresh refit on all 60 before scoring 15 outer cases. The three model seeds yield one ensemble prediction per incident and schedule. The JSON field `seeds` counts acquisition repeats. The field `model_seeds` lists the three initializations. Of 60 selected training durations, 28 reached the fixed 40-epoch limit. No extension or post-hoc tuning was applied.

The paired intervals use 2,000 resamples of 15 groups with predictions fixed. The primary ablation changes capacity as well as observations. Known onset, one system, few groups, fully observed CPU and memory and repeated use of training data limit interpretation. Validation, calibration and test payloads remain sealed. No champion selection, calibrated probabilities or claims of graph benefit. Next, audit configuration support and observed calls across systems before a matched graph experiment.

## Reproduction and verification

From the repository root with the [locked setup](../README.md) and verified public archive already present, the first temporal run took 27.35 s including 8.40 s of replay on this machine. Timing excludes package startup and final manifest writing. Aggregate SHA-256 `23de617bbd46ea94d2c7ba74bfd9a61af729d76542fc9a86e2deab258a58339c`. Local outputs in `artifacts/temporal/` include charged traces, fold assignments, ten model bundles, predictions, JSON and Parquet metrics and case rows, timing and a checksum manifest.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
$env:TEMP="$PWD\.venv"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli temporal
ruff check src tests checks
ruff format --check src tests checks
mypy
python -m pytest -q
```

Ruff, formatting, strict mypy (30 files) and pip check passed. **113 offline tests passed in 5.23 s**. [New tests](../tests/test_temporal.py) check late arrivals, cost, masking, service permutation, causal convolution windows, finite-difference gradients, determinism and stopping.

The independent environment had the same locked dependencies. **117 passed, 0 failed, 0 skipped in 63.86 s** including four archive checks. The [temporal integration test](../checks/test_temporal_public.py) checked the 150 allowed archive reads, disjoint folds, all saved temporal scores, reference parity, manifest and aggregate. The synthetic demo matched byte for byte.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --junitxml=artifacts/sprint04-tests.xml
faultlens demo
if ((Get-FileHash artifacts/demo/eval.json).Hash -ne (Get-FileHash docs/examples/eval.json).Hash) {throw 'demo mismatch'}
```

# FaultLens · Sprint 03 reproducibility report

**Version 0.3.0** · CPython 3.13.1 on Windows 11 x64. The CPU-only [tabular comparison](../SPRINT_03.md) uses the existing training split. No validation, calibration or test payloads were opened. The [protocol](adr/0004-tabular.md) and [fold assignments](../configs/tabular.json) were fixed before fitting.

## Grouped out-of-fold results

[Aggregate JSON](examples/tabular.json) · [Paired differences](examples/tabular.svg) · [Data card](DATA_CARD.md)

| Schedule | Credits | Logistic top-1 | Top-3 | MRR | XGBoost top-1 | Top-3 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CPU | 10 | 74.7% | 82.7% | .808 | 72.0% | 82.7% | .801 |
| CPU and memory | 20 | 78.7% | 84.0% | .832 | 72.0% | 84.0% | .797 |
| CPU then random | 20 | 80.9% | 92.0% | .868 | 73.8% | 88.9% | .820 |
| Full catalogue | 50 | 89.3% | 100.0% | .938 | 84.0% | 94.7% | .900 |

On the primary 10-credit schedule, XGBoost had 54 correct first choices and logistic regression had 56. The paired difference was −2.7 percentage points with a 95% group bootstrap interval of [−9.3, +2.7]. The interval includes zero. At the exploratory fixed 20-credit schedule the difference was −6.7 points [−13.3, −1.3]. No multiple-comparison adjustment, refitting inside bootstrap draws or final test. Do not interpret the observed advantage as a release decision.

Five folds each trained on 12 groups and scored the remaining three groups. Each configuration has five cases. Repeated acquisition seeds stay in the same fold and share one case's weight. Across four schedules and two models this gives 40 fits, 450 distinct trajectories and 1,800 output rows including both statistical references. The effective incident denominator remains 75. Both statistical baselines reproduced the previous metrics. No failed episodes or abstentions occurred. The costs are shared across rankers. These are oracle-onset, uncalibrated rankings.

## Implementation and verification

- [Input checks](../src/faultlens/folds.py) enforce the trace digest, scope, ledger, feature order, groups and seed completeness. [Feature projection and fitting](../src/faultlens/tabular.py) use numeric matrices. [Evaluation](../src/faultlens/crossfit.py) joins evaluation targets after prediction and saves the fold artifacts. Only the fit-side binary labels are passed to estimators.
- Pinned scikit-learn 1.7.2, xgboost-cpu 3.1.3, NumPy 2.3.5 and SciPy 1.16.3. XGBoost reported CUDA disabled. The first run triggered a roundoff warning when scaling constant masks with uniform one-third weights. Using the equivalent unweighted moments for equal weights resolved it. Classifier weights remain unchanged. The rerun treated numerical warnings as errors and reproduced the aggregate exactly.
- Default suite **98 passed**. Installed wheel **101 passed, 0 failed, 0 skipped in 40.47 s** including three archive-backed checks. Ruff, formatting, strict mypy (26 Python files), pip check and the synthetic demo comparison passed. The new tests verify saved model scores, train-only moments, grouped folds, seed weighting, evidence identity, statistical references and artifact hashes.
- Outputs under `artifacts/tabular/` include eval.json, paired.svg, predictions.jsonl, metrics and per_case in JSON and Parquet, fits.json, 20 paired model files, timings and manifest.json. Local JUnit report at `artifacts/sprint03-tests.xml`. Aggregate SHA-256 `e532c732581dba4024874c4484bc09eb4f77f88b8d5aa9d15bf0d7798dd28785`.

## Commands

From the repository root with the Python 3.13 virtual environment on PATH. The local run reused the checksum-verified public archive and Sprint 02 traces. The [README](../README.md) includes fresh setup and download steps.

```powershell
python -m pip install --no-index --find-links .venv/wheelhouse -r requirements.lock
python -m pip install --no-index --no-deps --no-build-isolation -e .
python -m pip check
python -W error::RuntimeWarning -m faultlens.cli tabular
python -m pytest -q tests
ruff check src tests checks
ruff format --check src tests checks
mypy
```

For the independent installation, use the locked environment described in Sprint 01 with updated dependencies.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --find-links .venv/wheelhouse -r requirements.lock
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pytest -q tests checks --junitxml=artifacts/sprint03-tests.xml
faultlens demo
```

[CI](../.github/workflows/ci.yml) runs the offline suite on PRs to main and main pushes. Manual dispatch can add public data checks. The counts here refer to local execution. The owner controls merging. Next research task is to audit configuration support across systems before any external evaluation. Keep the original test sealed.

---

# Sprint 02 · historical reproducibility report

**Version 0.2.0** · Windows 11 x64, CPython 3.13.1, CPU only. The [Sprint 02 scope](../SPRINT_02.md) follows the previous handoff. All results below use **training cases with oracle onset**. No tuning, training, calibrated decisions or held-out evaluation occurred.

## Results

[Aggregate JSON](examples/re1-training.json) · [Paired intervals](examples/paired.svg) · [Frozen configuration](../configs/re1-training.json) · [Decision record](adr/0003-training-replay.md) · [Data card](DATA_CARD.md)

75 RE1-OB training incidents in 15 groups produced 450 replay episodes and 900 paired-method output rows. Both methods reused the same evidence in each episode. There were 10,500 charged queries, 556 unavailable responses, zero failed episodes and zero abstentions. Every output was an uncalibrated candidate set. The validation, calibration and frozen test partitions remain sealed.

| Schedule | Credits | MAD top-1 | MAD top-3 | MAD MRR | BARO score top-1 | BARO score top-3 | BARO score MRR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed CPU | 10 | 62.7% | 76.0% | .723 | 72.0% | 86.7% | .810 |
| Fixed CPU and memory | 20 | 60.0% | 77.3% | .710 | 64.0% | 85.3% | .752 |
| CPU then random | 20 | 62.2% | 83.1% | .743 | 65.3% | 90.7% | .784 |
| Fixed full catalogue | 50 | 66.7% | 85.3% | .775 | 76.0% | 92.0% | .852 |

MRR means mean reciprocal rank. Fixed runs have 75 cases each. Random acquisition uses seeds 7, 17 and 27 with seed-level outcomes averaged per incident. Full catalogue means the 50 allowed service-channel queries within 64 seconds. All paired 95% top-1 bootstrap intervals included zero. The CPU-only difference (MAD minus BARO score) was −9.3 percentage points with an interval from −22.7 to +4.0 points. The small, grouped training cohort cannot establish generalization or method superiority.

An exploratory paired check of the fixed 10 and 20 credit results found 9 losses and 3 gains in correct BARO first choices after memory was added. MAD had 3 losses and 1 gain. Additional channels can change the maximum score, including when the new signal belongs to a non-root service. No budget or threshold was changed in response.

## Reproduction and checks

Use the [setup instructions](../README.md) from the project root. With the existing virtual environment, refresh the package after pulling. All dependencies remain pinned. The public archive is required only for the audit, benchmark and two integration checks.

```powershell
$env:Path="$PWD\.venv\Scripts;$env:Path"
python -m pip install --no-deps --no-index --no-build-isolation -e .
python -m pip check
faultlens audit --fetch
faultlens benchmark
python -m pytest -q
ruff check src tests checks
ruff format --check src tests checks
mypy
```

The run used the verified archive already present locally. A second isolated environment used the existing Sprint 01 locked dependencies and a rebuilt, non-editable wheel.

```powershell
$env:Path="$PWD\.venv-check\Scripts;$env:Path"
$env:TEMP="$PWD\.venv-check"
$env:TMP=$env:TEMP
python -m pip install --no-index --no-deps --no-build-isolation --force-reinstall .
python -m pip check
python -m pytest -q tests checks --junitxml=artifacts/sprint02-tests.xml
```

- Offline tests passed 86/86. The installed wheel passed 88/88 including both archive checks, zero failures or skips in 27.37 s. Ruff lint, formatting and strict mypy passed across 21 Python files. Both environments passed pip check.
- The [archive-backed comparison test](../checks/test_training_public.py) rejected any access outside the training split, checked paired hashes and observation references across all episodes and independently recomputed the CPU-only BARO service ranking from CSV for all 75 cases. The original synthetic JSON and SVG examples still match byte for byte.
- The [benchmark command](../src/faultlens/benchmark.py) writes eval.json, paired.svg, per_case and metrics in JSON and Parquet, traces.jsonl, timing.json and manifest.json under artifacts/re1-training/. The two CLI runs matched across the six common deterministic outputs. The second added paired.svg. The installed-wheel check also reproduced the aggregate JSON and chart. Timing varies and is hashed separately.
- Aggregate SHA-256 is `a354b0a129eb61e8e2d17a23e75e2b7af30401132376b652e95702c7606c4fb1`. Protocol SHA-256 is `55dd1701d6c1f7307b13aeb502fa2b21a3321f8241a3ff50875d09530c610e4a`. Keep the local data, per-case metrics, evidence traces and evaluator labels out of Git.

**Limits and next step** — The [scoring code](../src/faultlens/scorers.py) implements a bounded adaptation of the upstream BARO ranking rule. No end-to-end paper reproduction, online detection or causal discovery. The original test partition has only two configurations from one fault family. Before further evaluation, pre-register a broader multi-system grouped design, retain the existing holdout and compare a train-only tabular baseline under matched retrieval. No Linux run has been performed.

---

# Sprint 01 · historical reproducibility report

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
python -m pytest -q tests/test_pipeline.py tests/test_replay.py tests/test_re1.py checks/test_public_pilot.py --junitxml=artifacts/tests.xml
python -c "import json;from pathlib import Path; m=lambda x: json.loads((Path('artifacts')/x/'manifest.json').read_bytes()); assert len(m('demo')['files'])==6 and m('demo')['files']==m('clean')['files'];print('six checksums match')"
```

## Implementation map and boundaries

- [Scope](adr/0001-scope.md) and [replay ADR](adr/0002-replay.md) specify the scope, accounting, decision and verification rules.
- [Contracts](../src/faultlens/contracts.py), [provider and broker](../src/faultlens/replay.py), [synthetic source](../src/faultlens/synthetic.py), [baseline](../src/faultlens/baseline.py) and [controller](../src/faultlens/controller.py) form the investigation path.
- [Evaluator](../src/faultlens/evaluation.py) joins a separate fixture truth after investigation. [Reports](../src/faultlens/report.py), [chart](../src/faultlens/plot.py), [CLI](../src/faultlens/cli.py) and [audit adapter](../src/faultlens/re1.py) provide the runnable interfaces.
- Tests live in tests/ with the explicit real-data check in checks/. Local outputs, raw archive, staging and protected evaluator files are Git-ignored.
- Limits include trusted in-process isolation, a synchronous deadline check without hard interruption, metrics-only summaries, no durable worker resume, no Linux execution and no release license selected. No user credentials or private telemetry are needed.

**Original Sprint 02 recommendation** — Validate units, aliases and missing-channel masks on training data. Freeze a broader grouped protocol and measured tariff before comparing the statistical baseline with a compatible published reference under separately reported full and masked retrieval. Keep the pilot holdout sealed.
