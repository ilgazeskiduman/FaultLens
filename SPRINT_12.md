# Sprint 12 · Train Ticket learned acquisition

Lock the training-only P3 pilot before scoring. Use the Sprint 10 protocol and
add 8 queries (19.51% of 41) to 5, 10, 20, 30 and the shared full reference.
Compare Utility with Random, Centrality and Neighborhood on identical
random-mask-trained rankers. Keep Sprint 11 policy-specific refits separate.

Primary contrast is paired GraphSAGE top-1 at 8 for Utility minus Random.
Report all three controls, normalized trapezoidal top-1 areas on the new
grid, root coverage, tie diagnostics and the four other rankers. Resample
15 groups with replacement 2,000 times after averaging seeds and replicates.
Intervals are descriptive. No model selection, early stopping of acquisition,
or changes to splits based on these results.

Require nested teacher splits, signed targets, prefix equivalence, exact
broker charges, historical trace checks, reproducible outputs and a manual
CI data check. See [ADR 0013](docs/adr/0013-tt-utility.md).
