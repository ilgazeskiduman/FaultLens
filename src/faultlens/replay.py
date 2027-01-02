"""Trusted replay side. Never pass a provider or broker into scoring code."""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from statistics import median, quantiles
from threading import Lock
from time import monotonic
from typing import Literal, Protocol
from uuid import UUID

from pydantic import ValidationError

from .contracts import (
    PACKET_FEATURES,
    RE2_FEATURES,
    RESOURCE_FEATURES,
    TRACE_FEATURES,
    UNITS,
    Budget,
    Contract,
    Cost,
    DependencyEdge,
    Digest,
    DistributionSummary,
    EvidenceAction,
    EvidenceRecord,
    Feature,
    IncidentSpec,
    Sample,
    SeriesRecord,
    Source,
    Summary,
    Time,
    digest,
    encoded,
    utc,
)

TARIFF: dict[Feature, int] = {"latency": 1, "cpu": 2}


LEGACY: tuple[Feature, ...] = ("re1_cpu", "re1_mem", "re1_latency", "load", "latency-50")
PERCENTILES: tuple[Feature, ...] = ("re1_cpu", "re1_mem", "latency-90", "workload", "latency-50")
RE1_TARIFF: dict[Feature, int] = {f: 1 for f in (*LEGACY, *PERCENTILES)}
RE2_CPU: tuple[Feature, ...] = ("re1_cpu",)
TT_MULTI: tuple[Feature, ...] = ("re1_cpu", "latency-90", "span-p90")
RE2_TARIFF: dict[Feature, int] = {f: 1 for f in RESOURCE_FEATURES}
SOURCES: dict[str, Source] = {"RE1-OB": "re1-ob-v1", "RE2-OB": "re2-ob-v1", "RE2-TT": "re2-tt-v1"}


class ReplayClock:
    def __init__(self, spec: IncidentSpec):
        self._cursor = spec.alert_time_utc
        self._end = spec.horizon_end

    @property
    def cursor(self) -> datetime:
        return self._cursor

    def advance(self, to: datetime) -> None:
        if not self.cursor <= utc(to) <= self._end:
            raise ValueError("clock outside monotone incident horizon")
        self._cursor = to


class TelemetryProvider(Protocol):
    def inventory(self, incident: UUID) -> tuple[UUID, ...]: ...
    def available_actions(self, cursor: datetime) -> tuple[EvidenceAction, ...]: ...
    def estimate_cost(self, action: EvidenceAction) -> int: ...
    def query(self, action: EvidenceAction, cursor: datetime) -> tuple[Sample, ...]: ...
    def snapshot_version(self) -> Source: ...


class ReplayProvider:
    def __init__(
        self,
        spec: IncidentSpec,
        samples: tuple[Sample, ...],
        *,
        catalogue: tuple[Feature, ...] | None = None,
        calibration: bool = False,
    ):
        self._spec = spec
        self._version: Source = "synthetic-v1"
        if catalogue is not None:
            allowed = {
                "RE1-OB": (LEGACY, PERCENTILES),
                "RE2-OB": (RE2_CPU, RE2_FEATURES, PACKET_FEATURES, RESOURCE_FEATURES),
                "RE2-TT": (RE2_CPU, TT_MULTI, RE2_FEATURES, PACKET_FEATURES, RESOURCE_FEATURES),
            }
            held = "calibration" if calibration else "validation"
            allowed_split = spec.split_id == held and catalogue in (
                RE2_FEATURES,
                PACKET_FEATURES,
                RESOURCE_FEATURES,
            )
            if not (
                allowed_split or (not calibration and spec.split_id == "train")
            ) or catalogue not in allowed.get(spec.system_id, ()):
                raise ValueError("unsupported replay scope")
            self._version = SOURCES[spec.system_id]
        self._prices = TARIFF if catalogue is None else {f: 1 for f in catalogue}
        index: dict[tuple[UUID, Feature], list[Sample]] = defaultdict(list)
        for row in samples:
            if (
                row.feature not in self._prices
                or row.incident_id != spec.incident_id
                or row.service_id not in spec.allowed_service_ids
            ):
                raise ValueError("foreign sample")
            index[row.service_id, row.feature].append(row)
        for channel in index.values():
            channel.sort(key=lambda x: x.event_time)
            if len({x.event_time for x in channel}) != len(channel):
                raise ValueError("duplicate event")
        self._index = dict(index)

    def inventory(self, incident: UUID) -> tuple[UUID, ...]:
        return self._spec.allowed_service_ids if incident == self._spec.incident_id else ()

    def snapshot_version(self) -> Source:
        return self._version

    def estimate_cost(self, action: EvidenceAction) -> int:
        return self._prices.get(action.feature, 0)

    def available_actions(self, cursor: datetime) -> tuple[EvidenceAction, ...]:
        s = self._spec
        if not s.alert_time_utc < utc(cursor) <= s.horizon_end:
            return ()
        return tuple(
            EvidenceAction(
                incident_id=s.incident_id,
                service_id=service,
                feature=f,
                modality="traces" if f in TRACE_FEATURES else "metrics",
                start=s.history_start,
                end=cursor,
                estimated_credits=price,
            )
            for f, price in self._prices.items()
            if ("traces" if f in TRACE_FEATURES else "metrics") in s.permitted_modality_mask
            for service in s.allowed_service_ids
        )

    def query(self, action: EvidenceAction, cursor: datetime) -> tuple[Sample, ...]:
        if (
            action not in self.available_actions(action.end)
            or not action.end <= cursor <= self._spec.horizon_end
        ):
            raise ValueError("outside catalogue")
        rows = self._index.get((action.service_id, action.feature), [])
        return tuple(
            x
            for x in rows
            if action.start <= x.event_time < action.end and x.available_at <= cursor
        )[-action.limit :]


