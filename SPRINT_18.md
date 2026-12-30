# Sprint 18 · Adaptive telemetry at low budgets

Recover Travel and Order diagnoses under the same query costs as Sprint 17.
Keep the original multimodal ranker and all 41 service candidates. Compare
the fixed role order and the adaptive policy to the pinned Sprint 17 rows.
The primary endpoint is pooled Travel and Order top-1 at eight credits.
Report each service, coverage, Auth delay, trade-offs on other roots and
actual spending. Use the [locked configuration](configs/tt-adaptive.json)
and [decision record](docs/adr/0019-tt-adaptive.md). Keep validation,
calibration and test sealed.
