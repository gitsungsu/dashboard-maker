"""Static SVG charts. Scale coordinates before taking differences or sums."""
import math
from html import escape
from statistics import quantiles

TREND_LIMIT = 366
DOT_LIMIT = 24
EMPTY = '<p class="dm-empty">표시할 값이 없어요.</p>'


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def fmt(value):
    if value is None:
        return "값 없음"
    if abs(value) >= 1e15 or 0 < abs(value) < .001:
        return f"{value:.2e}"
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def fmt_tick(value):
    if value is None:
        return "값 없음"
    if 1e12 <= abs(value) < 1e15:
        short = round(value / 1e12, 1)
        if short == 0:
            short = 0.0
        return f"{short:,.1f}".rstrip("0").rstrip(".") + "조"
    if 1e9 <= abs(value) < 1e12:
        short = round(value / 1e8, 1)
        if short == 0:
            short = 0.0
        return f"{short:,.1f}".rstrip("0").rstrip(".") + "억"
    return fmt(value)


def items(values, key):
    value = values.get(key)
    return value if isinstance(value, list) else []


def series(values):
    return [(str(item.get("label", index)), number(item.get("value")))
            if isinstance(item, dict) else (str(index), number(item))
            for index, item in enumerate(items(values, "series"), 1)]


def unit(values):
    return str(values.get("unit") or "단위 없음")


def omission(size, shown):
    return f'<p class="dm-meta">{shown}개 표시 · 나머지 {size - shown}개 생략</p>' if size > shown else ""


def latest_note(size, shown):
    return f'<p class="dm-meta">최근 {shown}개 표시 · 이전 {size - shown}개 생략</p>' if size > shown else ""


def missing_values(count):
    return f'<p class="dm-meta">값 없음 {count}개</p>' if count else ""


def scale(data, start, end, zero=False):
    magnitude = max((abs(v) for v in data), default=0) or 1
    scaled = [v / magnitude for v in data]
    if zero:
        scaled.append(0)
    low, high = min(scaled), max(scaled)
    if low == high:
        low, high = (0, 1) if zero else (low - .5, high + .5)

    def position(value):
        return start + (end - start) * (value / magnitude - low) / (high - low)

    ticks = [low, (high + low) / 2, high]
    if low < 0 < high:
        ticks[1] = 0
    # Keep ticks finite when constant values sit near the float limit.
    bound = max(abs(min(data)), abs(max(data))) if data else 1
    if bound >= 1e308:
        ticks = [max(-bound / magnitude, min(bound / magnitude, tick)) for tick in ticks]
    return position, list(dict.fromkeys(tick * magnitude for tick in ticks))


def svg(body, label, width=360, height=150, *, stretch=False):
    sizing = ' preserveAspectRatio="none"' if stretch else ""
    return (f'<svg class="dm-chart" viewBox="0 0 {width} {height}" role="img"{sizing} '
            f'aria-label="{escape(label, quote=True)}">{body}</svg>')


def line(x1, y1, x2, y2, style="dm-axis"):
    return f'<line class="{style}" x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}"/>'


def rect(x, y, width, height, style="dm-fill"):
    return f'<rect class="{style}" x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}"/>'


def dot(x, y, style="dm-fill"):
    return f'<circle class="{style}" cx="{x:.2f}" cy="{y:.2f}" r="3"/>'


def tick(x, y, label, anchor="end"):
    return f'<text class="dm-tick" x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}">{escape(label)}</text>'


def axis(position, marks):
    endpoints = [marks[0], marks[-1]] if len(marks) > 1 else marks
    accepted = list(endpoints)
    for v in marks[1:-1]:
        if all(abs(position(v) - position(other)) >= 18 for other in accepted):
            accepted.append(v)
    return "".join(line(78, position(v), 348, position(v)) +
                   tick(72, position(v) + 4, fmt_tick(v)) for v in accepted)


def coordinates(points):
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in points)


def path(points, style="dm-line"):
    return f'<polyline class="{style}" points="{coordinates(points)}"/>'


def segments(points):
    current = []
    for point in [*points, None]:
        if point is not None:
            current.append(point)
        elif current:
            yield current
            current = []


def extent(data, unit_name):
    return f'<div class="dm-chart-axis"><span>{escape(data[0][0])}</span><span>{escape(data[-1][0])}</span></div><p class="dm-meta">세로축 단위 {escape(unit_name)}</p>'


