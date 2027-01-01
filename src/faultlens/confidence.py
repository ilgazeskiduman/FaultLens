"""Terminal probability scaling and split conformal inference. No broker access."""

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, exp, fsum, isfinite, log
from statistics import fmean

from .contracts import Diagnosis, Score


def log_probabilities(logits: Sequence[float], temperature: float) -> tuple[float, ...]:
    if not logits or not isfinite(temperature) or temperature <= 0:
        raise ValueError("invalid temperature or empty ranking")
    peak = max(logits)
    centered = [(x - peak) / temperature for x in logits]
    if not all(map(isfinite, centered)):
        raise ValueError("invalid logits")
    normalizer = log(fsum(exp(x) for x in centered))
    return tuple(x - normalizer for x in centered)


def fit_temperature(
    sample: Sequence[tuple[tuple[float, ...], int]], grid: Sequence[float]
) -> float:
    if not sample or not grid or any(not 0 <= i < len(x) for x, i in sample):
        raise ValueError("invalid temperature fit")

    def objective(t: float) -> tuple[float, float]:
        return fmean(-log_probabilities(x, t)[i] for x, i in sample), abs(log(t))

    return min(grid, key=objective)


@dataclass(frozen=True)
class Threshold:
    count: int
    rank: int
    q: float | None  # None encodes the unattainable order statistic (+infinity).


def threshold(scores: Sequence[float], alpha: float) -> Threshold:
    if not 0 < alpha < 1 or any(not 0 <= x <= 1 for x in scores):
        raise ValueError("invalid conformal input")
    n = len(scores)
    rank = ceil((n + 1) * (1 - Fraction(str(alpha))))
    return Threshold(n, rank, sorted(scores)[rank - 1] if rank <= n else None)


def terminal(decision: Diagnosis, temperature: float, cutoff: Threshold) -> Diagnosis:
    """Scale the original ranking once and include equality at the boundary."""
    if cutoff.q is not None and not 0 <= cutoff.q <= 1:
        raise ValueError("invalid threshold")
    original = decision.ranking
    logs = log_probabilities([s.logit for s in original], temperature)
    ranking = tuple(
        Score(service_id=s.service_id, logit=s.logit, probability=exp(p))
        for s, p in zip(original, logs, strict=True)
    )
    selected = tuple(
        s.service_id for s in ranking if cutoff.q is None or 1 - s.probability <= cutoff.q
    )
    return Diagnosis.model_validate(
        {
            **decision.model_dump(),
            "ranking": ranking,
            "prediction_set": selected,
            "status": "candidate_set" if selected else "abstain",
            "limitations": (
                "Known onset. Unverified terminal candidates. Logits are pre-scaling.",
            ),
            "model_version": "with-tail-temperature-v1",
            "policy_version": "loss-v1",
        }
    )
