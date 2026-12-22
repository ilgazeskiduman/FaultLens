# ADR 0010 · Nested Train Ticket query budgets

## Decision

Use the [locked Sprint 08 setup](0009-tt-baselines.md) and [five budgets](../../configs/tt-budgets.json). Before scoring, fix three independent pseudorandom streams (7, 17, 27). In the existing case order, draw one uniform permutation of all 41 CPU actions per stream and incident without replacement. Use prefixes of lengths 5, 10, 20 and 30. Each prefix gets a fresh broker with that exact query and credit limit. At 41 use the original inventory order once and require the Sprint 08 trace digest. All shorter acquisitions are subsets of this reference. The schedule uses only the catalogue size and random stream. It cannot see service identities, labels, graph or measurements.

Keep all 41 candidates at every budget. Unqueried rows have empty masks. Learned methods may rank these services using missingness and, for GraphSAGE, observed pre-alert calls. The statistical rules place unsupported services last. Count exact first-place ties, retain inventory order and report fractional top-1 for uniform tie breaking. Only the evaluator checks whether the root was queried. The graph remains an up-front input with its bytes reported separately. The byte ledger measures logical retrieval, independent of local file loading and compute.

Refit GraphSAGE, logistic regression and XGBoost separately for each budget and acquisition seed. Use the same held configurations, graph seeds and early stopping as Sprint 08. Share the acquired episode across all five methods. Average outcomes across acquisition seeds within incident before averaging across the 45 incidents. Compare each point with its own full-budget reference using 2,000 paired resamples of 15 service and fault groups, conditional on the fitted predictions. Report top-1, top-3, mean reciprocal rank and actual costs. The primary curve uses top-1 against paid queries. Intervals are descriptive and unadjusted.

This training-only comparison measures uniform acquisition with budget-specific training at known onset. The 41-query endpoint was already known. No adaptive acquisition, stopping rule, calibration or test-set selection is involved.
