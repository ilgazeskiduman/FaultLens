# FaultLens — Research & Engineering Blueprint
## Budget-Constrained, Uncertainty-Aware Agentic Root Cause Analysis for Distributed Systems

**Proposed research project | Ilgaz Eskiduman | 21 December 2026 | Design v1.0**

**Status:** Architecture and experimental protocol, not implemented or benchmarked. All numerical thresholds below are candidate design targets, not achieved results. FaultLens is a working title: unrelated public projects already use it [15]; choose a distinct name and check availability before publication.

---

## 1. Executive decision

Build a read-only autonomous incident investigator with a learned service-graph root-cause ranker, an active telemetry acquisition policy, a constrained tool-calling LLM, a reproducible evidence ledger, a calibrated terminal diagnostic decision, and a production-style model lifecycle. The system will diagnose controlled microservice failures, not autonomously operate production infrastructure.

**Central research question:** At a controlled diagnostic budget, can a graph-conditioned acquisition policy coupled with an evidence-grounded LLM improve root-service localization, abstention quality, and evidence fidelity relative to static, random, statistical, graph-only and LLM-only investigators?

**Claim boundary:** Correlation-based RCA is not causal identification. The offline benchmark supplies injected-fault labels; limited causal validation is a distinct experiment in an isolated testbed. Reading a small fraction of recorded telemetry demonstrates lower *diagnostic retrieval volume*, not automatically lower production instrumentation, storage or collection overhead. Measure those separately in the live prototype. Nothing here claims novelty, SOTA, publication acceptance or measurable performance in advance.

### Intended deliverables

1. Open-source, installable Python application with a CLI, API and incident workbench.
2. Versioned benchmark adapter, masked evidence-replay simulator, experiment runner, immutable split manifest, and reproducibility package.
3. Original, learned cost-aware action-selection method, graph ranker, LLM tool interface, deterministic verifier and abstention mechanism.
4. Isolated, instrumented microservice demo and controlled intervention study.
5. Research-format report with related work, methods, paired comparisons, confidence intervals, ablations, failures, limitations and costs.
6. CI-tested model/policy registry and promotion/rollback workflow; short reproducible demo video, architecture diagrams, model card and data card.

Non-goals: training a foundation LLM, an all-purpose SRE assistant, multi-agent roleplay, unrestricted shell access, automated remediation of real systems, mandatory Kubernetes or a claimed production deployment.

## 2. Related work and contribution

| Work | Relevance | What we must do differently |
| --- | --- | --- |
| RCAEval [1,2] | Open controlled-fault benchmark, 735 cases and 15 baseline methods | Reproduce its protocol; add explicitly budgeted replay, incident-level splits and evidence accounting |
| AIOpsLab [3] | Controlled workloads, fault injection, agent interactions and evaluation | Reuse its ideas or adapter for a small live trial, not recreate its entire benchmark |
| ITBench [4] | Agentic SRE task evaluation | Optional external test, after the core RCA benchmark; avoid conflating task definitions |
| UniSage [5] | Diagnosis-aware trace/log sampling | Our question is selective *querying of available evidence*, with calibrated decisions and LLM proposal ablation; not a claim that diagnosis-aware sampling is new |
| EDDI [6] | Expected information gain under observation cost | Learn acquisition utility over graph/service/modality actions, measure accuracy-cost frontier and compare to simple acquisition |
| DiagGuard [7] | Agent trajectories, grounding and verification | Audit evidence references, contradictions and path fidelity, not just final label. This is related work, not a claim of unprecedented verification |
| Harness Matters [8] | Tool analytical interface influences LLM RCA performance | Use same typed tools, budgets, fixed prompts and candidate universe for model comparisons; separate LLM planner from numerical estimators |
| Split conformal / selective prediction [9,10] | Prediction sets and reject option | Calibrate a frozen terminal policy on separate incident cases; report risk vs coverage, no universal out-of-distribution guarantee |

**Three testable contributions rather than broad novelty claims:** (C1) graph-conditioned active evidence acquisition in an explicit costed incident-replay environment; (C2) constrained LLM proposals + numerical ranker + auditable evidence in one controlled evaluation; (C3) a reproducible offline-to-live reliability study. A thorough citation review should precede publication; even positive results might be incremental.

## 3. Functional behavior and architecture

### 3.1 Component diagram

```mermaid
flowchart TD
    A["Live sandbox: Go/Python services + workload + fault controller"] --> B["OTel Collector"]
    B --> C["Telemetry stores: metrics / traces / logs"]
    D["RCAEval immutable raw cases"] --> E["Canonical adapter + replay clock"]
    C --> F["Live TelemetryProvider"]
    E --> G["Replay TelemetryProvider"]
    F --> H["Read-only evidence broker + cost ledger"]
    G --> H
    H --> I["Streaming feature encoder + topology"]
    I --> J["Service ranker: baseline → temporal GraphSAGE"]
    J --> K["Controller: acquisition policy + stop gate"]
    L["LLM: bounded hypothesis / action proposals"] --> K
    H --> L
    K --> H
    K --> M["Terminal calibration + evidence verifier"]
    H --> M
    M --> N["Diagnosis / candidate set / abstain"]
    N --> O["API + incident workbench"]
    P["DVC / MLflow / CI / offline eval"] --> J
    P --> K
    P --> M
    N --> Q["Audit bundle + monitoring"]
```

