# Sprint 05 · Trace inventory and directed GraphSAGE

1. Audit the nine RCAEval datasets in the pinned Parquet index. Check trace availability, grouping and license before downloading training telemetry.
2. Build the first RE2-OB graph experiment from completed pre-onset calls and ten brokered CPU windows. Retain all candidates and keep missing samples masked.
3. Compare a two-layer directed GraphSAGE encoder to its shared-node counterpart. Fix the [protocol](docs/adr/0006-graph.md) and [data hashes](configs/graph.json) before fitting. Use grouped out-of-fold predictions, inner stopping, three seeds and paired group intervals.
4. Test trace isolation, timing, direction, gradients, inventory and reproducibility. Publish aggregate measurements and limitations. Keep payloads, labels, model files and case-level outputs local.
