# ADR 0032 | Direct probes after missing packet-loss evidence

Accepted for the [Sprint 31 comparison](../../SPRINT_31.md).

## Evidence and scope

The twelve misses under channel loss repeat six inspected incidents. Exploratory validation probes measured hub and sparse-service timing, sockets, workload and error metrics. Auth had no incoming gap observations in the pilot. Some masks removed all its other original readings. The measured error peaks offered no positive signal. Exclude error metadata. Use only the existing pinned files. Channel availability alone never increases a score.

## Rules

Keep the first eight queries, the existing early stop checks and the Sprint 30 guard. Only intervene after a paid miss with weak initial CPU changes. With extra leaves, buy the hub gap when the quiet leaf gap fails, or after missing relay latency and quiet follow-ups. If both gap checks fail, buy hub workload. If the leaf burst but the hub gap failed, buy hub span. A fourfold hub span with an isolated leaf burst can support the hub over the leaf. A workload rise must reach 1.5 times baseline.

Without extra leaves, preserve strong downstream or relay signals. A rising sparse span with a peak at least three times baseline can supply the missing CPU evidence if competing scores are weak and no other span doubled. If that span was unavailable after weak gap checks, allow a socket measurement at ten. Score only positive socket changes with a stable baseline. Use the existing history, sample support and burst thresholds. No decisions use a service name, incident, mask or fault type. These proxies do not establish packet loss as a cause.

## Matched costs and backup sensitivity

Keep all four original masks unchanged. The packet catalogue also offers socket and workload to every service for one credit per attempt. At most one backup can be purchased, always at step ten. There is no imputation. Keep the Sprint 30 ranking on the new purchases as an acquisition-only comparison, excluding the new measurements it cannot score.

The primary comparison measures backup availability as recorded. Separately remove the final backup contribution, retaining its charge. Since it is the only potential backup and no subsequent action depends on it, the exact conditional expectation for 20% independent backup loss is 0.8 times the recorded hit count plus 0.2 times the withheld hit count. This is sensitivity analysis, not another independent data set. Report denominators, group intervals and changes outside the two target groups. No tuning after this comparison.
