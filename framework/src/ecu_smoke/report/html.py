"""Test report as one HTML file without any other file, and as JSON."""

import json
from pathlib import Path

import jinja2

from ecu_smoke.engine.results import RunResult

_TEMPLATES = jinja2.Environment(
    loader=jinja2.FileSystemLoader(Path(__file__).parent),
    autoescape=True,
    trim_blocks=True,
    lstrip_blocks=True,
)


def render(result: RunResult) -> str:
    components = list(dict.fromkeys(t.component for t in result.tests))
    return _TEMPLATES.get_template("report.html").render(
        run=result,
        components=[(c, result.components.get(c, c), result.counts(c)) for c in components],
    )


def write(result: RunResult, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    data = json.dumps(result.as_dict(), indent=1, ensure_ascii=False)
    (folder / "result.json").write_text(data, encoding="utf-8")
    report = folder / "report.html"
    report.write_text(render(result), encoding="utf-8")
    return report
