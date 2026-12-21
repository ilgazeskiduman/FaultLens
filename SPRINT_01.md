# Sprint 01 — Reproducible data and evidence replay foundation

**Goal:** A working CPU-only end-to-end synthetic incident replay with a statistically honest minimal baseline, plus a verified small public-data ingestion pilot if network/licensing allow. No LLM need, GPU or paid API.

## Ordered tasks

1. Inspect current folder and environment. Initialize appropriate Python packaging and lock dependencies with a lightweight configuration; include Windows/PowerShell and Linux commands. Establish .gitignore, sensible config, docs/STATUS.md, docs/adr/0001-scope.md and test layout. If Git is unavailable, note that rather than block.
2. Build Pydantic/data typed contracts precisely from the blueprint, with explicit timestamps, unit and scope validation, observed/unknown state, opaque incident IDs, and isolated evaluator ground truth.
3. Design deterministic synthetic fixture with 3–5 services, normal/fault observations, known root cause, dependency relation and missing modality/channel. Clearly label data synthetic. Separate evaluator-only truth from query surface.
4. Implement canonical TelemetryProvider, replay clock and EvidenceBroker. Query action templates only, allowed service/time range/availability, cost and hard budget, evidence ID/hash, cache semantics, rejected calls, idempotency. Never expose raw labels/path or unacquired data to ranker. Add property-style tests.
5. Implement cheap static metrics summaries, deterministic robust statistical ranker plus fixed and seeded-random acquisition policies. Build CLI that can replay one incident, output a diagnosis and record query cost. Keep the cloud-independent path working.
6. Implement evaluation with per-case top-1/top-k, trace/cost and machine-readable artifacts. Use only protected labels in evaluator, not the agent. Add no-data/abstain behavior and unit/integration tests; avoid reporting synthetic results as real benchmarks.
7. Verify RCAEval primary source, current license, release identifier, manifest/actual available modalities, raw formats and timestamp units. Fetch a small sample only if technically permitted; use documented pinned revision/checksums. Sanitize label-encoded directory names to opaque IDs, keep labels in separate sealed manifest. If fetch unavailable, implement explicit adapter fixture and report blocked real-data test rather than invent results.
8. Create initial group split proposal and freeze metadata where feasible. Record known missingness and dataset limitations. No model tuning on test.
9. Run lint/type checks as configured, test suite and one end-to-end demo. Generate reproducibility note and status with exact commands, version, fixture vs real data, result artifacts and open blockers. Explain what the next phase should do.

## Mandatory acceptance gates
- Fresh installation and runnable synthetic demo on CPU, no API key and no internet after installation.
- Query eligibility verified for invalid service, invalid/future time, absent modality, incorrect incident, duplicate and over-budget requests.
- Every accepted observation has unique provenance and time/availability metadata; replay results repeat deterministically for a fixed seed.
- Model cannot infer root label from filenames or access evaluator truth/unqueried observations.
- Every cost ledger update is accounted for; failed/cache behavior explicit and tests exercise it; no budget overshoot.
- Distinguish unavailable data from observed zero.
- Produce actual test output and machine-readable results. Report blockers and unrun tests honestly.
- Real-data pilot, if possible, shows schema and count audit, not an unsupported accuracy claim. Do not weaken gates or jump into GNN/LLM until reproducible foundation exists.

## Deliverable handoff
Return a concise status: changes; tests with exact count/failures; commands for reproduction; generated result paths; risks; recommended Sprint 02 goal. Maintain docs/STATUS.md as source of truth.
