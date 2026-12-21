"""Trusted window adapter for the frozen Online Boutique training split."""

import csv
import io
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

from .contracts import UNITS, Budget, Feature, IncidentSpec, Sample
from .re1 import Case, opaque, pinned_archive, verified_cases
from .replay import LEGACY, PERCENTILES, EvidenceBroker, ReplayProvider

# Exact application names, independent of the injected-service subset.
SERVICES = (
    "adservice",
    "cartservice",
    "checkoutservice",
    "currencyservice",
    "emailservice",
    "frontend",
    "paymentservice",
    "productcatalogservice",
    "recommendationservice",
    "shippingservice",
)
INVENTORY = tuple(opaque("service", name) for name in SERVICES)
HALF = 32
CHANNELS: dict[str, Feature] = {
    "cpu": "re1_cpu",
    "mem": "re1_mem",
    "latency": "re1_latency",
    "latency-90": "latency-90",
    "latency-50": "latency-50",
    "load": "load",
    "workload": "workload",
}


@dataclass(frozen=True)
class Window:
    incident: UUID
    boundary: datetime
    catalogue: tuple[Feature, ...]
    samples: tuple[Sample, ...]
    blank_clock: int
    divergent_clock: int

    def broker(self, credits: int, *, series: bool = False) -> EvidenceBroker:
        spec = IncidentSpec(
            incident_id=self.incident,
            system_id="RE1-OB",
            history_start=self.boundary - timedelta(seconds=HALF),
            alert_time_utc=self.boundary,
            horizon_end=self.boundary + timedelta(seconds=HALF),
            allowed_service_ids=INVENTORY,
            permitted_modality_mask=("metrics",),
            topology_source="unknown",
            split_id="train",
            budget_vector=Budget(credits=credits, queries=credits),
        )
        return EvidenceBroker(
            spec, ReplayProvider(spec, self.samples, catalogue=self.catalogue), series=series
        )


def seconds(value: str) -> int:
    if not re.fullmatch(r"[0-9]{10}(?:\.0+)?", value):
        raise ValueError("expected integral Unix seconds")
    return int(value.partition(".")[0])


def window(incident: UUID, onset: int, metrics: bytes) -> Window:
    reader = csv.reader(io.StringIO(metrics.decode("utf-8-sig")), strict=True)
    header = next(reader, [])
    clocks = [i for i, v in enumerate(header) if v == "time"]
    if not clocks or clocks[0] != 0 or len(clocks) > 2:
        raise ValueError("unknown clock layout")
    # No joining by row number. All fields following a second clock are excluded.
    stop = clocks[1] if len(clocks) == 2 else len(header)
    cols: dict[tuple[UUID, Feature], int] = {}
    for i, key in enumerate(header[1:stop], 1):
        name, _, channel = key.partition("_")
        if name not in SERVICES or channel not in CHANNELS:
            continue
        pair = (opaque("service", name), CHANNELS[channel])
        if pair in cols:
            raise ValueError("duplicate channel")
        cols[pair] = i
    features = {f for _, f in cols}
    catalogue = LEGACY if "re1_latency" in features else PERCENTILES
    if not cols or not features.issubset(catalogue):
        raise ValueError("unexpected channel layout")
    rows = []
    previous = None
    blank = divergent = 0
    for row in reader:
        if len(row) != len(header):
            raise ValueError("ragged metrics")
        if not row[0]:
            blank += 1
            continue
        t = seconds(row[0])
        if previous is not None and t <= previous:
            raise ValueError("out-of-order time")
        previous = t
        if stop < len(header) and (not row[stop] or seconds(row[stop]) != t):
            divergent += 1
        if not onset - HALF <= t < onset + HALF:
            continue
        at = datetime.fromtimestamp(t, UTC)
        for (sid, f), index in cols.items():
            raw = row[index]
            if raw.lower() in ("", "nan", "null"):
                continue
            value = float(raw)
            if not math.isfinite(value) or value < 0:
                raise ValueError("invalid metric")
            rows.append(
                Sample(
                    incident_id=incident,
                    service_id=sid,
                    feature=f,
                    unit=UNITS[f],
                    value=value / 1e6 if f == "re1_mem" else value,
                    event_time=at,
                    available_at=at,
                )
            )
    return Window(
        incident, datetime.fromtimestamp(onset, UTC), catalogue, tuple(rows), blank, divergent
    )


def training_windows() -> Iterator[tuple[Case, Window]]:
    raw, rotations = pinned_archive(False)
    with ZipFile(io.BytesIO(raw)) as z:
        cases = verified_cases(z.namelist(), rotations, Path("artifacts/re1"))
        for case in cases:
            if case.split != "train":
                continue
            onset = seconds(z.read(case.folder + "inject_time.txt").decode().strip())
            yield case, window(case.incident, onset, z.read(case.folder + "data.csv"))
