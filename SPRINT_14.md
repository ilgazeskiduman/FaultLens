# Sprint 14 · Controlled exploration on unseen root services

Lock the rule before scoring. Retain Sprint 13's five held roots, 45 training
incidents, 41 candidates, known onset, ranking models and retrieval limits.
Compare greedy Utility with two deterministic exploration schedules driven
by the same three order seeds. At every fourth purchase, Explore uses a
separate random order. Hybrid alternates degree and random exploration,
starting with degree. Neither receives extra credits.

Primary comparison is Explore minus Utility for GraphSAGE top-1 at eight
queries. Report paired changes in coverage, ranker top-1, normalized area
and per-service outcomes. Hybrid is exploratory. Reproduce the original
greedy control from frozen weights. Preserve the shared 41-query endpoint.
Do not tune on the outcomes or open validation, calibration or test.

See [ADR 0015](docs/adr/0015-tt-explore.md) and the
[settings](configs/tt-explore.json).
