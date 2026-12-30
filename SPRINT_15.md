# Sprint 15 · Explore isolated and low-degree services

Compare Sparse against Sprint 14 Hybrid on the same Train Ticket training
incidents, held-service folds, 41 candidates, five frozen rankers, three
orders and six budgets. Use a matched Lottery arm to isolate the effect
of using historical load. Freeze the rules in [ADR 0016](docs/adr/0016-tt-sparse.md)
and [configuration](configs/tt-sparse.json) before scoring.

The primary outcome is the change in Auth coverage at eight queries.
Report top-1 diagnosis separately for each ranker, plus the other services,
matched gains and losses, area across budgets and any lost Travel coverage.
Verify train-only profiles, label-blind decisions, exact baseline replay
and unchanged charges. Keep validation, calibration and test sealed.
