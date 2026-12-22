# Sprint 08 · Train Ticket ranker comparison

Compare local GraphSAGE, XGBoost, logistic regression, BARO score and Median-MAD on one verified Train Ticket replay. Reuse the [Sprint 07 folds](configs/in-domain.json), [Sprint 03 estimators](configs/tabular.json) and existing statistical rules. Keep every evaluation group separate from fitting and stopping.

- Check acquisition parity and reproduce the Sprint 07 local GraphSAGE rankings.
- Report paired differences against GraphSAGE, top-1, top-3, MRR, ties, failures and query costs. Publish aggregate results and a reproducible interval chart.
- Keep per-case evidence, weights and predictions local. Run offline and public-data checks. Leave the validation, calibration and test data sealed.

[Method](docs/adr/0009-tt-baselines.md) · [Settings](configs/tt-baselines.json)
