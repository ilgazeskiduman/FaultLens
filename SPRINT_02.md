# Sprint 02 · Training-set replay and matched baselines

Implement the next gate in the research blueprint on the existing RE1-OB archive. Use all 75 training cases in 15 configuration groups. Preserve the frozen pilot allocation. Keep validation, calibration and test payloads sealed. No model training or method selection.

- Validate service identities, units, time support, and missingness on the training split. Fix the acquisition tariff from observed request sizes before scoring.
- Use the same broker and paired acquired evidence for a robust median-shift baseline and a bounded adaptation of RCAEval's BARO scorer.
- Freeze oracle onset, a common horizon, budgets, seeds and evaluation denominators. Separate masked retrieval from a full catalogue reference. Include failures, raw volume, abstentions, reciprocal rank and group-level uncertainty.
- Export reproducible per-case and aggregate artifacts. Add offline and guarded real-data tests. Keep results specific to this diagnostic training exercise.
- Update README, ADR, data card and status. Commit and push the tested implementation to the existing private repository.
