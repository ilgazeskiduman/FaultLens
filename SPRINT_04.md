# Sprint 04 · Masked temporal service ranking

Measure the incremental value of within-window dynamics on RE1-OB train. Use ten CPU queries as primary and twenty CPU plus memory queries as exploratory. Reuse the frozen five grouped folds. Keep validation, calibration and test closed.

- Extend the broker with an opt-in series response, account for its bytes, and keep summary replay stable.
- Compare a shared incident-level summary head with and without a masked causal Conv1D branch. Train on CPU with three fixed seeds. Refit Sprint 03 references on the same acquired summaries.
- Publish paired top-1 intervals, top-3, MRR, costs and limitations. Save trace, model, fold and prediction artifacts locally.
- Verify acquisition boundaries, gradients, ordering, missingness, disjoint groups and replay parity. Run offline CI and pinned archive checks.

The [protocol](docs/adr/0005-temporal.md) applies only to known-onset training replay. Topology is unknown. Leave the graph ablation and external evaluation pending an audit of observed calls and configuration coverage.
