# ADR 0007 · Training-only cross-system transfer

## Decision

Use the same RCAEval Parquet revision as Sprint 05. The source remains RE2 Online Boutique. The target is the training partition of RE2 Train Ticket. Apply [the grouped rotation](0006-graph.md) separately within each system. Each contributes 45 incidents, 15 service and fault configurations with three repeats each. Reserve 15 further incidents per system for each of validation, calibration and test. Only pinned training files and the case directory are allowed. This exploratory transfer protocol cannot replace a three-system leave-one-system-out study.

Lock the target inventory before scoring. The 41 CPU column prefixes matching ts-*-service in the training schema are the declared application candidates. Exclude data stores and the UI dashboard. Trace services must match exactly. Scope service and group identifiers by system. Use the same units, availability assumption, completed nested calls and pre-onset snapshot as in Sprint 05. Preserve untraced services, report partial topology and keep missing readings masked.

Use one CPU series per candidate, 41 queries per target incident. The source used ten. Aggregate bytes for the initial graph separately. Compare methods within target on exactly the same evidence. The two systems have different operating costs, label distributions and candidate counts.

Rebuild all five source folds with unchanged inner stopping and three seeds each. Freeze these models and average their 15 logits per candidate. No target update, target model selection or target-fitted normalization. Labels enter evaluation after scoring. The primary contrast is observed GraphSAGE minus the separately trained no-edge model on top-1. Use 2,000 paired bootstrap draws over 15 whole target groups, holding the predictions fixed. Report top-3 and MRR alongside top-1.

For an exploratory diagnostic, keep GraphSAGE weights fixed and randomize the endpoints of its numeric message matrices. For each of three seeded runs attempt ten directed double-edge swaps per edge per incident. Reject self-loops and collisions. Preserve each node's in-degree, out-degree and outgoing count multiset. Incoming weight totals may change. Normalize again and average logits across the three runs before ranking. Report the fraction of directed pairs replaced. No randomized link is asserted as evidence or persisted as an observed call. This is an inference-time sensitivity check. It cannot identify a causal effect or fully remove role information.
