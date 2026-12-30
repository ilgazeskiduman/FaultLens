# 0019 · Separate historical service roles from adaptive probes

Sprint 17 spent its eight credits without querying either Travel or Order
when they failed. Inspection of training graphs suggested high total
degree for Travel and more callers than callees for Order. These patterns
informed the role definitions. This is exploratory and roles may identify
particular services in a stable deployment. No service names, fault labels
or current unpurchased measurements enter selection.

For each held service, use only the other 36 incidents' pre-alert call
graphs and charged pre-alert CPU medians from Sprint 13. Use the median
distinct undirected degree to select a hub, then the largest median
caller count minus callee count among relays with positive median outdegree.
Reserve a slot for the highest historical load with median degree at most
one. Next prefer terminal callees of the hub seen in a majority of graphs,
then remaining services by historical load. Break ties by historical load
then the original seeded permutation. Skip duplicates and fall back to
load when a role is absent.

Roles buys five CPU summaries then five trace summaries in that order.
After ten, alternate the next CPU and the next trace. Adaptive starts with
the same three CPU choices. If the leading direct CPU score is less than
log(2) ahead of the runner-up, probe the sparse slot's spans immediately.
Otherwise finish the five CPU purchases first. By six queries it has both
the five CPU purchases and that probe. On subsequent secondary steps, buy
latency for the last span if support is insufficient or its median at least
doubled. Otherwise probe the largest CPU change without a span. Break
ties by purchase order. Keep alternating CPU and secondary steps after ten.

Replay each budget independently through the broker with the same horizon,
tariffs, graph, support threshold and additive score as Sprint 17. Compare
each case and order at equal total cost, including 24 as a distinct policy
comparison. Report the fixed role control to distinguish service selection
from adaptation. Average within each held service before resampling five
services. Report raw paired counts for the two target services. Three tie
orders per incident may yield identical paths. No extra independent trials
or evidence of generalization are implied.

## Post-hoc follow-up

The original eight-query policy missed two Order incidents without
probing the relay's spans. Keep the original protocol and results.
Separately replay all three arms at eight credits. The follow-up
reserves action seven for the relay's span. Action eight uses the
normal adaptive rule on the updated evidence. This diagnostic uses
the same inspected cases and requires independent confirmation.