**Control plane:** deterministic incident state machine; policy scores permissible actions and owns all budgets; LLM proposes only. **Data plane:** canonical telemetry and retrieval provider; no model access to raw directory, hidden test labels or unrestricted query engine. **Learning plane:** offline feature, ranker and policy training; independent calibration, evaluation and versioning.

Prefer a modular monolith for FaultLens itself, one API and worker initially. Use services only for the *system under investigation*. Split workers / stores if profiling justifies it. No unnecessary Kafka or graph database.

### 3.2 Incident lifecycle

1. **INIT:** accept incident id, observed alert time, candidate service inventory, horizon, budgets, model bundle versions; snapshot topology and permitted tools. Production-like alerts may differ from true fault onset.
2. **OBSERVE:** fetch a predeclared cheap metrics summary across eligible services; charge its cost and record unavailable modalities. Missing is not zero.
3. **RANK:** create per-service probabilities and uncertainty; rank all eligible services, including those with weak evidence.
4. **PROPOSE:** optional LLM proposes competing hypotheses and bounded requests with rationale, referenced evidence IDs and estimated discrimination value.
5. **SELECT:** deterministic controller filters valid actions, computes learned utility and estimated cost, selects or stops. Queries cannot exceed horizon, credits, steps, wall clock or token ceiling.
6. **QUERY:** provider reveals only requested observations, emits immutable evidence, actual cost and availability; cache policy is same for every method.
7. **UPDATE:** compute features using only revealed observations, update posterior-like model scores, log exact state transition. Repeat until frozen termination rule.
8. **VERIFY:** validate claim IDs, service/time ranges, numerical values, contradictions, topology support and data availability. Distinguish observation from inference.
9. **SUBMIT:** return rank + terminal prediction set, or abstention/unknown; reasons and remaining evidence gaps. Independent evaluation then accesses protected labels.

### 3.3 Canonical contracts (Python Pydantic types; serialize JSON/Parquet)

- IncidentSpec: incident_id (opaque UUID), system_id (for split accounting, not a label predictor), alert_time_utc, allowed_service_ids, horizon_end, permitted_modality_mask, budget_vector, topology_source, split_id.
- ServiceNode: opaque service_id, canonical namespace/type, observed features, mask, age, optional node resource metadata. No trainable embedding of service identity.
- DependencyEdge: caller, callee, count, latency summaries, error-rate summaries, event-time support, observed/known flag. Physical graph direction caller→callee is not fault propagation direction; encode both directions as separate edge types. Distinguish unknown topology from absent edge.
- EvidenceAction: service_id or edge_id, modality, allowlisted feature/query template, time window, granularity, query limit, estimated upper-bound cost. Action parameters never include arbitrary shell/SQL or network addresses.
- EvidenceRecord: evidence_id, incident_id, action_id, source/modality/query, start/end timestamp, eligible event horizon, data availability, feature/units, value or bounded redacted text, provenance hash, raw/returned bytes, wall latency, credits, token counts (if applicable).
- DiagnosisState: evidence_ids, observed/unavailable masks, time cursor, graph snapshot, service logits, budget_remaining, previous action ids, tool errors, current hypotheses. Freeze serialized snapshots to support replay.
- Diagnosis: status (diagnosed / candidate_set / abstain), ranked services, normalized probabilities (not guaranteed individual certainty), terminal prediction set, observations (typed values and evidence IDs), inferences, limitations, cost breakdown, model/policy/prompt versions, audit hash.
- GroundTruth: separate evaluator-only case manifest containing nominal fault service/type, injection time and annotated indicator when available. Never passed to model, LLM or provider response.

### 3.4 API and replay interface (proposed)

```text
POST /v1/incidents                 # create investigation with allowed scope and budgets
POST /v1/incidents/{id}/step       # run safe next transition; idempotency key
GET  /v1/incidents/{id}            # summary, rank, cost, status
GET  /v1/incidents/{id}/evidence   # evidence with provenance (bounded/paginated)
GET  /v1/incidents/{id}/audit      # redacted replay bundle
POST /v1/incidents/{id}/cancel     # stop without new side effects
GET  /healthz
GET  /metrics
```

Provider interface: inventory(incident), query(action, state), available_actions(state), estimate_cost(action), snapshot_version(). Replay provider is authoritative for visibility and budget; code must not read full arrays inside the ranker or policy. Server validates all inputs, authenticates local clients if exposed, limits concurrency, enforces timeouts and returns typed errors. Cancellation and duplicate requests cannot double-charge or acquire duplicate data.

## 4. Data protocol: reproducibility before model complexity

RCAEval [1,2] comprises RE1 (375 metric-only cases), RE2 (270 multi-source resource/network cases), and RE3 (90 code-level cases), across Online Boutique, Sock Shop and Train Ticket. Do not assume every case has every modality; inventory the actual data and its version. Start with metrics-only RE1, then a multi-source subset of RE2 where trace data are available, expand to RE3 as domain-shift stress test. Dataset and code licenses must be verified at the specific pinned revision; do not redistribute raw data without permission. Provide fetch scripts and checksums.

### 4.1 Canonical preprocessing

