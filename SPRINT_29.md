# Sprint 29 | Recover after a paid telemetry miss

Compare a missing-aware acquisition policy with the frozen [Sprint 28 experiment](SPRINT_28.md). Lock the [comparison](configs/recovery.json) and [decision rules](docs/adr/0030-recovery.md) before replay. The primary outcome is the paired change in unique top-1 hits under 20% channel loss at ten credits. Also report caps eight and nine, all seven conditions, costs, gains, regressions and grouped uncertainty. Verify all 3,420 historical views. Reuse only the previously inspected cohorts and training histories. Keep the release test sealed.

Separately test whether the same six readings justify a single diagnosis in the 90 independent delay fixtures. Count unanswered cases, errors and correct answers separately. Retain forced rankings for comparison. Do not award credit for abstaining.
