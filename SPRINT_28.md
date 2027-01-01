# Sprint 28 | Stress the frozen rankings

Evaluate the [Sprint 27 rule](docs/adr/0028-stability.md) and its Sprint 26 control on identical purchases. Lock the [settings](configs/resilience.json) and [stress design](docs/adr/0029-resilience.md) before measuring outcomes. Verify the 180 recorded case/cap controls for 30 validation and 30 previously inspected calibration cases across RE2 Online Boutique and Train Ticket. Keep the release test sealed.

The primary comparison is top-1 at ten credits. Report caps eight and nine, paired changes against recorded data, costly unavailable requests, reversals, and calibration confidence under each stress. Run five paired random masks and keep deterministic outages separate. Check independent caller delays with a separate synthetic experiment. Publish failures and uncertainty without changing the policy or refitting to stress outcomes.