- Freeze dataset release, content checksums, parser versions, sampling granularity, case counts and missing-modality inventory.
- Preserve event time in UTC, reported source units, raw counts, service mapping and observed mask. Align using backward-looking windows; never backward-fill from future samples.
- Derive independent normal/reference statistics from permissible earlier observations, training split or a baseline observation window explicitly available to all methods; fit transforms on training only. Use robust median/MAD with variance floor and separate missing flag.
- Initial metrics: request rate, error rate, p50/p95 duration where present, CPU/memory/disk signals, network delay and saturation only where measurable. Normalize comparable units and explicitly track unsupported metrics.
- Logs: counts by severity, error-template frequency change, novel templates. Fit template miner/dictionary on train or build causal online without looking ahead. Keep raw bounded redacted excerpts only if acquired. Do not embed unknown high-cardinality secrets.
- Traces: caller/callee span associations, counts, duration and status changes, edge support. Discover only from normal/training-visible traces or charged observations. Know that incomplete traces imply partial graph.
- All models receive identical initial evidence and candidate service inventory for a given protocol; no peeking at unused evidence, timestamps beyond cutoff, root service encoded in paths, injected-fault marker strings, labels, metadata naming, or annotations.
- For retrospective *localization*, an explicit oracle-onset setting may supply a known incident boundary to all methods, matching suitable published baselines. Separately evaluate realistic observed alerts from a threshold detector. Do not describe oracle onset localization as end-to-end detection. Report alert detection delays and false positives on normal windows separately; labelled failure cases alone are not representative production incident prevalence.

### 4.2 Locked split and leakage controls

Unit of splitting/statistics is **incident case**, never a time window or telemetry row. Repeated injections of the same config can be highly correlated; group by system, service and fault type when appropriate. Create three protocols before tuning:

A. **In-domain, configuration holdout:** grouped train/validation/calibration/test within systems, splitting all repeats of a service × fault combination together. Make class-support feasibility explicit, and publish group assignments and counts. Target 60/15/15/10 or approximately 60/15/10/15 according to feasibility; fix one allocation in manifest before training. All preprocessing/tuning occurs train/validation only, terminal calibration on calibration only, sealed test once.

B. **Leave-one-system-out (LOSO):** 3 rotations, train/validate/calibrate on other systems, test complete held-out system. No service name, service ID, system identity embedding or held-out label use. Candidate universe and permitted topology are provided operational data. Report each fold; do not claim a coverage guarantee on shifted topology.

C. **Fault-type / modality shift:** hold out selected fault family or RE3 code-level cases, then evaluate missing signals, randomly masked windows, correlated channel outage, time delay and noisy features. For stress tests distinguish actual missing records from simulated masks. Train-only perturbations for robustness; fixed independent evaluation perturbation seeds. Never fine-tune on the external test.

For small calibration cohorts, report confidence intervals and attainable granularity; if split-conformal sample count cannot support chosen target, return broad/all-candidate set or clearly disable coverage claim. Preserve paired outputs for every case, including timeouts and failures. Hash split manifests, keep hidden labels separate and scan feature/provenance files for leakage.

## 5. ML engine — staged technical design

### 5.1 Baselines first

Reproduce subset of published baselines: BARO (statistical), CIRCA or RCD (dependency/causal-inspired), MicroRank/TraceRCA if input support and compatible implementation; use RCAEval's standard full-data protocol and a budget-masked protocol separately. Statistical score: robust pre/post anomaly magnitude + onset rank + graph proximity, with documented weights chosen on validation. Add logistic/XGBoost per-service scores using same canonical feature schema. Full-data baselines are references, not fair budget-constrained competitors. Compare each method only on modalities it supports; log unsupported cases and denominators.

### 5.2 Proposed ranker: Masked Temporal Graph Ranker (MTGR)

Let S be the eligible service nodes in one incident. For each service i, input x_i(t) has a fixed feature vocabulary shared across systems, observed mask m_i(t), time-since-last-measurement d_i(t); observed zeros remain distinct. Use a small GRU or temporal Conv1D (TCN) as competing temporal encoders. First candidate is GRU, 1 layer, hidden 64; fixed deterministic summaries pooled alongside it. Separate small modality encoders (metrics/logs/traces) with learned gating and modality availability.

Graph layer: two message-passing GraphSAGE-style layers, hidden 64, with separate caller and callee aggregators and observed edge attributes; residual/self connection, dropout tuned on validation. For cases without reliable topology, use a no-edge/shared-node encoder with optional invariant pooling, not fabricated edges. Do not train a huge model with only hundreds of cases. Compare simple independent-node ranker (same encoder), graph convolution and temporal graph ranker under matched inputs/capacity where feasible.

Service logits z_i are generated by a shared head; softmax across the variable service set: p(i | revealed state) = exp(z_i) / sum_j exp(z_j). Single-root incident label y uses incident-level cross entropy -log p(y). Masked evidence augmentation creates intermediate-state prefixes from training case episodes, but does not increase independent sample size. Per-case weighting prevents a long trajectory from dominating. Train with early stopping, l2 regularization and 3–5 fixed seeds. Validation selects architecture; if XGBoost/independent model beats graph, report honestly and keep best as champion.

Optional auxiliary tasks: predict next visible modality features or finite diagnostic outcomes for acquisition utility; source predictor may share encoder but loss weighted explicitly. No unvalidated claims of causal graph inference from attention weights.

## 6. Original ML contribution — cost-aware active acquisition

### 6.1 State and action space

