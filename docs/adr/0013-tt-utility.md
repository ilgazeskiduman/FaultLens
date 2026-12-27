# 0013 · Learn one-step CPU query value inside training folds

Accepted for Sprint 12. Keep the 45 Train Ticket training incidents, 15
configuration groups and frozen five folds. Materialize one extra complete
broker replay for offline training. Exclude the entire outer evaluation fold
before building each policy. Within the remaining four folds, fit a
standardized logistic service scorer on three folds (27 incidents) and
label actions in the fourth (9). Rotate four times. Fit on the random
prefixes in the configuration plus full states, with one row per service.
Recompute ranks within each mask. The intercept and centering terms cancel
in the service softmax.

For every remaining action at each sampled prefix, the target is the change
in log probability assigned to the true service after adding just that CPU
record. Keep negative values. This is a proxy from an uncalibrated teacher.
Fit one shallow squared-error tree ensemble per outer fold. Its inputs are
pre-alert graph statistics and summaries of paid CPU evidence. No IDs,
target values, unobserved summaries or complete-state ranks enter the policy.
The broker buys the highest predicted value, breaking ties by seeded order.
Unit costs cancel in the argmax. Force the specified count even with
negative predictions to keep comparisons matched. This does not validate a
stopping rule or optimize wall time.

Share Sprint 10 random-mask rankers across policies to isolate acquisition.
Do not use the Sprint 11 refits as matched controls. Retain the shared
41-query endpoint. Training costs and policy execution time are recorded
separately from evaluation query counts. No validation, calibration or test
telemetry is needed.
