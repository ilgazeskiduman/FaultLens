"""Immutable wire types for one incident. Truth lives in evaluation only."""

import hashlib
import json
from datetime import datetime, timedelta
from math import isclose
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


def utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError("explicit UTC required")
    return value


Time = Annotated[datetime, AfterValidator(utc)]
Count = Annotated[int, Field(ge=0)]
Ratio = Annotated[float, Field(ge=0, le=1)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Mode = Literal["metrics", "logs", "traces"]
Feature = Literal[
    "latency",
    "cpu",
    "re1_cpu",
    "re1_mem",
    "latency-90",
    "latency-50",
    "re1_latency",
    "load",
    "workload",
    "span-p90",
    "call-gap",
    "socket",
    "memory",
]
Unit = Literal["ms", "ratio", "MB", "source"]
Source = Literal["synthetic-v1", "re1-ob-v1", "re2-ob-v1", "re2-tt-v1"]
UNITS: dict[Feature, Unit] = {
    "latency": "ms",
    "cpu": "ratio",
    "re1_mem": "MB",
    "re1_cpu": "source",
    "latency-90": "source",
    "latency-50": "source",
    "re1_latency": "source",
    "load": "source",
    "workload": "source",
    "span-p90": "ms",
    "call-gap": "ms",
    "socket": "source",
    "memory": "source",
}


TRACE_FEATURES: tuple[Feature, ...] = ("span-p90", "call-gap")
RE2_FEATURES: tuple[Feature, ...] = ("re1_cpu", "latency-90", *TRACE_FEATURES)
BACKUPS: tuple[Feature, ...] = ("socket", "workload")
PACKET_FEATURES: tuple[Feature, ...] = (*RE2_FEATURES, *BACKUPS)
RESOURCE_FEATURES: tuple[Feature, ...] = (*PACKET_FEATURES, "memory")


def encoded(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data: object) -> str:
    return hashlib.sha256(encoded(data)).hexdigest()


class Contract(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", strict=True, allow_inf_nan=False, revalidate_instances="always"
    )

    def wire(self) -> dict[str, object]:
        return self.model_dump(mode="json")


class Budget(Contract):
    credits: Count
    queries: Count
    tokens: Count = 0
    wall_ms: Count = 5000


class IncidentSpec(Contract):
    incident_id: UUID
    system_id: str
    history_start: Time
    alert_time_utc: Time
    horizon_end: Time
    allowed_service_ids: tuple[UUID, ...] = Field(min_length=1)
    permitted_modality_mask: tuple[Mode, ...]
    budget_vector: Budget
    topology_source: Literal["observed", "unknown"]
    split_id: str

    @model_validator(mode="after")
    def scope(self) -> Self:
        if not self.history_start < self.alert_time_utc < self.horizon_end:
            raise ValueError("invalid incident interval")
        if len(set(self.allowed_service_ids)) != len(self.allowed_service_ids):
            raise ValueError("duplicate service")
        return self


class Measurement(Contract):
    feature: Feature
    unit: Unit
    value: float = Field(ge=0, le=1e12)

    @model_validator(mode="after")
    def scale(self) -> Self:
        if self.unit != UNITS[self.feature] or (self.unit == "ratio" and self.value > 1):
            raise ValueError("invalid metric scale")
        return self


class Sample(Measurement):
    incident_id: UUID
    service_id: UUID
    event_time: Time
    available_at: Time

    @model_validator(mode="after")
    def arrived(self) -> Self:
        if self.available_at < self.event_time:
            raise ValueError("arrival predates event")
        return self


class ServiceNode(Contract):
    service_id: UUID
    namespace: str
    kind: str
    features: tuple[Measurement, ...] = ()
    unavailable: tuple[Feature, ...] = ()
    age_seconds: Count | None = None
    resource_cores: Count | None = None

    @model_validator(mode="after")
    def masks(self) -> Self:
        if any(x.feature in self.unavailable for x in self.features):
            raise ValueError("inconsistent masks")
        return self


class DependencyEdge(Contract):
    caller: UUID
    callee: UUID
    count: Count | None = None
    latency_p95_ms: float | None = Field(default=None, ge=0)
    error_rate: Ratio | None = None
    start: Time
    end: Time
    observed: bool

    @model_validator(mode="after")
    def support(self) -> Self:
        if self.start > self.end or self.observed != (self.count is not None):
            raise ValueError("edge support")
        if not self.observed and (self.error_rate is not None or self.latency_p95_ms is not None):
            raise ValueError("unknown edge cannot carry summaries")
        return self


class EvidenceAction(Contract):
    incident_id: UUID
    service_id: UUID
    modality: Mode = "metrics"
    template: Literal["robust_summary"] = "robust_summary"
    feature: Feature
    start: Time
    end: Time
    granularity_s: Literal[1] = 1
    limit: int = Field(default=64, ge=1, le=64)
    estimated_credits: int = Field(ge=1, le=2)

    @model_validator(mode="after")
    def interval(self) -> Self:
        if self.start >= self.end:
            raise ValueError("empty or reversed window")
        return self

    @property
    def action_id(self) -> str:
        return digest(self.wire())


class Summary(Contract):
    before_count: Count
    after_count: Count
    before: float | None
    mad: float | None
    after: float | None
    last_event: Time | None
    last_arrival: Time | None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.before_count > 0) != (self.before is not None) or (self.before is None) != (
            self.mad is None
        ):
            raise ValueError("reference mask")
        if (self.after_count > 0) != (self.after is not None):
            raise ValueError("current mask")
        for t in (self.last_event, self.last_arrival):
            if bool(self.before_count + self.after_count) != (t is not None):
                raise ValueError("timestamp mask")
        return self


