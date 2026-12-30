# 0015 · Interleave controlled exploration with frozen Utility

Sprint 13 exposed service-specific gaps. Use a fixed cadence to preserve
nested prefixes and equal budgets. On steps 4, 8, 12 and so on, Explore
selects the first unpurchased service in an independent permutation. Generate
one permutation per case and seed, in the original case order, using the
seed plus 1000. Hybrid uses highest distinct undirected degree at steps
4, 12, 20 and 28 and the same exploration permutation at steps 8, 16 and
24. Break degree ties by the original Utility order. All other steps use
the frozen Utility model with the newly paid prefix. The exploration order
never affects greedy ties. No fixed service names or hidden values enter
selection. A forced action can coincide with a greedy one.

Use the verified Sprint 13 per-case table and fit registry. Load the
corresponding held-root policy and the same budget, seed and fold ranker
weights from its completed manifest. Recompute the greedy arm alongside both
challengers and require the previous evidence and ranking outcomes. Reuse
the shared 41-query endpoint since there is no service choice at full
coverage. Treat replay charges separately from the cost of preparing the
reference. Bootstrap the five services as whole clusters with the same 2,000
draws as Sprint 13. Keep negative outcomes and report gains and losses on
matched trajectories. Prior results informed this design, so this remains
an exploratory training-only stress test.
