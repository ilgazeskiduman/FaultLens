# RCAEval · data card

## Sprint 33 · Sparse memory and downstream CPU

The [comparison](adr/0035-resource.md) reuses the 301 pinned RE2 files and training histories. Auth memory and Route CPU each have three inspected Train Ticket calibration incidents. Each incident appears under five masks in the primary comparison. Ten additional mask draws reuse the same 30 Train Ticket validation and calibration incidents with seeds 33001 through 33010 and the existing calibration offset of 10000.

The opt-in [adapter](../src/faultlens/graph_data.py) reads the original `_mem` metric in source units. It uses the same 32 seconds before and after the known onset as CPU and the same event-time availability assumption. The resource catalogue offers memory for every service even if its column or samples are missing. Only the candidate can request it and only at step ten. Every accepted request costs one credit. Missing replies carry no positive evidence. The original four channel masks also cover redirected spans. Memory, sockets and workload use recorded availability. The separate memory sensitivity check removes the final reading while retaining its charge.

Two development pilots used the broker on inspected data. One checked call gap, latency, span, socket and workload on two historical roles for the six target incidents (60 credits). The other checked sparse memory and two downstream spans for all 30 Train Ticket incidents (90 credits). The pilot costs are separate from the matched comparison. Both pilots influenced the rules. Service and fault labels enter the evaluator after it writes predictions. Additional masks test new outages on known incidents. The release test remains sealed.

## Sprint 32 · Timing on low-traffic leaves

The [paired study](adr/0033-leaf.md) reuses the same 301 pinned files, training histories, availability rules and five masks per incident as Sprint 31. The original channel masks also apply to redirected span requests. Query costs and the expanded catalogue are unchanged. The first additional leaf comes from historical call roles. Only the evaluator uses the service and fault labels to form subgroups after the predictions are written.

The Email socket subgroup consists of three previously inspected validation incidents. The CPU subgroup consists of three previously inspected calibration incidents. Each incident is replayed five times under random channel loss. All eight previous misses followed an unavailable CPU reading for that service. The eight errors do not represent eight distinct incidents.

Before locking the comparison we bought five summaries for the first additional leaf on each of 30 inspected Online Boutique incidents as recorded. This pilot covered call gaps, latency, span duration, socket counts and workload for 150 credits outside the paired totals. We used both inspected splits for development. Neither supplies an independent test of these rules. The release test remains sealed.

The [relative CPU follow-up](adr/0034-relative-leaf.md) was proposed after observing the first result. Its protocol pins the first arm's trace hashes. A separate check uses mask seeds 32001 through 32010, with the same 10000 calibration offset as the main replay, on the same 30 Online Boutique incidents. Under these draws, the original four channels again have 20% loss probability. No additional service or incident was held out. Report these observations separately from the main five masks.

## Sprint 31 · Backup measurements for packet-loss incidents

The [paired comparison](adr/0032-packet.md) keeps Sprint 30's 301 verified files, windows, masks and historical role order. The 30 target observations under channel loss come from three Checkout and three Auth validation incidents, each replayed under five masks. Calibration includes different faults. The policy has no access to service names, target labels or future availability. The evaluator attaches service and fault names after writing predictions.

The opt-in [adapter](../src/faultlens/graph_data.py) reads the original `_socket` and `_workload` metric columns in source units, with the same known-onset window and event-time availability as CPU. The expanded broker catalogue offers both to every service regardless of column presence. Missing data still cost one credit. The original four channels keep their exact mask draws. The primary run uses the two additional channels as recorded. Only one backup query can occur and it must be the tenth purchase. The sensitivity calculation removes its contribution while retaining the cost. This yields both the all-backups-missing case and the conditional expected hits with independent backup loss.

Development pilots used the broker on previously inspected validation cases. We probed four alternative timing channels after the first six purchases on each target incident as recorded and under each of the five masks (360 credits). We also checked socket and workload summaries on three historical roles in all 30 validation incidents (180 credits). A separate error-metric check showed no positive peaks on the tested roles. Column presence is unsuitable evidence. The experiment excludes that channel. Pilots are outside the paired query counts. These observations informed the design and the release test remains sealed.

## Sprint 30 · Relay coverage and late ranking changes

[The comparison](adr/0031-guard.md) reuses the Sprint 29 training histories, two inspected cohorts, five masks, graph views and 301 pinned files. The [control digest](../configs/guard.json) binds the previous candidate's 3,420 views including trace hashes, first choices, ranks, costs and abstentions. The same 60 incidents appear repeatedly. The 15 Order memory observations under channel loss come from three validation incidents under five masks each. Order memory is absent from calibration.

A six-trajectory exploratory replay on validation informed the follow-up queries. Each trajectory spent ten credits including the first eight original purchases. This pilot and the previously inspected errors make the exercise developmental. The release test remains sealed. The system localizes the affected service using paid CPU and timing evidence. The memory fault type enters only the evaluation. No memory channel or additional sensor was added.