def control_limits(data):
    """Individuals chart: moving ranges use only adjacent observed pairs."""
    known = [v for v in data if v is not None]
    if not known:
        return None, None, None
    magnitude = max(map(abs, known)) or 1
    normalized = [v / magnitude if v is not None else None for v in data]
    center = math.fsum(v for v in normalized if v is not None) / len(known)
    ranges = [abs(b - a) for a, b in zip(normalized, normalized[1:])
              if a is not None and b is not None]
    if not ranges:
        return None, center * magnitude, None
    delta = 3 * math.fsum(ranges) / len(ranges) / 1.128
    limits = [(center + delta) * magnitude, center * magnitude, (center - delta) * magnitude]
    return tuple(v if math.isfinite(v) else None for v in limits)


def quartiles(data):
    if not data:
        return ()
    if len(data) == 1:
        return (data[0],) * 3
    magnitude = max(map(abs, data)) or 1
    return tuple(v * magnitude for v in quantiles([v / magnitude for v in data], method="inclusive"))


def percentages(data):
    magnitude = max(data, default=0) or 1
    scaled = [v / magnitude for v in data]
    total = math.fsum(scaled)
    return [100 * v / total if total else 0 for v in scaled]


def pareto(data):
    ranked = sorted(((label, v) for label, v in data if v is not None and v >= 0),
                    key=lambda item: -item[1])
    running = 0
    output = []
    for (label, v), share in zip(ranked, percentages([v for _, v in ranked])):
        running = min(100, math.fsum((running, share)))
        output.append((label, v, running))
    if output and running:
        label, value, _ = output[-1]
        output[-1] = label, value, 100.0
    return output


def histogram(data, count):
    if not data:
        return []
    magnitude = max(map(abs, data)) or 1
    lo, hi = min(data) / magnitude, max(data) / magnitude
    if lo == hi:
        return [(min(data), max(data), len(data))]
    counts = [0] * count
    for v in data:
        counts[min(count - 1, int((v / magnitude - lo) / (hi - lo) * count))] += 1
    edges = [(lo + (hi - lo) * i / count) * magnitude for i in range(count + 1)]
    edges[0], edges[-1] = min(data), max(data)
    return list(zip(edges, edges[1:], counts))


def stacked_totals(data):
    return (sum(v for v in data if v is not None and v < 0),
            sum(v for v in data if v is not None and v >= 0))


def trend(values, mode):
    full = series(values)
    shown = full[-TREND_LIMIT:]
    data = [v for _, v in shown if v is not None]
    if not data:
        return EMPTY + latest_note(len(full), len(shown))
    limits = control_limits([v for _, v in full]) if mode.startswith("spc") else ()
    known_limits = [v for v in limits if v is not None]
    y, marks = scale(data + known_limits, 128, 16, zero=mode in {"bar", "area"})
    step = 268 / len(shown)
    points = [(78 + (i + .5) * step, y(v)) if v is not None else None
              for i, (_, v) in enumerate(shown)]
    body = axis(y, marks)
    if limits:
        for v, css in zip(limits, ("dm-limit", "dm-centerline", "dm-limit")):
            if v is not None:
                body += line(78, y(v), 348, y(v), css)
    if mode == "bar":
        base = y(0)
        body += line(78, base, 348, base, "dm-zero")
        body += "".join(rect(x-step*.32, min(base, h), step*.64, abs(h-base))
                        for x, h in (p for p in points if p))
    else:
        for group in segments(points):
            if mode == "area":
                base = y(0)
                polygon = [(group[0][0], base), *group, (group[-1][0], base)]
                body += f'<polygon class="dm-area" points="{coordinates(polygon)}"/>'
            if mode != "spc-points" and len(group) > 1:
                body += path(group)
            # Dense lines read without dots, but a lone observation has no line to show it.
            if mode == "spc-points" or len(shown) <= DOT_LIMIT or len(group) == 1:
                body += "".join(dot(x, h) for x, h in group)
    caption = extent(shown, unit(values))
    if limits:
        caption += '<p class="dm-meta">' + " · ".join(
            f"{label} {fmt(v)}" for label, v in zip(("상한 UCL", "중심 CL", "하한 LCL"), limits)) + "</p>"
    return (svg(body, f"{len(shown)}개 구간에서 값 {len(data)}개를 표시한 그래프, "
                f"최소 {fmt(min(data))}, 최대 {fmt(max(data))}, 단위 {unit(values)}")
            + caption + latest_note(len(full), len(shown)))


