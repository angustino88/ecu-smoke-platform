"""Measured values as data: with unit, limits and curve. Reports, statistics and trends use them."""

from dataclasses import dataclass, field
from typing import Literal

MOST_SAMPLES = 400

type Verdict = Literal["passed", "failed", "info"]
type Point = tuple[float, float]  # seconds since the start of the check, value


@dataclass
class Measurement:
    name: str
    value: float
    unit: str = ""
    low: float | None = None
    high: float | None = None
    verdict: Verdict = "info"  # info: there is no limit
    samples: list[Point] = field(default_factory=list)


def measurement(
    name: str,
    value: float,
    unit: str = "",
    low: float | None = None,
    high: float | None = None,
    samples: list[Point] | None = None,
    good: bool | None = None,
) -> Measurement:
    """`good`: the decision of the check, if it knows more than the limits, such as `holds`"""
    if good is None and (low is not None or high is not None):
        good = (low is None or value >= low) and (high is None or value <= high)
    verdict: Verdict = "info" if good is None else "passed" if good else "failed"
    return Measurement(name, tidy(value), unit, low, high, verdict, thin(samples or []))


def tidy(value: float) -> float:
    """Without the noise of binary numbers: 0.30000000000000004 is 0.3"""
    return float(f"{value:.9g}")


class Curve:
    """Collects the values of a check. A value that stays the same needs only its two ends."""

    def __init__(self) -> None:
        self.points: list[Point] = []

    def add(self, time: float, value: float) -> None:
        time, value = round(time, 4), tidy(value)
        if len(self.points) > 1 and self.points[-1][1] == self.points[-2][1] == value:
            self.points[-1] = (time, value)
        else:
            self.points.append((time, value))


def thin(points: list[Point]) -> list[Point]:
    """Keeps the smallest and the largest value of each section, so that no peak gets lost."""
    if len(points) <= MOST_SAMPLES:
        return points
    size = len(points) * 2 / MOST_SAMPLES
    kept: list[Point] = []
    for number in range(MOST_SAMPLES // 2):
        part = points[int(number * size) : int((number + 1) * size)]
        ends = {min(part, key=lambda p: p[1]), max(part, key=lambda p: p[1])}
        kept += sorted(ends)
    return sorted({points[0], *kept, points[-1]})
