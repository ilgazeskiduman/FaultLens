"""Pure service rankers. Inputs exclude identifiers for cases, groups and evidence."""

from math import copysign, exp, log1p
from typing import Literal, NamedTuple
from uuid import UUID

from .contracts import Score

Method = Literal["median-mad", "baro-score"]


class Reading(NamedTuple):
    service: UUID
    reference: float
    current: float
    mad: float
    iqr: float
    peak: float
    before_varies: bool
    after_varies: bool


def channel_score(x: Reading, method: Method) -> float | None:
    if method == "median-mad":
        scale = max(1.4826 * x.mad, 0.01 * abs(x.reference), 1e-12)
        return abs(x.current - x.reference) / scale
    if method == "baro-score":
        if not x.before_varies or not x.after_varies:
            return None
        # RobustScaler with a float64 scale vector.
        scale = x.iqr if x.iqr >= 10 * 2.220446049250313e-16 else 1.0
        return (x.peak - x.reference) / scale
    raise ValueError("unsupported comparison")


def service_scores(
    services: tuple[UUID, ...], readings: tuple[Reading, ...], method: Method
) -> tuple[Score, ...]:
    best: dict[UUID, float] = {}
    for x in readings:
        if x.service not in services:
            raise ValueError("foreign signal")
        value = channel_score(x, method)
        if value is not None:
            best[x.service] = max(value, best.get(x.service, value))
    if not best or (method == "median-mad" and max(best.values()) == 0):
        return ()
    # A monotone compression keeps extreme scores finite. Missing ranks are last.
    logits = {key: copysign(log1p(abs(v)), v) for key, v in best.items()}
    minimum = min(logits.values()) - 1
    ordered = sorted(services, key=lambda sid: -logits.get(sid, minimum))
    weights = [exp(logits.get(k, minimum)) for k in ordered]
    total = sum(weights)
    return tuple(
        Score(service_id=k, logit=logits.get(k, minimum), probability=w / total)
        for k, w in zip(ordered, weights, strict=True)
    )
