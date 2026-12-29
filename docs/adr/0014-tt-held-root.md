# 0014 · Hold out injected services inside the Train Ticket training partition

Sprint 12 held out service and fault combinations. Its learners could see
other faults of the same root service. To measure sensitivity to this
choice, assign one fold per injected service in deterministic inventory
order. Keep the original group IDs and case order for paired replay. Check
that each root has three complete configurations of three incidents, with
no shared configuration across roots.

The trusted evaluator uses the root label to assign folds. The models
receive no root lookup, service name, ID feature or fold indicator.
The held service can occur as a non-root candidate in training. Observed
pre-alert links and paid CPU windows for all candidates remain eligible.
This measures unseen positive labels on a familiar system.

For each outer root, learn the policy from the other four roots. Rotate
one of those four as the target fold for each inner logistic teacher.
GraphSAGE selects epochs on the next root cyclically, then refits on the
four training roots. Tabular preprocessing also uses only those roots.
All four policies share the same downstream random-mask fits. The full
endpoint is refitted once per outer fold and shared across policies.

Pair outcomes by incident, seed, policy, budget and method, retaining the
original configuration IDs. Require identical evidence for all nonlearned
schedules. Utility can acquire different services after retraining. Its
paired change measures the combined effect of policy and ranker refitting.
The same incident and seed count applies to each root. Resample whole
roots 2,000 times and show individual root results because five clusters
give limited precision. Interpret the differences descriptively. Overlap
between training sets, changed fault mix and repeated use of this public
training cohort limit inference.
