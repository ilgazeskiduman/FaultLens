# FaultLens

**How much telemetry does it take to find a failing service?**

FaultLens replays a distributed-system incident under a fixed query budget. It ranks candidate services from the measurements it has acquired and records the evidence and cost behind each decision. The current research prototype runs on a CPU with Python 3.13.

[Sprint 33 results](docs/examples/resource.json) · [Sprint 32 comparison](docs/examples/leaf-relative.json) · [Data inventory](docs/examples/graph-inventory.json) · [Reproducibility report](docs/STATUS.md) · [Data card](docs/DATA_CARD.md) · [Research blueprint](docs/RESEARCH_BLUEPRINT.md)

## Can the last query distinguish a slow caller from a failing service?

**Sprint 33 recovered the four missed Auth memory diagnoses and four missed Route CPU diagnoses.** With 20% channel loss at a cap of ten, first-choice accuracy rose from **93.0% to 95.7%** at the same cost of 2,846 credits. No previously correct first choice regressed.

| First-choice hits | Sprint 32 relative CPU | New queries with Sprint 32 scoring | Sprint 33 |
| --- | ---: | ---: | ---: |
| Auth memory | 11/15 | 11/15 | **15/15** |
| Route CPU | 11/15 | 14/15 | **15/15** |
| Other cases | 257/270 | 257/270 | 257/270 |
| All faults | 279/300 | 282/300 | **287/300** |

The first nine purchases stayed the same. Two Auth corrections used a sustained rise in span duration. Two more required a paid memory measurement when both CPU and span readings were missing. Three Route corrections came from measuring the downstream service's own span. The fourth paired a CPU spike with longer gaps between calls. These rules rank the affected service using its historical role and purchased evidence.

**Limits.** The 30 target observations repeat six inspected incidents under five masks. Memory was available as recorded. With both memory replies withheld, the result fell to 285/300. Under ten additional masks on the same Train Ticket incidents, Auth improved from 25/30 to 30/30 and Route from 22/30 to 28/30. The release test remains sealed.

