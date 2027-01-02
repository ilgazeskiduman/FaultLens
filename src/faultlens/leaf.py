"""Timing evidence for the first low-traffic leaf when its CPU probe failed."""

from math import log
from uuid import UUID

from . import corroboration, latency, packet
from .contracts import EvidenceRecord
from .loss import Tail
from .stopping import Rule


def gap(paid: packet.Paid, rule: Rule, tail: Tail) -> EvidenceRecord | None:
    # Only the expanded role order has six initial CPU probes.
    if not packet.weak(paid, tail) or any(r.query.feature != "re1_cpu" for r in paid[:6]):
        return None
    return leaf_gap(paid, rule)


def leaf_gap(paid: packet.Paid, rule: Rule) -> EvidenceRecord | None:
    cpu = paid[5]
    if cpu.availability != "unavailable":
        return None
    found = None
    for r in paid[6:]:
        if r.query.feature != "call-gap":
            continue
        if r.query.service_id == cpu.query.service_id:
            found = r
        elif latency.burst(r, rule):
            return None
    return found


def relative_support(paid: packet.Paid, rule: Rule, tail: Tail) -> tuple[UUID, float, str] | None:
    """Separate exploratory arm. Relax only the absolute CPU veto on sustained gaps."""
    if (
        len(paid) < 8
        or packet.weak(paid, tail)
        or any(r.query.feature != "re1_cpu" for r in paid[:6])
    ):
        return None
    probe = leaf_gap(paid, rule)
    if probe is None:
        return None
    median, _ = corroboration.rise(probe, tail.minimum)
    if median < tail.peak_multiple:
        return None
    observed = [r for r in paid[:6] if r.availability == "observed"]
    if not observed:
        return None
    for r in observed:
        level, peak = corroboration.rise(r, tail.minimum)
        if not (0 < level < tail.weak_ratio and 0 < peak < tail.weak_ratio):
            return None
    return probe.query.service_id, log(median), "relative-gap"


def redirect(planned: packet.Key, paid: packet.Paid, rule: Rule, tail: Tail) -> packet.Key:
    if len(paid) != 9:
        return planned
    probe = gap(paid, rule, tail)
    if probe is None or latency.burst(probe, rule):
        return planned
    if corroboration.rise(probe, tail.minimum)[0] >= tail.peak_multiple:
        return planned
    node = probe.query.service_id
    if any(r.query.service_id == node and r.query.feature == "span-p90" for r in paid):
        return planned
    for r in paid[6:]:
        if r.query.feature == "latency-90" and r.query.service_id == paid[1].query.service_id:
            median, peak = corroboration.rise(r, tail.minimum)
            if 0 < median < rule.median_ratio and peak < tail.peak_multiple:
                return node, "span-p90"
    return planned


def support(paid: packet.Paid, rule: Rule, tail: Tail) -> tuple[UUID, float, str] | None:
    probe = gap(paid, rule, tail)
    if probe is None:
        return None
    node = probe.query.service_id
    median, _ = corroboration.rise(probe, tail.minimum)
    if median >= tail.peak_multiple:
        return node, log(median), "leaf-gap"
    last = paid[-1]
    if len(paid) == 10 and last.query.service_id == node and last.query.feature == "span-p90":
        median, peak = corroboration.rise(last, tail.minimum)
        if median > 1 and peak >= rule.burst_ratio:
            return node, log(peak / rule.burst_scale), "leaf-span"
    return None