Represent each incident as partial observation of a latent fault label. At step t, evidence E_t, mask M_t, graph G_t and remaining vector B_t form state s_t. Action a = (service/edge, modality, time-band, feature template, granularity). Allow a small discrete catalogue initially, e.g. per-service CPU/memory window, error template summary, sampled span statistics. Candidate generator includes all eligible actions (subject to masks/budget). LLM proposals may add priorities/features, but may not bypass eligibility or permanently prune all alternative services.

Hard budgets: fixed start evidence, total retrieval credits, query count, token ceiling and deadline. Costs are separately recorded: bytes accessed/returned, query compute/wall milliseconds, LLM input/output tokens and estimated provider currency (when applicable). Credit tariff defined **before** tests from training workload measurements; use one fixed tariff per protocol and report actual component costs. Do not compare arbitrary weighted credits as if pounds. Cache reuse does not expose unqueried evidence. Failed queries remain logged / charged according to measured cost. For equal-budget comparisons include start-cost, compute and LLM overhead, not just final queries; report telemetry-only and end-to-end cost separately.

### 6.2 Policy variants

P0 — fixed schedule: globally cheap metrics, then predefined topologically local traces/logs; deterministic ordering.
P1 — random admissible acquisition: fixed seeds, all same costs and initial evidence.
P2 — uncertainty/anomaly heuristic: score candidate using suspicious service score, entropy proxy and cost; no learned utility.
P3 — learned one-step lookahead (primary): generate partial states from train incident replays. For each feasible candidate use a frozen, cross-fitted ranker to evaluate the same state's probability before and after revealing a. Training target is reduction in true-label log loss:
     u(s,a) = [-log p_before(y)] - [-log p_after(y)]
Estimate expected utility conditional on actually visible state, action descriptors and graph context with shallow regressor/MLP. Use grouped out-of-fold predictions within training to avoid training-label memorisation; no raw unobserved value as inference feature. Regression/Huber loss, evaluate negative benefits rather than clipping them away. At inference choose feasible argmax of predicted u minus lambda * normalized cost (lambda tuned on validation). Alternative utility is expected entropy reduction estimated from a conditional observation model trained only on train data; avoid calling the primary label-dependent utility entropy. Use positive-utility stop threshold only if validated; if none profitable stop.
P4 — graph-conditioned LLM-guided policy: concatenate proposal flag/priority and evidence-backed hypothesis type to action features, keeping full candidate catalogue and hard constraints. Compare with same policy without proposals. Deterministic fallback if LLM unavailable, malformed or budget exhausted.
P5 — optional later: two-step model-based lookahead or contextual bandit with explicit simulator access and held-out evaluation. Offline RL is not a core requirement; one-step supervised utility is easier to validate with the dataset size.

An omniscient single-step oracle may select the best action using full hidden train/test label as an *upper-bound diagnostic reference* only; isolate scorer from real investigator and never compare as deployable policy. Greedy search may not learn a globally optimal plan; record this limitation.

### 6.3 Research hypothesis and experiment

For fixed retrieval budgets of e.g. 10%, 20%, 40%, 100% of same-case eligible evidence cost within fixed horizon, plot service accuracy and selective risk versus actual measured cost (use discrete credit values where partial percentages are not feasible). Fractions use offline reference total solely in evaluator or a predetermined allowed schedule, not via hidden exact per-case cost supplied to agent. The learned policy should outperform fixed and random schedules at equal credit/time budget; if it fails, analyze utility calibration, missing modality, degree and evidence redundancy. Time-to-correct diagnosis is evaluated only retrospectively by checking when correct predictions were made; elapsed wall-clock and simulation time are separate.

## 7. LLM agent — bounded investigator, not an LLM wrapper

One provider-neutral adapter, not multiple role-playing agents. Start with a scripted deterministic planner and mock LLM for tests. Add one accessible hosted or local model, model ID/prompt hash/temperature/token cap pinned wherever provider permits; add a second model only for independent replication. Never require paid cloud inference to reproduce non-LLM experiments.

Tool surface, fixed schema:
- list_services / get_graph_summary (allowed topology only)
- get_metric_summary and get_metric_window
- get_log_templates / get_log_excerpt (bounded/redacted)
- get_trace_summary / get_edge_trace
- propose_actions (structured suggestions)
- submit_hypotheses (structured candidates, claim/evidence IDs and rival hypotheses)

All analytical calculations run in deterministic Python/feature modules. Controller, not LLM, authorizes and executes typed actions. LLM sees only acquired evidence and graph summaries, not filenames or label manifest. It can critique and prioritize; cannot edit probabilities, cost accounting, logs, evidence or model versions.

Output constraints: structured JSON, action set, allowlisted service IDs, rationale as short text, exact evidence IDs, uncertainty and missing evidence. Validate with Pydantic, retry once within budget; otherwise fallback. Use deterministic comparable analytical tools for LLM-only and hybrid methods; make model knowledge of benchmark case labels impossible through filenames, and anonymize service names for contamination check, while preserving topology.

Evidence verifier:
1. Schema/referential integrity: existence, same case, service, provenance hash, time cutoff.
2. Quantitative claim checks: recompute stated delta/ratio, sign, units and bounds from acquired typed records. Never trust LLM arithmetic.
3. Graph/path checks: each stated hop must use supported edge with evidence; label direction as call-path relation rather than established causal influence.
4. Semantic claim audit: classify as directly observed, inference consistent with evidence, contradiction, unsupported, unavailable. Human rubric sample for nuance; an optional second LLM judge is not ground truth.
5. Reject malformed, invented or contradicted claims; render templated verified summary if agent output fails. Valid evidence IDs alone do not prove a natural-language assertion, and absence of contradictory evidence is not proof.

