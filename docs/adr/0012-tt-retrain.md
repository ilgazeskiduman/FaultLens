# ADR 0012 · Change training acquisitions while keeping evaluation fixed

## Decision

Use the [locked policy experiment](0011-tt-policies.md) as the reference. Verify the exact [Sprint 10 files](../../configs/tt-retrain.json) and training index. Reconstruct features only from recorded paid responses. Both sides evaluate exactly the same held-out Centrality or Neighborhood queries. Sprint 10 trained on random queries. Sprint 11 trains on the corresponding guided queries. This is a training comparison within each policy.

For each of 2 policies, 4 partial budgets and 3 order seeds, fit 5 grouped folds. Retain the 41 candidates, 45 training incidents, 15 service and fault configurations, pre-alert graph, known onset, locked estimators, graph seeds and stopping procedure. Fit logistic scaling only inside the training fold. No pooling across acquisition policies, budgets or order seeds. At 41 all services have already been observed, so both sides share the original full-budget endpoint. Recompute BARO score and Median-MAD as invariant controls. Keep reference outcomes outside fitting.

Match predictions by incident, method, policy, budget and acquisition seed. Reject changed evidence digests, folds, groups, costs or control scores. Compare normalized area under the top-1 curve over 5–41 queries by trapezoidal integration. For each budget and area, average the three acquisition repeats within incident, pair by configuration and bootstrap the 15 groups 2,000 times with predictions fixed. Report policy-specific minus random-trained scores, top-3, MRR, ties and costs. The prior curves were known. Intervals are descriptive, unadjusted for multiple comparisons. No model selection, calibration or opening of validation, calibration or test telemetry.
