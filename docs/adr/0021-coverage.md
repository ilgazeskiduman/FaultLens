# 0021 · Probe regular callees omitted by load ordering

## Motivation and scope

Sprint 19 repeatedly measured five services. The historical Online Boutique hub had four regular terminal callees. The two with the smallest CPU medians fell outside the initial five, including email in seventh place. Prior inspection found large CPU peaks for disk and memory injections and brief call-gap peaks for loss. Two loss examples had little median change and one had only three populated post-alert seconds. A checkout slowdown could also raise the gaps of multiple downstream services. These observations informed the following exploratory rules. They require fresh validation.

## Comparison fixed before the new replay

Use the same local histories, held-service folds, known onset, candidates, tariffs and seed as Sprint 19. Reproduce the sorted digest of 270 Network results including incident, budget, trace hash, top-1, top-3 and reciprocal rank. The primary outcome is email query coverage at eight. Report top-1 for every service, paired gains and losses, top-3, MRR and costs at eight, nine and ten. Resample the five held roots per system.

Keep the first five CPU candidates. If any other terminal services are called by the hub in more than half the training snapshots, buy CPU for up to two more in ascending historical load order. Buy the quietest added service's incoming gap first. If that probe shows a burst, query the hub's own incoming gap next. If both show bursts, query the hub's local spans and suppress the downstream burst bonus. Otherwise spend remaining probes on the original fourth and fifth roles' gaps in order. With no extra leaves, preserve Network's acquisition sequence. Never expose a current measurement before the broker has charged for it.

Compare the original gap score on these purchases with a second score that also recognizes short spikes. Require four pre-alert and three post-alert populated seconds, a peak over 100 ms and a peak at least 32 times the pre-alert median (1 ms floor). Use the larger of the old bonus and log(peak / (8 times baseline)). Apply the spike rule to both systems. A call gap may contain client overhead or queuing. This score does not identify packet loss directly.

Separately drop each historical directed edge independently with probability 0.2 for seeds 0 through 19. Recompute the five profiles on each system, preserving CPU histories and folds. Compare projected root coverage of the selected CPU sets before any scoring. The simulation measures selection sensitivity only. It adds no independent incidents. Keep validation, calibration and test sealed.