The candidate buys evidence independently from its control. The acquisition-only and guarded rankings use the same candidate trace. When the guard retains the ranking from nine purchases, the tenth still counts toward cost and can affect the optional conflict check. The evaluator writes predictions before attaching service and fault labels. Only the aggregate comparison is tracked.

## Sprint 29 · Paired recovery after missing telemetry

[The recovery study](adr/0030-recovery.md) replays the same 301 verified files, 60 inspected incidents, training histories, windows and outages described below. The two brokers share the channel mask, role order and cap. Each pays independently for every requested channel, including an unavailable result. The selector sees only historical roles and previously purchased summaries. It never receives the simulator mask. The evaluator records both predictions before joining the root. The [control digest](../configs/recovery.json) covers all 3,420 Sprint 28 views. Graph variants reuse a trajectory within each arm. The split called calibration is an inspected development cohort here. No new fit or release-test access is involved.

[The unchanged synthetic fixtures](../src/faultlens/delay_stress.py) contain 18 pairs with identical paid observations but opposite causes. A decision can be withheld on a tie or conflicting delay evidence. Withholding a decision earns zero correct diagnoses. The public top-1 comparison always uses the forced rankings, with ties counted as misses. Local traces, masks and per-case predictions remain outside version control.

## Sprint 28 · Frozen resilience experiment

The [protocol](adr/0029-resilience.md) reuses the 301 pinned files and the two previously inspected RE2 cohorts. Sprint 28 introduces no new public system, label split or calibration fit. The [settings](../configs/resilience.json) bind the scoring code, reference results and 180 recorded controls. The release test remains sealed. All public runs use the same 32 seconds before and after known onset and the same training-only role histories.

Each system uses five channel masks with base seeds 2207, 2801, 2803, 2819 and 2833. Calibration adds 10,000 to each channel seed. Each stream advances in manifest order across all service and feature combinations. Masking withholds the complete channel from the replay provider before purchase. The first validation draw matches the earlier Sprint 22–24 masks. In total 6,229 of 30,600 channel slots were masked. Slots include channels that could already lack samples. The broker preserves query eligibility and charges for missing results.

Graph loss applies only to the visible current snapshot. A digest of the base seed, opaque incident ID and directed endpoints gives the same edge mask at every cap and in the joint outage. Of 7,485 edge opportunities across five draws, 3,696 remained visible. The policy acquires evidence using historical roles. The scoring step receives the thinned graph. Withholding all traces also removes the current graph. Hiding the graph alone keeps trace queries available.

The [synthetic fixtures](../src/faultlens/delay_stress.py) use the RE2-TT replay schema for distribution summaries, with three synthetic IDs and a separate synthetic output. They have no public incident labels or acquired public measurements. A fixed six-query schedule buys three CPU channels, a callee gap, caller latency and a caller span. Delay source is set before scoring. A remote queue before the child span and a local stall during the same outbound interval deliberately share identical evidence. All fixtures are local simulations. No external service was slowed.

## Sprint 27 · Ranking stability on recorded trajectories

The [experiment](adr/0028-stability.md) reuses Sprint 26's 301 input files, known onset, historical roles, service inventory and stopping procedure. A single acquisition supplies both terminal rankings. The [controls](../configs/stability.json) bind each trajectory's evidence hash, group, root, rank, query count and byte cost. No new telemetry was acquired for the scoring rule.

The replay passes the broker's existing observed graph into scoring. Its direct edges come from nested, completed pre-alert calls, using only the 32-second history window. An edge indicates observed traffic. The incoming gap and caller span can come from different requests. Their association does not establish a causal mechanism. The scoring rule sees only opaque IDs, the graph and paid records. Labels enter the evaluator after ranking.

Inspection of Sprint 26 transitions across train, validation and calibration informed the rule. The 450 comparisons reuse 150 cases at three caps. Separate per-system, per-cap temperatures use validation only. The release test remains sealed and previous conformal thresholds are not reused.

## Sprint 26 · Reuse of inspected RE2 cases

The [paired comparison](adr/0027-corroboration.md) reuses the 301 files pinned through Sprint 25. No new partition, vendor or license is involved. The known onset and 32-second windows are unchanged. The [protocol](../configs/corroboration.json) pins the prior results and control digests. Train uses historical roles from other root folds. Validation and calibration use the full training profile of the same system.

The exploratory pilot compared recorded CPU, p90 latency, completed spans and incoming gaps on Product Catalog delays, Travel disk injections and earlier validation delays. Those exploratory reads are outside the benchmark. The measured replays start with fresh brokers. Each requested service and feature costs one credit and missing responses still consume their reservation. Roles and acquired summaries alone determine the probes. A disk injection is a label used by the evaluator. The model observes indirect symptoms and does not query disk I/O.

