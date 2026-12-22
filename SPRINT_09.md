# Sprint 09 · Train Ticket accuracy versus query cost

Compare the five [Sprint 08 rankers](SPRINT_08.md) at 5, 10, 20, 30 and 41 CPU queries. Keep the 41-service candidate list and the 45 training incidents fixed.

- Give every ranker the same broker responses at each budget. Refit on matched training budgets. Preserve the grouped folds and full-budget reference.
- Publish a reproducible accuracy–cost curve, paired differences from 41, query and byte totals, root query coverage and tie sensitivity.
- Verify acquisition isolation and reproduce all full-budget scores. Keep models, traces and predictions local. Keep validation, calibration and test telemetry sealed.

[Settings](configs/tt-budgets.json) · [Protocol](docs/adr/0010-tt-budgets.md)
