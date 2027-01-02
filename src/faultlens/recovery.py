"""Recover timing coverage after a paid miss. No mask or incident metadata enters selection."""

from math import log1p
from typing import BinaryIO
from uuid import UUID

from . import (
    corroboration,
    coverage,
    guard,
    latency,
    leaf,
    loss,
    multimodal,
    network,
    network_eval,
    packet,
    resource_policy,
    stability,
    stopping,
    tt_multimodal,
)
from .benchmark import Row
from .comparison import Schedule
from .contracts import BACKUPS, TRACE_FEATURES, EvidenceRecord, Feature
from .folds import Episode
from .replay import EvidenceBroker

type Key = tuple[UUID, Feature]
type Paid = tuple[EvidenceRecord, ...]


def fallback(
    order: tuple[UUID, ...],
    added: tuple[UUID, ...],
    child: UUID | None,
    paid: Paid,
    rule: stopping.Rule,
    tail: loss.Tail,
) -> Key | None:
    """Choose the first untried channel. Keep strong CPU and complete prefixes unchanged."""
    if len(paid) < 6 or not any(r.availability == "unavailable" for r in paid):
        return None
    cpu = [r for r in paid[:6] if r.query.feature == "re1_cpu" and r.availability == "observed"]
    if any(multimodal.cpu_change(r) >= log1p(tail.weak_ratio - 1) for r in cpu):
        return None
    seen = {(r.query.service_id, r.query.feature): r for r in paid}
    if len(seen) != len(paid):
        raise ValueError("repeated channel")
    hub, relay = order[:2]
    choices: list[Key] = []
    failed = sum(
        r.query.feature in TRACE_FEATURES and r.availability == "unavailable" for r in paid
    )
    if failed >= 2:
        choices.extend((n, "latency-90") for n in (hub, *order[3:5], relay, order[2]))

    if added:
        choices.append((relay, "latency-90"))
        metric = seen.get((relay, "latency-90"))
        if metric is not None:
            median, peak = corroboration.rise(metric, tail.minimum)
            if child and (
                metric.availability == "unavailable"
                or (median >= rule.median_ratio and peak >= tail.peak_multiple)
            ):
                choices.append((child, "latency-90"))
                check = seen.get((child, "latency-90"))
                if check and corroboration.rise(check, tail.minimum)[1] >= tail.peak_multiple:
                    choices.append((child, "call-gap"))
                else:
                    choices.append((relay, "span-p90"))
            elif median >= rule.median_ratio or metric.availability == "unavailable":
                choices.append((relay, "span-p90"))
            else:
                choices.append((added[0], "call-gap"))
                gap = seen.get((added[0], "call-gap"))
                if gap and latency.burst(gap, rule):
                    choices.append((hub, "call-gap"))
        choices.extend((n, "re1_cpu") for n in added[1:])
        choices.extend((n, "call-gap") for n in (added[0], *order[3:5]))
    else:
        for n in order[3:5]:
            choices.append((n, "call-gap"))
            gap = seen.get((n, "call-gap"))
            if (
                gap
                and latency.burst(gap, rule)
                and gap.summary.after is not None
                and gap.summary.after > rule.peak_floor_ms
            ):
                choices.append((hub, "call-gap"))
                upstream = seen.get((hub, "call-gap"))
                if upstream and (
                    upstream.availability == "unavailable" or latency.burst(upstream, rule)
                ):
                    choices.extend([(hub, "latency-90"), (hub, "span-p90")])
        choices.extend([(hub, "span-p90"), (relay, "span-p90"), (hub, "latency-90")])
    return next(key for key in choices if key not in seen)


def next_query(
    order: tuple[UUID, ...],
    added: tuple[UUID, ...],
    child: UUID | None,
    paid: Paid,
    rule: stopping.Rule,
    tail: loss.Tail,
) -> Key:
    # Keep the Sprint 26 priority order intact outside the recovery branch.
    for priority in (fallback, loss.priority, corroboration.priority):
        selected = priority(order, added, child, paid, rule, tail)
        if selected is not None:
            return selected
    selected = latency.priority(order, added, paid, rule, tail.weak_ratio, tail.latency_ratio)
    if selected is not None:
        return selected
    if added:
        return coverage.next_query(
            order,
            added,
            paid,
            minimum=rule.min_trace_seconds,
            after=rule.burst_minimum_after,
            floor=rule.peak_floor_ms,
            ratio=rule.burst_ratio,
        )
    return network.next_query(
        order,
        paid,
        network=True,
        minimum=rule.min_trace_seconds,
        ratio=tail.latency_ratio,
        weak_cpu=tail.weak_ratio,
    )


def acquire(
    b: EvidenceBroker,
    group: UUID,
    fold: int,
    schedule: Schedule,
    order: tuple[UUID, ...],
    stream: BinaryIO,
    cfg: Row,
    added: tuple[UUID, ...] = (),
    child: UUID | None = None,
) -> Episode:
    nodes = b.spec.allowed_service_ids
    if (
        schedule.policy not in ("recovery", "guard", "packet", "leaf", "resource")
        or schedule.budget not in cfg["budgets"]
        or b.remaining.queries != schedule.budget
        or len(order) != len(nodes)
        or set(order) != set(nodes)
        or len(nodes) < 5
        or len(added) > 2
        or not set(added) <= set(order[5:])
        or len(set(added)) != len(added)
        or (child is not None and child not in order[2:5])
    ):
        raise ValueError("invalid recovery scope")
    b.advance(b.spec.horizon_end)
    actions = {(q.service_id, q.feature): q for q in b.available_actions()}
    rule = network_eval.stopping_rule(cfg)
    tail = network_eval.tail_rule(cfg)
    last = stopping.Check(0)
    checks = []
    for _ in range(schedule.budget):
        key = next_query(order, added, child, b.evidence, rule, tail)
        if schedule.policy in ("guard", "packet", "leaf", "resource"):
            key = guard.redirect(key, order, b.evidence, rule)
        if schedule.policy in ("packet", "leaf", "resource"):
            key = packet.redirect(key, order, added, b.evidence, rule, tail)
        if schedule.policy in ("leaf", "resource"):
            key = leaf.redirect(key, b.evidence, rule, tail)
        if schedule.policy == "resource":
            key = resource_policy.redirect(key, b.evidence, rule, tail)
        action = actions.pop(key, None)
        if action is None or b.request(action) is None:
            raise ValueError("invalid recovery purchase")
        if key[1] in (*BACKUPS, "memory"):
            if len(b.evidence) != 10 or b.remaining.queries:
                raise ValueError("backup outside terminal slot")
            last = stopping.Check(10, reason="cap")
        else:
            last = stopping.check(nodes, order[:5] + added, b.evidence, last, rule)
        checks.append(last.wire())
        if last.stop:
            break
    return tt_multimodal.finish_acquisition(
        b, group, fold, schedule, stream, tail.minimum, checks=checks
    )


def conflict(pair: tuple[UUID, UUID], paid: Paid, rule: stopping.Rule) -> bool:
    """Flag unresolved wait attribution among the two highest-ranked services."""
    for span in paid:
        caller = span.query.service_id
        if (
            caller not in pair
            or span.query.feature != "span-p90"
            or corroboration.rise(span, rule.min_trace_seconds)[0] < rule.median_ratio
        ):
            continue
        other = pair[1] if caller == pair[0] else pair[0]
        independent = tuple(r for r in paid if r != span)
        if stability.dependent_gap(independent, caller, other, rule) is not None:
            return True
    return False
