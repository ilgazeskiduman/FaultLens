# 0017 · Preserve local evidence when graph messages are absent

An isolated service has no incoming or outgoing messages. Prior work found
that GraphSAGE missed Auth even at full coverage. Test whether a direct
path for paid CPU signals helps without conditioning on a service identity.
This is exploratory because Sprint 15 motivated both the design and target.

Reuse the 675 Sparse and 45 complete paid trajectories. Refit GraphSAGE
with the original **random** training masks at each partial budget and the
fixed mask at 41. A training Sparse trajectory from another outer fold
could depend on the current held root through its fitted selector.
Random masks avoid that leakage. Hold all nine failures of one root out.
Use the next root for stopping inside the other 36 cases, then refit on
all 36 with the selected epoch count for each of three seeds. Preserve
the original graph, temporal encoder, optimizer and training limits.

- Node-SAGE appends log absolute CPU changes (positive peak rise and
  absolute median shift), signed log peak shift in pre-alert IQR units,
  log change in IQR and fractions of observed post-alert points above
  or below the pre-alert median by more than one IQR. Missing slots stay
  zero with separate request and observation masks.
- Local-SAGE uses the larger of log peak rise and log absolute median
  change as a direct local score.
- Fusion uses the existing BARO score instead of that local score.
  This is the score implementation with known onset, not a full detector.

For both blends map the local scores and Node-SAGE mean logits separately
to [0,1] over the candidate inventory within each replay. A constant
vector maps to zero. Give the local branch three quarters of the weight
so that graph context cannot overturn a local gap greater than one third
of the range. If no BARO signal is usable, use Node-SAGE alone. These
are ranking scores, without calibration. No weight search or threshold
tuning. Keep all 41 candidates and the existing tie rule.

The primary outcome is Fusion minus original GraphSAGE top-1 on roots
with zero distinct pre-alert neighbors at eight purchases. Join root
degree and names only after scoring. Include connected roots and all
services, compare to standalone BARO and report normalized areas. Average
orders within incidents and incidents within roots for paired intervals
over five services. Report raw counts for small subgroups, without
independence claims.