Calibration cases informed the new rules. The resulting comparisons are retrospective, including the probability metrics. Each temperature fit uses only the 15 validation incidents for its own system, policy and cap. The smoothing weight is fixed. Sprint 25 conformal thresholds apply only to the original policy. No release test telemetry was opened.

## Sprint 25 · RE2 calibration access

After protocol commit `9a8842c`, Sprint 25 opened the calibration partition on Online Boutique and Train Ticket. The release test stays sealed. Each earlier section records the data status **at that sprint**.

The [manifest](../configs/confidence.json) adds 60 metric and trace files totaling 402,781,879 bytes. Sizes and SHA-256 values come from LFS metadata for the existing [MIT-labeled RCAEval distribution](https://huggingface.co/datasets/phamquiluan/RCAEval/blob/8b6c06a7a15bcecdbf70b611a13b789c5925dc17/README.md). Including the shared index and train and validation files, the cache holds 301 files and 2,126,469,467 bytes. No logs are required.

The zero-based fault index minus the service index modulo six equals four for calibration. All three repeats stay together. The 15 cases per system include the following five groups.

| System | Service and injection |
| --- | --- |
| Online Boutique | Checkout memory, Currency socket, Email CPU, Product Catalog delay, Recommendation disk |
| Train Ticket | Auth memory, Order socket, Route CPU, Train delay, Travel disk |

The [runner](../src/faultlens/confidence_eval.py) builds roles from 45 training incidents per system and fits temperatures on 15 validation incidents per system. It uses 32 seconds on each side of known onset. Only terminal scores from purchased summaries enter probability scaling. The evaluator joins labels for fitting and scoring. Conformal diagnostics exclude all three target repeats when constructing each threshold. Final thresholds use all calibration groups and have no independent test score. Reuse of these cases to change acquisition or scaling would make further comparisons exploratory.

## Sprint 24 · Packet-loss follow-up

The [study](adr/0025-loss.md) reuses Sprint 23's files, license, training profiles, validation cases, outage masks and windows around known onset. The [settings](../configs/loss.json) pin the previous configuration and a digest of 630 Sprint 23 control outcomes and trace hashes. Both the Auth validation miss and the Product Catalog training regression were inspected before choosing the rule. These are exploratory replays. Calibration and test remain sealed.

A shared terminal candidate must be a regular callee of both historical roles, with zero median outgoing degree. The selector receives its opaque ID and paid evidence. No provider or label reaches the scorer. A supported span peak can change the terminal ranking after acquisition. It cannot request evidence or change the early stopping decision. The evaluator records two scores on each trace and counts its cost once.

Earlier validation predictions inherited a training description in their output metadata. The shared writer now labels validation decisions after ranking. Replay split assignments, score calculations and the Sprint 23 control digest remain unchanged.

## Sprint 23 · Earlier latency and trace probes

The [latency study](adr/0024-latency.md) reuses the exact Sprint 22 training and validation files, known onset, service inventories, licensing and outage masks. No new data were downloaded. The pilot acquired CPU for the five initial roles and any extra leaves, plus latency-90, span-p90 and call-gap on both hub and relay. Its separate budget was 13 requests per Online Boutique incident and 11 per Train Ticket incident. All pilot observations came through the broker.

Training inspection preceded validation inspection. The validation delays informed the choice of probes, so these results measure recovery on known cases. The comparison keeps the same 36-case held-root profiles for training and a single 45-case training profile per system for validation. The pilot used the latter profiles for both cohorts. No pilot values are passed into the comparative replays.

The [manifest](../configs/latency.json) pins both pilot digests and the previous adaptive outcomes. Policy decisions use only acquired records, historical role order and numeric settings. The second extra CPU measurement may arrive later or fall outside the cap. The broker still charges for unavailable results and early stopping still requires all planned CPU observations. Calibration and test telemetry remain sealed.

## Sprint 22 · Held configurations and simulated outages

The [validation manifest](../configs/validation.json) adds 60 metric and trace files (474,768,440 bytes) from the same [MIT-labeled RCAEval revision](https://huggingface.co/datasets/phamquiluan/RCAEval/blob/8b6c06a7a15bcecdbf70b611a13b789c5925dc17/README.md). The size and SHA-256 pins come from the distribution's LFS metadata. The existing training manifests and shared index add 1,248,919,148 bytes. Only aggregates and checksums are published.

For each system, sort services and faults separately. The existing split assigns a pair to validation when the zero-based fault index minus the service index modulo six is three. Each pair contributes three incidents. The public audit checks disjoint groups, IDs and training-only profile medians. The same services occur with other faults in training. The split holds out combinations within each deployment.

The [protocol](adr/0023-validation.md) fixes 32 seconds before and after known onset and keeps the Sprint 21 ranking and stopping policy. Each system uses all 45 of its own training snapshots to estimate historical roles. Masks remove entire channels before evidence retrieval. Empty requests still cost one credit. Trace removal also hides the current topology. The random scenario removed 618 of 3,060 possible service and feature channels, including channels that may already lack observations. One realization per case limits interpretation.

**Partition status** — Sprint 22 opened RE2 validation for both systems. These cases have now been inspected. Calibration and test telemetry remain sealed. Earlier sections describe the partitions as they stood at each experiment.

## Sprint 21 · Adaptive stopping

The [stopping study](adr/0022-stopping.md) reuses the 45 Online Boutique and 45 Train Ticket training incidents from Sprint 20, the same verified files and license, known onset, 32-second windows on each side, seed 7 and five held-service folds per system. Historical profiles exclude all nine incidents with the held root. A case appears once per cap and policy. These repetitions share the same underlying evidence.

The stop rule receives numeric settings, candidate IDs, required CPU IDs, acquired records and the previous check. The fixed runs use separate brokers. An adaptive run issues no requests after stopping. Missing required CPU measurements prevent early termination. A missing new result resets the streak and remains charged. A leader's score has no calibrated probability interpretation.

Prior inspection informed the thresholds. Fixed controls and adaptive outcomes are paired after the replay. The raw and returned byte counts measure broker traffic. The offline adapter still reads the underlying files. Validation, calibration and test remain sealed.

## Sprint 20 · Low-traffic service coverage

The [coverage comparison](adr/0021-coverage.md) reuses the pinned Sprint 19 RE2-OB and RE2-TT training data, license and 32-second windows before and after known onset. Each service profile uses the other 36 training incidents' pre-alert calls and paid CPU medians. The nine incidents with the held root stay out of that profile. A service can still appear as an ordinary candidate in the historical graphs.

Email coverage and packet-loss examples motivated the new selection and scoring rules. The burst score accepts three populated post-alert seconds with at least four pre-alert seconds. The original median-based gap score still requires four per half. A high gap can also arise from upstream delay or other application work. No missing seconds are imputed. The policy has no service-name or system-name conditions.

An additional selection check independently drops historical directed edges with 20% probability across 20 seeds and recomputes the profiles. It keeps CPU history fixed and does not simulate changes to telemetry values. Repeated edge removals share the same 90 incidents. Both applications informed the design. Validation, calibration and test remain sealed.

## Sprint 19 · Call gaps on two systems

The [network study](adr/0020-network.md) uses the same pinned RE2-TT and RE2-OB training files and license as the earlier transfer study. It retains 41 Train Ticket and 10 Online Boutique candidates. Each system contributes 45 incidents in five held-service folds. Only the other 36 incidents supply the historical CPU medians and pre-alert graph profile for each fold. Service IDs join observations within a system. No thresholds were refit on Online Boutique.

The metrics include socket counts but no direct packet-loss series. The new trace channel estimates time outside a nested remote call. It requires distinct services, a parent ID match within a trace, positive durations, consistent timestamps, unique eligible span IDs and exactly one qualifying nested remote child. Both spans must lie in the same half of the 64-second window. Each populated second releases its maximum gap in milliseconds at the end of the parent completion second. The broker charges one credit per receiving service even if there are no usable calls. Missing seconds are never filled.

Only summaries with at least four populated seconds per half can contribute to ranking. A missing trace can reflect sampling, clock skew or an absent link. The gap includes other work and cannot establish the cause of a delay. Earlier inspection of Train Ticket loss examples informed the threshold choices. Validation, calibration and test telemetry remain sealed.

## Sprint 18 · Adaptive telemetry

The [adaptive study](adr/0019-tt-adaptive.md) uses the same 45 RE2-TT training incidents, known onset, 41 candidate services and broker tariff as Sprint 17. Each of five historical profiles excludes all nine failures of one injected service. The other 36 pre-alert graphs and paid CPU medians come from the pinned Sprint 13 replay. A held service may still appear as an ordinary candidate in these histories. Stable service identifiers join the historical profiles to the replay catalogue.

Prior inspection of Travel and Order connectivity informed the rules. A hub, a relay with many callers, a low-degree service and the hub's terminal callees can uniquely identify services in this deployment. This limits generalization even when code uses no service names. Multiple tie orders can produce identical sequences. The comparison reuses inspected training data. Validation, calibration and test remain sealed.

## Sprint 17 · Latency and completed spans

The [multimodal comparison](adr/0018-tt-multimodal.md) uses the same pinned RE2-TT training files. Of the 41 candidates, 27 have latency-50 and latency-90 columns in 39 incidents and 21 in the other six. Only latency-90 enters scoring. The recorded metric stays in source units. A missing column or insufficient observations on either side produce a charged unavailable response. The inventory of available actions stays constant.

Trace queries summarize spans by emitting service, including local spans that generate no cross-service graph edge. The adapter requires nonempty trace and span IDs, a unique pair within the eligible window, positive duration and consistent timestamps. It discards spans crossing onset. For each nonempty completion second it computes the discrete p90 of durations in milliseconds and releases the result at the end of that second. Four nonempty seconds on each side are required for scoring. The replay assumes no additional arrival delay. The free pre-alert graph remains separate.

Only Auth and Order have delay injections in this training split. Three Auth delay incidents motivated the design, and each is replayed in three orders at partial budgets. Full acquisitions for the other 36 incidents train the logistic model in each fold. The evaluator joins root and fault labels after ranking. Validation, calibration and test remain sealed.

## Sprint 16 · Isolated-root diagnosis

The [fusion comparison](adr/0017-tt-fusion.md) reuses pinned CPU broker outputs. Training masks come from the random Sprint 13 replay. The 675 partial evaluation trajectories come from Sprint 15 Sparse. The 45 full trajectories use Sprint 13's fixed 41 purchases. No new telemetry enters the study. The six extra features use only acquired CPU observations. Absolute CPU differences depend on the source scale and may favor busy services.

Root identity and pre-alert degree define evaluation strata after scoring. Eleven incidents have an isolated injected service, including all nine Auth incidents, one Order incident and one Train incident. The three seeded orders per partial budget repeat the same underlying cases. Prior analysis of Auth motivated the study. The standalone CPU check was added after scoring. No validation, calibration or test data was accessed.

## Sprint 15 · Low-degree services

[Sparse](adr/0016-tt-sparse.md) uses the same 45 RE2-TT training incidents and five held-service folds. The historical source is the pinned Sprint 13 replay of 1,845 charged CPU windows. Each fold excludes the nine incidents with its held root. For each of the 41 candidates, the profile takes the median of 36 pre-onset CPU medians. The held service can appear as a candidate during other failures. This requires a stable inventory and comparable CPU scales across incidents.

Only the fitted profile, pre-alert graph, seeded orders and evidence already purchased in the current replay inform selection. Service identifiers join profiles to nodes. Auth is the evaluation target because its isolation and historical activity motivated the study. The experiment reuses previously inspected training data. Validation, calibration and test remain sealed. Only aggregate results and the chart are published.

## Sprint 14 · Controlled exploration

The [exploration study](adr/0015-tt-explore.md) reuses all 45 Sprint 13 training incidents, the original 41 candidates and the five held-service folds. It verifies the previous fit registry and per-case table by pinned digest. The five selectors and 75 partial-budget ranker bundles are checked against the completed Sprint 13 manifest. There is no additional fitting on the new purchases. The full-budget predictions come from the same prior evaluation.

The extra random orders use seeds 1007, 1017 and 1027, separate from the original tie orders. Every policy uses the same pre-alert graph and pays for each requested CPU window. An exploration slot replaces a greedy choice. Subsequent decisions can use the new measurement. Per-service outcomes are joined after acquisition. The earlier service-specific results motivated the experiment, so this remains exploratory. Validation, calibration and test telemetry stay sealed.

## Sprint 13 · Leave one injected Train Ticket service out

The [root holdout](adr/0014-tt-held-root.md) reorganizes the 45 pinned RE2-TT training incidents. Each of five services accounts for nine incidents, covering three fault configurations with three repetitions each. All nine move together. Each outer fit uses 36 incidents from the other four root services. Every inner teacher and GraphSAGE stopping split also separates roots. The original configuration identifiers and replay order stay fixed for comparison with Sprint 12.

All 41 services remain eligible for diagnosis. The held service can occur in the pre-alert graph and in training measurements during faults elsewhere. Only its positive root labels are unseen. Service names in the report come from the public inventory after evaluation. The evaluator links each incident to its service for splitting and reporting. Model features exclude this lookup. The bootstrap resamples five services, and training sets overlap across folds. Changes in the mix of faults can affect the results.

## Sprint 12 · Learning which CPU query to buy

The [one-step policy](adr/0013-tt-utility.md) uses the same pinned RE2-TT training files as Sprint 10. A separate 1,845-query replay provides the offline teacher inputs. Each outer policy uses only 36 incidents from 12 configurations. The four inner splits hold out three configurations at a time for generating training targets. The same incident contributes many correlated prefixes and candidate actions. The unit for the bootstrap remains a configuration.

Each prefix is a subset of charged CPU windows at the original fixed horizon. Adding a candidate changes its availability and measured values and can change the relative ranks of previously observed services. The offline projection recomputes those ranks. At decision time the regressor sees only graph counts, connectivity and summaries of acquired responses. Graph structure may still identify frequently injected services. Queries cost one credit each, with the pre-alert call snapshot supplied separately. Time spent learning and running the selector is measured outside the credit tariff.

## Sprint 11 · Policy-specific training

The [refits](adr/0012-tt-retrain.md) reuse the 1,080 guided partial acquisitions from Sprint 10. The [reference pins](../configs/tt-retrain.json) cover the ordered evidence, per-case scores and aggregate. The training loader uses the verified index for group assignments and reconstructs inputs from charged CPU responses and pre-alert call edges. Each fit uses a single policy, budget and seed. Sprint 10 outcomes enter the comparison after prediction. The 17,550 replayed queries are shared across five rankers. Reusing the recordings incurs no additional telemetry purchases. No new cases or splits enter this comparison.

## Sprint 10 · Graph-guided acquisition

The [policy comparison](adr/0011-tt-policies.md) uses the same pinned CPU and trace files as Sprint 09. Pre-alert snapshots cover 0–26 of the 41 candidates per incident. Two of the 45 graphs are empty. Keep these incidents, and retain every isolated service. The snapshots total 426,754 bytes across the 45 cases. This input is supplied before the first CPU purchase and accounted for separately. The graph policies use distinct neighbors from observed calls. Neighborhood expansion also uses the already purchased CPU summaries. No new files or held-out partitions are required.

## Sprint 09 · Nested query budgets

The [budget sweep](adr/0010-tt-budgets.md) reuses the Sprint 08 Train Ticket files, injection times, 41 candidates and five folds. Each incident contributes 12 partial replays and a single full reference. The 585 acquisitions and 2,925 model decisions still describe just 45 training incidents in 15 configurations. Each partial replay has a separate broker ledger. Hidden CPU channels remain masked. The evaluator uses labels after prediction to measure how often the sampled services include the injected one. No new data source or split was added.

## Sprint 08 · Five Train Ticket rankers

The [comparison](adr/0009-tt-baselines.md) uses only the [Train Ticket pins](../configs/transfer.json) from Sprint 06. The common index and 90 training files total 812,581,656 bytes. The runner verifies the Sprint 07 target trace digest before fitting. A fresh run requires no Online Boutique telemetry. The 225 rankings share just 45 incidents, 15 service and fault configurations and five distinct injected services. Folds separate configurations. A service can recur in different folds under different faults.

## Sprint 07 · Same Train Ticket evidence, two training systems

This experiment reuses the two Sprint 06 manifests without adding files. The [paired protocol](adr/0008-in-domain.md) fixes the Train Ticket acquisition trace SHA-256 before fitting. Each arm receives the same 41 CPU windows, pre-alert call snapshot, masking and candidates. The two incidents with no eligible links remain in the denominator. The configuration folds cover 15 groups with three repeated injections each. Model seeds, checkpoints and prediction arms add no independent incidents.

Train Ticket labels now enter local optimization and early stopping within the training partition. For every prediction the entire incident group stays outside both stages. The transfer models continue to use only Online Boutique labels. The [settings](../configs/in-domain.json) specify the contrasts and reference the prior manifests. This repeated use of training cases is exploratory. The untouched telemetry partitions remain reserved for later work.

## Sprint 06 · Train Ticket transfer

The target uses the same [MIT-labeled RCAEval Parquet revision](https://huggingface.co/datasets/phamquiluan/RCAEval/blob/8b6c06a7a15bcecdbf70b611a13b789c5925dc17/README.md) as the source below. The [target pins](../configs/transfer.json) cover the common index and 90 new files. Together, the manifests contain 181 unique files totaling 1,248,919,148 bytes. The two training partitions have 45 cases each with disjoint, system-scoped groups. Only the index is shared. No log files or validation, calibration or test telemetry were fetched.

The Train Ticket schema audit found 41 distinct application prefixes matching `ts-*-service_cpu`, present in all 45 training files. The fixed candidate universe includes those 41 services. It excludes 26 database prefixes and `ts-ui-dashboard`. Service strings serve as join keys outside the neural network. Only five services receive fault injections, so overall accuracy cannot establish per-service generalization. CPU values retain their source scale. Missing samples stay masked.

The [post-scoring audit](../src/faultlens/transfer.py) counted 31,747,347 training spans with 27 distinct service names, all exact matches. All start times agreed with the millisecond field when truncated from microseconds and all durations were positive. These checks do not measure clock synchronization across hosts. The full-span counts have no role in predictions. The model receives only aggregations of eligible calls in each pre-onset window. Across 43 incidents with qualifying calls the maximum graph coverage was 26 of 41 services. Two incidents had no supported links, so they used zero message matrices with unknown topology.

See the [transfer protocol](adr/0007-transfer.md) for the split, ensemble and randomized-neighbor control. The assumed instant availability, known onset, different candidate counts and per-service query tariff constrain comparisons across systems.

## Sprint 05 · trace availability and RE2 Online Boutique

Pham et al., [RCAEval Parquet dataset](https://huggingface.co/datasets/phamquiluan/RCAEval/blob/8b6c06a7a15bcecdbf70b611a13b789c5925dc17/README.md), revision `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`. The dataset card declares MIT for this distribution. The earlier Zenodo distribution has a separate license below. The project publishes aggregate measurements and [checksums](../configs/graph.json). No Parquet payloads are redistributed.

The [verified index](examples/graph-inventory.json) contains 735 cases. The table counts records where the index reports traces and a positive span count. This is metadata coverage. Only the selected RE2-OB training traces were checked for viable parent-child links.

| Suite | Online Boutique | Sock Shop | Train Ticket |
| --- | ---: | ---: | ---: |
| RE1 | 0/125 | 0/125 | 0/125 |
| RE2 | 90/90 | 0/90 | 90/90 |
| RE3 | 30/30 | 0/30 | 30/30 |

The [training adapter](../src/faultlens/graph_data.py) verifies file sizes and SHA-256 against the pinned file metadata. The index contains annotations, so it stays on the trusted side of evaluation. The [split rule](adr/0006-graph.md) assigns 45/15/15/15 RE2-OB cases to training, validation, calibration and test. The manifest contains the index and just the training metrics and traces. No logs are needed. In the original 90 cases, only five application services receive injected faults. All ten application services remain candidates.

Metric timestamps use Unix seconds. CPU is in source units. The existing `re1_cpu` feature key represents this same measurement in the RE2 adapter, with distinct source `re2-ob-v1`. Span timestamps use microseconds and must agree with the millisecond field. We assume duration in microseconds and immediate availability on span completion. Each snapshot uses completed parent-child pairs in the same trace, with unique eligible span IDs, a bounded time interval and distinct mapped services. The mapping uses `frontendservice` for metric prefix `frontend` and otherwise exact names. No Redis, external aliases, unknown endpoints or inferred edges enter the graph.

Only seven application services appear in the training traces. A missing edge is ambiguous. Telemetry sampling, clock skew and exporter delays could all affect coverage. Message weights use counts. Reported p95 is the child span duration. Status codes were incomplete and error rates remain unknown. The graph can encode service roles even when explicit identity fields are removed. A result on this single deployment cannot establish cross-system transfer.

# RE1 Online Boutique

## Source and permission

Luan Pham, [RCAEval dataset, Zenodo 14590730](https://zenodo.org/records/14590730), DOI 10.5281/zenodo.14590730. The [record metadata](https://zenodo.org/api/records/14590730) identifies [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) and supplies no separate version string. Pin the record and exact bytes. Credit the creator and identify transformations if sharing derived data. No raw data is included in the project source.

The [upstream repository](https://github.com/phamquiluan/RCAEval/tree/3c3e25f3f50a511beb777117b63ead4acb8fdf5a) reports MIT and the [1.0.0 license](https://github.com/phamquiluan/RCAEval/blob/1.0.0/LICENSE) was checked separately. [Zenodo 15117188](https://zenodo.org/records/15117188) is a software release. No upstream benchmark implementation was installed or run.

The dataset manifest lists OB, SS and TT archives for each of RE1, RE2 and RE3. The published counts of 375, 270 and 90 cases describe the source. This audit inspected only RE1-OB.zip, the smallest archive. The archive is the smallest independently checksummed unit. Its size is 30,966,778 bytes. Published MD5 47cce26ed24140e8974e68f9db2a5e9c matched. Local SHA-256 pinned in [the protocol](../configs/re1-ob.json) is 4a709297e0a829f0f2ee8a7792a6d74da32d663c600565b7fffc860963b840c4.

## Sprint 04 · acquired series

The [temporal replay](adr/0005-temporal.md) uses the same training cases, service inventory and clock assumptions. Only CPU and memory requests can return points. The broker charges each accepted slot once and serializes second offsets with the eligible values and the summary. Unavailable responses carry an empty series. The ranker receives numeric shifts, masks, elapsed time and summaries. Identifiers and absolute times stay outside its inputs.

The two schedules produced 2,250 paid slots including CPU slots repeated across schedules. All returned 64 points, so the public-data results cannot measure resilience to missing samples or delayed arrivals. Synthetic tests cover both. The models use training-side labels for optimization and inner stopping. The outer predictions are scored separately. RE1-OB provides no verified call graph for this comparison.

## Sprint 02 · training comparison

The [training adapter](../src/faultlens/training.py) reads exactly the 75 training cases from the same pinned archive. This includes the original ten-case pilot. The archive-backed guard verified 150 payload reads, two per training case. It rejects any read outside the training allowlist. Validation, calibration and test payloads stay sealed.

[Online Boutique's service list](https://github.com/GoogleCloudPlatform/microservices-demo#architecture) defines the ten application services used as candidates. Their exact channel prefixes match the inventory. Redis, proxy labels, ambiguous aliases, other systems' prefixes and the load generator are excluded. The annotated service was in the inventory for all 75 cases. The label is used only in evaluation. Oracle onset is supplied to the trusted replay adapter, with event time assumed equal to arrival time.

| Schema | Incidents | Channels used |
| --- | ---: | --- |
| Legacy | 30 | CPU, memory, latency and load where available |
| Percentile | 45 | CPU, memory, latency-90, workload and latency-50 |

The [RCAEval transformation](https://github.com/phamquiluan/RCAEval/blob/3c3e25f3f50a511beb777117b63ead4acb8fdf5a/RCAEval/io/time_series.py) divides memory by 1,000,000 to get decimal MB. CPU is never treated as a bounded ratio. CPU, latency and load retain source scales. Latency and percentile latency stay distinct, as do load and workload. The scores compare changes within a channel. The zero-dispersion fallbacks can still be sensitive to source units. The schema itself may correlate with the injected fault.

The extended audit found 22 blank first timestamps and 4,201 rows where a secondary timestamp was missing or disagreed with the primary one. Counts refer to the files, including rows outside the scoring window. Parse integral seconds including decimal notation with a zero fractional part. Ignore unstamped rows and exclude all columns after a second clock. Exclude error channels across both schemas. No temporal interpolation or alignment by row position.

Of 3,750 possible service-channel queries across the full training catalogue, 3,440 returned complete 64-sample windows. The 310 unavailable slots comprise 300 absent latency-50 channels on legacy cases and ten missing load windows. Missing slots consume a credit. One credit reserves 16 KiB for logical input, based on the observed size audit. See [the decision record](adr/0003-training-replay.md) and [measured aggregate results](examples/re1-training.json).

## Sprint 01 · ten-case parser pilot

The central directory has 125 paired data.csv and inject_time.txt files, 25 configurations × five repetitions. Metrics only. No trace, log or separate indicator files. Only ten training cases were decompressed for the parser pilot. No validation, calibration or test payloads were opened.

| Training sample | Result |
| --- | --- |
| Cases and rows | 4 × 4,201 plus 6 × 721 = 21,130 rows |
| Metric columns per case | 49, 56, 58 or 59 |
| Numeric metric cells | 1,074,304 with zero explicit blanks, NaN or null |
| Time support | Consecutive Unix seconds, UTC, step 1 s in all ten |
| Duplicate time fields | 4 cases, exact row-wise agreement required |
| Annotation | All 10 integer injection times strictly inside their case intervals |
| Prefix coverage | 13 or 14 distinct prefixes per case, annotated service present in 10/10 |

The CSV schema varies. Older-style load and latency fields coexist across cases with workload and latency-50/latency-90 fields. Available errors and series prefixes differ. A missing channel is distinct from an empty cell. The names main, PassthroughCluster and frontend-external require review before declaring a candidate service inventory. Source metric scales, aliases, arrival delays and any upstream imputation remain unresolved. Window length and schema may confound fault type. This pilot performed no physical unit conversion, temporal backfill or scoring. The later training adapter above handles a broader set of schemas.

The ingestion code validates the archive before parsing. It converts event times to explicit UTC, normalizes numeric serialization, verifies and collapses duplicate time columns, and maps prefixes and case paths to deterministic UUIDs. These identifiers are pseudonyms and can be reconstructed from public inputs. Keep raw data, staged CSVs and mappings away from models. Only the trusted ingestion/evaluator side accesses them. Staged columns are opaque service IDs plus channel names. See artifacts/re1/audit.json for per-case counts and file hashes. The sealed training-only truth and service lookup live under data/evaluator/re1. Seal means write-once with equality checks on subsequent runs. It provides no OS access isolation.

## Frozen pilot grouping and limits

The grouping unit is system × injected service × fault family, including every repeat. The pinned rotation assigns 15/4/4/2 groups to train/validation/calibration/test, respectively 75/20/20/10 cases. Each injected service and each fault occurs in three training groups. The Sprint 01 pilot selected repetitions 1 and 2 of rotation column zero from each service for ingestion only. The five sampled configurations cover five services and five fault families. Selection used archive metadata before inspecting values.

The split SHA-256 is 2a01f3f53afa04d5c439976635ad1764d3b6cbeb0da7616b7b67083b3ef38476. This allocation leaves only two configurations from one fault family in test. It cannot support broad fault-level conclusions. Keep it sealed. No tuning, calibration or estimates of generalization. For a later multi-system study, pre-register a separately versioned grouped protocol with support checks, three leave-one-system-out rotations and distinct fault/modality stress tests. Preserve the pilot manifest and never treat repeated windows as independent incidents.
