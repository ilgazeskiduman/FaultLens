# 0018 · Measure completed spans separately from graph edges

Auth can emit spans without a qualifying cross-service edge. Inspection
of Auth training incidents showed larger post-onset span durations during
delay. This observation informed the design. Treat results as exploratory.

Use the existing Train Ticket training files and 32 seconds on each side
of known onset. Each CPU, source latency-90 or trace query for one service
costs one credit. A trace observation is the discrete p90 duration in ms
of unique, positive spans completed in that second, including local spans.
Require consistent timestamps, a start in the same half-window and a
finish before its end. Release a bucket only at the end of its second.
Missing seconds are absent. Require four populated seconds per side for
a trace score. Preserve the broker's charging and cache rules.

Replay the pinned Sparse CPU prefix. At budgets 5, 8, 10, 20, 30 and 41
buy 4, 6, 8, 14, 20 and 29 CPU windows. Probe the fourth service first
(the low-degree slot), then other purchased candidates in descending
direct CPU change with purchase-order ties. Buy a trace and latency-90
pair per probe, or just the trace at five. Also measure all three channels
on the same eight services for 24 queries and all 41 for 123. The latter
is a separate training resource for fitting. No lookahead into unpurchased
CPU windows or use of service names, fault family or root in selection.

Freeze the Sprint 16 direct CPU check as a control. Add positive log ratios
of post/pre medians for latency and completed spans, weighted equally
with the log CPU change. Use a floor of 1e-6 source units and 1 ms
respectively. Report each channel addition separately on identical paid
trajectories. Missing or unsupported channels contribute zero. Also fit
a logistic ranker on the three scores, log positive median increases
for latency and spans, and two support flags. Use all 41 candidates in
the 36 full training incidents of each outer fold. Keep the nine failures
of the held service out of fitting. No service identity, threshold tuning
or test data. Compare against the pinned Sprint 16 rows by incident and
order. Resample five held services for overall paired differences. Report
counts for Auth delay, which is only three repeated training incidents.
