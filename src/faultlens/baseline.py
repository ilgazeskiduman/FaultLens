"""Pure selection and scoring functions. No file, broker or evaluator handles."""

from math import exp, log1p
from random import Random
from typing import Literal, NamedTuple
from uuid import UUID

from .contracts import Feature, Score, Unit

Policy = Literal["fixed", "random"]


class Signal(NamedTuple):
    service_id: UUID
    unit: Unit
    before: float
    after: float
    mad: float


def choose(features: tuple[Feature, ...], policy: Policy, rng: Random) -> int:
    if policy not in ("fixed", "random"):
        raise ValueError("unknown policy")
    if "latency" in features:
        return features.index("latency")
    return 0 if policy == "fixed" else rng.randrange(len(features))


def rank(services: tuple[UUID, ...], evidence: tuple[Signal, ...]) -> tuple[Score, ...]:
    """Largest robust median shift per service, compressed to a log score."""
    scores = {sid: 0.0 for sid in services}
    for s in evidence:
        floor = 1.0 if s.unit == "ms" else 0.01
        shift = abs(s.after - s.before) / max(1.4826 * s.mad, floor)
        sid = s.service_id
        scores[sid] = max(scores[sid], log1p(shift))
    if not any(scores.values()):
        return ()
    total = sum(exp(x) for x in scores.values())
    return tuple(
        Score(service_id=sid, logit=v, probability=exp(v) / total)
        for sid, v in sorted(scores.items(), key=lambda pair: -pair[1])
    )
