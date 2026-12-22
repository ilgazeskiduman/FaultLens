# Sprint 10 · Graph-guided Train Ticket queries

Compare degree centrality and anomaly-guided neighborhood expansion against the [Sprint 09 random orders](SPRINT_09.md) at 5, 10, 20, 30 and 41 CPU queries. Hold all five rankers fixed within each budget, seed and fold. Report both root query coverage and ranking accuracy, including paired differences and area under the accuracy–cost curves. Verify the random replay, shared endpoint, label isolation and measured cost. Keep validation, calibration and test telemetry sealed.

[Protocol](docs/adr/0011-tt-policies.md) · [Settings](configs/tt-policies.json)
