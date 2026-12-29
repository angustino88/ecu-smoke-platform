"""Everything that a run leaves behind, in formats that people and other tools can read."""

import json
from pathlib import Path

from ecu_smoke.engine.results import RunResult
from ecu_smoke.report import html, junit, measurements


def write(result: RunResult, folder: Path) -> Path:
    """The path of the HTML report"""
    folder.mkdir(parents=True, exist_ok=True)
    data = json.dumps(result.as_dict(), indent=1, ensure_ascii=False)
    (folder / "result.json").write_text(data, encoding="utf-8")
    (folder / "junit.xml").write_bytes(junit.render(result))
    (folder / "measurements.csv").write_text(measurements.render(result), encoding="utf-8-sig")
    report = folder / "report.html"
    report.write_text(html.render(result), encoding="utf-8")
    return report


__all__ = ["write"]
