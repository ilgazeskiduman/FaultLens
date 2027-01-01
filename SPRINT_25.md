# Sprint 25 | Terminal confidence

Lock [the protocol](configs/confidence.json) and [ADR 0026](docs/adr/0026-confidence.md) before fetching calibration telemetry. Run the same Sprint 24 loss policy and with-tail ranking on recorded RE2 Online Boutique and Train Ticket incidents. Use nine credits as primary and eight and ten as secondary caps. Preserve the known onset, seed, catalogue, histories and stopping rule. Require all 90 validation case/cap controls to match their pinned audit, charge and top-k outcomes. Fail closed on drift.

Compare raw and temperature-scaled probabilities on the 30 calibration incidents. Report top-1, actual cost, confidence, multiclass negative log likelihood (primary), summed Brier, ten equal-width bin ECE, reliability plots and selective risk at the configured cuts. Report paired changes and empirical set coverage with percentile intervals from 2,000 whole-group resamples within system and cap. Report worst group, empty and singleton counts, set size and finite-sample resolution. Preserve individual predictions and separate evaluation outcomes locally. Publish aggregates only.

The release test stays sealed. A worse score or an uninformative set is a reportable result. No policy revision, threshold selection or promotion on these observations.
