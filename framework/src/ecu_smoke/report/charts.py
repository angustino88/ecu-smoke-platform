"""Curves as SVG, without any script, because the report has to work as a single file."""

import math

from markupsafe import Markup, escape

from ecu_smoke.engine.measure import Measurement

WIDTH, HEIGHT = 560, 150
LEFT, RIGHT, TOP, BOTTOM = 52, 12, 10, 24


def ticks(low: float, high: float, wanted: int = 4) -> list[float]:
    """Round numbers between two values"""
    span = high - low
    if span <= 0:
        return [low]
    raw = span / wanted
    size = 10 ** math.floor(math.log10(raw))
    step = next(size * f for f in (1, 2, 5, 10) if size * f >= raw)
    first = math.ceil(low / step - 1e-9)
    last = math.floor(high / step + 1e-9)
    return [round(n * step, 12) for n in range(first, last + 1)]


def curve(m: Measurement) -> Markup:
    """Value over time, with the band of good values behind it"""
    times, values = zip(*m.samples, strict=True)
    end = max(times[-1], 1e-3)
    known = [*values, *(v for v in (m.low, m.high) if v is not None)]
    low, high = min(known), max(known)
    space = (high - low) * 0.12 or max(abs(high) * 0.1, 1.0)
    low, high = low - space, high + space

    def x(time: float) -> float:
        return round(LEFT + time / end * (WIDTH - LEFT - RIGHT), 1)

    def y(value: float) -> float:
        return round(TOP + (high - value) / (high - low) * (HEIGHT - TOP - BOTTOM), 1)

    parts = []
    if m.low is not None or m.high is not None:
        top = y(m.high) if m.high is not None else TOP
        bottom = y(m.low) if m.low is not None else HEIGHT - BOTTOM
        size = max(bottom - top, 2)
        parts.append(
            f'<rect class="band" x="{LEFT}" y="{top}" width="{WIDTH - LEFT - RIGHT}" '
            f'height="{size}"/>'
        )
    for value in ticks(low, high):
        parts.append(f'<path class="grid" d="M{LEFT} {y(value)}H{WIDTH - RIGHT}"/>')
        parts.append(f'<text x="{LEFT - 6}" y="{y(value) + 4}" text-anchor="end">{value:g}</text>')
    factor, unit = (1, "s") if end >= 1 else (1000, "ms")
    for time in ticks(0, end * factor, 5):
        place = x(time / factor)
        anchor = "end" if place > WIDTH - 40 else "middle"
        parts.append(
            f'<text x="{place}" y="{HEIGHT - 6}" text-anchor="{anchor}">{time:g} {unit}</text>'
        )
    # A value stays until the next one was read, so the line has steps.
    path = f"M{x(times[0])} {y(values[0])}"
    for time, value in m.samples[1:]:
        path += f"H{x(time)}V{y(value)}"
    parts.append(f'<path class="line" d="{path}"/>')
    parts.append(f'<circle class="dot" cx="{x(times[-1])}" cy="{y(values[-1])}" r="3.5"/>')
    title = escape(f"{m.name} over time, at the end {m.value:g} {m.unit}")
    return Markup(
        f'<svg class="curve" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{title}">'
        f"{''.join(parts)}</svg>"
    )


def worth_a_curve(m: Measurement) -> bool:
    return len({value for _, value in m.samples}) > 1
