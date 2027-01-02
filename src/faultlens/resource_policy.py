"""Use only purchased CPU, gap, span and memory summaries to resolve weak signals."""

from math import log, log1p
from uuid import UUID

from . import corroboration, latency, multimodal, packet
from .contracts import BACKUPS, EvidenceRecord
from .loss import Tail
from .stopping import Rule


def prefix(paid: packet.Paid) -> packet.Paid:
    """The sparse schedule buys five CPU readings and a span in its first six steps."""
    cpu = tuple(r for r in paid[:6] if r.query.feature == "re1_cpu")
    if len(cpu) != 5 or not any(
        r.query.feature == "span-p90" and r.query.service_id == cpu[2].query.service_id
        for r in paid[:6]
    ):
        return ()
    return cpu


def transient(paid: packet.Paid, rule: Rule, tail: Tail) -> bool:
    gaps = [r for r in paid if r.query.feature == "call-gap"]
    return any(latency.burst(r, rule) for r in gaps) and all(
        corroboration.rise(r, tail.minimum)[0] < tail.latency_ratio for r in gaps
    )


def redirect(planned: packet.Key, paid: packet.Paid, rule: Rule, tail: Tail) -> packet.Key:
    if len(paid) != 9 or planned[1] in BACKUPS or not packet.weak(paid, tail):
        return planned
    cpu = prefix(paid)
    if not cpu:
        return planned
    hub, _, sparse = (r.query.service_id for r in cpu[:3])
    seen = {(r.query.service_id, r.query.feature): r for r in paid}
    if (
        cpu[2].availability == "unavailable"
        and seen[sparse, "span-p90"].availability == "unavailable"
        and transient(paid, rule, tail)
    ):
        return sparse, "memory"
    if any(
        r.query.feature == "call-gap"
        and (latency.burst(r, rule) or corroboration.rise(r, tail.minimum)[0] >= tail.latency_ratio)
        for r in paid
    ):
        return planned
    span = seen.get((hub, "span-p90"))
    metric = seen.get((hub, "latency-90"))
    gaps = [seen.get((r.query.service_id, "call-gap")) for r in cpu[3:]]
    slow = span is not None and corroboration.rise(span, tail.minimum)[0] >= tail.latency_ratio
    blind = (
        metric is not None
        and metric.availability == "observed"
        and all(g is not None and g.availability == "unavailable" for g in gaps)
    )
    if slow or blind:
        for r, gap in zip(cpu[3:], gaps, strict=True):
            key: packet.Key = (r.query.service_id, "span-p90")
            if r.availability == "unavailable" and gap is not None and key not in seen:
                return key
    return planned


def memory_score(record: EvidenceRecord, tail: Tail, rule: Rule) -> float:
    s = record.summary
    if (
        record.query.feature != "memory"
        or record.availability != "observed"
        or min(s.before_count, s.after_count) < tail.minimum
        or not s.before
        or s.after is None
        or s.mad is None
        or s.after < tail.latency_ratio * s.before
    ):
        return 0.0
    return log1p((s.after - s.before) / max(s.mad, s.before / rule.burst_ratio))


def support(paid: packet.Paid, rule: Rule, tail: Tail) -> tuple[UUID, float, str] | None:
    cpu = prefix(paid)
    if len(paid) < 8 or not cpu or not any(r.availability == "unavailable" for r in paid):
        return None
    sparse = cpu[2].query.service_id
    if (
        cpu[2].availability == "unavailable"
        and packet.weak(paid, tail)
        and transient(paid, rule, tail)
    ):
        span = next(r for r in paid[:6] if r.query.feature == "span-p90")
        median, peak = corroboration.rise(span, tail.minimum)
        if median >= tail.weak_ratio:
            return sparse, log(median) + log(peak), "sparse-duration"
        last = paid[-1]
        if (
            len(paid) == 10
            and span.availability == "unavailable"
            and last.query.service_id == sparse
        ):
            score = memory_score(last, tail, rule)
            if score:
                return sparse, score, "memory"
    downstream = {r.query.service_id: r for r in cpu[3:]}
    sustained = [
        (r.query.service_id, corroboration.rise(r, tail.minimum)[0])
        for r in paid
        if r.query.feature == "call-gap" and r.query.service_id in downstream
    ]
    strong = [(n, level) for n, level in sustained if level >= tail.peak_multiple]
    if len(strong) == 1:
        node, ratio = strong[0]
        change = multimodal.cpu_change(downstream[node])
        if change >= log(rule.cpu_ratio):
            return node, change + log(ratio), "cpu-gap"
    return None
