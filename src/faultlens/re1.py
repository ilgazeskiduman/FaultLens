"""Trusted RE1-OB ingestion only. Never extract archive paths or read test payloads."""

import csv
import hashlib
import io
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import urlopen
from uuid import UUID, uuid5
from zipfile import ZipFile

from .contracts import encoded
from .evaluation import GroundTruth
from .report import sha, write_json

CONFIG_HASH = "9cc6d403d829b0114b6563eaff2fc1ae7fb70485fed1f98dbbf9a1abad033aa3"
SPLIT_HASH = "2a01f3f53afa04d5c439976635ad1764d3b6cbeb0da7616b7b67083b3ef38476"
URL = "https://zenodo.org/api/records/14590730/files/RE1-OB.zip/content"
NS = UUID("16a5fa58-c33b-4204-841b-4b74d0dd8805")
FEATURES = {"cpu", "mem", "workload", "load", "error", "latency", "latency-50", "latency-90"}


def opaque(kind: str, key: str) -> UUID:
    return uuid5(NS, kind + "/" + key)


@dataclass(frozen=True)
class Case:
    incident: UUID
    group: UUID
    split: str
    folder: str
    service: str
    fault: str
    pilot: bool


def assignments(names: list[str], rotations: list[list[str]]) -> list[Case]:
    files = [n for n in names if not n.endswith("/")]
    if len(set(files)) != len(files) or any(
        not re.fullmatch(
            r"RE1-OB/[a-z]+_(?:cpu|delay|disk|loss|mem)/[1-5]/(?:data\.csv|inject_time\.txt)", n
        )
        for n in files
    ):
        raise ValueError("unexpected or duplicate member")
    groups = {n.split("/")[1] for n in files}
    services = sorted({g.split("_")[0] for g in groups})
    faults = sorted({g.split("_")[1] for g in groups})
    if len(services) != 5 or len(faults) != 5:
        raise ValueError("configuration drift")
    cases = []
    for i, s in enumerate(services):
        for j, f in enumerate(faults):
            col = (j - i) % 5
            group = opaque("group", f"{i}/{j}")
            for r in range(1, 6):
                folder = f"RE1-OB/{s}_{f}/{r}/"
                if any(folder + k not in files for k in ("data.csv", "inject_time.txt")):
                    raise ValueError("incomplete configuration")
                split = rotations[i][col]
                selected = col == 0 and r <= 2
                if selected and split != "train":
                    raise ValueError("non-training pilot")
                cases.append(Case(opaque("case", folder), group, split, folder, s, f, selected))
    return sorted(cases, key=lambda c: c.incident)


def parse(metrics: bytes) -> tuple[bytes, dict[str, object], dict[str, str], list[int]]:
    rows = csv.reader(io.StringIO(metrics.decode("utf-8-sig")), strict=True)
    header = next(rows, [])
    times = [i for i, k in enumerate(header) if k == "time"]
    if not times or len(times) > 2:
        raise ValueError("invalid time columns")
    labels = []
    mapping = {}
    channels: Counter[str] = Counter()
    for name in header:
        if name == "time":
            continue
        service, sep, feature = name.partition("_")
        if not sep or not re.fullmatch("[A-Za-z0-9-]+", service) or feature not in FEATURES:
            raise ValueError("unknown metric header")
        mapping[service] = str(opaque("service", service))
        channels[feature] += 1
        labels.append(mapping[service] + "_" + feature)
    if not labels or len(set(labels)) != len(labels):
        raise ValueError("empty or duplicate channels")
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["event_time_utc", *labels])
    stamps: list[int] = []
    missing = 0
    for row in rows:
        if len(row) != len(header) or len({row[i] for i in times}) != 1:
            raise ValueError("ragged row or conflicting time columns")
        t = int(row[times[0]])
        if not 1_500_000_000 <= t < 2_000_000_000 or (stamps and t - stamps[-1] != 1):
            raise ValueError("expected consecutive Unix seconds")
        stamps.append(t)
        values = []
        for k, v in enumerate(row):
            if k in times:
                continue
            if v.lower() in ("", "nan", "null"):
                values.append("")
                missing += 1
            elif not math.isfinite(float(v)):
                raise ValueError("non-finite metric")
            else:
                values.append(str(float(v)))
        writer.writerow([datetime.fromtimestamp(t, UTC).isoformat(), *values])
    if not stamps:
        raise ValueError("empty case")
    stats: dict[str, object] = {
        "rows": len(stamps),
        "time_columns": len(times),
        "metric_columns": len(labels),
        "series_prefixes": len(mapping),
        "channels": dict(channels),
        "missing_cells": missing,
        "metric_cells": len(stamps) * len(labels),
    }
    return output.getvalue().encode(), stats, mapping, stamps


