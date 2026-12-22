# Sprint 07 · Train Ticket in-domain comparison

Train both Sprint 05 rankers directly on Train Ticket using only the Sprint 06 training partition. Compare the held-out predictions with frozen Online Boutique transfer on exactly the same evidence.

- Keep the previous data pins, 41 candidates, grouped folds, input windows, topology rules and budget. Do not open validation, calibration or test telemetry.
- Compare each architecture at matched model counts and against the full Sprint 06 ensemble. Preserve the original predictions as a reproducibility check.
- Report paired top-1 differences with group intervals, top-3, MRR, query costs and limitations. Save fold models and case outputs locally.
- Test group isolation, model and evidence alignment, output integrity and prior replay parity.

[Protocol](docs/adr/0008-in-domain.md) · [Settings](configs/in-domain.json)
