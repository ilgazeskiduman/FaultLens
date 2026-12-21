import hashlib
import json
from collections import Counter
from pathlib import Path
from uuid import UUID

import pytest

from faultlens.contracts import encoded
from faultlens.re1 import SPLIT_HASH, assignments, parse, pinned_archive, seal

CONFIG = Path("configs/re1-ob.json")


def test_parser_sanitizes_and_preserves_zero() -> None:
    data, stats, mapping, ts = parse(
        b"time,secret_cpu,time\n1685200588,0,1685200588\n1685200589,,1685200589\n"
    )
    assert b"secret" not in data and str(UUID(mapping["secret"])).encode() in data
    assert b",0.0\n" in data and data.endswith(b",\n")
    assert stats["missing_cells"] == 1 and ts[1] - ts[0] == 1


@pytest.mark.parametrize(
    "bad",
    [
        b"time,a_cpu,time\n1685200588,0,1685200589",
        b"time,a_cpu\n1685200588000,0",
        b"time,a_cpu\n1685200588,inf",
        b"time,a_cpu\n1685200588,1\n1685200587,0",
        b"time,a_cpu\n1685200588,1\n1685200590,0",
        b"time,a_cpu,a_cpu\n1685200588,0,0",
        b"time,inject_time\n1685200588,0",
        b"time,a_mem\n1685200588",
        b"time,a_error\n",
        b"",
    ],
)
def test_invalid_input(bad: bytes) -> None:
    with pytest.raises(ValueError):
        parse(bad)


def test_frozen_group_split() -> None:
    cfg = json.loads(CONFIG.read_bytes())
    files = [
        f"RE1-OB/{s}_{f}/{r}/{k}"
        for s in (
            "adservice",
            "cartservice",
            "checkoutservice",
            "currencyservice",
            "productcatalogservice",
        )
        for f in ("cpu", "delay", "disk", "loss", "mem")
        for r in range(1, 6)
        for k in ("data.csv", "inject_time.txt")
    ]
    cases = assignments(files, cfg["rotations"])
    assert cases == assignments(files[::-1], cfg["rotations"])
    assert len({c.incident for c in cases}) == 125
    assert len({(c.group, c.split) for c in cases}) == 25
    assert Counter(c.split for c in cases) == dict(train=75, validation=20, calibration=20, test=10)
    assert len([c for c in cases if c.pilot and c.split == "train"]) == 10
    split = [
        {"incident_id": str(c.incident), "group": str(c.group), "split": c.split} for c in cases
    ]
    assert hashlib.sha256(encoded(split) + b"\n").hexdigest() == SPLIT_HASH
    for invalid in (files[:-1], files + ["../data.csv"], files + [files[0]]):
        with pytest.raises(ValueError):
            assignments(invalid, cfg["rotations"])


def test_seal_detects_drift(tmp_path: Path) -> None:
    path = tmp_path / "sealed.json"
    seal(path, ["a"])
    seal(path, ["a"])
    with pytest.raises(ValueError):
        seal(path, ["b"])


def test_corruption_rejected_before_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "configs").mkdir()
    (tmp_path / CONFIG).write_bytes(CONFIG.read_bytes())
    (tmp_path / "data/raw").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError):
        pinned_archive(False)
    Path("data/raw/RE1-OB.zip").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="checksum"):
        pinned_archive(False)
