# ADR 0011 · Graph-guided acquisition with fixed Train Ticket rankers

## Decision

Use the [Sprint 09 design](0010-tt-budgets.md) and [pinned policy settings](../../configs/tt-policies.json). Keep all 41 services, including isolates. All three policies have access to the same supplied pre-alert call snapshot. Only completed calls count. An edge records an observed call and carries no causal interpretation.

- Random takes the Sprint 09 uniform order without replacement.
- Centrality takes the remaining service with most distinct incoming or outgoing neighbors. Reciprocal calls count once. Dividing degree by 40 would give the same order.
- Neighborhood starts with centrality. After each paid response, find the queried service with largest positive Median-MAD CPU shift magnitude that still has an unqueried neighbor. Break anchor ties by acquisition order. Query its highest-degree remaining neighbor. Fall back to centrality if no eligible anchor exists. Missing readings never act as anchors.

Break equal degrees with the same incident-specific random permutation as the reference. Empty graphs therefore reproduce random selection. Each cap has its own broker, clock and ledger. Each longer order extends the shorter order for that seed. All decisions use a fixed horizon at 32 seconds after known onset. At 41 every order gives the same complete evidence set, so reuse the inventory-order endpoint once. The rankers use service-indexed inputs. The policies cannot access labels or unrequested samples.

Fit each learned ranker on the random acquisitions only, using the original grouped folds, acquisition seeds and graph seeds. Apply the same fitted weights to the three held-out acquisitions. This isolates changing the query policy for existing models. The shifted input distribution can penalize graph-guided acquisition. Retraining for each policy is a separate question. Statistical scores need no training.

Compare policies within ranker. The main summary integrates top-1 over 5–41 queries with trapezoids and divides by 36. Interpolation is a summary of this grid only. Also report top-1, top-3, MRR, ties, retrieval bytes, query cost and root query coverage. Average acquisition seeds per incident. Compute paired differences against random and 95% percentile intervals from 2,000 resamples of 15 service and fault groups, holding fits fixed. All comparisons are exploratory and unadjusted. Random results were known. Keep validation, calibration and test partitions sealed.
