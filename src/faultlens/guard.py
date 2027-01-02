"""Late relay probes and evidence checks, independent of cap, scenario and labels."""

from math import log1p
from uuid import UUID

from . import corroboration, latency, multimodal
from .contracts import EvidenceRecord, Feature
from .loss import Tail
from .stopping import Rule

type Paid = tuple[EvidenceRecord, ...]
type Key = tuple[UUID, Feature]


def sustained(gap: EvidenceRecord, rule: Rule) -> bool:
    return (
        gap.query.feature == "call-gap"
        and gap.summary.after is not None
        and gap.summary.after > rule.peak_floor_ms
        and latency.burst(gap, rule)
    )


def redirect(planned: Key, order: tuple[UUID, ...], paid: Paid, rule: Rule) -> Key:
    """Use a displaced hub slot only after both downstream probes have been attempted."""
    hub, relay = order[:2]
    if len(paid) not in (8, 9) or planned != (hub, "span-p90"):
        return planned
    seen = {(r.query.service_id, r.query.feature): r for r in paid}
    cpu = seen.get((relay, "re1_cpu"))
    if cpu is None or cpu.availability != "unavailable":
        return planned
    for node in order[3:5]:
        gap = seen.get((node, "call-gap"))
        if gap is None or sustained(gap, rule):
            return planned
    span: Key = (relay, "span-p90")
    if len(paid) == 8:
        return planned if span in seen else span
    if seen.get(span) != paid[-1]:
        return planned
    check: Key
    if paid[-1].availability == "unavailable":
        check = (relay, "call-gap")
    elif corroboration.rise(paid[-1], rule.min_trace_seconds)[0] >= rule.median_ratio:
        check = (relay, "latency-90")
    else:
        return planned
    return planned if check in seen else check


def retain(leader: UUID, challenger: UUID, paid: Paid, rule: Rule, tail: Tail) -> str | None:
    """Return a reason for retaining the nine-query ranking on a proposed switch."""
    if len(paid) != 10 or leader == challenger:
        return None
    last = paid[-1]
    if last.query.service_id != challenger or last.availability != "observed":
        return None
    prior = [r for r in paid[:-1] if r.query.service_id == leader and r.availability == "observed"]
    span = max(
        (corroboration.rise(r, tail.minimum)[0] for r in prior if r.query.feature == "span-p90"),
        default=0.0,
    )
    if last.query.feature == "call-gap":
        strong = any(
            r.query.feature == "re1_cpu" and multimodal.cpu_change(r) >= log1p(rule.cpu_ratio - 1)
            for r in prior
        )
        if (
            (strong or span >= tail.peak_multiple)
            and last.summary.after is not None
            and last.summary.after <= rule.peak_floor_ms
        ):
            return "isolated-gap"
        return None
    if last.query.feature != "span-p90":
        return None

    quiet = False
    for r in paid[:-1]:
        if r.query.service_id != challenger or r.availability != "observed":
            continue
        s = r.summary
        if min(s.before_count, s.after_count) < tail.minimum or s.before is None or s.after is None:
            continue
        if s.after >= rule.median_ratio * max(s.before, 1e-6) or (
            r.query.feature == "call-gap" and latency.burst(r, rule)
        ):
            return None
        if r.query.feature in ("re1_cpu", "call-gap") and s.before > 0:
            quiet = True
    if quiet and any(sustained(r, rule) for r in prior):
        return "shared-wait"
    if (
        span >= tail.latency_ratio
        and corroboration.rise(last, tail.minimum)[0] < tail.peak_multiple
    ):
        return "weak-span"
    return None