def horizontal(values, mode):
    full = series(values)
    missing = sum(v is None for _, v in full)
    if mode.startswith("pareto"):
        if any(v is not None and v < 0 for _, v in full):
            return '<p class="dm-empty">누적 비율을 표시하려면 음수가 없어야 해요.</p>' + missing_values(missing)
        ranked = pareto(full)
        shown = ranked[:8]
        data = [(label, share if mode == "pareto-share" else value)
                for label, value, share in shown]
        notes = [f"누적 {share:.1f}%" for _, _, share in shown]
        units = "%" if mode == "pareto-share" else unit(values)
    else:
        data = sorted(full, key=lambda item: (item[1] is None, -(item[1] or 0)))[:8]
        notes = [""] * len(data)
        units = unit(values)
    known = [v for _, v in data if v is not None]
    if not known:
        return EMPTY + missing_values(missing)
    x, _ = scale(known + ([100] if mode == 'pareto-share' else []), 0, 100, zero=True)
    base = x(0)
    rows = []
    for (label, value), note in zip(data, notes):
        bar = ""
        if value is not None:
            pos = x(value)
            bar = svg(line(base, 0, base, 12, "dm-zero") +
                      (line(pos, 6, pos, 6, "dm-rank-mark") if mode == "rank-dot" else
                       rect(min(base, pos), 3, abs(pos - base), 6)),
                      f"{label} {fmt(value)} {units}", 100, 12, stretch=True)
        rows.append(f'<li><span>{escape(label)}</span><strong>{fmt(value)}</strong>{bar}'
                    + (f'<small>{note}</small>' if note else "") + '</li>')
    return (f'<ol class="dm-bars">{"".join(rows)}</ol><p class="dm-meta">가로축 단위 {escape(units)}</p>'
            + omission(len(full) - missing, len(known)) + missing_values(missing))


def donut(values, mode):
    full = series(values)
    if any(v is not None and v < 0 for _, v in full):
        return '<p class="dm-empty">비중을 표시하려면 음수가 없어야 해요.</p>'
    max_named = 4
    shown = full[:max_named]
    overflow = [v for _, v in full[max_named:] if v is not None]
    magnitude = max((v for _, v in full if v is not None), default=0) or 1
    normalized = [v / magnitude if v is not None else None for _, v in shown]
    labels = [label for label, _ in shown]
    if overflow:
        labels.append(f"그 외 {len(overflow)}개")
        normalized.append(math.fsum(v / magnitude for v in overflow))
    hidden_missing = len(full[max_named:]) - len(overflow)
    known = percentages([v for v in normalized if v is not None])
    if not any(known):
        shown_count = sum(v is not None for _, v in shown)
        return (EMPTY + omission(shown_count + len(overflow), shown_count)
                + missing_values(len(full) - shown_count - len(overflow)))
    dominant = max(known)
    shares = iter(known)
    body, borders, legend, offset = [], [], [], 0
    highlight = False
    for index, (label, v) in enumerate(zip(labels, normalized), 1):
        share = next(shares) if v is not None else None
        if share:
            middle = (offset + share / 2) * math.tau / 100
            accent = not highlight and (mode == "donut-legend" or share == dominant)
            css = 1 if accent else 2 + index % 3
            highlight = highlight or accent
            body.append(f'<circle class="dm-ring dm-series-{css}" cx="80" cy="80" r="52" '
                        f'pathLength="100" stroke-dasharray="{share:.8f} 100" '
                        f'stroke-dashoffset="{-offset:.8f}" transform="rotate(-90 80 80)">'
                        f'<title>{escape(label)} {share:.1f}%</title></circle>')
            if share < 100:
                angle = offset * math.tau / 100
                borders.append(line(80 + 43 * math.sin(angle), 80 - 43 * math.cos(angle),
                                    80 + 61 * math.sin(angle), 80 - 61 * math.cos(angle), "dm-divider"))
            # Direct numbers stay readable even when slices are very small.
            if share >= 12:
                body.append(tick(80 + 68 * math.sin(middle), 84 - 68 * math.cos(middle), str(index), "middle"))
            offset += share
        legend.append(f'<li><span>{index}. {escape(label)}</span><strong>'
                      f'{f"{share:.1f}%" if share is not None else "값 없음"}</strong></li>')
    center = (tick(80, 80, f"{dominant:.1f}%", "middle") + tick(80, 96, "가장 큰 몫", "middle")
              if mode == "donut-total" else "")
    return ('<div class="dm-donut-layout">' + svg("".join(body + borders) + center,
            f"항목별 비중을 그린 도넛 차트, 가장 큰 몫 {dominant:.1f}%", 160, 160)
            + f'<ol class="dm-list">{"".join(legend)}</ol></div>' + missing_values(hidden_missing))