Evaluate endpoint correctness AND trajectories. Mechanisms include evidence/reference precision, numeric claim exactness, unsupported-claim rate, path edge precision/recall only when independently annotated, redundant queries and time spent. Count a correct service guess with no support as correct localization but failed evidence criterion, not autonomous success.

LLMOps: log prompt/config hashes, tool history, model response, validation/retry/fallback rates, token/cost, durations and trace IDs; redact secrets and apply retention policy. Store prompt fixtures and golden scripted responses for CI; hosted models can change behavior despite pinned model names, so record date/provider metadata. Evaluate natural-language robustness through benign and hostile strings in simulated logs; data is untrusted and cannot modify tools, authority or budget [14]. Disable arbitrary shell, file I/O, write actions, unrestricted URLs and external egress for tools. Use least-privilege read-only credentials. No key in repository or telemetry.

## 8. Uncertainty, decision-making and causal testing

### 8.1 Terminal uncertainty

Raw softmax is a ranking score; it is not a reliable probability merely because it sums to one. Temperature scaling (fit validation or dedicated probability-calibration partition) and report multiclass NLL, Brier score and reliability plots. On frozen policy and frozen stopping procedure, use separate held-out incidents to fit split-conformal score q at chosen alpha. Simple service-label nonconformity: 1 - p(y | terminal state). For n calibration incidents, q is the ceil((n+1)(1-alpha))-th smallest score (use +infinity if rank > n); return C(x) = {i: 1 - p(i|x) <= q}. Choose alpha, budget and terminal policy on validation, not test or conformal calibration. Repeat calibration for separately fixed budgets or policy bundles with sufficient cases; no per-step adaptive coverage guarantee. Do not repeatedly query conformal set and stop based on it unless calibrating that exact stopping procedure on new independent trajectories. Use separate validation stop threshold or fixed budgets in v1.

Interpretation: under exchangeable calibration/test incidents, prediction set has marginal inclusion coverage [9], not a confidence guarantee for individual diagnosis, not guaranteed on LOSO or under fault drift. Measure empirical coverage, average set size and worst reported groups; report sample size and confidence intervals. Calibrate the entire trajectory-generating procedure, including LLM variability under the fixed invocation protocol; if exchangeability is doubtful, report empirical results only.

Decision: verified diagnosis only if singleton set, enough independent required evidence, no contradictions, supported modality, and policy gates passed; otherwise candidate_set/abstain. No invented system "unknown" ground truth in single-root closed-set benchmark; unknown fault cases and unsupported labels tested separately. Coverage = fraction diagnosed, selective risk = fraction incorrect among diagnosed; report both as well as overall top-k accuracy (abstention separately and counted as unsuccessful in end-to-end strict accuracy). Set coverage differs from decision coverage.

### 8.2 Controlled causal validation (live sandbox, optional after core passes)

Offline call graph and temporal precedence provide hypotheses, not proof. In own isolated local services with synthetic traffic and predefined bounded scenarios, choose matched seeded runs, inject a known service impairment with transparent labels separated from agent, then revert the controlled condition and observe downstream latency/error recovery; use equal traffic seeds, randomized run order, warmup, washout and full baseline/control runs. Compare difference-in-differences or paired change with confidence intervals; monitor competing bottlenecks, load/caching/state changes. Repeat negative-control and no-fault scenarios; don't assert broad causal discovery from one intervention. No LLM write access; a separate experiment harness (human initiated) owns interventions and restores state. Failure of recovery is a reported counterexample. Do not run against external systems.

## 9. Live infrastructure, workbench and performance

Stage 1: lightweight local Docker Compose testbed, 4–6 distinct Go/Python services (gateway, orders, inventory, DB/cache, optional worker), synthetic workload; OpenTelemetry SDK/Collector and service identity semantics [11]. Start with documented OpenTelemetry demo minimal deployment if hardware permits [12], or own smaller lab if not. Use existing demo legitimately and credit its source; do not present it as original code. Use Docker networks, no public ports except local workbench, resource limits, reproducible seeded load and health checks. Telemetry: Prometheus metrics, Jaeger traces, bounded JSONL or OpenSearch logs (as needed); use Parquet + DuckDB for offline scans. PostgreSQL for metadata/evidence ledger via API; no additional streaming infrastructure without measured need.

Stage 2: integrate AIOpsLab read-only adapter for a small external test if compute/time available [3]. Optional future k3d/kind Kubernetes and Helm deployment; no requirement for cloud spend. Live traffic trials compare same load and triggered fault under methods; distinguish retrieval bytes, store query time, exported telemetry bytes and service overhead. Baseline instrumented vs uninstrumented overhead if claiming collection effects. Never claim 80% storage savings from only 20% of retrieved data.

Workbench: one incident view, topology with observed edges and suspicious service rank, telemetry budget consumed, evidence timeline, confidence set/status, primary and competing hypotheses, validated observations, tool costs, replay. Second view benchmarks: cost-accuracy frontier, risk-coverage, per-system/per-fault results, failed experiments. UI must label illustrative data and real logged results separately. FastAPI plus lightweight Streamlit for v1; frontier visualisation from CSV/Parquet produced by evaluator, not hand-entered numbers. Optional React only if core complete.

## 10. MLOps — release an actual reproducible ML system

