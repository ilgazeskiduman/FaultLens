# ADR 0009 · Five local rankers on identical Train Ticket acquisitions

## Decision

Freeze the [Train Ticket comparison](../../configs/tt-baselines.json) before fitting the new baselines. Require the exact [Sprint 07](0008-in-domain.md) target trace digest, the same training cases, candidate order and configuration folds. Rebuild the local GraphSAGE ensemble on Train Ticket only. Skip the Online Boutique transfer experiment. Verify that the local reference retains its published performance.

Each incident has a pre-alert graph and 41 paid CPU series covering 32 seconds on either side of the annotated onset. Only GraphSAGE uses graph messages and the ordered samples. The other four methods use deterministic summaries from the same responses. The graph is supplied up front, with its bytes reported separately. This comparison measures performance under the same acquisition schedule. It cannot isolate the effect of topology alone.

Reuse [the locked estimators](0004-tabular.md) with one binary service label per candidate and exactly one positive per incident. Fit the scaler for logistic regression on the 36 training incidents in each fold. XGBoost uses unscaled rows. Retain the 42-column representation for compatibility. Only the six CPU fields can be nonzero. Do not provide IDs, source annotations or service names. Rank by raw margin. The three GraphSAGE seeds retain grouped inner stopping and refit. Statistical methods use the [Median-MAD and BARO scoring rules](0003-training-replay.md). BARO uses peak deviation over reference IQR with the existing constant-channel guard. Onset detection is outside this localization experiment.

Retain inventory-order ties and count abstentions as misses. As a sensitivity check, count exact ties for first place and calculate expected top-1 under uniform selection among the top-scoring candidates. Keep the original ordering for the main metrics.

Report top-1, top-3, mean reciprocal rank and four paired differences in top-1 accuracy, GraphSAGE minus each baseline. Use 2,000 paired resamples of 15 configuration groups with predictions fixed. The intervals are descriptive, without adjustment for multiple comparisons. GraphSAGE results were already known. Do not select hyperparameters or open sealed partitions based on these results.
