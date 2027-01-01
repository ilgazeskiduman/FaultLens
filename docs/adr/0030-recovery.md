# ADR 0030 | Adapt acquisition after observed outages

Accepted for the [Sprint 29 experiment](../../SPRINT_29.md).

## Decision

Run independent brokers with the same histories, order, masks and budgets. The control retains Sprint 28 acquisition and Sprint 27 ranking. The candidate follows the same steps through the first unavailable purchase and the initial six readings. Keep the original stopping rule, including its required CPU coverage, and charge every unavailable response. Never inspect a mask, hidden service name, failure label, remaining cap or future reading to choose a query.

When observed CPU changes in the first six are weak (original factor three cutoff), keep probing timing even with incomplete CPU coverage. For extra terminal roles, check relay latency, cross-check a rise with the shared terminal and use a span if latency fails. Preserve the quiet leaf gap check and deferred CPU coverage. Otherwise check downstream gaps. Follow a sustained burst with the hub gap and use hub timing to distinguish upstream delay. Prefer hub and relay spans after quiet gaps. After two failed trace purchases prefer metric latency. Skip previously attempted keys. Keep the existing strong CPU path. Reuse the pinned rise, burst and sample support thresholds. Leave the forced ranking unchanged for any given set of observations.

## Conflicting delay evidence

A large caller span and a persistent incoming gap at another service can reflect the same wait. When the leading pair contains these signals, caller CPU is quiet and other purchased caller measurements offer no independent support, withhold a unique answer even if the edge is absent. A tie also withholds the answer. Report this selective decision separately from forced top-1. Use the unchanged six-query fixtures, including identical evidence with opposite labels. No simulated oracle or new instrument is assumed. A missing edge can make unrelated services look ambiguous.

## Evaluation

Reuse [the five paired draws](0029-resilience.md), both development cohorts and all caps. Lock the prior audit hashes, rankings, labels, costs and view keys. For each split and condition, average paired hit differences across repeats and masks within each service/fault group, then bootstrap the ten group means with the existing seed and draw count. Report both directions of change. The design responds to inspected Sprint 28 errors. Results are descriptive and the confidence model is not refitted.
