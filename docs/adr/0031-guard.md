# ADR 0031 | Reserve relay evidence and check late reversals

Accepted for [Sprint 30](../../SPRINT_30.md).

## Context

In Sprint 29 a final downstream gap overruled seven correct diagnoses under channel loss. Two further Order memory misses followed a hub span displacing relay latency. A third lacked CPU, span and latency. In an exploratory validation replay we spent ten credits on each of six matching trajectories. After eight original purchases we bought relay span and either latency or, on a missing span, incoming gap. The latter returned a 600 ms peak in the remaining Order example. This observation informed the rule. The subsequent comparison is descriptive.

## Acquisition

Keep the first eight purchases, coverage requirement and stopping rule. With relay CPU unavailable, if both downstream gap checks came back without a sustained burst and the next planned probe is a hub span, check the relay span first. Buy its latency if elevated, its incoming gap if unavailable, otherwise resume the hub span. Only use paid observations, historical roles and original thresholds. Never select on a service name, label, mask, system or eventual cap.

## Ranking

At the tenth purchase compare the original scorer on the first nine records and on all ten. A unique leader can retain its nine-record ranking if the latest measurement alone would replace it under one of these conditions.

- The new gap has a median at most 100 ms despite a large peak, and the leader had strong CPU change (factor six) or at least a fourfold span rise.
- The leader had a sustained gap burst (median over 100 ms and the prior burst test). A new span may be the same wait. Require a quiet CPU or incoming gap on the challenger and no independent rise before suppressing the switch. No edge is required. Missing evidence alone cannot count as quiet.
- A doubled span would lose to a span below fourfold without independent support for the challenger.

Use the existing minimum sample counts and 1.5 median ratio for independent support. Keep both predictions and the reason. All ten measurements remain in the ledger and count toward cost. This rule may suppress a valid correction. Keep optional abstention separate from forced accuracy. Reuse the Sprint 29 paired group bootstrap and report the acquisition-only result, all reversals and the net difference.
