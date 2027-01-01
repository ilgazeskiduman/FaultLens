# 0028 | Limit the effect of a caller span after a persistent downstream delay

A caller's duration can include time waiting on its callee. The inspected Train reversal showed a large incoming gap at the leading service and a later long span on a direct caller. The observed graph can support a dependence check but cannot establish causality.

Use the Sprint 26 scores and only paid records. When a new span arrives, require a leader across the two preceding prefixes, a current lead of at least ln(2), a supported incoming gap with median above 100 ms, median growth of at least 1.5 times and a qualifying burst. Require a direct observed caller-to-leader edge from the pre-alert graph. Apply the rule only with observed caller CPU that has not risen materially and without separate caller timing support.

Limit that span's positive contribution to half the caller's prior deficit. Retain the measurement and its cost. Preserve all other scores. Do not apply the cap to new gap measurements, independent CPU evidence or unrelated services. Fail back to ordinary scoring for missing prerequisites. This is a heuristic. A genuine independent caller slowdown may be discounted.

Compare both rankings on the same broker trace. Fit each temperature on validation by system and cap. Track useful changes as well as harmful reversals, since freezing the first answer also blocks recoveries. Keep the release test sealed.