class Entry(Contract):
    cursor: Time
    action_id: Digest | None
    key_hash: Digest | None
    outcome: Literal["accepted", "cached", "rejected", "failed"]
    reason: str | None
    evidence_id: Digest | None
    cost: Cost
    credits_left: int
    queries_left: int


def summarize(
    rows: tuple[Sample, ...], boundary: datetime, source: Source = "synthetic-v1"
) -> Summary:
    pre = [r.value for r in rows if r.event_time < boundary]
    post = [r.value for r in rows if r.event_time >= boundary]
    center = median(pre) if pre else None
    basic = Summary(
        before_count=len(pre),
        after_count=len(post),
        before=center,
        mad=median(abs(x - center) for x in pre) if center is not None else None,
        after=median(post) if post else None,
        last_event=max((r.event_time for r in rows), default=None),
        last_arrival=max((r.available_at for r in rows), default=None),
    )

    if source == "synthetic-v1":
        return basic
    iqr = None
    if pre:
        quartiles = quantiles(pre, n=4, method="inclusive") if len(pre) > 1 else [pre[0]] * 3
        iqr = quartiles[2] - quartiles[0]
    return DistributionSummary(
        **basic.model_dump(),
        iqr=iqr,
        peak=max(post, default=None),
        before_varies=len(set(pre)) > 1,
        after_varies=len(set(post)) > 1,
    )


def make_record(
    provider: TelemetryProvider,
    q: EvidenceAction,
    cursor: datetime,
    boundary: datetime,
    rows: tuple[Sample, ...],
    cost: Cost,
    *,
    series: bool = False,
) -> EvidenceRecord:
    if (
        len(rows) > q.limit
        or any(
            r.incident_id != q.incident_id
            or r.service_id != q.service_id
            or r.feature != q.feature
            or r.unit != UNITS[q.feature]
            or not q.start <= r.event_time < q.end
            or not r.event_time <= r.available_at <= cursor
            for r in rows
        )
        or any(a.event_time >= b.event_time for a, b in zip(rows, rows[1:], strict=False))
    ):
        raise ValueError("provider violated scope")
    summary = summarize(rows, boundary, provider.snapshot_version())
    availability = "observed" if summary.before_count and summary.after_count else "unavailable"
    payload: dict[str, object] = {
        "unit": UNITS[q.feature],
        "availability": availability,
        "summary": summary.wire(),
    }
    if series:
        if any((r.event_time - q.start).microseconds for r in rows):
            raise ValueError("fractional series timestamp")
        payload["points"] = (
            [(int((r.event_time - q.start).total_seconds()), r.value) for r in rows]
            if availability == "observed"
            else []
        )
    body = {
        "action_id": q.action_id,
        "query": q.wire(),
        "source": provider.snapshot_version(),
        "eligible_horizon": cursor.isoformat().replace("+00:00", "Z"),
        "provenance_hash": digest([r.wire() for r in rows]),
        "cost": {**cost.wire(), "returned_bytes": len(encoded(payload))},
        **payload,
    }
    schema = SeriesRecord if series else EvidenceRecord
    return schema.model_validate_json(encoded({**body, "evidence_id": digest(body)}))