def distribution(values, mode):
    full = series(values)
    raw = [v for _, v in full if v is not None]
    missing = missing_values(len(full) - len(raw))
    bins = histogram(raw, 5 if mode == "hist-wide" else 9)
    if not bins:
        return EMPTY + missing
    y, marks = scale([count for _, _, count in bins], 128, 16, zero=True)
    step = 270 / len(bins)
    marks = [value for value in marks if value.is_integer()]
    body = axis(y, marks) + line(78, y(0), 348, y(0), "dm-zero") + "".join(
        rect(78 + i * step, y(count), step - 1, y(0) - y(count))
        for i, (_, _, count) in enumerate(bins))
    return (svg(body, f"관측값 {len(raw)}개를 {len(bins)}개 구간으로 나눈 히스토그램")
            + f'<div class="dm-chart-axis"><span>{fmt(bins[0][0])}</span><span>{fmt(bins[-1][1])}</span></div>'
            + f'<p class="dm-meta">가로축 {escape(unit(values))} · 세로축 관측 건수</p>' + missing)


def scatter(values, mode):
    pairs = [(number(p.get("x")), number(p.get("y"))) for p in items(values, "points")
             if isinstance(p, dict)]
    shown = pairs[:120]
    valid = [(a, b) for a, b in shown if a is not None and b is not None]
    unshown = sum(a is not None and b is not None for a, b in pairs[120:])
    missing = missing_values(len(pairs) - len(valid) - unshown)
    if not valid:
        return EMPTY + omission(unshown, 0) + missing
    xs, ys = zip(*valid)
    x, xt = scale(xs, 82, 336)
    y, yt = scale(ys, 120, 16)
    body = axis(y, yt)
    # Only label endpoints to leave room for scientific notation.
    for v, anchor in ((xt[0], "start"), (xt[-1], "end")):
        body += tick(x(v), 142, fmt_tick(v), anchor)
    if mode == "scatter-quadrants":
        body += line(x(quartiles(xs)[1]), 16, x(quartiles(xs)[1]), 120, "dm-limit")
        body += line(78, y(quartiles(ys)[1]), 348, y(quartiles(ys)[1]), "dm-limit")
    body += "".join(dot(x(a), y(b)) for a, b in valid)
    return (svg(body, f"두 수치의 관계를 보여 주는 산점도, 관측값 {len(valid)}개")
            + f'<p class="dm-meta">가로축 {escape(str(values.get("x_unit") or "단위 없음"))} · 세로축 {escape(unit(values))}</p>'
            + omission(len(valid) + unshown, len(valid)) + missing)


def matrix(values, mode):
    raw = items(values, "matrix")
    grid = [row if isinstance(row, list) else [] for row in raw[:8]]
    columns = max((len(row) for row in grid), default=0)
    data = [[number(v) for v in row[:8]] for row in grid]
    highlights = [v for row in data for v in row if v is not None]
    if not highlights:
        return EMPTY
    low, mid, high = quartiles(highlights)
    width = min(columns, 8)
    body = ""
    for i, row in enumerate(data):
        for j, v in enumerate(row):
            if v is None:
                continue
            level = 3 if v >= high else 2 if v >= mid else 1 if v >= low else 0
            css = f"dm-heat-{level}" if mode == "heat-density" else ("dm-fill" if v >= high else "dm-heat-1")
            body += rect(24 + 32*j, 12 + 28*i, 28, 24, css)
            if mode == "heat-values":
                # Compact identifiers point to the exact values in the accessible table.
                body += tick(38 + 32*j, 28 + 28*i, str(j + 1), "middle").replace("dm-tick", "dm-heat-label")
    chart = svg(body, f"행 {len(grid)}개, 열 {width}개의 히트맵, 빈 칸은 값 없음", 48 + width*32, len(grid)*28 + 20)
    heading = "".join(f'<th scope="col">{j}</th>' for j in range(1, width + 1))
    rows = "".join(f'<tr><th scope="row">{i}</th>' + "".join(
        f"<td>{fmt(row[j] if j < len(row) else None)}</td>" for j in range(width)) + "</tr>"
        for i, row in enumerate(data, 1))
    return (chart + f'<details><summary>칸별 값 · {escape(unit(values))}</summary><div class="dm-scroll">'
            f'<table class="dm-table"><thead><tr><th>행 / 열</th>{heading}</tr></thead>'
            f'<tbody>{rows}</tbody></table></div></details>'
            + omission(len(raw), len(grid)) + (f'<p class="dm-meta">열 {width}개 표시 · 나머지 {columns-width}개 생략</p>' if columns > width else ""))

