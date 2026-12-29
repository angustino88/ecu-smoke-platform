"""All measured values as a table for a spreadsheet."""

import csv
import io

from ecu_smoke.engine.results import RunResult, StageResult, TestResult

HEAD = ["test", "title", "step", "measurement", "value", "unit", "low", "high", "verdict"]


def _safe(text: str) -> str:
    """A spreadsheet runs a cell that starts like this as a formula."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def render(result: RunResult) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(HEAD)
    everything: list[StageResult | TestResult] = [*result.stages, *result.tests]
    for test in everything:
        title, key = ("", test.id) if isinstance(test, StageResult) else (test.title, test.key)
        for step in test.steps:
            for m in step.measurements:
                texts = [_safe(text) for text in (key, title, step.text, m.name)]
                writer.writerow([*texts, m.value, m.unit, m.low, m.high, m.verdict])
    return output.getvalue()