class EvidenceBroker:
    def __init__(
        self,
        spec: IncidentSpec,
        provider: TelemetryProvider,
        graph: tuple[DependencyEdge, ...] = (),
        now: Callable[[], float] = monotonic,
        *,
        series: bool = False,
    ):
        if series and (
            spec.split_id != "train" or provider.snapshot_version() != SOURCES.get(spec.system_id)
        ):
            raise ValueError("unsupported series scope")
        self._series = series
        if provider.inventory(spec.incident_id) != spec.allowed_service_ids:
            raise ValueError("wrong inventory")
        if any(
            spec.topology_source != "observed"
            or e.caller not in spec.allowed_service_ids
            or e.callee not in spec.allowed_service_ids
            or e.end > spec.alert_time_utc
            or e.start < spec.history_start
            for e in graph
        ):
            raise ValueError("out-of-scope topology")
        self.spec = spec
        self.graph = graph
        self._clock = ReplayClock(spec)
        self._provider = provider
        self._tariff = TARIFF if provider.snapshot_version() == "synthetic-v1" else RE1_TARIFF
        if provider.snapshot_version() in ("re2-tt-v1", "re2-ob-v1"):
            self._tariff = RE2_TARIFF
        self._lock = Lock()
        self._cache: dict[str, EvidenceRecord] = {}
        self._keys: dict[str, str] = {}
        self._failures: dict[str, str] = {}
        self._ledger: list[Entry] = []
        self._timings: list[float] = []
        self._remaining = spec.budget_vector
        self._now = now
        self._deadline = now() + self._remaining.wall_ms / 1000

    @property
    def cursor(self) -> datetime:
        return self._clock.cursor

    def advance(self, to: datetime) -> None:
        with self._lock:
            self._clock.advance(to)

    @property
    def ledger(self) -> tuple[Entry, ...]:
        return tuple(self._ledger)

    @property
    def timings_ms(self) -> tuple[float, ...]:
        return tuple(self._timings)

    @property
    def evidence(self) -> tuple[EvidenceRecord, ...]:
        return tuple(self._cache.values())

    @property
    def remaining(self) -> Budget:
        return self._remaining

    @property
    def total(self) -> Cost:
        costs = [x.cost for x in self.ledger]
        return Cost(
            credits=sum(c.credits for c in costs),
            queries=sum(c.queries for c in costs),
            raw_bytes=sum(c.raw_bytes for c in costs),
            returned_bytes=sum(c.returned_bytes for c in costs),
        )

    def _deny(self, q: EvidenceAction) -> str | None:
        s = self.spec
        if q.incident_id != s.incident_id:
            return "incident"
        if q.service_id not in s.allowed_service_ids:
            return "service"
        expected = "traces" if q.feature in TRACE_FEATURES else "metrics"
        if q.modality != expected or q.modality not in s.permitted_modality_mask:
            return "modality"
        if q.start != s.history_start or not s.alert_time_utc < q.end <= self.cursor:
            return "window"
        if (
            q.feature not in self._tariff
            or (self._series and q.feature not in ("re1_cpu", "re1_mem"))
            or q.limit != 64
            or q.estimated_credits != self._tariff[q.feature]
            or self._provider.estimate_cost(q) != self._tariff[q.feature]
        ):
            return "catalogue"
        if self._now() >= self._deadline:
            return "deadline"
        if q.action_id in self._cache:
            return None
        if q.action_id in self._failures:
            return "previous_failure"
        if self.remaining.queries < 1 or self.remaining.credits < self._tariff[q.feature]:
            return "budget"
        return None

    def available_actions(self) -> tuple[EvidenceAction, ...]:
        with self._lock:
            return tuple(
                q
                for q in self._provider.available_actions(self.cursor)
                if q.action_id not in self._cache and self._deny(q) is None
            )

    def request(self, action: object, key: UUID | None = None) -> EvidenceRecord | None:
        with self._lock:
            started = self._now()
            key_hash = digest(str(key)) if key is not None else None
            aid = None

            def finish(
                outcome: Literal["accepted", "cached", "rejected", "failed"],
                reason: str | None = None,
                record: EvidenceRecord | None = None,
                cost: Cost | None = None,
            ) -> EvidenceRecord | None:
                self._ledger.append(
                    Entry(
                        cursor=self.cursor,
                        action_id=aid,
                        key_hash=key_hash,
                        outcome=outcome,
                        reason=reason,
                        evidence_id=record.evidence_id if record else None,
                        cost=cost or Cost(),
                        credits_left=self.remaining.credits,
                        queries_left=self.remaining.queries,
                    )
                )
                self._timings.append((self._now() - started) * 1000)
                return record

            try:
                q = EvidenceAction.model_validate(action)
            except ValidationError:
                return finish("rejected", "schema")
            aid = q.action_id
            if key_hash is not None and self._keys.setdefault(key_hash, aid) != aid:
                return finish("rejected", "key_conflict")
            if reason := self._deny(q):
                return finish("rejected", reason)
            if aid in self._cache:
                return finish("cached", record=self._cache[aid])

            # Reserve before dispatch. A failed acquisition also consumes its slot.
            price = self._tariff[q.feature]
            self._remaining = self.remaining.model_copy(
                update={
                    "credits": self.remaining.credits - price,
                    "queries": self.remaining.queries - 1,
                }
            )
            cost = Cost(credits=price, queries=1)
            try:
                rows = self._provider.query(q, self.cursor)
                cost = Cost(
                    credits=price, queries=1, raw_bytes=sum(len(encoded(r.wire())) for r in rows)
                )
                record = make_record(
                    self._provider,
                    q,
                    self.cursor,
                    self.spec.alert_time_utc,
                    rows,
                    cost,
                    series=self._series,
                )
            except Exception:
                self._failures[aid] = "provider"
                return finish("failed", "provider", cost=cost)
            if self._now() >= self._deadline:
                self._failures[aid] = "timeout"
                return finish("failed", "timeout", cost=cost)
            self._cache[aid] = record
            return finish("accepted", record=record, cost=record.cost)
