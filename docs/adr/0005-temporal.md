# ADR 0005 · A shared temporal ranker without edges

## Decision

Use the blueprint's temporal convolution alternative on the CPU. With just 75 incidents across 15 groups, a single shared layer and a linear summary control give a small, auditable first experiment. RE1-OB has metrics and no verified calls. Do not infer edges or fit a graph on service identities.

Use [frozen folds](../../configs/tabular.json), [replay settings](../../configs/re1-training.json) and [temporal settings](../../configs/temporal.json). Each accepted query returns a summary and observed (second offset, value) pairs from the very same eligible rows. Preserve the one-credit scan tariff, charge the larger serialized response, withhold points on unavailable channels and retain the original cache and failure rules. All methods share this acquisition. Sprint 03 used smaller summary responses.

Each service has two channels over 64 seconds, split at known onset. Inputs are signed log shifts from the acquired pre-window median using the Sprint 03 robust scale, observation bits and elapsed time since the last reading divided by 64 (one if never seen). No interpolation. Left-pad a width-five Conv1D, apply eight tanh filters and average separately before and after onset. Concatenate both pools with the CPU and memory summary features. A shared linear head scores each service. The control drops the convolution and keeps the same summary head. This comparison changes both inputs and capacity.

Minimize incident softmax cross-entropy with full-batch Adam and L2 on all parameters. For outer fold k, select the epoch on training fold (k + 1) modulo five using the other three folds for optimization. Minimize inner cross-entropy, keeping the first best epoch. Reinitialize and refit on all four training folds for that duration. Average logits over the three seeds before ranking. Fit logistic regression and XGBoost once per outer fold using the locked Sprint 03 settings. No preprocessing fitted on evaluation cases.

The primary difference is temporal minus summary top-1 at ten credits. Bootstrap the 15 intact groups with fixed out-of-fold predictions as in Sprint 02. The memory arm and logistic comparison are exploratory. Report failures and abstentions. Stop on a broken acquisition or incomplete cohort. These are uncalibrated candidate sets. No architecture selection, test opening or graph effect claim.
