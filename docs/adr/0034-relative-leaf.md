# ADR 0034 | Exploratory CPU scale check

The [locked experiment](0033-leaf.md) recovered five CPU and two socket misses. Preserve its code path, [results](../examples/leaf.json) and first endpoint. One socket miss exposed an absolute CPU veto on another node with a high baseline. A peak increase of 2.71 units from 30.76 suppressed a sustained gap rise on the leaf. This finding motivated a separate exploratory scoring arm after the first run.

[Pin the follow-up](../../configs/leaf-relative.json) to the same paid traces. Change no purchases or original thresholds. Only revisit sustained gaps when the original weak-CPU condition fails. Require a positive baseline and at least four samples per window on every observed initial CPU channel, with both median and peak below three times baseline. Require at least one observed CPU and preserve the competing burst veto. Keep the existing fourfold gap requirement and log median-ratio floor. Never expand the span rule or alter early stopping.

Compare separately against Sprint 31 and the locked arm. Report ten additional mask draws on the same Online Boutique cases for both arms. This is development on inspected incidents. Keep the release test sealed. Do not retune either arm on the follow-up results.
