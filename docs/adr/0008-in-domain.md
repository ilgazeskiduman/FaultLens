# ADR 0008 · Isolate the training system on fixed Train Ticket evidence

## Decision

Compare two training systems for each of the two existing architectures. Score all arms on the same 45 RE2-TT training incidents used in [Sprint 06](0007-transfer.md). Pin the previous acquisition trace hash before fitting. Keep all 41 candidates and 41 CPU queries, including incidents without usable pre-alert edges. Only the target training partition may supply labels for the new fits. Preserve the original source training and stopping protocol.

Use five existing outer folds with all three repeats of each service and fault configuration together. For target fold k, optimize on 27 incidents, stop on the nine in fold (k+1) modulo five and refit on 36 for the selected epoch count. Score only the nine held-out incidents. Use the same seeds, hyperparameters, loss and preprocessing as the source. No selection using predictions on the held-out groups.

The primary comparison is target-trained GraphSAGE minus transferred GraphSAGE using three seeds on each side. For target fold k, take the three frozen source models from source fold k. This deterministic pairing equalizes the number of models and the number of training cases per fit. Fold numbers do not imply corresponding services. Also compare the no-edge models, the two local architectures and the full 15-model transfer references from Sprint 06. The full source ensemble uses more unique cases across its members. Average logits before ranking. Do not count the same incident more than once per method.

Use paired top-1 differences in percentage points with 2,000 bootstrap draws over the 15 intact target configurations, holding predictions fixed. Average over all 45 incidents for top-3 and reciprocal rank. The primary question was selected after seeing Sprint 06 results. All comparisons are exploratory. These estimates describe a change in training domain, including its label distribution and available topology. They cannot attribute residual errors to intrinsic task difficulty or establish performance on a sealed test.
