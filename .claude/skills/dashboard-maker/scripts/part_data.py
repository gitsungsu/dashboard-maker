"""Shared encodings for parts that read the same data."""
import math
from html import escape

from part_charts import (EMPTY, fmt, items, line, missing_values, number, omission, percentages,
                         rect, scale, series, stacked_totals, svg, unit)


def scalar(values):
    from_series = [v for _, v in series(values)]
    return number(values["value"]) if "value" in values else (from_series[-1] if from_series else None)


def goal(values):
    return number(values.get("target", 100 if values.get("unit") == "%" else None))


def measure(values, mode):
    value, target = scalar(values), goal(values)
    if value is None:
        return EMPTY
    suffix = escape(unit(values))
    if target is None:
        return f'<p class="dm-meta">현재 {fmt(value)} {suffix} · 목표값 없음</p>'
    label = f"현재 {fmt(value)} {unit(values)}, 목표 {fmt(target)} {unit(values)}"
    if mode.startswith("gauge") or mode.startswith("progress"):
        if target <= 0 or value < 0:
            return '<p class="dm-meta">진행 정도를 표시하려면 현재 값이 0 이상이고 목표가 0보다 커야 해요.</p>'
        ratio = 1 if value >= target else value / target
        percent = f'{ratio * 100:.1f}'.removesuffix('.0')
        if mode == "gauge-arc":
            base = '<path d="M14 66 A50 50 0 0 1 114 66" pathLength="100" class="dm-meter-track"/>'
            paint = (f'<path d="M14 66 A50 50 0 0 1 114 66" pathLength="100" class="dm-meter-line" '
                     f'stroke-dasharray="{ratio*100:.6f} 100"/>')
            picture = svg(base + paint, label, 128, 78)
        elif mode == "gauge-dial":
            angle = math.pi * (1 - ratio)
            track = '<path d="M14 66 A50 50 0 0 1 114 66" class="dm-meter-track"/>'
            pointer = line(64, 66, 64 + 46 * math.cos(angle), 66 - 46 * math.sin(angle), "dm-centerline")
            picture = svg(track + pointer, label, 128, 78)
        elif mode == "progress-steps":
            picture = svg("".join(rect(i*20, 2, 16, 8, "dm-neutral") +
                                  rect(i*20, 2, 16 * min(1, max(0, ratio*5-i)), 8)
                                  for i in range(5)), label, 100, 12)
        else:
            picture = svg(rect(0, 3, 100, 6, "dm-neutral") + rect(0, 3, 100 * ratio, 6), label, 100, 12)
        status = " · 목표 초과" if value > target else f" · {percent}%"
        return f'<div class="dm-meter">{picture}</div><p class="dm-meta">{escape(label)}{status}</p>'
    floor, ceiling = sorted((0, target * .8))
    x, _ = scale([value, target], 4, 96, zero=True)
    origin, current, mark = x(0), x(value), x(target)
    background = (rect(x(floor), 2, x(ceiling) - x(floor), 12, "dm-neutral")
                  if mode == "bullet-band" else line(4, 8, 96, 8))
    return (svg(background + rect(min(origin,current), 5, abs(current-origin), 6) +
                line(mark, 1, mark, 15, "dm-centerline"), label, 100, 16)
            + f'<p class="dm-meta">{escape(label)} · 세로 표시가 목표 · 가로축 {suffix}</p>')


def row_data(values):
    raw = items(values, "rows")
    return [row for row in raw if isinstance(row, dict)]


