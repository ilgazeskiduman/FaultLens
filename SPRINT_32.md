# Sprint 32 | Recover missing CPU evidence on low-traffic leaves

Compare [Sprint 31](SPRINT_31.md) and a [leaf timing rule](docs/adr/0033-leaf.md) using the same broker, catalogue, early stops, incidents, five outage draws and budgets of eight, nine and ten. The [pinned control](configs/leaf.json) binds the earlier protocol, aggregate and all 3,420 control views. No additional data or model fitting.

The primary endpoint is first-choice service accuracy under 20% channel loss at ten credits. Count corrections and regressions separately for Email CPU and socket incidents, all other faults and the full cohort. Report query costs, unavailable replies, changes across budgets, optional abstention and sensitivity to withholding the redirected span. Check the previous Checkout and Auth packet-loss result. Keep the release test sealed.

The two groups cover six previously inspected validation and calibration incidents under five masks, with three incidents per fault. Five distinct incidents account for the eight previous errors. Exploratory evidence on both cohorts informed this choice. Treat all improvements as descriptive.

After the locked comparison, a separate [exploratory CPU scale check](docs/adr/0034-relative-leaf.md) reused its paid traces. See the [reproducibility report](docs/STATUS.md) for both results and the additional outage draws.
