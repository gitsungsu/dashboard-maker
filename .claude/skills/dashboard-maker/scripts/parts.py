import argparse
import json
import re
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import part_charts as charts
import part_data as readings
from htmldoc import atomic, digest, read

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "parts"
TOKEN = re.compile(r"\{\{([\w:-]+)\}\}")
CATEGORIES = {"frame": "화면 구성", "numbers": "숫자와 상태", "charts": "그래프",
              "lists": "표와 목록", "states": "안내와 화면 상태"}


class FieldText(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.fragments = []
        self.feed(source)
        self.close()

    def handle_data(self, text):
        self.fragments.append(text)


def catalog():
    return {path.parent.name: json.loads(read(path)) for path in sorted(ASSETS.glob("*/kind.json"))}


def definition(kind):
    return json.loads(read(ASSETS / kind / "kind.json"))


def json_attr(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def rows(values, mode):
    full = charts.items(values, "series")
    entries = charts.series(values)
    if mode in {"rank-number", "rank-reading"}:
        entries.sort(key=lambda item: (item[1] is None, -(item[1] or 0)))
    start = 0
    if mode in {"table", "table-numbered"} and len(entries) > 12:
        import inventory
        if inventory.analyze_time_labels([label for label, _ in entries])["status"] == "valid":
            start = len(entries) - 12
    result = []
    for index, (label, value) in enumerate(entries[start:start + 12], start + 1):
        if mode == "list":
            item = full[index-1]
            raw = item.get("value") if isinstance(item, dict) else item
            text = str(raw) if isinstance(raw, str) else charts.fmt(value)
        else:
            text = charts.fmt(value)
        if value is not None and values.get("unit"):
            text += " " + str(values["unit"])
        a, b = escape(label), escape(text)
        if mode == "table-numbered":
            result.append(f"<tr><td>{index}</td><th scope='row'>{a}</th><td>{b}</td></tr>")
        elif mode == "table":
            result.append(f"<tr><th scope='row'>{a}</th><td>{b}</td></tr>")
        elif mode == "rank-reading":
            result.append(f"<li><strong>{b}</strong><span>{a}</span></li>")
        else:
            result.append(f"<li><span>{a}</span><strong>{b}</strong></li>")
    if mode in {"table", "table-numbered"}:
        columns = 3 if mode == "table-numbered" else 2
        if len(entries) > len(result):
            note = "최근 12개 표시 · 이전" if start else "12개 표시 · 나머지"
            result.append(f'<tr><td colspan="{columns}">{note} {len(entries)-12}개 생략</td></tr>')
        return "".join(result) or f'<tr><td colspan="{columns}">표시할 값이 없어요.</td></tr>'
    if not result:
        return charts.EMPTY
    tag = "ol" if mode == "rank-number" else "ul"
    return (f'<{tag} class="dm-list dm-{mode}">{"".join(result)}</{tag}>'
            + charts.omission(len(entries), len(result)))


def drawers(draw, modes):
    return {mode: lambda v, m=mode: draw(v, m) for mode in modes.split()}


def filter_controls(values):
    control = values.get("control")
    if not isinstance(control, dict) or not control.get("table") or not control.get("column"):
        return ('<label>구역 <select class="dm-control"><option>전체</option><option>가 구역</option></select></label>'
                '<label>상태 <select class="dm-control"><option>전체</option><option>가동</option><option>점검</option></select></label>')
    label = escape(str(values.get("control_label") or control["column"]))
    t = escape(str(control["table"]), quote=True)
    c = escape(str(control["column"]), quote=True)
    options = values.get("control_options") or []
    opts_html = "".join(
        f'<option value="{escape(str(opt), quote=True)}">{escape(str(opt))}</option>'
        for opt in options
    )
    return (f'<label>{label} <select class="dm-control" data-filter-table="{t}" '
            f'data-filter-column="{c}" data-filter-role="category">'
            f'<option value="">전체</option>{opts_html}</select></label>')


def date_range_controls(values):
    control = values.get("control")
    if not isinstance(control, dict) or not control.get("table") or not control.get("column"):
        return ('<label>시작일 <input type="date" class="dm-control" value="2026-12-10"></label>'
                '<label>종료일 <input type="date" class="dm-control" value="2026-12-16"></label>')
    t = escape(str(control["table"]), quote=True)
    c = escape(str(control["column"]), quote=True)
    options = [str(opt) for opt in (values.get("control_options") or [])]
    start_opts = "".join(
        f'<option value="{escape(opt, quote=True)}"' + (" selected" if i == 0 else "") + f'>{escape(opt)}</option>'
        for i, opt in enumerate(options)
    )
    end_opts = "".join(
        f'<option value="{escape(opt, quote=True)}"' + (" selected" if i == len(options) - 1 else "") + f'>{escape(opt)}</option>'
        for i, opt in enumerate(options)
    )
    return (f'<label>시작 <select class="dm-control" data-filter-table="{t}" '
            f'data-filter-column="{c}" data-filter-role="start">{start_opts}</select></label>'
            f'<label>끝 <select class="dm-control" data-filter-table="{t}" '
            f'data-filter-column="{c}" data-filter-role="end">{end_opts}</select></label>')


DRAW = {
    **drawers(charts.trend, "line bar area spc-line spc-points"),
    **drawers(charts.horizontal, "rank-bar rank-dot pareto-bars pareto-share"),
    **drawers(charts.donut, "donut-legend donut-total"),
    **drawers(charts.distribution, "hist-wide hist-fine"),
    **drawers(charts.scatter, "scatter-points scatter-quadrants"),
    **drawers(charts.matrix, "heat-density heat-values"),
    **drawers(readings.measure, "progress-bar progress-steps gauge-arc gauge-dial bullet-target bullet-band"),
    **drawers(readings.stack, "stack-total stack-share"),
    **drawers(readings.timeline, "timeline-bars timeline-list"),
    **drawers(readings.records, "strip strip-detail log-time log-detail"),
    "filter-controls": filter_controls,
    "date-range": date_range_controls,
    **drawers(rows, "table table-numbered list rank-number rank-reading"),
}


def template_for(kind, variant):
    if not isinstance(kind, str) or not isinstance(variant, str):
        raise ValueError("이 부품이나 모양을 찾을 수 없어요.")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", kind):
        raise ValueError("이 부품을 찾을 수 없어요.")
    path = ASSETS / kind / "kind.json"
    if not path.is_file() or variant not in {item["id"] for item in json.loads(read(path))["variants"]}:
        raise ValueError("이 모양을 찾을 수 없어요.")
    return read(ASSETS / kind / f"{variant}.html").strip()


def defaults(template):
    return dict(re.findall(r'data-field="([\w-]+)">\{\{field:\1\}\}([^<]*)<', template))


def render(kind, variant, *, part_id, name, slot, style="", fields=None, values=None):
    template = template_for(kind, variant)
    values = values or {}
    fields = fields or {}
    default_fields = defaults(template)
    if kind == "kpi" and values:
        default_fields["value"] = charts.fmt(readings.scalar(values))
        default_fields["unit"] = str(values.get("unit", ""))
    kept = {key: fields[key] for key in sorted(fields) if key not in default_fields}
    attrs = {
        "part-id": part_id, "part": kind, "variant": variant, "name": name, "slot": slot,
        "style": style, "values": json_attr(values), "kept": json_attr(kept),
    }
    template = re.sub(r'(\{\{field:[\w-]+\}\})[^<]*(?=<)', r"\1", template)

    def replace(match):
        key = match[1]
        group, _, arg = key.partition(":")
        if group == "draw":
            return DRAW[arg](values)
        if group == "field":
            return escape(str(fields.get(arg, default_fields[arg])))
        return escape(str(attrs[key]), quote=True)

    return TOKEN.sub(replace, template)


def data(doc, node):
    fields = json.loads(node.attrs.get("data-kept", "{}"))
    fields.update({key: "".join(FieldText(doc.source[item.body:item.close]).fragments)
                   for key, item in doc.own_fields(node).items()})
    return fields, json.loads(node.attrs.get("data-values", "{}"))


def whole(value):
    """1 and 1.0 are the same reading; browsers and Python write them differently."""
    if isinstance(value, float) and value.is_integer() and abs(value) < 2 ** 53:
        return int(value)
    if isinstance(value, list):
        return [whole(v) for v in value]
    return {k: whole(v) for k, v in value.items()} if isinstance(value, dict) else value


def payload(shape, values, keys=("value", "series", "rows", "matrix", "points", "events", "target", "limits", "unit")):
    """Canonical text of the stored measurements, ignoring labels and provenance."""
    kept = {key: values[key] for key in keys if key in values}
    if shape == "single" and "value" in keys:
        kept["value"] = readings.scalar(values)
    return json.dumps(whole(kept), ensure_ascii=False, sort_keys=True)


def comparison_basis(values):
    """Identify the numbers that a handwritten comparison such as '직전보다 +2%' was written for."""
    return digest(payload("single", values, ("value", "series", "target", "unit")))[:12]


def incompatibility(source, target, values):
    if source["shape"] != target["shape"]:
        return "이 부품은 다른 모양의 데이터가 필요해요."
    shape, kind = target["shape"], target["kind"]
    if not isinstance(values, dict):
        return "저장된 데이터를 읽을 수 없어요."
    if shape in {"series", "rows", "matrix", "points", "events"}:
        if shape in values and not isinstance(values[shape], list):
            return "자료가 항목별 목록으로 저장되어 있어야 해요."
    if shape == "series" and kind != "alert-list":
        for item in charts.items(values, "series"):
            v = item.get("value") if isinstance(item, dict) else item
            if v is not None and charts.number(v) is None:
                return "이 부품에는 숫자나 비워 둔 값만 넣을 수 있어요."
        if kind in {"donut", "pareto"} and any(v is not None and v < 0 for _, v in charts.series(values)):
            return "음수가 들어 있으면 비율을 비교할 수 없어요."
    if kind == "stacked-bar" and any(
        not isinstance(row, dict) or not isinstance(row.get("segments"), dict)
        for row in charts.items(values, "rows")
    ):
        return "막대마다 어떤 항목으로 나뉘는지 값이 필요해요."
    if shape == "rows" and kind != "stacked-bar" and any(
        not isinstance(row, dict) or "value" not in row for row in charts.items(values, "rows")
    ):
        return "목록의 각 항목에서 읽을 값이 필요해요."
    if shape == "single":
        history = charts.items(values, "series")
        value = values.get("value", history[-1] if history else None)
        if isinstance(value, dict) and "value" not in values:
            value = value.get("value")
        if value is not None and readings.scalar(values) is None:
            return "현재 값이 숫자로 저장되어 있어야 해요."
    if kind in {"gauge", "progress"}:
        current, target_value = readings.scalar(values), readings.goal(values)
        if current is not None and (target_value is None or target_value <= 0 or current < 0):
            return "현재 값은 0 이상이고 목표값은 0보다 커야 해요."
    return ""


def swap(doc, node, variant, kind=None):
    fields, values = data(doc, node)
    original = node.attrs["data-part"]
    if kind is not None and kind != original:
        library = catalog()
        if not isinstance(kind, str) or kind not in library:
            raise ValueError("바꿀 부품을 찾을 수 없어요.")
        reason = incompatibility(library[original], library[kind], values)
        if reason:
            raise ValueError(reason)
    return render(kind or original, variant, part_id=node.id, name=node.name,
                  slot=node.attrs["data-slot"], style=node.attrs.get("style", ""),
                  fields=fields, values=values)


def example(kind):
    if kind["kind"] == "stacked-bar":
        return {"unit": "대", "rows": [
            {"label": "가 구역", "segments": {"가동": 24, "점검": 4, "대기": 2}},
            {"label": "나 구역", "segments": {"가동": 17, "점검": 3, "대기": 6}},
        ]}
    return {
        "none": {},
        "single": {"value": 74, "target": 90, "unit": "%", "series": [55, 63, 61, None, 74]},
        "series": {"unit": "건", "series": [
            {"label": label, "value": value} for label, value in
            zip(("가 구역", "나 구역", "다 구역", "라 구역", "마 구역"), (18, 12, None, 9, 5))
        ]},
        "rows": {"rows": [
            {"label": "냉각기 점검", "value": "09:00" if kind["kind"] == "activity-log" else "24대",
             "detail": "가 구역"},
            {"label": "공급 장치 확인", "value": "09:20" if kind["kind"] == "activity-log" else "18대",
             "detail": "나 구역"},
        ]},
        "matrix": {"unit": "건", "matrix": [[1, 2, None, 5], [4, 5, 11, 9], [2, 5, 8, 3]]},
        "points": {"unit": "분", "x_unit": "대", "points": [
            {"x": x, "y": y} for x, y in ((5, 8), (7, 6), (9, 10), (10, 13), (11, 11), (15, 16))
        ]},
        "events": {"unit": "시", "events": [
            {"start": 7, "end": 9, "label": "가동"}, {"start": 9, "end": 10, "label": "점검"},
            {"start": 10, "end": 13, "label": "재가동"},
        ]},
    }[kind["shape"]]


def previews(kind):
    return [{**v, "html": render(kind["kind"], v["id"], part_id="preview",
                                name=kind["name"], slot="미리보기", values=example(kind))}
            for v in kind["variants"]]


def gallery(output):
    library = catalog()
    sections = []
    for category, label in CATEGORIES.items():
        kinds = []
        for kind in library.values():
            if kind["category"] != category:
                continue
            options = []
            for variant in previews(kind):
                warning = variant.get("warn")
                note = ""
                if warning:
                    other_kind, _, other_variant = warning["instead"].rpartition("/")
                    alternative = library[other_kind] if other_kind else kind
                    other_name = next(v["name"] for v in alternative["variants"] if v["id"] == other_variant)
                    note = f'<p class="dm-gallery-note">{escape(warning["why"])} · 대신 {escape(other_name)}</p>'
                html = variant["html"].replace('data-part-id="preview"',
                                               f'data-part-id="{kind["kind"]}-{variant["id"]}"', 1)
                options.append(f'<div><h4>{escape(variant["name"])}</h4><p>{escape(variant["when"])}</p>{note}{html}</div>')
            kinds.append(f'<section><h3>{escape(kind["name"])}</h3><div class="dm-gallery-grid">{"".join(options)}</div></section>')
        sections.append(f'<section><h2>{label}</h2>{"".join(kinds)}</section>')
    atomic(output, """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>대시보드 부품 모음</title><style id="dm-parts-css">
""" + read(ASSETS / "parts.css") + """</style></head>
<body class="dm-gallery"><main>
<header><h1>대시보드 부품 모음</h1><button class="dm-control" id="theme" type="button">어두운 화면으로 보기</button></header>
<p class="dm-gallery-note">미리보기의 숫자와 기록은 가짜 데이터예요.</p>
""" + "\n".join(sections) + """
</main><script>
const button = document.querySelector("#theme");
let dark = matchMedia("(prefers-color-scheme: dark)").matches;
function update() {
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
  button.textContent = dark ? "밝은 화면으로 보기" : "어두운 화면으로 보기";
}
button.onclick = () => { dark = !dark; update(); };
update();
</script></body></html>
""")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["gallery"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    gallery(args.output)
    print(args.output)

