# 0029 | Separate graph visibility, purchased telemetry and independent slowdowns

Keep the Sprint 26 acquisition policy, stopping rule, training profiles, Sprint 27 scoring and validation-fitted temperatures fixed. No new fitting. Masking applies to current incidents only.

- Hide all current call edges, or independently remove each observed edge with probability 0.5. The frozen policy uses historical roles during acquisition. Only terminal scoring consumes the current graph. Reuse the same paid trace and record the visible edge subset for each scoring pass.
- Withhold hub CPU, or all current traces including the graph. Independently mask complete service/feature channels with probability 0.2. Remove samples before acquisition. Retain the full catalogue and charge for unavailable requests. Reuse each channel mask at every cap. Combine random graph and channel loss using the same paired draws as the separate tests.
- Treat the three caps and five seeds as repeated measurements. Average masks within each case before resampling service/fault groups. Only compare confidence on calibration and use the original validation temperatures. A completely flat score has no unique diagnosis. Record ties and count a tied first place as a miss.

Test the scoring rule separately on synthetic paid summaries. Use three delay sizes and three baseline span durations. Compare independent local caller work, a remote queue delay, and a caller stall inside the outbound interval with or without separate CPU or latency corroboration. The remote queue and unsupported local stall intentionally give the same measured gap and duration. Vary whether the caller edge is visible. Freeze the generated source of delay before ranking. Keep the synthetic outcomes outside public benchmark totals.

The study characterizes failure modes on inspected data and simulated signals. It makes no causal attribution claim. The live system and release test are outside scope.
