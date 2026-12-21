"""Four synthetic services with a pre-alert observed call graph."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from .contracts import UNITS, Budget, DependencyEdge, Feature, IncidentSpec, Sample
from .replay import EvidenceBroker, ReplayProvider

CASE = UUID("6987fff7-1976-4e72-91cf-1da844fc1926")
SERVICES = tuple(
    map(
        UUID,
        (
            "7e312553-5d21-47d6-a316-29809200fd87",
            "22fe8d65-282e-496b-a78d-21c09c02294a",
            "36cd9300-f7ce-483e-a00b-33e999c50b7a",
            "e5fc03f1-b936-4f52-9aa9-42063241971d",
        ),
    )
)
ALERT = datetime(2025, 1, 1, 12, tzinfo=UTC)


def fixture(credits: int = 8, queries: int = 8, empty: bool = False) -> EvidenceBroker:
    spec = IncidentSpec(
        incident_id=CASE,
        system_id="synthetic",
        allowed_service_ids=SERVICES,
        history_start=ALERT - timedelta(seconds=8),
        alert_time_utc=ALERT,
        horizon_end=ALERT + timedelta(seconds=6),
        permitted_modality_mask=("metrics",),
        topology_source="observed",
        split_id="demo",
        budget_vector=Budget(credits=credits, queries=queries),
    )
    edges = tuple(
        DependencyEdge(
            caller=SERVICES[a],
            callee=SERVICES[b],
            start=spec.history_start,
            end=ALERT - timedelta(seconds=1),
            count=20,
            observed=True,
        )
        for a, b in ((0, 1), (1, 2), (0, 3))
    )
    rows = []
    features: tuple[Feature, ...] = ("latency", "cpu")
    for i, sid in enumerate(SERVICES):
        for f in features:
            if empty or (i == 3 and f == "cpu"):
                continue
            for t in range(-8, 6):
                event = ALERT + timedelta(seconds=t)
                noise = (t % 3) - 1
                latency = 20 + noise + ((6, 10, 25, 0)[i] if t >= (2, 1, 0, 0)[i] else 0)
                cpu = 0.25 + noise * 0.01 + (0.6 if i == 2 and t >= 0 else 0)
                rows.append(
                    Sample(
                        incident_id=CASE,
                        service_id=sid,
                        feature=f,
                        unit=UNITS[f],
                        value=float(latency) if f == "latency" else cpu,
                        event_time=event,
                        available_at=event,
                    )
                )
    return EvidenceBroker(spec, ReplayProvider(spec, tuple(rows)), edges)
