# 0003 · Matched RE1-OB training replay

Protocol re1-ob-train-v1. Fixed before scoring. The [configuration](../../configs/re1-training.json) locks all schedules, denominators and the size audit. The previous split and synthetic v1 contract remain in force.

## Inputs

Use the 75 training cases only. The ingestion side supplies the annotated onset to both methods as an oracle alert boundary. Only event times in [onset − 32 s, onset + 32 s) qualify. Assume zero ingestion lag because arrival times are absent. Reject fractional timestamps. Use the first time block only. Never align a subsequent block by row index. No interpolation or filling. No inferred graph.

Use exact names for the ten application services in [Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo#architecture). Exclude infrastructure, traffic generators, proxies, Redis and ambiguous aliases. Keep the same service universe regardless of which service was injected. Follow [RCAEval preprocessing](https://github.com/phamquiluan/RCAEval/blob/3c3e25f3f50a511beb777117b63ead4acb8fdf5a/RCAEval/io/time_series.py) for decimal memory MB. Retain other channels in their source units. The five action slots are CPU, memory, latency or latency-90, load or workload, and latency-50. Keep names distinct. The older schema has no latency-50. A query to that slot returns unavailable. Exclude error metrics across both schemas because a separate clock can govern them.

## Retrieval

Across 3,440 measured training windows, each 64-row input occupied 14,402–15,971 canonical JSON bytes (median 15,493). Use one 16 KiB reservation per query. Charge uniformly even for missing or failed dispatches. Log actual bytes separately. A tariff overflow invalidates the run. The accounting boundary excludes reading the offline archive and constructing the index. Percentages refer to the 50 nominal slots. They do not measure fractions of physical bytes.

All schedules start with CPU for all ten services. Fixed runs at 10, 20 and 50 credits use catalogue order. At 20 credits also sample ten of the remaining slots without replacement for each of three independent seed streams over the frozen case order. The random schedule sees only the slot count. The 50-credit reference covers this limited catalogue and horizon, not all source telemetry. No label-based decisions, budget extension, tuning or post-hoc exclusions.

## Ranking and evaluation

Both scores consume identical acquired summaries. Use the largest eligible channel score for each service. For median-MAD take the absolute median change divided by the largest of 1.4826 times reference MAD, one percent of the absolute reference median and 1e-12 in source units. This relative floor replaces the fixture's synthetic unit-specific floors. A zero-only ranking abstains.

For [RCAEval BARO](https://github.com/phamquiluan/RCAEval/blob/3c3e25f3f50a511beb777117b63ead4acb8fdf5a/RCAEval/e2e/baro.py), reproduce the signed maximum post-onset deviation from the reference median divided by the reference IQR. Use linear quartiles, unit scale for near-zero IQR and skip channels constant in either half, as in the pinned dataset-aware preprocessing. Adaptations include the acquired windows, allowlisted channels and aggregation from metric to service. No change-point detection or published end-to-end replication is claimed.

Sort descending, break ties in inventory order and place unsupported services last. Require at least one eligible signal. A missing ranking counts as a miss. No calibrated diagnosis. Report top-1, top-3, mean reciprocal rank and failures on the full denominator. Average seeds within incident before computing schedule metrics. Bootstrap paired top-1 differences by resampling 15 complete, equally sized configuration groups with replacement. Report 2.5th and 97.5th percentiles across 2,000 draws. Intervals describe training configurations only. No held-out or cross-system inference.
