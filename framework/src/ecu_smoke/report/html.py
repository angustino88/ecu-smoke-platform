"""Test report as one HTML file: no other file, no script, readable for years."""

from collections import Counter
from datetime import datetime
from pathlib import Path

import jinja2

from ecu_smoke.engine.results import VERDICTS, RunResult, StageResult, TestResult
from ecu_smoke.report.charts import curve, worth_a_curve
from ecu_smoke.spec.links import link

TEMPLATES = jinja2.Environment(
    loader=jinja2.FileSystemLoader(Path(__file__).parent),
    autoescape=True,
    trim_blocks=True,
    lstrip_blocks=True,
)


def _limits(m) -> str:
    low, high, unit = m.low, m.high, f" {m.unit}".rstrip()
    if low is not None and high is not None:
        return f"{low:g}{unit}" if low == high else f"{low:g} to {high:g}{unit}"
    if low is not None:
        return f"at least {low:g}{unit}"
    return f"at most {high:g}{unit}" if high is not None else ""


def _duration(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    return f"{seconds:.1f} s" if seconds < 60 else f"{seconds // 60:.0f} min {seconds % 60:.0f} s"


TEMPLATES.filters |= {"limits": _limits, "duration": _duration, "curve": curve, "link": link}
TEMPLATES.tests["curve"] = worth_a_curve


def render(result: RunResult) -> str:
    components = list(dict.fromkeys(t.component for t in result.tests))
    counts = result.counts()
    everything: list[StageResult | TestResult] = [*result.stages, *result.tests]
    return TEMPLATES.get_template("report.html").render(
        run=result,
        started=f"{datetime.fromisoformat(result.started):%d %b %Y, %H:%M} UTC",
        counts=counts,
        total=len(result.tests),
        verdicts=[v for v in VERDICTS if v in counts],
        wrong=[t for t in everything if t.verdict in ("failed", "error")],
        deviating=[t for t in result.tests if t.verdict == "skipped" or t.adjusted],
        covered=Counter(r["state"] for r in result.requirements),
        components=[(c, result.components.get(c, c), result.counts(c)) for c in components],
    )