def stack(values, mode):
    rows = row_data(values)
    if not rows:
        return EMPTY
    shown = rows[:8]
    parsed = []
    omitted_segments = 0
    for row in shown:
        data = row.get("segments", {})
        segments = list(data.items()) if isinstance(data, dict) else []
        omitted_segments += max(0, len(segments) - 8)
        parsed.append((str(row.get("label", "항목")), [(str(k), number(v)) for k, v in segments[:8]]))
    magnitude = max((abs(v) for _, parts in parsed for _, v in parts if v is not None), default=0) or 1
    normalized = []
    for _, parts in parsed:
        if mode == "stack-share":
            shares = iter(percentages([abs(v) for _, v in parts if v is not None]))
            scaled = [math.copysign(next(shares), v) if v is not None else None for _, v in parts]
        else:
            scaled = [v / magnitude if v is not None else None for _, v in parts]
        normalized.append(scaled)
    x, _ = scale([v for parts in normalized for v in stacked_totals(parts)], 1, 99, zero=True)
    result = []
    for (label, parts), scaled in zip(parsed, normalized):
        start = [0, 0]
        body, keys, marks = [], [], []
        for index, ((key, original), value) in enumerate(zip(parts, scaled), 1):
            name = f"{index}. {escape(key)}"
            if value is not None:
                side = int(value >= 0)
                a, b = x(start[side]), x(start[side] + value)
                width = abs(a-b)
                body.append(rect(min(a, b), 2, width, 10, f"dm-band dm-series-{min(index,4)}"))
                if width >= 12:
                    marks.append(f'<span style="--dm-mark:{(a+b)/2:.2f}%">{index}</span>')
                start[side] += value
            keys.append(f"<span>{name} {fmt(value if mode == 'stack-share' else original)}</span>")
        graph = svg("".join(body) + line(x(0), 0, x(0), 14, "dm-zero"),
                    f"{label}의 항목별 구성 막대", 100, 14, stretch=True) if any(v is not None for v in scaled) else EMPTY
        if marks:
            graph += f'<div class="dm-band-marks" aria-hidden="true">{"".join(marks)}</div>'
        result.append(f'<li><strong>{escape(label)}</strong>{graph}<div class="dm-keys">{"".join(keys)}</div></li>')
    caption = "비중 % · 표시한 값의 절댓값 합계 기준" if mode == "stack-share" else escape(unit(values))
    if omitted_segments:
        caption += f" · 막대마다 최대 8개 표시, 총 {omitted_segments}개 생략"
    return (f'<ol class="dm-stack">{"".join(result)}</ol><p class="dm-meta">가로축 {caption}</p>'
            + omission(len(rows), len(shown)))


def timeline(values, mode):
    events = []
    missing = 0
    for event in items(values, "events"):
        bounds = event if isinstance(event, dict) else {}
        start, end = number(bounds.get("start")), number(bounds.get("end"))
        if start is None or end is None:
            missing += 1
        elif start <= end:
            events.append((start, end, str(event.get("label", "상태"))))
    events.sort(key=lambda event: event[0])
    shown = events[:8]
    if not shown:
        return EMPTY + missing_values(missing)
    x, _ = scale([v for a, b, _ in shown for v in (a, b)], 4, 96)
    rows = []
    for start, end, label in shown:
        graphic = (svg(line(4, 7, 96, 7) + rect(x(start), 3, x(end)-x(start), 8),
                       f"{label}, {fmt(start)}에서 {fmt(end)}까지", 100, 14, stretch=True)
                   if mode == "timeline-bars" else "")
        rows.append(f'<li><strong>{escape(label)}</strong>{graphic}<span>{fmt(start)} → {fmt(end)}</span></li>')
    return (f'<ol class="dm-stack dm-timeline">{"".join(rows)}</ol>'
            f'<p class="dm-meta">시간 단위 {escape(unit(values))}</p>' + omission(len(events), len(shown))
            + missing_values(missing))


def records(values, mode):
    raw = row_data(values)
    rows = []
    for row in raw[:12]:
        label = escape(str(row.get("label", "항목")))
        note = escape(str(row.get("detail", "")))
        value = row.get("value")
        right = escape(fmt(number(value)) if value is None or number(value) is not None else str(value))
        if mode == "strip":
            rows.append(f'<div><dt>{label}</dt><dd>{right}</dd></div>')
        elif mode == "strip-detail":
            rows.append(f'<div><dt>{label}</dt><dd>{right}</dd><dd class="dm-meta">{note}</dd></div>')
        elif mode == "log-time":
            rows.append(f'<li><strong>{right}</strong><div>{label}<p class="dm-meta">{note}</p></div></li>')
        else:
            rows.append(f'<li><div>{label}<p class="dm-meta">{note}</p></div><strong>{right}</strong></li>')
    if not rows:
        return EMPTY
    tag = "dl" if mode.startswith("strip") else "ol"
    return (f'<{tag} class="dm-records dm-{mode}">{"".join(rows)}</{tag}>'
            + omission(len(raw), len(rows)))