class DistributionSummary(Summary):
    """Additional statistics for the paired RE1 comparison."""

    iqr: float | None = Field(ge=0)
    peak: float | None = Field(ge=0)
    before_varies: bool
    after_varies: bool

    @model_validator(mode="after")
    def distribution(self) -> Self:
        if (self.before is None) != (self.iqr is None) or (self.after is None) != (
            self.peak is None
        ):
            raise ValueError("distribution mask")
        if self.peak is not None and self.after is not None and self.peak < self.after:
            raise ValueError("peak below median")
        if (self.before_varies and self.before_count < 2) or (
            self.after_varies and self.after_count < 2
        ):
            raise ValueError("invalid variation flag")
        return self


class Cost(Contract):
    credits: Count = 0
    queries: Count = 0
    raw_bytes: Count = 0
    returned_bytes: Count = 0
    tokens: Count = 0
    # Timing is recorded separately so content IDs are reproducible.
    wall_ms: float | None = Field(default=None, ge=0)


class EvidenceRecord(Contract):
    evidence_id: Digest
    provenance_hash: Digest
    source: Source
    action_id: Digest
    query: EvidenceAction
    eligible_horizon: Time
    availability: Literal["observed", "unavailable"]
    unit: Unit
    summary: DistributionSummary | Summary
    cost: Cost

    @model_validator(mode="after")
    def verify(self) -> Self:
        q, s = self.query, self.summary
        if (
            self.unit != UNITS[q.feature]
            or self.action_id != q.action_id
            or q.end > self.eligible_horizon
        ):
            raise ValueError("scope or unit mismatch")
        real = self.source != "synthetic-v1"
        if q.modality != ("traces" if q.feature in TRACE_FEATURES else "metrics"):
            raise ValueError("wrong evidence modality")
        if q.feature in TRACE_FEATURES and self.source not in ("re2-tt-v1", "re2-ob-v1"):
            raise ValueError("unsupported span source")
        if q.feature in ("socket", "memory") and self.source not in ("re2-ob-v1", "re2-tt-v1"):
            raise ValueError("unsupported resource source")
        if self.source in ("re2-ob-v1", "re2-tt-v1") and q.feature not in RESOURCE_FEATURES:
            raise ValueError("unsupported RE2 channel")
        if real != isinstance(s, DistributionSummary) or real != (
            q.feature not in ("latency", "cpu")
        ):
            raise ValueError("source and summary disagree")
        if (self.availability == "observed") != bool(s.before_count and s.after_count):
            raise ValueError("availability mismatch")
        if s.before_count + s.after_count > q.limit:
            raise ValueError("query limit exceeded")
        if s.last_event is not None and not (
            q.start <= s.last_event < q.end
            and s.last_arrival is not None
            and s.last_event <= s.last_arrival <= self.eligible_horizon
        ):
            raise ValueError("future evidence")
        for v in (s.before, s.after, s.mad):
            if v is not None:
                Measurement(feature=q.feature, unit=self.unit, value=v)
        if self.evidence_id != digest(self.model_dump(mode="json", exclude={"evidence_id"})):
            raise ValueError("evidence hash mismatch")
        return self


class SeriesRecord(EvidenceRecord):
    """Training replay extension. Offsets are integral seconds from the query start."""

    points: tuple[tuple[Count, Annotated[float, Field(ge=0)]], ...]

    @model_validator(mode="after")
    def check_points(self) -> Self:
        offsets = [t for t, _ in self.points]
        span = (self.query.end - self.query.start).total_seconds()
        expected = self.summary.before_count + self.summary.after_count
        if (
            self.source == "synthetic-v1"
            or self.query.feature not in ("re1_cpu", "re1_mem")
            or len(offsets) != (expected if self.availability == "observed" else 0)
            or offsets != sorted(set(offsets))
            or any(t >= span for t in offsets)
        ):
            raise ValueError("invalid series payload")
        return self


class Score(Contract):
    service_id: UUID
    logit: float
    probability: Ratio


class DiagnosisState(Contract):
    evidence_ids: tuple[Digest, ...]
    observed: tuple[tuple[UUID, Feature], ...]
    unavailable: tuple[tuple[UUID, Feature], ...]
    cursor: Time
    graph: tuple[DependencyEdge, ...]
    scores: tuple[Score, ...]
    budget_remaining: Budget
    previous_action_ids: tuple[Digest, ...]
    tool_errors: tuple[str, ...]
    hypotheses: tuple[UUID, ...] = ()


class Observation(Measurement):
    service_id: UUID
    evidence_id: Digest


class Diagnosis(Contract):
    incident_id: UUID
    status: Literal["diagnosed", "candidate_set", "abstain"]
    ranking: tuple[Score, ...]
    prediction_set: tuple[UUID, ...]
    observations: tuple[Observation, ...]
    inferences: tuple[str, ...]
    limitations: tuple[str, ...]
    cost: Cost
    model_version: str
    policy_version: str
    prompt_version: None = None
    audit_hash: Digest

    @model_validator(mode="after")
    def decision(self) -> Self:
        ids = {s.service_id for s in self.ranking}
        if self.ranking and (
            not isclose(sum(s.probability for s in self.ranking), 1)
            or len(ids) != len(self.ranking)
        ):
            raise ValueError("invalid ranking")
        if not set(self.prediction_set) <= ids or (self.status == "abstain") != (
            not self.prediction_set
        ):
            raise ValueError("invalid candidates")
        if self.status == "diagnosed" and len(self.prediction_set) != 1:
            raise ValueError("singleton required")
        if self.prediction_set and not self.observations:
            raise ValueError("unsupported prediction")
        return self
