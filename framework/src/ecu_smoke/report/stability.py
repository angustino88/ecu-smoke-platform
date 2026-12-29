"""Compares several runs of the same software on the same bench."""

import statistics
from collections import Counter, defaultdict
from typing import Any

from ecu_smoke.engine.results import RunResult


def stability(results: list[RunResult]) -> dict[str, Any]:
    verdicts: dict[str, Counter[str]] = defaultdict(Counter)
    values: dict[str, dict[tuple[str, str], list[float]]] = defaultdict(lambda: defaultdict(list))
    for result in results:
        for test in result.tests:
            verdicts[test.key][test.verdict] += 1
            for step in test.steps:
                for m in step.measurements:
                    values[test.key][m.name, m.unit].append(m.value)
    return {
        "runs": len(results),
        "tests": [
            {
                "test": key,
                "stable": len(found) == 1,
                "verdicts": dict(found),
                "measurements": [
                    {
                        "name": name,
                        "unit": unit,
                        "count": len(numbers),
                        "min": min(numbers),
                        "mean": statistics.fmean(numbers),
                        "max": max(numbers),
                        "deviation": statistics.stdev(numbers) if len(numbers) > 1 else 0.0,
                    }
                    for (name, unit), numbers in values[key].items()
                ],
            }
            for key, found in verdicts.items()
        ],
    }