def pinned_archive(fetch: bool) -> tuple[bytes, list[list[str]]]:
    config = Path("configs/re1-ob.json").read_text(encoding="utf8").encode()
    if hashlib.sha256(config).hexdigest() != CONFIG_HASH:
        raise ValueError("protocol changed")
    cfg = json.loads(config)
    path = Path("data/raw/RE1-OB.zip")
    if path.exists():
        raw = path.read_bytes()
    elif fetch:
        with urlopen(URL, timeout=120) as response:
            raw = response.read(cfg["size"] + 1)
    else:
        raise FileNotFoundError("run faultlens audit --fetch to acquire the pinned archive")
    if (
        len(raw) != cfg["size"]
        or hashlib.sha256(raw).hexdigest() != cfg["sha256"]
        or hashlib.md5(raw, usedforsecurity=False).hexdigest() != cfg["md5"]
    ):
        raise ValueError("archive checksum mismatch")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    return raw, cfg["rotations"]


def seal(path: Path, value: object) -> None:
    content = encoded(value) + b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError("sealed metadata differs")
    else:
        with path.open("xb") as stream:
            stream.write(content)


def verified_cases(names: list[str], rotations: list[list[str]], out: Path) -> list[Case]:
    cases = assignments(names, rotations)
    split = [
        {"incident_id": str(c.incident), "group": str(c.group), "split": c.split} for c in cases
    ]
    if hashlib.sha256(encoded(split) + b"\n").hexdigest() != SPLIT_HASH:
        raise ValueError("split drift")
    seal(out / "splits.json", split)
    return cases


def pilot(fetch: bool = False) -> dict[str, object]:
    raw, rotations = pinned_archive(fetch)
    out = Path("artifacts/re1")
    protected = Path("data/evaluator/re1")
    with ZipFile(io.BytesIO(raw)) as z:
        cases = verified_cases(z.namelist(), rotations, out)
        stats = []
        truth = []
        mapping = {}
        covered = 0
        for case in cases:
            if not case.pilot or case.split != "train":
                continue
            content, counts, services, ts = parse(z.read(case.folder + "data.csv"))
            t = int(z.read(case.folder + "inject_time.txt"))
            if not ts[0] < t < ts[-1]:
                raise ValueError("injection outside observed seconds")
            if case.service in services:
                covered += 1
            mapping.update(services)
            truth.append(
                GroundTruth(
                    incident_id=case.incident,
                    service_id=opaque("service", case.service),
                    fault_type=case.fault,
                    injection_time=datetime.fromtimestamp(t, UTC),
                ).wire()
            )
            destination = Path("data/staging/re1") / f"{case.incident}.csv"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            stats.append({"incident_id": str(case.incident), "sha256": sha(destination), **counts})
        seal(protected / "truth.json", truth)
        seal(protected / "services.json", mapping)
    report: dict[str, object] = {
        "dataset": "RE1-OB",
        "parser": "re1-v1",
        "license": "CC-BY-4.0",
        "archive_sha256": hashlib.sha256(raw).hexdigest(),
        "config_sha256": CONFIG_HASH,
        "split_sha256": sha(out / "splits.json"),
        "cases": len(cases),
        "groups": len({c.group for c in cases}),
        "split_counts": dict(Counter(c.split for c in cases)),
        "training_pilot": len(stats),
        "files_per_case": ["data.csv", "inject_time.txt"],
        "modalities": ["metrics"],
        "cadence_seconds": 1,
        "unit": "Unix seconds UTC",
        "metric_units": "unverified source scales",
        "root_prefix_present": covered,
        "audit": stats,
    }
    write_json(out / "audit.json", report)
    return {k: v for k, v in report.items() if k != "audit"}