Primary stack:
- Python (choose one tested version via locked dependency file) + PyTorch, PyTorch Geometric, scikit-learn/XGBoost; Go where building instrumented services gives meaningful systems evidence. No C++ component unless profiling shows meaningful need.
- Parquet/Polars or pandas + DuckDB; Pydantic typed contracts; pytest; Ruff; type checks.
- Git + DVC data/pipeline hashes [13]; immutable experiment config, lockfile, seeds, source revisions, environment metadata. DVC pipeline stages: fetch → audit → split → transform → train → calibrate → evaluate → package. Keep protected test separate/release-only evaluation. Separate cold data and derived features with manifests.
- MLflow experiments / model registry [16]: log model, policy, calibration bundle and feature schema/version together; aliases champion/challenger, promotion only after gates; database-backed metadata store, local artifact store or object storage if available. Never deploy independent incompatible ranker/policy versions. Pin resolved immutable bundle version at incident start.
- GitHub Actions: per-PR lint/type/unit/property tests, tiny deterministic fixture pipeline, mocked model/tool/LLM tests, build images, security/dependency checks; scheduled replay regression with public pinned artifacts when available; expensive LLM tests opt-in with spending cap and no secrets in PR from forks. Protocol test lock gates and model release records.
- Deployment: Docker Compose profiles offline/api/live/mlflow; smoke test that model bundle and schema match; optional ONNX export only if equivalence verified, otherwise use PyTorch.
- Monitoring: Prometheus/Grafana on inference p50/p95/p99 and throughput, query cost, missingness, graph support, abstention, OOD feature drift, LLM error and unsupported claims. Delayed ground-truth: track realized accuracy and calibration by confirmed labels, not predicted labels. Trigger review/retraining candidate when drift persists; no automatic promotion, compare shadow predictions, human-approved alias switch and tested rollback. Drift is a signal, not proof model accuracy dropped.
- LLM trace capture uses structured ledger first; optional Langfuse or MLflow tracing if useful; no dual tool redundancy. Secret storage and log redaction. Pin data/prompt/model hashes for exact replay of stored outputs (fresh hosted calls may not be reproducible). Real cost accounting and model/data cards.

Security/reliability gates: scope isolated sandbox; bounded tool args/time/token/bytes, no privileged containers, no external side effects, malformed responses and injection strings cannot alter permissions, no observed unacquired data, no cross-case evidence, no future timestamp access. Property-based tests over query masks/budget invariants; idempotency and interruption/resume; race tests and TOCTOU budget checks in worker. Fail closed if no model or no usable evidence; fallback statistical ranker or abstain.

## 11. Evaluation plan — locked before final test

### 11.1 Comparison matrix

| ID | Method / data | Why |
| --- | --- | --- |
| B0 | Statistical ranker, fixed budget | Minimum credible baseline |
| B1 | RCAEval BARO + CIRCA/RCD, full-data and masked variants as applicable | Published baseline comparability |
| B2 | Per-node logistic/XGBoost, matched evidence | Traditional ML |
| B3 | Masked temporal ranker, no graph | Temporal encoder contribution |
| B4 | Temporal GraphSAGE, full and fixed acquisition | Graph contribution |
| B5 | Graph + random acquisition | Budget-controlled null policy |
| B6 | Graph + heuristic acquisition | Cheap nonlearned policy |
| M1 | Graph + learned action selection | Core research contribution |
| B7 | LLM-only via identical bounded tools | Test agent alone; no raw file privileges |
| M2 | Graph + learned selection + constrained LLM | Incremental LLM value |
| M3 | M2 + verifier + terminal uncertainty | Full system; compare effect on decision coverage/risk/evidence quality |

Isolate verifier and calibration ablations separately. Comparative pipelines use the same clocks, case inventory, telemetry eligibility, cost schedule and labels; LLM-only may rank from tools without model probabilities. If baseline cannot support a modality, report supported common subset and total denominators. No silently dropped errors.

### 11.2 Metrics and statistics

Primary endpoints predeclare: top-1 service localization at 20% retrieval budget and accuracy-vs-cost area over common discrete budgets, compared to the strongest validation-selected fixed/heuristic baseline. Secondary: top-3, MRR, macro per-system/per-fault accuracy, time-to-localization, byte/credit/token/currency/latency, set coverage and set size, decision coverage vs selective risk, Brier/NLL, numeric evidence accuracy, unsupported assertions, invalid actions, fallback rate, missed/false alerts, run success. Multiple budget increments and model variants are exploratory unless predefined; avoid selecting a lucky slice.

Compute paired case-level differences; use case/group-level bootstrap 95% intervals (group repeats by injection configuration), descriptive McNemar or appropriate grouped analysis for paired top-1 as assumptions allow; 3–5 seeds and/or repeated LLM calls with fixed budget, report per-case variance and aggregate by case, not treating repeats as independent. Stratify by system/fault and topology availability; LOSO results reported per fold. Publish full result tables and negative results. Do not say SOTA unless same task, split, resources, eligible cases and matched protocol with literature.

### 11.3 Acceptance criteria (proposed, not achieved)

**Release correctness (mandatory):** zero tested budget violations, hidden-file access, cross-case/temporal leaks and unlabeled unsupported factual claims in verified templated output; every diagnosis references provenance; exact deterministic replay for stored non-LLM decisions within numerical tolerance; clean test pass and reproducible small run. Verify manually sampled evidence claims and document residual unsupported semantic inferences. Models cannot guarantee zero real-world errors.

