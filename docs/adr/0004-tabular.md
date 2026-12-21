# 0004 · Cross-fitted tabular service ranking

Predeclared for Sprint 03. The [locked configuration](../../configs/tabular.json) lists the fold assignments, feature order, model settings and ordered evidence digest. Use the [Sprint 02 protocol](0003-training-replay.md) unchanged, including the same 450 traces, budgets, acquisition schedules and oracle onset. Primary comparison is XGBoost minus logistic regression in top-1 accuracy at 10 credits (20% of slots). Other schedules, top-3, MRR and comparisons against the two statistical references are descriptive.

## Separation

Only use the 15 training configurations in the existing split. For sorted training service and fault indexes i and j, hold out groups with (i + j) modulo 5 equal to the fold index. Each fold contains three groups with different services and faults. Train on 60 cases in the other 12 groups and predict the 15 held-out cases. No incident, repeat of the same configuration, acquisition seed or service row can cross folds. Keep the five repeats of each configuration together. Use no validation, calibration or test payloads. The existing pilot was inspected in earlier sprints, so estimates are internal cross-validation only.

One independent fit per model, fold and schedule. For random acquisition pool the three training seeds and weight each row by 1/3. Each case contributes ten effective service rows and one positive. The trusted evaluator provides a binary target for fit rows only. Keep case, group, fold, service identity, absolute time, labels, path, ranking and unrevealed channels out of estimator features. No learned model influences the acquisition schedule.

## Features and fitting

Each candidate has seven distinct channels, including separate latency variants. For each channel record requested and observed masks. Compute signed median change, its magnitude and signed peak change relative to the reference median. Divide changes by max(1.4826 × reference MAD, 0.01 × absolute reference median, 1e-12). Compress each with sign(x) × log(1 + abs(x)). Add the fraction of other observed services with strictly smaller absolute shift in the same channel, zero if alone. Unknown numeric slots are zero with explicit masks. No raw metric levels or absolute service positions are features.

Fit a weighted standard scaler on each training fold for L2 logistic regression. Fit shallow CPU histogram boosted trees on the same unscaled numeric features. Use fixed settings without search or early stopping, single-threaded fitting and no stochastic subsampling. Rank candidates by binary margin with inventory-order ties. Return a candidate set with uncalibrated softmax scores or abstain on acquisition failure or absent evidence. The trained artifacts are local fold models for research only.

## Analysis

Count a miss for abstention. Compute top-1, top-3 and reciprocal rank per case, averaging seeds first. Use the same 2,000 paired configuration bootstrap draws and seed as Sprint 02 for score differences. The descriptive percentile intervals condition on these predictions and do not refit overlapping training folds. They omit model-fitting uncertainty. Report all schedules including negative results. No final test, causal inference, calibrated certainty or release selection.

A future multi-system evaluation should use a separate manifest with grouped within-system holdouts and three leave-one-system-out rotations, with system, service and fault support audited before any fitting. The current experiment is confined to Online Boutique.
