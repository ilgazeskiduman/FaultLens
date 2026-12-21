# FaultLens — instructions for Codex

## Mission and owner
Build the portfolio-grade, research-oriented distributed-system root-cause analysis platform planned with Ilgaz Eskiduman. The full authoritative design is in `docs/RESEARCH_BLUEPRINT.md`; read it before making architectural changes. `docs/PROJECT_CONTEXT.md` records the preceding design discussion, decisions and rationale; `SPRINT_01.md` specifies the first implementation milestone. FaultLens is a working name, not cleared for public branding.

The owner requests **Astra 6.3, High reasoning effort** (the exact model label may vary by client). The user must select the actual model/effort in Codex settings or the model selector; a prompt cannot change the running model. Do not pretend to have selected it, silently substitute another, or invent a model ID. Report if it is unavailable. This request is the preferred *coding agent*, not an LLM dependency to bake into the project.

## Working method
- Check the actual repository and environment first. Use an isolated virtual environment, locked dependencies and a reproducible CPU-only path. Windows-friendly instructions plus Linux/WSL if necessary.
- Start with Sprint 01. Build the reproducible evidence-replay, contracts, baseline and evaluation pipeline before neural training, LLM or deployment. Implement incrementally, run tests and inspect outputs rather than merely generating a plan.
- Maintain `docs/STATUS.md` (actual files, completed checks, results, limitations, subsequent tasks). Log architecture changes in ADRs. Show exact commands and test counts. Mark untested or proposed features truthfully.
- Do not treat assumed performance targets as results. No fake metrics, charts, papers, benchmark completion, SOTA, production readiness or publication claims. Do not move gates because results disappoint.
- Use only synthetic fixtures and verified public benchmark data, pinned checksums, documented licensing. Never ingest or expose private data/credentials. No paid API/cloud provision, public deployment, external system action, privileged container, or purchase without explicit approval.
- Keep model/policy/LLM away from hidden label metadata and raw unacquired telemetry. Separate evaluation labels. Enforce time/order, scope, missingness, costs and query budget in executable broker code. Costs of cached/failed queries must be defined and recorded.
- All learned transformations/calibration use independent documented grouped splits. Do not split windows from one incident across train and test. Reveal only evidence already acquired; no future backfill. Frozen test remains sealed until protocol is locked.
- Graph edges represent observable calls, not established causality. Controlled interventions only in our own isolated local sandbox, with ground truth independent of the agent and reproducible controls.
- LLM is a bounded read-only proposer using typed tools, not arbitrary shell/code, not an authority over budgets or probabilities. Verify every factual claim against evidence; fail closed or abstain. No real-world remediation.
- Write unit, property-style and integration tests as part of each change. Prefer simple working implementation, no unnecessary architecture or dependencies. Commit logically only if repo has Git and user has authorized commits; never push without approval.
- For requested repository updates, use a dedicated branch and open a pull request targeting main. Share the PR URL with the owner as soon as it opens. The owner reviews and merges on GitHub. Never push directly to main or merge on the owner's behalf.
- Work continuously until Sprint 01 exit gates pass or a genuine blocker requires owner input. Do not jump to Phase 2 unless the owner requests it or approves the milestone. At completion give a concise reproducibility report, exact results and next task.