**Research stretch target:** at 20% nominal retrieval budget, M1 improves matched heuristic top-1 or matches best full-data reference within 5 percentage points while reducing actual diagnostic retrieval volume; show paired intervals and per-system results. An alternative important finding is a quantified accuracy/cost trade-off or reliable abstention improvement without better top-1. For same-budget LLM plus policy, require a measurable incremental benefit in accuracy or evidence fidelity relative to additional token/latency cost. Do not force a positive finding.
**Reliability target:** e.g. 90% nominal terminal set inclusion on exchangeable held-out cases, report actual estimate and CI; rate on LOSO explicitly empirical. Decision-selective error/coverage curve; no singleton guarantee. Desired actual type-I/II thresholds must be frozen using validation and sufficient sample sizes, not moved in response to test results.
**Performance target:** for cached small replay, measure under documented hardware and step budget; separate model inference from data query and LLM network. Establish SLO from initial benchmark before final performance gates, not an invented millisecond result.

## 12. Repository layout and build contract

```text
faultlens/
  README.md                       # disclosure, zero-to-demo, actual results
  pyproject.toml / dependency lock
  configs/{data,model,policy,eval,live}/
  src/faultlens/
    contracts/                     # Pydantic entities + schemas
    data/{adapters,splits,features}/
    telemetry/{protocol,replay,live,broker}/
    topology/
    models/{statistical,tabular,temporal,graph,calibration}/
    policy/{catalogue,baselines,utility,controller}/
    agent/{provider,schemas,prompts,verifier}/
    evaluation/{metrics,runner,report}/
    api/
  lab/{compose,services,workload,experiments}/
  ui/
  tests/{unit,property,integration,replay,security,regression}/
  fixtures/                        # tiny synthetic public cases; no secrets
  scripts/{fetch,audit,split,train,calibrate,eval,package}/
  artifacts/                       # ignored large files; manifest refs
  dvc.yaml / dvc.lock
  infra/{compose,monitoring,optional_k8s}/
  docs/{architecture,adr,data-card,model-card,protocol,limitations}/
  paper/                           # methods, references, source for figures
  .github/workflows/
```

Proposed developer commands (implement, then document): make setup; make test; make demo (synthetic fixture, CPU, no key/network); make fetch DATASET=re1ob; make audit; make split; make train; make calibrate; make evaluate BUDGET=0.2; make report; make lab; make replay INCIDENT=opaque_id. Don't claim these already exist. Pin all input/output versions, produce machine-readable eval.json + metrics.parquet + per_case.parquet + plots, and a provenance manifest, each with checksum.

## 13. Stage gates and realistic build plan

Estimate: 12–14 weeks at roughly 8–12 focused hours/week (96–168 hours), after balancing dissertation/exams; time may grow due to dataset/agent infrastructure issues. No requirement for GPU or external paid API in Phase 1, and avoid full raw downloads until audit. Standard CPU baseline + small neural model first. RCAEval documentation recommends substantial disk/RAM for full suite; OTel minimal demo can demand additional RAM/disk [12,17]. Measure actual hardware and set explicit trial cap before API/cloud use. Aim for a functioning portfolio release at stage 3 even if the later paper experiments take longer.

| Weeks | Stage and output | Exit gate |
| --- | --- | --- |
| 1 | Research register, ADRs, env and tiny synthetic fixtures; pin data source; 10–20 real-case parser pilot; baseline protocol | Schema, split and provenance tests; measured dataset inventory |
| 2 | Replay provider and cost ledger, static/random policies, OTel-style feature data; leakage checks | Hidden evidence inaccessible, deterministic replay, budgets obeyed |
| 3 | Statistical, tabular and one published RCA baseline; locked splits, evaluation runner | One end-to-end run and case-level metric/cost exports; honest denominators |
| 4–5 | Masked temporal shared-node model then graph ranker; training-only masks; seeds | Compare graph vs no graph; selected validation champion |
| 6–7 | Cross-fitted action utility targets, scoring policy and budget sweeps | Compare at matched budgets vs fixed/random/heuristic; publish tradeoffs |
| 8 | LLM-only baseline, bounded hybrid tool adapter, fallback and evidence verifier | Structured traces, correct budgets, verifier tests, model outage safety |
| 9 | Frozen stopping/calibration, robust/shift tests, terminal uncertainty and evidence rubric | Held-out calibration + empirical coverage, abstention and failure table |
| 10 | Isolated live testbed, replay/live adapter parity, runbook and bounded interventions | End-to-end local incident demo, repeated controlled runs, cost and overhead measurements |
| 11–12 | DVC/MLflow bundle, CI, monitoring, deployment and workbench; shadow and rollback | Clean install and reproducibility path; no-key demo; metrics and rollback |
| 13–14 | Locked test release, ablations/statistical analysis, report and documentation | Reproducibility manifest, limitations and publishable code/data cards; paper draft |

Strict prioritization: 1) masked replay + credible baselines, 2) original acquisition algorithm, 3) graph modeling and budget frontier, 4) LLM contribution demonstrated by ablation, 5) calibration/verification, 6) live/MLOps. Add Kubernetes, bandits, conditional generative model, multi-agent planner, LoRA, ONNX, second benchmark only if time and evidence justify them. Do not pretend the project is less impressive if simpler methods win. A high-quality negative result and mechanistic analysis are stronger than fabricated improvements.

