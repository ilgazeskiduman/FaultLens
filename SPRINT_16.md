# Sprint 16 · Diagnose isolated services

Keep every Sparse purchase and the 41-query endpoint from Sprint 15.
Compare the previous GraphSAGE and BARO score with richer GraphSAGE node
features, a local anomaly residual and a GraphSAGE/BARO blend. Use only
paid CPU observations and pre-alert graphs. No service-specific rules.

Lock [ADR 0017](docs/adr/0017-tt-fusion.md) and the [configuration](configs/tt-fusion.json)
before fitting. Measure the change in isolated-root top-1 at eight queries
against GraphSAGE. Compare against BARO separately. Report Auth, connected
roots, all six budgets, paired gains and losses, costs and uncertainty.
Verify the two controls exactly. Keep validation, calibration and test sealed.
