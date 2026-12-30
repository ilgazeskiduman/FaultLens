# 0016 · Reserve a query for low-degree services

Auth had no observed pre-alert links in the nine training incidents where
it was the injected root. Each of these snapshots contained 15–20 isolated
nodes including Auth. A review of the other 36 incidents showed that some
isolated nodes, including Auth, had substantial pre-alert CPU activity.
This finding informed the design. The experiment is exploratory.

Keep one exploration purchase per four steps. At steps 4, 12, 20 and 28
choose from remaining services with at most one distinct undirected
neighbor. Sparse prioritizes high historical load. Lottery takes the first
eligible service in the Sprint 14 exploration permutation. Use that order
for load ties and for fallback if no low-degree service remains. At steps
8, 16 and 24 both select the highest remaining degree. All other choices
use frozen Utility on paid evidence. Sprint 14 Hybrid uses high degree
first and unrestricted random draws second. Comparing Sparse with Lottery
holds cadence and candidate filtering fixed.

Build five load profiles. For each held service exclude all nine of its
failure incidents. From the other 36 complete paid training replays use
only the CPU summary before onset. Take the median across incidents per
candidate. Validate the pinned replay before projection. Opaque IDs join
the profile to graph nodes. The rule has no service-specific conditions.
No current unpurchased CPU window, root label, incident identity or
post-alert value enters the profile. Historical windows are a training
resource, separate from the per-replay retrieval budget. This assumes a
stable service inventory and does not test a new deployment.

Reproduce every prior partial-budget Hybrid result before comparison.
Count hits for the named service only after prediction. Use descriptive
paired intervals across five roots for aggregate comparisons. The three
order seeds reuse nine incidents per service. Do not treat them as 27
independent trials. Querying a root does not establish correct diagnosis.