## 14. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Repeated configurations leak across splits | Group cases, freeze split before tuning, audit filenames and labels; no window-level splitting |
| Only hundreds of independent incidents | Small shared-node models, regularization, training-only masks, seeds and paired intervals; abstain when evidence limited |
| Few trace/log modalities in some systems | Preserve availability, topology fallback, common-subset and all-eligible metrics |
| Unknown service topology | Use allowed inventory + observed edges only; graph/no-graph ablation, no hallucinated edges |
| Optimism from full retrospective data | Reveal limited observations through broker; audit accesses; data-horizon cap; separate oracle-onset from realistic detection |
| LLM errors, cost, prompt injection or benchmark memorisation | Typed read-only tools, anonymized labels/entities sensitivity, explicit budget, verifier, no-key fallback, structured state trace |
| Calibration fails under distribution shift | Frozen terminal policy, separate calibration, empirical OOD reporting, reject/abstain |
| False causality claims | Label call edges, controlled replicated interventions and no general proof from associations |
| Tool framework complexity / laptop limits | Minimal CPU replay, compact case samples and Compose profiles; external benchmark optional |
| Existing work matches hypothesis | Literature matrix and honest ablations/contribution reframing; name collision review |
| Overoptimizing portfolio metrics | Frozen release gates, publish negative results, distinguish targets from achieved results |

## 15. First sprint checklist — exact sequence

- [ ] Create repository, license choice (own code only, external licenses separate), Python dependency lock, ADR-001 scope and dataset license/revision log.
- [ ] Define Pydantic schemas, opaque IDs, timestamp and unit validation, candidate inventory and sealed labels.
- [ ] Build tiny synthetic incident with 3–5 services, one root label, observed propagation, normal/fault windows and missing channel.
- [ ] Implement replay provider, visibility assertions, fixed initial features and ledger; verify action limits plus denied/future/invalid/cross-case queries.
- [ ] Fetch a small RE1 sample from verified primary dataset, create data card counts, explicit path-to-ID sanitizer, check time units and all candidate coverage.
- [ ] Produce static/random/statistical rankers and one case-level scoring script; run end-to-end with output artifacts and recorded costs.
- [ ] Freeze experimental split manifests and protocol before model tuning.
- [ ] Only then extend neural model and policy. Avoid starting with LLM, front-end, Kubernetes or full-scale training.

## 16. Primary sources and implementation references

[1] Pham et al., RCAEval: A Benchmark for Root Cause Analysis of Microservice Systems with Telemetry Data. https://arxiv.org/abs/2412.17015 ; code: https://github.com/phamquiluan/RCAEval

[2] RCAEval dataset (Zenodo), controlled cases and modality inventory: https://zenodo.org/records/14590730 ; benchmark release: https://zenodo.org/records/15117188

[3] Chen et al., AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds (2025). https://arxiv.org/abs/2501.06706 ; repository: https://github.com/microsoft/AIOpsLab/

[4] Jha et al., ITBench: Evaluating AI Agents across Diverse Real-World IT Automation Tasks (ICML 2025). https://proceedings.mlr.press/v267/jha25a.html

[5] Zhu et al., UniSage: A Unified and Post-Analysis-Aware Sampling for Microservices. https://arxiv.org/abs/2509.26336 (consult version when comparing claims)

[6] Ma et al., EDDI: Efficient Dynamic Discovery of High-Value Information with Partial VAE (ICML 2019). https://proceedings.mlr.press/v97/ma19c.html

[7] Lu et al., Beyond Fault Localization: A Trajectory-Level Study of LLM Agents for Microservice Root Cause Analysis (2026 preprint). https://arxiv.org/abs/2608.21310

[8] Husom et al., Harness Matters: Code Execution versus Analytical Tools for Agentic Root Cause Analysis (2026 preprint). https://arxiv.org/abs/2612.24182

[9] Romano, Sesia & Candès, Classification with Valid and Adaptive Coverage (NeurIPS 2020). https://proceedings.neurips.cc/paper_files/paper/2020/file/244edd7e85dc81602b7615cd705545f5-Paper.pdf ; Angelopoulos & Bates tutorial: https://arxiv.org/abs/2107.07511

[10] Geifman & El-Yaniv, Selective Classification for Deep Neural Networks (NeurIPS 2017). https://arxiv.org/abs/1705.08500

[11] OpenTelemetry semantic conventions: https://opentelemetry.io/docs/specs/semconv/resource/service/

[12] OpenTelemetry demo Docker deployment and requirements: https://opentelemetry.io/docs/demo/docker-deployment/ ; feature flags: https://opentelemetry.io/docs/demo/feature-flags/

[13] DVC documentation: https://doc.dvc.org/user-guide

[14] OWASP LLM Prompt Injection Prevention Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html

[15] Example of prior unrelated FaultLens naming: https://pkg.go.dev/github.com/MangoGreenTeaz/FaultLens@v0.2.1/internal/diagnosis/rules

[16] MLflow Model Registry and alias workflow: https://mlflow.org/docs/latest/ml/model-registry/workflow

[17] RCAEval package prerequisites and version-specific setup: https://pypi.org/project/RCAEval/1.5.0/

---

**Decision:** Build replay and measurement infrastructure first; deliver an honest, reproducible research result before scaling the LLM/MLOps ecosystem. This document defines the initial scope and design; implementation may justify documented ADR changes.
