# Sprint 03 · Grouped tabular comparison

Compare per-service logistic regression and XGBoost with the Sprint 02 statistical rankers on exactly the same evidence. Use five grouped folds inside the 75 training cases. Leave validation, calibration and test sealed. No hyperparameter search, network service or GPU.

Freeze the protocol before fitting. Preserve episode-level costs and ranks, original group membership and all random acquisition seeds. Average repeated seeds per incident. Publish the grouped out-of-fold comparison, uncertainty, limitations and reproduction commands. Keep labels, trained fold artifacts and individual results local.

Run automated lint, type checks, offline tests and a synthetic smoke test on pull requests targeting main and after merge. Make archive-dependent checks opt-in. Deliver through a review branch and pull request. The owner merges.