[Protocol](SPRINT_33.md) · [Decision rules](docs/adr/0035-resource.md) · [Additional masks](docs/examples/resource-masks.json) · [All budgets and checks](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## What happens when Email's CPU reading is missing?

**Sprint 32 recovered seven of the eight previous misses in the locked experiment. A follow-up recovered the eighth using the same queries.** With 20% channel loss and a cap of ten, first-choice accuracy rose from 90.3% to 92.7% and then 93.0%. Each run cost 2,846 credits. No previously correct first choice regressed.

| First-choice service hits | Sprint 31 | Sprint 32 locked | Relative CPU follow-up |
| --- | ---: | ---: | ---: |
| Email CPU faults | 10/15 | 15/15 | **15/15** |
| Email socket faults | 12/15 | 14/15 | **15/15** |
| Checkout and Auth packet loss | 30/30 | 30/30 | **30/30** |
| All faults | 271/300 | 278/300 | **279/300** |

The first nine purchases stayed the same. When the CPU query for a low-traffic service failed, the policy looked for sustained gaps between calls. If the gaps were inconclusive and relay latency was quiet, it could spend the last credit on the service's own span duration. The final socket miss exposed a problem with absolute CPU changes on a busy service. The [follow-up](docs/adr/0034-relative-leaf.md) checked that increase against the service's baseline.

**How well did this transfer to other outages?** The table repeats six inspected Email incidents under five masks alongside 54 other incidents. Under ten additional masks on those same Email incidents, hits rose from 51/60 to 54/60 and then 55/60. Two CPU and three socket misses remained. The follow-up was designed after seeing the first result. The release test remains sealed.

[Protocol](SPRINT_32.md) · [Locked results](docs/examples/leaf.json) · [Follow-up results](docs/examples/leaf-relative.json) · [Costs and limitations](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Can we still locate packet loss when telemetry goes missing?

**Sprint 31 recovered all 12 missed Checkout and Auth diagnoses and kept the 18 correct ones.** At a cap of ten queries, the overall first-choice accuracy rose from **85.7% to 90.3%** for the same 2,846 credits. The other two gains came from Checkout memory incidents. No previous correct answer became wrong.

| 20% loss on the original four channels | Sprint 30 | New queries scored by Sprint 30 | Sprint 31 with backups unavailable | Sprint 31 with backups as recorded |
| --- | ---: | ---: | ---: | ---: |
| Checkout packet loss | 9/15 | 13/15 | 14/15 | **15/15** |
| Auth packet loss | 9/15 | 9/15 | 13/15 | **15/15** |
| All faults | 257/300 | 263/300 | 268/300 | **271/300** |

When CPU changes are weak and a paid query has failed, the policy can check call timing or span duration. If direct evidence is still missing, it can spend the last credit on workload or socket counts. Three of the twelve recoveries needed these extra signals. The policy uses service roles and observed changes. It ranks the affected service without identifying the fault type.

The 30 target observations repeat **six previously inspected incidents under five masks**. The original four channels use the same masks in both runs. The new measurements use recorded availability in the final column. With all current traces and graph edges removed in a separate test, two of three Checkout packet-loss incidents still failed. The release test remains sealed.

[Protocol](SPRINT_31.md) · [Decision rules](docs/adr/0032-packet.md) · [Budget comparisons and limitations](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Does the tenth query still help?

**Under 20% channel loss the tenth query corrected six diagnoses and overturned zero correct answers.** Sprint 29 had corrected three and spoiled seven. Both policies used 2,846 credits at a cap of ten.

| Query cap | Sprint 29 | New purchases alone | Sprint 30 | Sprint 30 accuracy |
| --- | ---: | ---: | ---: | ---: |
| 8 | 234/300 | 234/300 | 234/300 | 78.0% |
| 9 | 251/300 | 251/300 | 251/300 | 83.7% |
| 10 | 247/300 | 250/300 | **257/300** | **85.7%** |

**Order memory incidents improved from 10/15 to 15/15 at ten.** When CPU was missing, checking the relay service's span and then latency or incoming call gap recovered three answers. The ranking check protected two more Order diagnoses from isolated gap spikes. It also preserved two Checkout memory and three Recommendation disk diagnoses.

These are first-choice service rankings. The 300 observations repeat 60 previously inspected incidents under five masks. The Order result covers three incidents. The optional abstention rule withheld four correct answers under channel loss. The release test remains sealed.

[Experiment](SPRINT_30.md) · [Decision rules](docs/adr/0031-guard.md) · [All conditions, costs and limitations](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Can a different query recover a missing measurement?

**With 20% channel loss, the new policy raised top-1 accuracy from 71.3% to 82.3% at the same cost.** After a paid request returns no data, the policy can check latency and call timing even when CPU coverage is incomplete. Under this stress it corrected 35 mistakes and introduced two, both for one Order memory incident. Both policies spent 2,846 credits. Unavailable responses fell from 624 to 594.

| Forced first choice at cap 10 | Sprint 28 | Sprint 29 |
| --- | ---: | ---: |
| Recorded | 60/60 | 60/60 |
| Hub CPU missing | 47/60 | 52/60 |
| No current traces or graph | 50/60 | 52/60 |
| 20% channel loss | 214/300 | 247/300 |
| Channel and edge loss | 215/300 | 245/300 |

Across the 60 delay observations under channel loss, hits rose from **23 to 55**. Nine credits gave the best overall result under channel loss, 251/300. The tenth query fixed three cases and spoiled seven. The 300 observations repeat 60 inspected incidents under five masks. Neither cohort is a fresh test.

**When the cause is ambiguous, the policy can withhold a diagnosis.** On 90 separate synthetic delays, forcing a choice gave 72 correct and 18 wrong. With the optional check, 54 were correct, none were wrong and 36 were unanswered. This traded coverage for fewer errors. On the recorded data the check also withheld two correct Train diagnoses. The table uses the forced ranking throughout.

[Protocol](SPRINT_29.md) · [Decision rules](docs/adr/0030-recovery.md) · [Costs, regressions and uncertainty](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## How well does the diagnosis survive missing evidence?

**Random channel loss had the largest effect.** With a cap of ten, Sprint 27 ranked the correct service first in 60/60 recorded incidents. Hiding each service and feature combination with 20% probability reduced accuracy to 71.3%. Removing the entire current graph alone cost one correct diagnosis.

| Stress at cap 10 | Sprint 26 top-1 | Sprint 27 top-1 | Sprint 27 accuracy | Mean queries per incident |
| --- | ---: | ---: | ---: | ---: |
| As recorded | 59/60 | 60/60 | 100% | 7.67 |
| 50% edge loss | 295/300 | 298/300 | 99.3% | 7.67 |
| No current graph | 59/60 | 59/60 | 98.3% | 7.67 |
| No current traces or graph | 50/60 | 50/60 | 83.3% | 8.17 |
| Hub CPU missing | 47/60 | 47/60 | 78.3% | 10.00 |
| 20% channel loss | 216/300 | 214/300 | 71.3% | 9.49 |
| Both random losses | 216/300 | 215/300 | 71.7% | 9.49 |

Sprint 28 tested both frozen rankings on 30 validation and 30 inspected calibration incidents. Rows with 300 observations replay those same cases under five masks. Both rankings shared each purchase. Missing responses still cost one credit. The release test remains sealed.

**The Train fix has a tradeoff.** With no current graph, the original Train reversal returned. With random channel loss, the rule incorrectly discounted Travel's own delay in two masks of one incident. The tenth purchase corrected 12 answers but spoiled 13 in this condition.

**Independent caller delays can look like a downstream queue.** In separate synthetic tests, the two faults produced identical observations. With an edge visible, Sprint 27 found the downstream cause in 9/9 examples and missed the independent caller stall in 9/9. Adding caller CPU or latency evidence restored 9/9 in each variant. These fixtures test the scoring rule in isolation.

[Experiment](SPRINT_28.md) · [Mask design](docs/adr/0029-resilience.md) · [All caps, failures and uncertainty](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## When an extra query overturns a correct answer

**Sprint 27 retained all three Train delay diagnoses at ten queries, up from two in Sprint 26.** The ninth query corrected eight mistakes across the 150 inspected incidents. The tenth query previously introduced one mistake. The new scoring rule preserved all eight corrections and eliminated that reversal.

| Cap | Training top-1 | Validation top-1 | Calibration top-1 | Total queries |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 85/90 | 27/30 | 30/30 | 1,057 |
| 9 | 90/90 | 30/30 | 30/30 | 1,109 |
| 10 | 90/90 | 30/30 | **29/30 → 30/30** | 1,160 |

The arrow shows the only change from Sprint 26. Each comparison uses identical paid evidence. **The nine-query cap achieved the same accuracy at lower cost on this replay.** Increasing the cap to ten bought 51 more measurements.

Train led after queries eight and nine. Query ten found long spans at Travel, which calls Train. That duration can include time waiting on Train. When an observed dependency and a sustained downstream delay support this interpretation, the new rule limits how far the caller's span can close the score gap. Independent signals can still change the answer.

At ten, mean negative log likelihood on the 30 calibration cases fell from 0.250 to 0.055. The rule affected only two repeats of the same Train delay group. These cases informed the design, so the results do not establish performance on new incidents. The release test remains sealed.

[Protocol](SPRINT_27.md) · [Scoring rule](docs/adr/0028-stability.md) · [Transitions and confidence](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Checking a slow caller against its dependencies

**Sprint 26 recovered three Product Catalog delays and one Travel disk incident at nine queries.** On the same 30 previously inspected calibration incidents, top-1 accuracy rose from 26/30 to 30/30 at the same cost. No previously correct first choice was lost across 450 paired replays of training, validation and calibration cases.

| Query cap | Sprint 25 top-1 | Sprint 26 top-1 | Queries per policy | NLL, Sprint 25 → 26 | Errors above 90% confidence |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 26/30 | 30/30 | 207 | 0.904 → 0.305 | 2 → 0 |
| **9** | **26/30** | **30/30** | **215** | **1.946 → 0.055** | **2 → 0** |
| 10 | 26/30 | 29/30 | 223 | 2.100 → 0.250 | 3 → 1 |

- **Product Catalog** slowed Recommendation too. The new eighth query checks latency at the shared downstream service. A large peak there prompts an incoming call-gap check. All three Recommendation delays in validation still ranked correctly.
- **Travel** showed rising CPU and longer spans. Moving the span measurement from query ten to eight recovered the remaining miss. The system localizes the service. These measurements alone cannot identify disk failure.
- **Train** still lost first place to Travel on one delay at ten. Its incoming gap identified Train at nine, but the last query exposed a much longer Travel span. Both policies made this error.

**What reduced overconfidence?** The new queries fixed the rankings. Separately, mixing 5% uniform probability into each prediction reduced Sprint 25 log loss from 1.946 to 0.563 at nine while leaving all four mistakes in place. On the revised policy it increased log loss from 0.007 to 0.055. The remaining wrong prediction at ten still carried 94.8% confidence.

These are retrospective results on cases that informed the policy. No independent generalization or conformal coverage claim follows. The release test remains sealed.

[Protocol](SPRINT_26.md) · [Method](docs/adr/0027-corroboration.md) · [Probability comparisons and costs](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Can we trust the top-ranked service?

**Temperature scaling reduced probability error on Train Ticket and made two wrong Online Boutique predictions extremely confident.** On 30 previously unused calibration cases, both versions ranked the correct service first 26 times (86.7%) with 215 queries at a cap of nine. Sprint 24's 30/30 came from a different, previously inspected validation cohort.

| System at cap 9 | Top-1 | Queries | NLL, raw → scaled | Brier, raw → scaled | ECE, raw → scaled |
| --- | ---: | ---: | ---: | ---: | ---: |
| Online Boutique | 12/15 | 113 | 1.687 → 3.780 | 0.593 → 0.356 | 0.578 → 0.167 |
| Train Ticket | 14/15 | 102 | 1.077 → 0.111 | 0.416 → 0.067 | 0.564 → 0.042 |

Lower is better for all three error measures. Negative log likelihood (NLL), the primary measure, penalizes assigning almost zero probability to the true service. **Mean NLL rose from 1.382 to 1.946** across both systems. Even a 99% confidence cutoff retained two wrong predictions among 26 accepted cases. Both ranked Recommendation first during Product Catalog delays.

![Reliability plots for Online Boutique and Train Ticket showing binned top-1 accuracy against mean confidence at cap nine](docs/examples/confidence.svg)

**Can conformal prediction narrow the search?** At a 90% target, five service/fault groups per system are too few. The grouped rule kept all 10 or 41 candidates. An exploratory incident-level rule covered 12/15 Online Boutique cases and 14/15 Train Ticket cases when each group was held out in turn. Repeated incidents share a configuration, so these rates carry no coverage guarantee.

The experiment used recorded telemetry and known onset. Scaling happens after the final purchase and preserves ranking and cost. Keep confidence advisory. The calibration cohort is now inspected and the release test stays sealed.

[Protocol](SPRINT_25.md) · [Method](docs/adr/0026-confidence.md) · [All caps and intervals](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Recovering two missed packet-loss diagnoses

**Sprint 24 recovered the remaining Auth miss on validation and the Product Catalog regression on training.** The number of queries stayed the same in all 630 comparisons with Sprint 23. Both changes use measurements already purchased or replace an existing query.

| Recorded telemetry | Cap | Sprint 23 top-1 | Sprint 24 top-1 | Queries per policy |
| --- | ---: | ---: | ---: | ---: |
| Validation | 8 | 26/30 | 27/30 | 213 |
| Validation | 9 | 29/30 | **30/30** | 225 |
| Validation | 10 | 29/30 | 30/30 | 237 |
| Training | 8 | 82/90 | 85/90 | 637 |
| Training | 9 | 87/90 | 90/90 | 669 |
| Training | 10 | 89/90 | 90/90 | 700 |

- **Auth** ranked second despite a 1.21-second peak in completed spans. When the original ranking is weak, the new score gives a bounded bonus to a large peak supported by a rising median and observed CPU. This recovered the missed case without another request.
- **Product Catalog** is a regular callee of both Checkout and Recommendation. A spike in relay latency or a large CPU decline can now move a shared callee's incoming gap to query eight. This recovered all three Product Catalog loss cases by eight and retained the earlier delay corrections.

**These cases informed the design.** The 30/30 result is exploratory. With a cap of nine, random channel loss reduced accuracy to 23/30. Removing traces or the hub's CPU channel gave 24/30. Calibration and test were sealed during this experiment. The system ranks the faulty service. Timing evidence alone cannot establish packet loss as the cause.

[Sprint 24](SPRINT_24.md) · [Policy and evidence](docs/adr/0025-loss.md) · [Separate effects and costs](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Sprint 23 · Can earlier latency checks recover missed delays?

**At a nine-query cap, the new order identified the faulty service in 29 of 30 validation incidents, up from 23 with Sprint 22. Both policies bought 225 measurements.** The six gains were all three Recommendation delays and all three Travel delays. Auth ranked second in the remaining packet-loss case.

| Cap | Sprint 22 top-1 | Sprint 23 top-1 | Queries per policy | Sprint 23 top-3 |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 20/30 | 26/30 | 213 | 27/30 |
| 9 | 23/30 | 29/30 | 225 | 30/30 |
| 10 | 24/30 | 29/30 | 237 | 30/30 |

The policy keeps the first six measurements, ranking formula and stopping rule. When CPU changes are small, it can check the relay's latency and completed spans earlier. If a downstream call shows sustained excess duration, it checks the hub before attributing the delay to the downstream service. Neither branch uses service names.

**The comparison is exploratory.** We inspected these validation cases to design the order. It preserved every previously correct first diagnosis on this validation cohort. On the training replay at ten, it lost one Product Catalog packet-loss diagnosis (90/90 → 89/90). At nine, removing current traces reduced the new result to 24/30 and random channel loss to 22/30. Calibration and test were sealed during this experiment.

[Sprint 23](SPRINT_23.md) · [Probe order](docs/adr/0024-latency.md) · [Matched results](docs/examples/latency.json) · [Outages and costs](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## Sprint 22 · Does early stopping work on unseen incidents?

**At nine queries per incident, adaptive stopping saved 45 of 270 purchases (16.67%) and preserved all 23 correct first choices.** The frozen Sprint 21 policy stopped early in 18 cases. All 18 were correct. The seven mistakes also occurred with the full budget.

The validation set holds out ten service and fault combinations, with three repeats each. Online Boutique scored 12/15 and Train Ticket scored 11/15 at nine. Both systems and the services were familiar. The two cohorts below have different fault mixes and historical profiles.

| Cap | Sprint 21 training top-1 | Sprint 22 validation top-1 | Validation queries, fixed → adaptive | Saved |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 82/90 | 20/30 | 240 → 213 | 11.25% |
| 9 | 87/90 | 23/30 | 270 → 225 | 16.67% |
| 10 | 90/90 | 24/30 | 300 → 237 | 21.00% |

**The training accuracy did not carry over.** At nine, both policies missed all three Recommendation delays, all three Travel delays and one Auth packet loss. The delay cases received only CPU measurements for the faulty service. The tenth query recovered one Travel delay.

### Missing telemetry at a nine-query cap

| Condition | Fixed top-1 | Adaptive top-1 | Adaptive queries | Saved | Early exits |
| --- | ---: | ---: | ---: | ---: | ---: |
| As recorded | 23/30 | 23/30 | 225 | 16.67% | 18 |
| No current traces | 21/30 | 21/30 | 237 | 12.22% | 18 |
| Hub CPU missing | 24/30 | 24/30 | 270 | 0.00% | 0 |
| 20% channel loss probability | 21/30 | 21/30 | 257 | 4.81% | 5 |

Missing mandatory CPU evidence disabled early stopping. Removing traces lost three Checkout packet-loss diagnoses and recovered one Travel delay. Channel loss cost two correct diagnoses. These changes affected both policies. The experiment used one random mask per incident and the known fault onset. Calibration and test telemetry were sealed during this experiment.

[Sprint 22](SPRINT_22.md) · [Validation results](docs/examples/validation.json) · [Frozen protocol](docs/adr/0023-validation.md) · [All caps and costs](docs/STATUS.md) · [Reproduce](#reproduce-the-rcaeval-comparisons)

## When should the investigator stop buying telemetry?

**At a nine-query cap, adaptive stopping used 669 queries instead of 810 and kept the same 87 correct first diagnoses across 90 training incidents.** That saved 17.41% of the requests and 15.81% of the bytes returned by the broker. The comparison uses Sprint 20's query order and ranking formula.

| Cap per incident | Fixed queries | Adaptive queries | Saved | Fixed top-1 | Adaptive top-1 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 720 | 637 | 11.53% | 82/90 | 82/90 |
| 9 | 810 | 669 | 17.41% | 87/90 | 87/90 |
| 10 | 900 | 700 | 22.22% | 85/90 | 90/90 |

The policy checks after each purchase, starting once it has at least six observations and the planned CPU measurements. It stops when a strong CPU signal supports a single leader that either has a large score margin or holds first place for three consecutive checks. Other incidents can use the full budget.

**Why keep the tenth query available?** In Sprint 20 it corrected three product catalog diagnoses but overturned four correct recommendation diagnoses and one Travel diagnosis. With a ten-query cap, the adaptive policy stopped early in 59 cases, protected all five diagnoses and kept all three improvements. It used 31 more queries than adaptive stopping at nine.

![Fixed versus adaptive query usage and top-1 hits on Online Boutique and Train Ticket at three caps.](docs/examples/stopping.svg)

These are replays of previously inspected training incidents at known onset. The 90/90 training result fell to 24/30 on the held configurations above. Each cap reuses the same cases. The savings measure diagnostic queries and exclude historical profile construction, instrumentation and raw-file loading.

[Sprint 21](SPRINT_21.md) · [Training results](docs/examples/stopping.json) · [Stopping rule](docs/adr/0022-stopping.md) · [Cost intervals and checks](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can a low-traffic service get a diagnosis in eight queries?

**Online Boutique's email service went from 0/9 to 9/9 for both coverage and correct first diagnoses.** In Sprint 19 it ranked seventh in the historical query order. Network stopped at five distinct services and spent the remaining credits on follow-up measurements.

Sprint 20 finds the service with the most historical neighbors. It then looks for regular callees of that hub that rarely call other services. It buys CPU measurements for up to two omitted services, starting with the one with the lowest historical CPU load. In Online Boutique those slots went to email and payment. With the old score, the extra measurements recovered all six email disk and memory incidents. A new score for brief spikes in call duration outside the receiving service recovered the three packet-loss incidents.

| System and queries | Sprint 19 Network | New purchases, old score | New purchases and burst score |
| --- | ---: | ---: | ---: |
| Online Boutique · 8 | 26/45 | 36/45 | **39/45 (86.67%)** |
| Online Boutique · 9 | 26/45 | 39/45 | **42/45 (93.33%)** |
| Online Boutique · 10 | 29/45 | 39/45 | 41/45 (91.11%) |
| Train Ticket · 8 | 43/45 | 43/45 | 43/45 (95.56%) |
| Train Ticket · 9 | 45/45 | 45/45 | 45/45 (100%) |
| Train Ticket · 10 | 45/45 | 45/45 | 44/45 (97.78%) |

**Nine queries gave the highest observed top-1 accuracy on both systems.** The ninth query checked whether checkout also showed a spike and recovered all three checkout delays. The tenth recovered three product catalog losses but displaced four correct recommendation diagnoses. Train Ticket already covered its regular terminal services. Its purchases stayed unchanged, and the burst score cost one Travel diagnosis at ten.

**How stable is coverage?** We repeated service selection 20 times, dropping each historical call edge with 20% probability. Email remained in the selected set for all nine failures in 18 runs and disappeared in two. These simulations measure coverage only. Both systems use previously inspected training data, known onset and local historical profiles. The results need confirmation on independent incidents.

![Paired change in top-1 accuracy against Sprint 19 at eight, nine and ten credits on both systems.](docs/examples/coverage.svg)

[Sprint 20](SPRINT_20.md) · [Policy design](docs/adr/0021-coverage.md) · [Costs and checks](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can call timing recover the four packet-loss misses?

**At eight queries, Network ranked the faulty service first in all six Route and Train packet-loss incidents. Sprint 18 Relay found two.** Moving two trace queries earlier also cost two Order diagnoses, one delay and one packet loss. A ninth query restored both by measuring the relay service's own spans.

The dataset has no direct packet-loss counter. For a caller span with one nested remote call, FaultLens subtracts the callee's processing time from the caller's duration. The gap can include network delay, client work and queuing. A large peak contributes to the callee's score only when the median gap also rises. Each query costs one credit.

| System and queries | Relay top-1 | Network purchases, gap score off | Network top-1 |
| --- | ---: | ---: | ---: |
| Train Ticket · 8 | 41/45 | 38/45 | **43/45 (95.56%)** |
| Train Ticket · 9 | 42/45 | 40/45 | **45/45 (100%)** |
| Train Ticket · 10 | 43/45 | 41/45 | **45/45 (100%)** |
| Online Boutique · 8 | 25/45 | 25/45 | **26/45 (57.78%)** |
| Online Boutique · 9 | 24/45 | 25/45 | **26/45 (57.78%)** |
| Online Boutique · 10 | 23/45 | 25/45 | **29/45 (64.44%)** |

**Transfer was limited.** With unchanged rules and local historical profiles, Network gained one Online Boutique diagnosis at eight queries. Neither policy reached the email service in any of its nine failures. At ten queries, Network gained nine diagnoses and lost three relative to Relay. All three losses were checkout delays.

These are training replays at known onset. The six Train Ticket loss cases informed the design. The five historical roles covered every injected service there, compared with four of five in Online Boutique. The perfect Train Ticket result needs independent validation. Only the eight-query Train Ticket control is the original Sprint 18 benchmark. The other controls run the same rule on a second system or extend its query sequence.

![Top-1 changes against Relay at matched query budgets on Train Ticket and Online Boutique, with intervals over five held services.](docs/examples/network.svg)

[Sprint 19](SPRINT_19.md) · [Policy and measurement](docs/adr/0020-network.md) · [Costs and checks](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can eight queries reach both Travel and Order?

**Adaptive ranked the faulty service first in 16 of 18 Travel and Order incidents, up from zero in Sprint 17.** Both policies used the same CPU, span duration and latency scoring formula. Sprint 17 spent all eight queries before reaching either service. Sprint 18 used historical call graphs and CPU load to choose which services to measure first.

| Eight queries, top-1 | Travel | Order | Auth | Route | Train | Overall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sprint 17 multimodal | 0/9 | 0/9 | 9/9 | 6/9 | 6/9 | 46.67% |
| Roles · fixed order | 9/9 | 9/9 | 9/9 | 6/9 | 6/9 | 86.67% |
| Adaptive · choose probes from paid evidence | 9/9 | 7/9 | 9/9 | 7/9 | 7/9 | 86.67% |
| Relay · post-hoc follow-up | 9/9 | 9/9 | 9/9 | 7/9 | 7/9 | 91.11% |

**Service order explains the main gain at eight queries.** Adaptive traded two Order diagnoses for one each on Route and Train, tying Roles overall. At five queries Adaptive found 15/18 target incidents and at ten it found 18/18. Roles matched both counts and had higher overall accuracy at both budgets.

In the two Order misses, Adaptive bought CPU data for Order but skipped its trace. A [separate follow-up](docs/examples/tt-relay.json) reserved query seven for the relay service's trace and let the policy choose query eight. It recovered both misses. Four packet-loss incidents on Route and Train remained unresolved.

These are 45 Train Ticket **training incidents** at known onset. Each service was held out as a fault source while building its profile. The first five roles identified exactly the five injected services in every fold. The three seeded orders gave identical paths for the new policies, so the table counts each incident once. Prior inspection informed the roles, and the relay rule was designed after seeing the two misses. Both need independent validation.

![Adaptive top-1 change against Sprint 17 across seven equal-cost budgets.](docs/examples/tt-adaptive.svg)

[Sprint 18](SPRINT_18.md) · [Policy design](docs/adr/0019-tt-adaptive.md) · [All budgets and costs](docs/STATUS.md) · [Relay comparison](docs/examples/tt-relay.svg) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can traces reveal a slowdown on an isolated service?

**At eight queries, the multimodal ranker placed Auth first in 9/9 delay replays, up from 0/9 with Sprint 16 Local-SAGE.** These are three training incidents in three seeded orders. Auth had no observed pre-alert neighbors, yet its own completed spans showed a slowdown in every incident.

The new policy buys six CPU windows, then one trace summary and one latency metric for the fourth service selected by Sparse. Each purchase costs one credit. The ranker adds the positive changes in log median latency and span duration to the direct CPU score. A second model learns how to combine the signals using logistic regression on the other four root services.

| Eight queries | Auth delay | All Auth faults | Overall top-1 |
| --- | ---: | ---: | ---: |
| Sprint 16 Local-SAGE · eight CPU windows | 0/9 | 18/27 | **48.15%** |
| Sprint 17 direct CPU score · six CPU windows | 3/9 | 21/27 | 42.22% |
| CPU + latency | 9/9 | 27/27 | 46.67% |
| CPU + completed spans | 9/9 | 27/27 | 46.67% |
| All three signals | 9/9 | 27/27 | 46.67% |
| Logistic regression · all three signals | 9/9 | 27/27 | 46.67% |

All Sprint 17 rows share the same purchases. Each comparison removes signals at scoring time. Either additional signal recovered the six delay misses of the direct CPU score. Relative to Local-SAGE, the new policy gained nine Auth diagnoses and lost 11 on Travel because the shorter CPU prefix never reached it.

**At ten queries**, keeping eight CPU purchases plus the two probes recovered those 11 Travel diagnoses. The multimodal ranker reached 74/135 correct (54.81%) versus 68/135 (50.37%) for Local-SAGE at the same budget. At 30 and 41 queries, Order outranked Auth in one of the three delay incidents. The eight-query result remains exploratory.

![Paired top-1 changes compared with Local-SAGE at eight queries, including the cost of replacing two CPU purchases.](docs/examples/tt-multimodal.svg)

[Sprint 17](SPRINT_17.md) · [Acquisition and scoring](docs/adr/0018-tt-multimodal.md) · [All budgets and checks](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can GraphSAGE diagnose an isolated service?

**Local-SAGE ranked Auth first in 18 of 27 replays. The original GraphSAGE missed all 27.** Both received exactly the same eight CPU windows from Sprint 15. The improvement came from giving the service's own CPU change a direct role in the ranking.

Sprint 16 adds six node features for CPU peaks, median changes, variability and sustained shifts. **Node-SAGE** learns from these features. **Local-SAGE** combines its score with the larger of the peak rise and absolute median change. **Fusion** combines Node-SAGE with BARO score. Both blends give the local signal 75% of the weight and the graph model 25%.

| Top-1 at eight queries | Auth | All isolated roots | Connected roots | Overall |
| --- | ---: | ---: | ---: | ---: |
| GraphSAGE · Sprint 15 | 0/27 | 0/33 | 5/102 | 3.70% |
| Node-SAGE | 0/27 | 0/33 | 17/102 | 12.59% |
| Local-SAGE | **18/27** | **18/33** | **47/102** | **48.15%** |
| Fusion · Node-SAGE + BARO | 7/27 | 7/33 | 39/102 | 34.07% |
| BARO score · Sprint 15 | 15/27 | 15/33 | 40/102 | 40.74% |

The primary comparison was Fusion against GraphSAGE on isolated roots. Fusion gained seven correct diagnoses but trailed standalone BARO by eight. Local-SAGE got all nine Auth CPU and all nine disk replays right. It missed all nine delay replays.

**How much did the graph contribute?** A [follow-up check](docs/examples/tt-direct.json) using the direct CPU change alone got 68/135 correct (50.37%), including 21/27 on Auth. Adding the learned score lost three correct rankings and gained none at eight queries. This check was added after seeing the results. It needs independent validation.

![Paired top-1 differences against Sprint 15 GraphSAGE at eight queries, with intervals over the five held services.](docs/examples/tt-fusion.svg)

The 135 replays cover 45 training incidents in three seeded orders. An isolated root has no observed pre-alert neighbors. Auth accounts for nine of the 11 isolated incidents. This experiment used no validation, calibration or test telemetry.

[Sprint 16](SPRINT_16.md) · [Model design](docs/adr/0017-tt-fusion.md) · [All budgets and checks](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can we find an isolated service?

**Sparse queried Auth on the fourth purchase in all 27 replays.** At an eight-query budget, Sprint 14 Hybrid missed Auth every time. Drawing randomly from low-degree candidates reached it twice. The 27 replays cover nine Auth incidents in three seeded orders.

Auth had no observed pre-alert calls in any of those nine incidents. Each graph contained 15–20 isolated services. To choose among them, Sparse uses historical CPU load from the other 36 training incidents. The rule applies to every service with zero or one neighbor. It never checks for a particular service name.

At eight queries, Sparse and Lottery both reserve query four for a low-degree service and query eight for a highly connected one. Sparse chooses the highest historical load and Lottery draws at random. Frozen Utility makes the other six choices. Across all five held services, the same 135 replays give the following coverage and top-1 accuracy.

| Policy | Root queried | GraphSAGE | XGBoost | Logistic regression | BARO score | Median-MAD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hybrid · Sprint 14 | 48.89% | 4.44% | 10.37% | 28.15% | 31.11% | 25.93% |
| Lottery | 48.15% | 3.70% | 8.15% | 25.19% | 31.11% | 24.44% |
| Sparse | **66.67%** | 3.70% | 17.04% | 31.11% | **40.74%** | 29.63% |

**Diagnosis remains harder than retrieval.** At eight queries, BARO score ranked Auth first in 15/27 replays, XGBoost in 10, logistic regression in seven and Median-MAD in six. GraphSAGE never ranked Auth first, even with all 41 services measured.

Sparse gained 27 Auth hits but lost two Order hits and one Travel hit relative to Hybrid. At five queries Travel fell from 11/27 to 0/27. Prior observations of Auth informed the design, and the five held services give wide uncertainty intervals. These results describe the Train Ticket training split.

![Coverage and top-1 accuracy for Sparse, Lottery and Hybrid at 5, 8, 10, 20, 30 and 41 queries.](docs/examples/tt-sparse.svg)

[Sprint 15](SPRINT_15.md) · [Selection rules](docs/adr/0016-tt-sparse.md) · [Paired results](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Does reserving queries for exploration help?

**At eight queries, Hybrid reached the failing service in 66 of 135 replays, up from 57 with greedy Utility. Random exploration reached it in 56.** The main gain came from Travel. Hybrid found it in 12 of 27 replays at eight queries and all 27 at 30. Utility missed it every time at both budgets.

Sprint 14 keeps the models from Sprint 13 frozen. Each fold holds out every failure of one service. **Explore** spends every fourth query on a random remaining service. **Hybrid** alternates between the most connected remaining service and a random one. At eight queries both use six Utility choices and two exploration choices within the same budget.

| Policy at 8 queries | Root queried | GraphSAGE top-1 | XGBoost | Logistic regression | BARO score | Median-MAD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Utility · Sprint 13 | 42.22% | 2.96% | 9.63% | 20.74% | 22.22% | 22.96% |
| Explore | 41.48% | 4.44% | 10.37% | 24.44% | 25.19% | 24.44% |
| Hybrid | 48.89% | 4.44% | 10.37% | 28.15% | **31.11%** | 25.93% |

The primary comparison was GraphSAGE with Explore versus Utility. It gained five correct first choices and lost three, a net improvement of 1.48 percentage points. The paired 95% interval spans −4.44 to +6.67 points. The improvement remains uncertain.

![Root query coverage and top-1 accuracy for Utility, Explore and Hybrid across six CPU query budgets.](docs/examples/tt-explore.svg)

| Held service | Utility reached root | Explore | Hybrid |
| --- | ---: | ---: | ---: |
| `ts-auth-service` | 0/27 | 0/27 | 0/27 |
| `ts-order-service` | 6/27 | 3/27 | 3/27 |
| `ts-route-service` | 27/27 | 27/27 | 27/27 |
| `ts-train-service` | 24/27 | 24/27 | 24/27 |
| `ts-travel-service` | 0/27 | 2/27 | 12/27 |

The table counts eight-query replays. Hybrid still missed Auth and lost three Order hits. BARO score with Hybrid led at eight queries with 42 correct first choices, including nine on Travel. The experiment covers 45 training incidents with known onset, three seeded orders and only five held services. Hybrid was a secondary comparison.

[Sprint 14](SPRINT_14.md) · [Exploration rules](docs/adr/0015-tt-explore.md) · [Paired results](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can the model find a service it has never seen fail?

**GraphSAGE with Utility ranked the correct service first in 4 of 135 replays at eight queries, down from 18 in Sprint 12.** The paired change was −10.37 percentage points, with a descriptive 95% interval from −22.96 to −2.22. Even when the broker queried all 41 services, GraphSAGE fell from 17/45 to 11/45. Query selection alone cannot explain the drop.

Sprint 13 held out all nine failures of one service at a time. The policy and rankers trained on failures of the other four. All 41 services remained eligible, so the held service could still appear in the graph and in measurements taken during other incidents. Sprint 12 allowed training on other failure types of the same service.

| Held service | Sprint 12 root queried | Sprint 13 root queried | Sprint 12 GraphSAGE top-1 | Sprint 13 GraphSAGE top-1 |
| --- | ---: | ---: | ---: | ---: |
| `ts-auth-service` | 1/27 | 0/27 | 0/27 | 0/27 |
| `ts-order-service` | 15/27 | 6/27 | 1/27 | 0/27 |
| `ts-route-service` | 24/27 | 27/27 | 6/27 | 3/27 |
| `ts-train-service` | 21/27 | 24/27 | 2/27 | 1/27 |
| `ts-travel-service` | 27/27 | 0/27 | 9/27 | 0/27 |
| **All services** | **88/135** | **57/135** | **18/135** | **4/135** |

At eight queries, Utility reached Route every time but GraphSAGE ranked it first just three times. Utility missed Travel even at 30 queries. Centrality reached Travel in all 27 replays at eight queries.

![Change in top-1 accuracy with Utility at eight queries when the entire root service is held out.](docs/examples/tt-held-root.svg)

| Ranker with Utility | Sprint 12 at 8 queries | Sprint 13 at 8 queries | Sprint 13 at 41 queries |
| --- | ---: | ---: | ---: |
| GraphSAGE | 13.33% | 2.96% | 24.44% |
| XGBoost | 14.07% | 9.63% | 31.11% |
| Logistic regression | 32.59% | 20.74% | **33.33%** |
| BARO score | 34.07% | 22.22% | 28.89% |
| Median-MAD | 28.89% | **22.96%** | 15.56% |

Median-MAD led BARO score by one correct replay at eight queries. Both use fixed scoring rules, so their differences between splits at eight queries come from what Utility bought. These results cover 45 training incidents with known onset and three order seeds per partial budget. Only five services were injected as roots. The intervals resample those five services and have limited precision.

[Sprint 13](SPRINT_13.md) · [Holdout protocol](docs/adr/0014-tt-held-root.md) · [All policies and budgets](docs/examples/tt-held-root-curves.svg) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Can a model learn which service to query next?

**With 8 of 41 queries, the learned policy reached the failing service in 88 of 135 replays. Random selection reached it in 20.** GraphSAGE ranked the service first in 18 and 10 replays respectively. That primary difference was +5.93 percentage points, with a paired 95% interval from −2.96 to +15.56. The evidence for a top-1 gain at eight queries remains inconclusive.

| Policy at 8 queries | Root queried | GraphSAGE top-1 | XGBoost | Logistic regression | BARO score | Median-MAD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Random | 14.81% | 7.41% | 2.96% | 6.67% | 11.11% | 5.93% |
| Centrality | 29.63% | 6.67% | 5.93% | 15.56% | 17.78% | 8.89% |
| Neighborhood | 30.37% | 8.15% | 7.41% | 15.56% | 17.78% | 11.11% |
| Utility | **65.19%** | 13.33% | 14.07% | 32.59% | **34.07%** | 28.89% |

Utility estimates how much each possible CPU query will reduce a logistic model’s loss on the true service. During training, a separate model scores examples from groups it has never seen. During replay, a small tree ensemble chooses from the remaining services using the pre-alert call graph and measurements already purchased. All four policies share the same rankers trained on random purchases.

![Root query coverage and top-1 accuracy for four policies, five rankers and six CPU budgets on Train Ticket.](docs/examples/tt-utility.svg)

Across 5–41 queries, GraphSAGE’s normalized top-1 area reached 27.78% with Utility and 21.46% with Random. Differences from the two graph heuristics were under one point. At 20 queries, Centrality still led Utility for GraphSAGE, 32.59% to 26.67%.

These are training-only results from 45 incidents with known onset and three order seeds at each partial budget. Only five of the 41 services appear as injected roots. Every held service also appears in the training folds under another fault configuration. The policy may recognize familiar graph roles. Generalization to unseen services remains open.

[Sprint 12](SPRINT_12.md) · [Training protocol](docs/adr/0013-tt-utility.md) · [Paired effects](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## Does training on the query policy improve diagnosis?

**At 30 queries, GraphSAGE ranked the failing service first in 59 of 135 replays after retraining, up from 46.** Both policies selected the same services at this budget. The gain was 9.6 percentage points, with a paired 95% interval from −0.7 to +21.5. The full 41-query reference scored 37.8%. The observed 43.7% at 30 queries does not establish that collecting less data is better.

Sprint 10 trained models on random queries. Sprint 11 trained separate models on Centrality and Neighborhood queries. We tested both versions on the same recorded evidence for each policy. The table summarizes top-1 accuracy over 5–41 queries using the normalized area under each curve. A gain of one point means a one-percentage-point increase in average accuracy across this range.

| Ranker | Query policy | Sprint 10 | Sprint 11 | Gain (pp) | Paired 95% interval (pp) |
| --- | --- | ---: | ---: | ---: | ---: |
| GraphSAGE | Centrality | 27.44% | 33.33% | +5.90 | [−0.12, +12.59] |
| GraphSAGE | Neighborhood | 27.23% | 32.92% | +5.69 | [+0.98, +11.45] |
| XGBoost | Centrality | 20.75% | 24.58% | +3.83 | [+1.15, +6.82] |
| XGBoost | Neighborhood | 20.19% | 24.63% | +4.44 | [+1.93, +6.99] |
| Logistic regression | Centrality | 27.16% | 30.00% | +2.84 | [+1.11, +5.08] |
| Logistic regression | Neighborhood | 26.13% | 29.74% | +3.61 | [+1.28, +6.41] |

![Paired changes in normalized top-1 area for three rankers and two query policies. Five of the six intervals lie above zero.](docs/examples/tt-retrain.svg)

All six estimates increased. The GraphSAGE interval for Centrality includes zero. BARO score and Median-MAD have no fitted parameters and reproduced every control decision. These exploratory results cover 45 training incidents with known onset, three order seeds at partial budgets and 15 service and fault groups. The intervals are unadjusted for multiple comparisons. This experiment used no validation, calibration or test telemetry.

[Sprint 11](SPRINT_11.md) · [Paired protocol](docs/adr/0012-tt-retrain.md) · [Results at each budget](docs/examples/tt-retrain.json) · [Reproduce the refits](#reproduce-the-rcaeval-comparisons)

## Which services should we query first?

**With 20 queries, GraphSAGE placed the failing service first in 32.6% of replays using degree centrality, 31.1% using neighborhood expansion and 20.7% using random selection.** Centrality reached the injected service in 105 of 135 replays, compared with 67 for random. Reaching the service and ranking it first are separate outcomes.

![Train Ticket query policies across five budgets. Root query coverage is shown separately from top-1 accuracy for each of the five rankers.](docs/examples/tt-policies.svg)

| CPU queries | Random · GraphSAGE top-1 | Centrality | Neighborhood | Root queried · random / centrality / neighborhood |
| ---: | ---: | ---: | ---: | ---: |
| 5 | 4.4% | 7.4% | 3.7% | 9.6% / 20.0% / 17.8% |
| 10 | 7.4% | 10.4% | 12.6% | 20.7% / 36.3% / 38.5% |
| 20 | 20.7% | 32.6% | 31.1% | 49.6% / 77.8% / 77.0% |
| 30 | 27.4% | 34.1% | 34.1% | 74.1% / 84.4% / 84.4% |
| 41 | 37.8% | 37.8% | 37.8% | 100% / 100% / 100% |

Centrality picks services with the most distinct callers and callees. Neighborhood expansion follows the strongest CPU shift among services already queried and selects a well-connected neighbor. Both use the pre-alert call graph and break degree ties using the same random order as the reference. At 30 queries they covered the same service sets in all 135 replays. At 41 all policies share one complete endpoint.

Across 5–41 queries, the normalized area under the GraphSAGE accuracy curve increased by **6.1 percentage points** with centrality and **5.9 points** with neighborhood expansion relative to random. BARO score also improved. The paired 95% intervals for XGBoost, logistic regression and Median-MAD included zero. The results do not establish a winner between the two graph policies.

The experiment used 45 Train Ticket training incidents, three order seeds per partial budget and known onset. For each budget, seed and fold, we held the rankers trained on random purchases fixed while changing which services they observed. The graph was supplied outside the CPU query budget.

[Sprint 10](SPRINT_10.md) · [Policy definitions](docs/adr/0011-tt-policies.md) · [All five models and paired intervals](docs/STATUS.md) · [Reproduce the comparison](#reproduce-the-rcaeval-comparisons)

## How much accuracy do fewer queries cost?

**At 30 queries, logistic regression ranked the failing service first 30.4% of the time.** That used 26.8% fewer CPU queries than checking all 41 services. Its own full-budget accuracy was 33.3%. The paired difference was −3.0 percentage points with a 95% interval from −11.1 to +4.4. The data leave room for a substantial loss.

![Train Ticket accuracy versus CPU queries. BARO score leads at 5 and 10 queries, GraphSAGE at 20 and 41, and logistic regression at 30.](docs/examples/tt-budgets.svg)

| CPU queries | Root queried | GraphSAGE | XGBoost | Logistic regression | BARO score | Median-MAD |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 9.6% | 4.4% | 0.0% | 5.9% | **7.4%** | 3.7% |
| 10 | 20.7% | 7.4% | 8.9% | 8.1% | **10.4%** | 5.2% |
| 20 | 49.6% | **20.7%** | 20.0% | 19.3% | 17.8% | 12.6% |
| 30 | 74.1% | 27.4% | 28.1% | **30.4%** | 24.4% | 17.8% |
| 41 | 100.0% | **37.8%** | 33.3% | 33.3% | 28.9% | 15.6% |

The five model columns show top-1 accuracy. **Root queried** counts how often a query reached the injected service. At five queries, that happened in only 13 of 135 replays. XGBoost tied for first place in 124 of those 135 replays. It scored 0% using inventory order to break ties and an expected 1.9% with uniform tie breaking.

We replayed the same 45 Train Ticket training incidents at known onset. Each incident had three random service orders. Larger budgets extended the same orders, and all rankers saw the same purchases. The 41-query reference ran once per incident and reproduced Sprint 08. Each learned ranker was refit per budget and order seed with the same five grouped folds. All 41 services remained eligible. GraphSAGE also received the pre-alert call graph outside the query budget.

The curve measures uniform random acquisition. The experiment did not test an adaptive policy or the exact 20% budget target. All results use the training partition.

[Sprint 09](SPRINT_09.md) · [Protocol](docs/adr/0010-tt-budgets.md) · [Top-3, MRR, costs and paired intervals](docs/examples/tt-budgets.json) · [Reproduce the curve](#reproduce-the-rcaeval-comparisons)

## How does GraphSAGE compare with simpler rankers on Train Ticket?

**GraphSAGE found the failing service first in 17 of 45 incidents. XGBoost and logistic regression each found it first in 15.** The two-incident lead is uncertain. Only the comparison with Median-MAD had a paired 95% interval entirely above zero.

| Ranker | Top-1 | Top-3 | Mean reciprocal rank |
| --- | ---: | ---: | ---: |
| GraphSAGE | 17/45 (37.8%) | 26/45 (57.8%) | .505 |
| XGBoost | 15/45 (33.3%) | 24/45 (53.3%) | .471 |
| Logistic regression | 15/45 (33.3%) | 23/45 (51.1%) | .473 |
| BARO score | 13/45 (28.9%) | 21/45 (46.7%) | .441 |
| Median-MAD | 7/45 (15.6%) | 13/45 (28.9%) | .282 |

![GraphSAGE top-1 gains in percentage points with paired 95% intervals. Only the gain over Median-MAD excludes zero.](docs/examples/tt-baselines.svg)

Each method used the same 41 CPU queries per incident. GraphSAGE also used sample order and the supplied pre-alert call graph. The other methods used summaries of the acquired samples. We supplied the fault onset to all methods, so BARO evaluates its localization score only. XGBoost tied for first place on eight incidents. Choosing uniformly among tied services would raise its expected top-1 from 33.3% to 34.4%.

These are exploratory training-partition results. Five folds kept all repeats of each service and fault combination together. The intervals resample 15 such groups with predictions fixed. This experiment used no validation, calibration or test telemetry.

[Sprint 08](SPRINT_08.md) · [Comparison protocol](docs/adr/0009-tt-baselines.md) · [Settings](configs/tt-baselines.json) · [Reproduce the results](#reproduce-the-rcaeval-comparisons)

## Does training on Train Ticket help?

**GraphSAGE ranked the failing service first in 17 of 45 Train Ticket incidents after local training, compared with 10 after transfer from Online Boutique.** Both sides averaged three models and scored the same 41 candidates from identical evidence. Each local model scored only configurations excluded from its training and early stopping.

| Training system | Models per prediction | GraphSAGE top-1 | Without edges top-1 |
| --- | ---: | ---: | ---: |
| Train Ticket | 3 | 17/45 (37.8%) | 14/45 (31.1%) |
| Online Boutique · matched | 3 | 10/45 (22.2%) | 12/45 (26.7%) |
| Online Boutique · full Sprint 06 ensemble | 15 | 8/45 (17.8%) | 13/45 (28.9%) |

Local GraphSAGE gained ten correct first choices and lost three against matched transfer. Its advantage was **15.6 percentage points** with a paired 95% group bootstrap interval of **0.0 to 31.1**. Local training helped on this sample, though the interval reaches zero. The locally trained model still missed 28 first choices. Differences in training domain alone cannot explain all the errors.

Among locally trained models, GraphSAGE placed the root in the top three in 26 incidents versus 20 without edges. Its top-1 advantage was 6.7 points (−4.4 to +17.8). The graph's contribution remains uncertain. These comparisons reuse 15 training configurations at known onset. This experiment used only the training partition.

[Sprint 07](SPRINT_07.md) · [Paired protocol](docs/adr/0008-in-domain.md) · [Top-3, MRR and intervals](docs/examples/in-domain.json)

## Does the graph model transfer to another system?

**On Train Ticket, the model without graph messages ranked the injected service first in 13 of 45 cases. GraphSAGE did so in eight.** We trained both on Online Boutique and froze all weights before scoring Train Ticket.

| Train Ticket · 41 CPU queries | Correct first | Top-1 | Top-3 | Mean reciprocal rank |
| --- | ---: | ---: | ---: | ---: |
| GraphSAGE with observed calls | 8/45 | 17.8% | 44.4% | .356 |
| Same architecture trained without messages | 13/45 | 28.9% | 51.1% | .442 |
| GraphSAGE with randomized neighbors | 9/45 | 20.0% | 51.1% | .392 |

All eight correct first choices from GraphSAGE were also correct without messages. The paired difference was **−11.1 percentage points** with a 95% group bootstrap interval of **−20.0 to −4.4**. Randomizing neighbors while preserving the number of incoming and outgoing links changed the total by one correct case. This diagnostic leaves the reason for the gap unresolved.

The target has 41 candidate services. Only 27 appeared in traces, and two incidents had no eligible pre-alert links. All candidates and incidents remained in the comparison. This pilot uses the training partitions of two systems and known onset. This experiment used no validation, calibration or test telemetry. The ten-query results below come from a smaller inventory on a different system.

[Sprint 06](SPRINT_06.md) · [Transfer protocol](docs/adr/0007-transfer.md) · [Service inventory and checksums](configs/transfer.json)

## Does the call graph help locate the failing service?

**GraphSAGE ranked the injected service first in one more incident. The model without edges placed it in the top three in two more incidents.** Both models used the same ten CPU queries across 45 RE2 Online Boutique training cases.

| Model | Correct first | Top-1 | Top-3 | Mean reciprocal rank |
| --- | ---: | ---: | ---: | ---: |
| Temporal GraphSAGE | 33/45 | 73.3% | 84.4% | .814 |
| Same model without edges | 32/45 | 71.1% | 88.9% | .799 |

GraphSAGE gained three correct first choices and lost two. The paired top-1 difference was **+2.2 percentage points** with a 95% group bootstrap interval of **−8.9 to +11.2**. This small experiment leaves the benefit uncertain. Keep the graph-free model as a reference.

The [dataset audit](docs/examples/graph-inventory.json) found traces in 240 of 735 indexed cases. We selected RE2-OB for its trace coverage and familiar ten-service inventory. A fixed snapshot uses calls completed in the 32 seconds before known onset. In 44 cases the graph covered seven services. In one case it covered three. All ten remained eligible. Call direction describes observed traffic and does not establish fault propagation.

The two models share a temporal encoder and two 64-unit layers. GraphSAGE aggregates callers and callees separately, weighted by observed call counts. The control disables both message paths. Five grouped folds and three seeds produced one ranking per model and incident. The snapshot is supplied upfront, with its size reported separately from CPU queries. This experiment used no validation, calibration or test telemetry.

[Sprint 05](SPRINT_05.md) · [Graph protocol](docs/adr/0006-graph.md) · [Frozen settings and checksums](configs/graph.json)

The following comparisons use a different dataset, RE1-OB. Their accuracy figures are specific to that cohort.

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

## Reproduce the RCAEval comparisons

### RE2 · Sparse memory and downstream CPU

```sh
faultlens resource --fetch
python -m pytest -q checks/test_resource_public.py
python -m checks.resource_masks
```

Omit `--fetch` if the verified 2.13 GB cache is present. The first command runs both policies with matched masks at eight, nine and ten credits. In `artifacts/resource/eval.json`, compare `control`, `acquisition` and `resource` under `changes`. The `without_memory` field retains the cost of failed memory requests. The final command writes the ten extra Train Ticket draws to `artifacts/resource-masks/eval.json`. Manual CI with `transfer_data` includes the public audit.

### RE2 · Leaf timing after missing CPU measurements

```sh
faultlens leaf --fetch
faultlens leaf --relative
python -m pytest -q checks/test_leaf_public.py
python -m checks.leaf_masks
python -m checks.leaf_masks --relative
```

Omit `--fetch` with the verified 2.13 GB cache. The comparison replays Sprint 31 and Sprint 32 under the same masks at caps of eight, nine and ten. The locked run writes `artifacts/leaf/eval.json` and the exploratory CPU scale check writes `artifacts/leaf-relative/eval.json`. In both, look under `changes` for `email`, `other` and `packet_loss`. The `control`, `acquisition` and `leaf` counts separate the Sprint 31 baseline, its scores on the new purchases and the final ranking. The `without_span` count uses the nine-query decision whenever the policy redirected query ten, retaining the cost. Manual CI with `transfer_data` runs both public audits. The two optional mask checks reuse the cache and report ten additional draws on Online Boutique.

### RE2 · Packet-loss localization

```sh
faultlens packet --fetch
python -m pytest -q checks/test_packet_public.py
```

Omit `--fetch` when the verified 2.13 GB cache is available. In `artifacts/packet/eval.json`, each entry under `changes` includes `outcomes`, `packet_loss` by service, paid backup counts and evidence adjustments. Compare `control`, `acquisition` and `packet` for the Sprint 30 baseline, changed purchases scored by Sprint 30, and the final result. The `without_backup` and `expected_hits` fields measure sensitivity to additional outages. Manual CI with `transfer_data` includes the public audit.

### RE2 · Late ranking changes and Order memory incidents

```sh
faultlens guard --fetch
python -m pytest -q checks/test_guard_public.py
```

Omit `--fetch` with the verified 2.13 GB cache. Both policies replay from the same pinned inputs. In `artifacts/guard/eval.json`, compare `stable_top1` (Sprint 29), `acquisition_top1` (new purchases alone) and `new_stable_top1` (final ranking). Inspect `changes` for paired transitions, Order memory results and the reasons for retaining a ranking. Manual CI with `transfer_data` includes this public audit.

### RE2 · Adaptive recovery

```sh
faultlens recovery --fetch
python -m pytest -q checks/test_recovery_public.py
```

Omit `--fetch` with the verified 2.13 GB cache. This command rebuilds both arms. In `artifacts/recovery/eval.json`, compare `stable_top1` with `new_stable_top1` for forced rankings. Use `new_correct`, `new_wrong` and `new_abstained` for selective decisions. The `changes` section pairs masks within groups. The `synthetic` section covers the separate delay fixtures. The manual CI option `transfer_data` runs the public audit.

### RE2 · Resilience to missing evidence

```sh
faultlens resilience --fetch
python -m pytest -q checks/test_resilience_public.py
```

Omit `--fetch` for the verified 2.13 GB cache. The runner rebuilds its histories and purchases from pinned inputs. In `artifacts/resilience/eval.json`, use `metrics` for top-1 counts and costs, `changes` for paired differences and budget transitions, and `synthetic` for the separate delay experiment. Graph variants reuse the same trace, so adding every row's costs would double count purchases. The manual CI option `transfer_data` includes this audit. Keep individual masks, predictions, traces and fixtures local.

### RE2 · Ranking stability

```sh
faultlens stability --fetch
python -m pytest -q checks/test_stability_public.py
```

Omit `--fetch` with the 2.13 GB verified RE2 cache. The command rebuilds the Sprint 26 purchases and scores each trajectory twice. In `artifacts/stability/eval.json`, inspect `transitions` for useful and harmful changes, `metrics` for the fixed-at-eight comparison and `reliability` for probability errors. Each local prediction records any limited score increment and the supporting evidence IDs. Keep individual artifacts local. Manual CI with `transfer_data` includes the audit.

### RE2 · Corroborating probes and confidence

```sh
faultlens corroborate --fetch
python -m pytest -q checks/test_corroboration_public.py
```

Omit `--fetch` with the verified 2.13 GB Sprint 25 cache. In `artifacts/corroboration/eval.json`, compare `loss` (Sprint 25) with `corroborate` (Sprint 26). The `scaled` and `smoothed` columns isolate probability smoothing on each policy. Each policy pays once. The manual CI option `transfer_data` includes the public audit. Keep histories, fits, traces, rankings and evaluation labels local.

### RE2 · Terminal confidence and conformal sets

```sh
faultlens confidence --fetch
python -m pytest -q checks/test_confidence_public.py
```

The first command verifies the [pinned inputs](configs/confidence.json) and fetches missing files. Allow 2.13 GB for the complete cache or 403 MB beyond Sprint 24. Omit `--fetch` for offline replay. Manual CI with `transfer_data` includes this audit.

In `artifacts/confidence/`, open `reliability.svg` and `eval.json` for the comparison, selective error rates and set sizes. The predictions use held-group thresholds. The separate `bundle.json` contains the final per-system and per-cap thresholds for future evaluation. Keep traces, fits, individual predictions, labels and bundles local.

### RE2 · Packet-loss follow-up

```sh
faultlens loss --fetch
python -m pytest -q checks/test_loss_public.py
```

Omit `--fetch` if the 1.72 GB Sprint 22 cache is already verified. Open `artifacts/loss/eval.json` for the Sprint 23 control, the two changes in isolation and the combined result. Each pair of rankings shares one acquisition bill. The manual CI option `transfer_data` includes this public audit. Keep per-case traces, predictions and histories local.

### RE2 · Earlier latency and trace probes

```sh
faultlens latency --fetch
python -m pytest -q checks/test_latency_public.py
```

The command reuses the 1.72 GB Sprint 22 cache. Omit `--fetch` for offline replay. Open `artifacts/latency/eval.json` for paired results by system, cap, condition and fault group. The public audit also reconstructs the separate inspection pilot. The manual CI option `transfer_data` includes this check. Keep individual records and predictions local.

### RE2 · Validation and missing telemetry

```sh
faultlens validation --fetch
python -m pytest -q checks/test_validation_public.py
```

A clean run needs 1.72 GB of pinned training and validation data (475 MB beyond Sprint 21). Omit `--fetch` for offline replay with a verified cache. Inspect `artifacts/validation/eval.json` for results by system, group, budget and outage, including paired intervals and the two prespecified checks. The `transfer_data` manual CI option also runs this audit. Keep raw telemetry, individual traces, masks and predictions local.

### RE2 · Adaptive stopping

```sh
faultlens stopping --fetch
python -m pytest -q checks/test_stopping_public.py
```

Omit `--fetch` with a verified cache. This command uses the pinned Online Boutique and Train Ticket training files (about 1.25 GB). It replays separate adaptive and fixed brokers and checks all 270 fixed controls against Sprint 20. Open `artifacts/stopping/eval.json` for paired outcomes and `artifacts/stopping/stopping.svg` for the comparison. Each adaptive trace records the evidence checks, termination reason and unspent credits. Keep individual traces and predictions local. The manual CI option `transfer_data` includes this audit.

### RE2 · Low-traffic service coverage

```sh
faultlens coverage --fetch
python -m pytest -q checks/test_coverage_public.py
```

Omit `--fetch` with a verified cache. This command uses the pinned Train Ticket and Online Boutique training subsets (about 1.25 GB), recreates both histories and verifies 270 Sprint 19 control replays. Open `artifacts/coverage/eval.json` for coverage, service results, costs and edge removal runs. The chart is `artifacts/coverage/coverage.svg`. The manual CI option `transfer_data` includes this audit. Keep individual traces, profiles and predictions local.

### RE2 · Network evidence across two systems

```sh
faultlens network --fetch
python -m pytest -q checks/test_network_public.py
```

The command verifies the pinned Train Ticket and Online Boutique training files (about 1.25 GB), rebuilds both CPU histories and checks the eight-query Relay predictions against Sprint 18. Omit `--fetch` with a verified cache. Open `artifacts/network/eval.json` for aggregate results and `artifacts/network/network.svg` for the paired comparison. The manual CI option `transfer_data` includes the public replay. Keep individual traces and predictions local.

### RE2-TT · Adaptive telemetry acquisition

```sh
faultlens tt-adaptive --fetch
faultlens tt-adaptive --relay-check
python -m pytest -q checks/test_tt_adaptive_public.py
```

On a clean checkout the first command builds missing Sprint 12–17 references. Omit `--fetch` with a verified cache. The [public audit](checks/test_tt_adaptive_public.py) reconstructs historical roles from other training incidents, checks each action against the evidence available at the time, verifies charges and recomputes rankings.

Open `artifacts/tt-adaptive/eval.json` for each budget, service and fault family. In `effects`, the `multimodal` baseline is Sprint 17 and `roles` is the new fixed order. Both use the same scoring formula as Adaptive. The second command writes the eight-query follow-up separately to `artifacts/tt-relay/`. Keep historical profiles, individual predictions and traces local.

### RE2-TT · CPU, latency and completed spans

```sh
faultlens tt-multimodal --fetch
python -m pytest -q checks/test_tt_multimodal_public.py
```

The command builds missing Sprint 12–16 references on a clean checkout. Omit `--fetch` with a verified training cache. The [public check](checks/test_tt_multimodal_public.py) independently reconstructs Auth delay summaries from the source data and verifies the CPU order, charges, held-service folds and rankings.

Open `artifacts/tt-multimodal/eval.json` for the per-budget results. The 24-query run measures all three signals on the same eight services as Sprint 16. The 123-query reference measures all 41 services. These two comparisons spend more than their CPU controls. Keep raw observations, model weights and per-incident predictions local.

### RE2-TT · GraphSAGE with local CPU evidence and BARO

```sh
faultlens tt-fusion --fetch
python -m checks.test_tt_fusion_public
python -m pytest -q checks/test_tt_fusion_public.py
```

The first command builds missing Sprint 12–15 references on a clean checkout. Omit `--fetch` with a verified training cache. The second command audits saved predictions and prints the direct CPU comparison. The public test retrains the models and independently reconstructs both blends. Open `artifacts/tt-fusion/fusion.svg` for paired differences or `eval.json` for top-1, top-3, reciprocal rank, coverage and service breakdowns. Keep individual traces and models local.

### RE2-TT · Low-degree exploration

```sh
faultlens tt-sparse --fetch
python -m pytest -q checks/test_tt_sparse_public.py
```

The first command builds the reference chain from Sprints 12–14 on a clean checkout using the same verified training cache (about 813 MB). Omit `--fetch` when the data is cached. A missing file in an existing reference or a checksum mismatch stops the comparison. Inspect the affected artifacts before rebuilding that reference.

Open `artifacts/tt-sparse/sparse.svg` for the curves and `eval.json` for the paired results. The public check recomputes the training profiles from paid pre-alert samples, reconstructs purchases and compares Hybrid with [Sprint 14](docs/examples/tt-explore.json). Keep `profiles.json`, traces, model files and individual predictions local.

### RE2-TT · Controlled exploration

```sh
faultlens tt-explore --fetch
python -m pytest -q checks/test_tt_explore_public.py
```

The first command builds the Sprint 13 reference and its Sprint 12 prerequisite if missing. Both use the same verified training cache (about 813 MB). Omit `--fetch` for offline runs. A changed reference stops the comparison. Inspect the local artifacts before rebuilding with `faultlens tt-held-root`.

Open `artifacts/tt-explore/exploration.svg` for the curves. In `eval.json`, `effects` reports paired gains and losses and `services` breaks them down by held service. The public check reconstructs every purchase and verifies that greedy Utility reproduces the prior results.

### RE2-TT · Leave one root service out

```sh
faultlens tt-held-root --fetch
python -m pytest -q checks/test_tt_held_root_public.py
```

The first command builds the Sprint 12 reference if `artifacts/tt-utility/` is absent, then runs the five held-service folds. Both use the same verified Train Ticket training files (about 813 MB). Omit `--fetch` with a populated cache. If the reference checksum fails, inspect the local files before rebuilding with `faultlens tt-utility`. The public check repeats the held-service experiment and audits every learned purchase, the model splits and the paired comparisons.

Open `artifacts/tt-held-root/held-root.svg` for the change at eight queries and `curves.svg` for all six budgets. In `eval.json`, `services` contains each service’s results and `changes` compares the splits. The saved fold assignments and trained models stay local.

### RE2-TT · Learn which CPU query to buy next

```sh
faultlens tt-utility --fetch
python -m pytest -q checks/test_tt_utility_public.py
```

The first command verifies about 813 MB of training data. Omit `--fetch` with a populated cache. The [protocol](configs/tt-utility.json) fixes six budgets and the regressor settings. The public check reruns the experiment, reloads the five saved policies and verifies every learned purchase against its paid prefix.

Open `artifacts/tt-utility/utility.svg` for the curves and `eval.json` for paired effects. The `teacher/` directory holds the offline training replay, inner fold audit and fitted policies. The evaluation ledgers, predictions, ranker weights and timings stay local.

### RE2-TT · Train each model on the policy it will use

```sh
faultlens tt-retrain --fetch
python -m pytest -q checks/test_tt_retrain_public.py
```

An empty cache needs about 813 MB of verified Train Ticket data. The command builds the Sprint 10 reference if `artifacts/tt-policies/` is absent. To use an existing reference and cached index offline, omit `--fetch`. A changed reference fails verification. Rebuild it with `faultlens tt-policies` after checking the local files. The public check repeats the refits.

Open `artifacts/tt-retrain/retraining.svg` for paired differences, `eval.json` for budget-level results and `fits.json` for fold membership. The reference supplies the 41-query endpoint. The new predictions cover the four partial budgets.

### RE2-TT · Graph-guided versus random queries

```sh
faultlens tt-policies --fetch
python -m pytest -q checks/test_tt_policies_public.py
```

Omit `--fetch` to use the existing Train Ticket cache offline. A fresh cache needs about 813 MB. The command rebuilds the Sprint 09 models, verifies the reference traces and scores all three policies. Open `artifacts/tt-policies/policies.svg` for the six plots and `eval.json` for the measured points and normalized areas. The public check reruns the experiment and verifies the query order at each step.

### RE2-TT · Accuracy versus CPU query cost

```sh
faultlens tt-budgets --fetch
python -m pytest -q checks/test_tt_budgets_public.py
```

Omit `--fetch` if the Train Ticket files are already cached. A fresh run downloads about 813 MB. The benchmark took 135 seconds on the local CPU with cached data. The public check runs the experiment again. Open `artifacts/tt-budgets/accuracy-cost.svg` for the curve or `eval.json` for all 25 points. The local `partial.jsonl` and `traces.jsonl` files contain the partial and full query ledgers.

### RE2-TT · Five rankers on Train Ticket

```sh
faultlens tt-baselines --fetch
python -m pytest -q checks/test_tt_baselines_public.py
```

An empty cache needs about 813 MB of pinned Train Ticket data. Omit `--fetch` to reuse the Sprint 06 or 07 cache offline. Under `artifacts/tt-baselines/`, open `paired.svg` for the four comparisons, `eval.json` for metrics and `fits.json` for fold membership. The check reconstructs all 225 rankings from exported models and acquired measurements.

### RE2-TT · Local training versus transfer

```sh
faultlens in-domain --fetch
python -m pytest -q checks/test_in_domain_public.py
```

The command reuses the Sprint 06 cache. A fresh run needs about 1.25 GB of pinned training data. Omit `--fetch` for offline runs. It rebuilds the Online Boutique ensembles, verifies the Train Ticket trace hash and fits five local folds. Inspect `artifacts/in-domain/eval.json` and `fits.json` for results and split membership. The `models/` directory holds the local fits and `source/models/` holds the frozen transfer weights.

### RE2-OB to RE2-TT · Frozen transfer

```sh
faultlens transfer --fetch
python -m pytest -q checks/test_transfer_public.py
```

This command verifies the two training subsets from the [pinned RCAEval release](https://huggingface.co/datasets/phamquiluan/RCAEval/tree/8b6c06a7a15bcecdbf70b611a13b789c5925dc17). A fresh download is about 1.25 GB, or 813 MB if the Online Boutique files are cached. Run `faultlens transfer` offline after download. Each run rebuilds the source ensembles under `artifacts/transfer/source/`. Open `artifacts/transfer/eval.json` for the target comparison. Only aggregate results are committed.

### RE2-OB · GraphSAGE

```sh
faultlens graph --inventory --fetch
faultlens graph --fetch
python -m pytest -q checks/test_graph_public.py
```

The first command downloads only the 31 KB index. The second verifies 91 SHA-256 hashes covering the index and 45 pairs of metric and trace files (436 MB total). It fetches missing files from the [pinned RCAEval Parquet release](https://huggingface.co/datasets/phamquiluan/RCAEval/tree/8b6c06a7a15bcecdbf70b611a13b789c5925dc17). Run `faultlens graph` for an offline rerun. Inspect `artifacts/graph/inventory.json`, `eval.json` and `fits.json`. No GPU or new package is required.

### RE1-OB · Statistical, tabular and temporal models

```sh
faultlens audit --fetch
faultlens benchmark
faultlens tabular
faultlens temporal
python -m pytest -q tests checks/test_public_pilot.py checks/test_training_public.py checks/test_tabular_public.py checks/test_temporal_public.py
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

[GitHub Actions CI](.github/workflows/ci.yml) runs on pull requests targeting `main` and pushes to `main`. It builds the package, checks dependencies, runs Ruff and mypy, executes the offline suite and compares the demo with the committed example. The default job needs no dataset or API keys.

Manual runs can select `public_data` for RE1, `graph_data` for RE2-OB, `transfer_data` for frozen transfer and `in_domain_data` for local training versus transfer. Train Ticket options include `tt_baselines_data` for the five rankers, `tt_budgets_data` for the random accuracy–cost curve, `tt_policies_data` for graph-guided acquisition, `tt_retrain_data` for policy-specific training, `tt_utility_data` for the learned policy and `tt_held_root_data` for held services, exploration, Sparse, GraphSAGE fusion, multimodal ranking and adaptive telemetry.

Use a dedicated branch and open a PR for owner review. The [status report](docs/STATUS.md) records the measured results and [research blueprint](docs/RESEARCH_BLUEPRINT.md) covers planned work.

FaultLens is a working name. The project code has no public release license yet.
