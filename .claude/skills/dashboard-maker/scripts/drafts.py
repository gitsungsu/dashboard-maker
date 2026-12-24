"""Validate plans and render standalone, editable drafts."""
import json
import re
from html import escape

import parts
import tables
from htmldoc import Document, digest, read, with_attrs

LAYOUTS = {
    "numbers": (6, "숫자 요약형"),
    "menu": (6, "왼쪽 메뉴형"),
    "issues": (6, "이상 먼저 보기"),
    "wall": (4, "멀리서 보는 상태판"),
    "focus": (6, "큰 그래프 중심"),
    "table": (4, "넓은 표 중심"),
}
# background, surface, primary, secondary, border, accent, text on accent
MOODS = {
    "cool": (("f1f4f6", "ffffff", "1c2930", "526872", "d6e0e5", "12766c", "ffffff"),
             ("171c21", "22292f", "e7edf0", "aab9c0", "3d4a53", "6ddbc8", "16252a"), 12),
    "warm": (("f3f1ee", "fffdfa", "2e2823", "665a4e", "ded8ce", "9a451a", "ffffff"),
             ("201e1b", "292622", "f2ebe0", "c0b4a6", "51463b", "f2ad79", "302016"), 8),
    "ink": (("f1f2f7", "ffffff", "232735", "555e72", "d9dde8", "384f9b", "ffffff"),
            ("191c26", "232835", "eaeef9", "b5bed4", "424a62", "a7bafa", "202641"), 16),
    "forest": (("f2f5f2", "ffffff", "1b2920", "4c6253", "d4dfd6", "156b43", "ffffff"),
               ("161d18", "202a23", "e7efe9", "a4b8aa", "3b4a40", "6ee0a8", "11281d"), 10),
    "slate": (("f2f4f7", "ffffff", "1c2530", "4f5f70", "d5dce5", "25538a", "ffffff"),
              ("161b22", "212832", "e8eef5", "a7b5c6", "3c4857", "89bdf8", "132338"), 8),
    "plum": (("f5f2f7", "ffffff", "281e30", "5e506b", "dfd7e6", "6d3b8e", "ffffff"),
             ("1b1721", "26202e", "efeaf4", "b7a9c4", "463c52", "d2a6f5", "241433"), 12),
}
DENSITIES = {"compact": (12, 16), "standard": (16, 20), "airy": (20, 24)}
ROLES = ("bg", "surface", "ink", "muted", "border", "accent", "accent-ink")
FONTS = '"맑은 고딕","Apple SD Gothic Neo",system-ui,sans-serif'
DIRECTION = ("product", "character", "world", "moments", "signature")
STATES = {"로딩": "값을 불러오고 있어요.", "빈 화면": "표시할 값이 없어요.",
          "오류": "값을 불러오지 못했어요. 다시 시도해 주세요.",
          "값이 없을 때": "값 없음"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text_fields(record, keys):
    require(isinstance(record, dict), "항목을 이름과 값으로 적어 주세요.")
    for key in keys:
        require(isinstance(record.get(key), str) and record[key].strip(), f"{key} 내용을 적어 주세요.")


def position_grid(sizes, columns):
    """Sparse row-first placement, matching the draft grid."""
    occupied = set()
    row, col = 1, 1
    for width, height in sizes:
        width = min(width, columns)
        while True:
            if col + width - 1 > columns:
                row, col = row + 1, 1
            cells = {(r, c) for r in range(row, row + height) for c in range(col, col + width)}
            if not cells & occupied:
                break
            col += 1
        occupied.update(cells)
        yield row, col


def layout_difference(first, second):
    """Compare occupied areas on a common 12-column grid, ignoring names and colours."""
    def areas(draft):
        cols = LAYOUTS[draft["layout"]][0]
        step = 12 // cols
        sizes = [(part["size"]["columns"], part["size"]["rows"]) for part in draft["parts"]]
        return {(r, c): part["kind"]
                for part, (row, col), (width, height) in zip(draft["parts"], position_grid(sizes, cols), sizes)
                for r in range(row, row + height)
                for c in range((col - 1) * step, (col + width - 1) * step)}
    a, b = areas(first), areas(second)
    return sum(a.get(cell) != b.get(cell) for cell in a.keys() | b.keys()) / max(1, len(a.keys() | b.keys()))


def validate(plan):
    plan = tables.fill(plan)
    text_fields(plan, ("name", "purpose", "viewer", "screen"))
    text_fields(plan.get("direction"), DIRECTION)
    data = plan.get("data")
    require(isinstance(data, dict) and data, "공통으로 쓸 데이터 항목을 적어 주세요.")
    for item in data.values():
        text_fields(item, ("name", "unit", "shape", "asof"))
        if "source" in item:
            require(not item.get("given"), "공개 자료 출처(source)와 받은 자료(given)는 함께 쓸 수 없어요.")
            text_fields(item["source"], ("name", "url", "license", "method"))
            require(item["source"]["url"].startswith("https://"), "공개 자료의 출처 주소를 적어 주세요.")
        if "given" in item:
            require(isinstance(item["given"], bool), "given 값은 참/거짓으로 적어 주세요.")
        require(isinstance(item.get("sample"), dict) and item["sample"], "데이터 예시를 적어 주세요.")
        shape = item["shape"]
        field = "value" if shape == "single" else shape
        require(shape in {"single", "series", "rows", "points", "matrix", "events"}
                and field in item["sample"] and
                (shape == "single" or isinstance(item["sample"][field], list)),
                f"{item['name']}의 표기 형식과 예시 값이 달라요.")
        require(any(key in item for key in ("target", "limits")), "목표나 한계를 적어 주세요. 없으면 null로 적어요.")
        if item.get("limits") is not None:
            require(isinstance(item["limits"], dict), "한계는 항목별로 적어 주세요.")
    drafts = plan.get("drafts")
    require(isinstance(drafts, list) and len(drafts) == 3, "시안은 3개를 적어 주세요.")
    library = parts.catalog()
    for draft in drafts:
        text_fields(draft, ("name", "layout", "mood", "density", "difference", "good", "tradeoff"))
        require(draft["layout"] in LAYOUTS and draft["mood"] in MOODS and draft["density"] in DENSITIES,
                "배치, 분위기, 간격은 안내에 있는 이름을 골라 주세요.")
        cols = LAYOUTS[draft["layout"]][0]
        require(isinstance(draft.get("parts"), list) and draft["parts"], "시안의 부품을 적어 주세요.")
        ids, used = set(), set()
        for part in draft["parts"]:
            text_fields(part, ("id", "kind", "variant", "slot", "reason"))
            require(part["id"] not in ids and re.fullmatch(r"[\w-]+", part["id"]), "부품 번호가 겹치거나 읽기 어려워요.")
            ids.add(part["id"])
            size = part.get("size")
            require(isinstance(size, dict) and type(size.get("columns")) is int and type(size.get("rows")) is int
                    and 1 <= size["columns"] <= cols and 1 <= size["rows"] <= 4, "부품의 칸 수를 확인해 주세요.")
            kind = library.get(part["kind"])
            require(kind and any(v["id"] == part["variant"] for v in kind["variants"]), "부품이나 모양을 찾을 수 없어요.")
            item_id = part.get("data")
            require(item_id is None or isinstance(item_id, str) and item_id in data, "데이터 항목 이름을 확인해 주세요.")
            require((item_id is None and kind["shape"] == "none") or
                    (item_id is not None and data[item_id]["shape"] == kind["shape"]),
                    f"{kind['name']}에 맞는 데이터 형식을 골라 주세요.")
            if part.get("control") is not None:
                require(item_id is None, "필터 부품에는 데이터 항목 대신 control만 적어 주세요.")
                tables.validate_control(plan, part["kind"], part["variant"], part["control"])
            if item_id is not None:
                used.add(item_id)
                issue = parts.incompatibility(kind, kind, values_for(item_id, data[item_id]))
                require(not issue, f"{data[item_id]['name']} · {issue}")
        require(used == data.keys(), "세 시안에 공통 데이터 항목을 모두 넣어 주세요.")
    for i, first in enumerate(drafts):
        for second in drafts[i + 1:]:
            require(first["layout"] != second["layout"], "세 시안은 서로 다른 배치를 골라 주세요.")
            require(layout_difference(first, second) >= .30, "두 시안의 자리가 너무 비슷해요. 먼저 읽는 부품이나 크기를 바꿔 주세요.")
    return plan


def values_for(key, item):
    values = {**item["sample"], "unit": item["unit"], "item": key, "label": item["name"],
              "shape": item["shape"], "asof": item["asof"], "fake": True}
    if item.get("source"):
        values.update(fake=False, source=item["source"])
    elif item.get("given"):
        values.update(fake=False, given=True)
    if item.get("target") is not None:
        values["target"] = item["target"]
    if item.get("limits") is not None:
        values["limits"] = item["limits"]
        values.update({k: v for k, v in item["limits"].items() if k in {"lower", "upper"}})
    if item.get("excluded"):
        values["excluded"] = item["excluded"]
    return values


def tokens(design):
    light, dark, radius = MOODS[design["mood"]]
    gap, padding = DENSITIES[design["density"]]
    return {"colours": dict(zip(ROLES, zip(light, dark))), "radius": radius, "gap": gap,
            "padding": padding, "font": FONTS, "body": 16, "title": 28, "line_height": 1.55,
            "number": 32, "grid_step": 4}


def tracks(design):
    layout = design["layout"]
    if layout == "menu":
        return "repeat(2,minmax(0,124px)) repeat(4,minmax(0,1fr))"
    if layout == "focus":
        return "repeat(4,minmax(0,1fr)) repeat(2,minmax(0,144px))"
    return f"repeat({LAYOUTS[layout][0]},minmax(0,1fr))"


def css(design):
    t = tokens(design)
    palette = " ".join(f"--dm-{key}: light-dark(#{a},#{b});" for key, (a, b) in t["colours"].items())
    return f"""
:root {{ {palette} }}
body {{ margin: 0; background: var(--dm-bg); color: var(--dm-ink); font: {t['body']}px/{t['line_height']} {t['font']}; word-break: keep-all; overflow-wrap: anywhere; }}
main {{ box-sizing: border-box; max-width: 1440px; margin: auto; padding: {t['padding']}px; display: grid; gap: {t['gap']}px;
  grid-template-columns: {tracks(design)}; grid-auto-rows: minmax(88px,auto); }}
main > .dm-part {{ font-family: inherit; line-height: inherit; padding: {t['padding']}px; border-radius: {t['radius']}px; }}
.dm-part h1 {{ font-size: {t['title']}px; letter-spacing: -.02em; text-wrap: balance; }}
.dm-part .dm-value {{ font-size: {t['number']}px; }}
.dm-part .dm-meta {{ font-size: 12px; }}
.dm-trend > .dm-chart {{ max-width: 720px; margin-inline: auto; }}
.dm-trend > .dm-chart-axis {{ box-sizing: border-box; width: min(100%,720px); margin-inline: auto; padding-inline-start: min(20%,144px); }}
.dm-control, summary {{ min-height: 24px; }}
@media (max-width: 720px) {{
  main {{ padding: 12px; gap: 12px; grid-template-columns: minmax(0,1fr); grid-auto-rows: auto; }}
  main > [data-part-id] {{ grid-column: auto !important; grid-row: auto !important; padding: 16px; }}
  .dm-part h1 {{ font-size: 24px; }}
}}
"""


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")


def metadata(doc):
    node = next((n for n in doc.nodes if n.attrs.get("id") == "dm-project"
                 and n.attrs.get("type") == "application/json"), None)
    return json.loads(doc.source[node.body:node.close]) if node else {}


def page(meta, fragments, data=None):
    title = escape(meta["name"])
    return (f'<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f'<title>{title}</title>\n<style id="dm-parts-css">\n' + read(parts.ASSETS / "parts.css")
            + '\n</style>\n<style>\n' + css(meta["design"]) + '</style>\n'
            + '<script id="dm-project" type="application/json">' + encoded(meta)
            + ("</script>\n" '<script id="dm-data" type="application/json">' + tables.encode(data) if data else "")
            + f'</script>\n</head>\n<body><main data-columns="{LAYOUTS[meta["design"]["layout"]][0]}">\n' + "\n".join(fragments) + '\n</main></body></html>\n')


def render_part(part, *, children=()):
    fragment = parts.render(part["kind"], part["variant"], part_id=part["id"], name=part["name"],
                            slot=part["slot"], style=part["style"], fields=part["fields"], values=part.get("values", {}))
    node = Document(fragment).parts[part["id"]]
    if part.get("override"):
        fragment = with_attrs(fragment[:node.body], {"data-user-choice": "true"}) + fragment[node.body:]
        node = Document(fragment).parts[part["id"]]
    return fragment[:node.close] + "".join(children) + fragment[node.close:]


def draft_page(plan, draft):
    plan = tables.fill(plan)
    library, data = parts.catalog(), tables.embedded(plan)
    baseline, fragments = {}, []
    for part in draft["parts"]:
        kind = library[part["kind"]]
        key = part.get("data")
        values = values_for(key, plan["data"][key]) if key else (
            tables.control_values(data, part["control"]) if part.get("control") else {}
        )
        fields = dict(part.get("fields", {}))
        fields.setdefault("title", values.get("label", plan["name"] if kind["kind"] == "header" else kind["name"]))
        if key:
            if not values["fake"] and values.get("source"):
                origin = "공개 자료 · " + values["source"]["name"]
            elif not values["fake"] and values.get("given"):
                origin = "받은 자료"
            else:
                origin = "가짜 데이터"
            fields["asof"] = f"{origin} · 단위 {values['unit']} · 기준 {values['asof']}"
            fields["asof"] = tables.note_excluded(fields["asof"], values.get("excluded"))
            text = tables.comparison(data, data["items"][key], values["unit"]) if data and key in data["items"] else None
            if text is not None:
                fields["delta"] = text
            if kind["kind"] == "kpi":
                fields.setdefault("delta", f"목표 {values['target']}{values['unit']}" if "target" in values else "")
        if kind["kind"] == "header":
            asof = ", ".join(dict.fromkeys(item["asof"] for item in plan["data"].values()))
            origins = dict.fromkeys(
                "공개 자료" if item.get("source") else ("받은 자료" if item.get("given") else "가짜 데이터")
                for item in plan["data"].values()
            )
            fields["asof"] = f"{' / '.join(origins)} · 단위 항목별 표시 · 기준 {asof}"
        w, h = part["size"]["columns"], part["size"]["rows"]
        style = f"grid-column: span {w}; grid-row: span {h}"
        fragment = render_part({**part, "name": kind["name"] + (f" · {fields['title']}" if values else ""),
                                "style": style, "fields": fields, "values": values})
        baseline[part["id"]] = {"hash": digest(fragment), "reason": part["reason"], "order": len(fragments)}
        fragments.append(fragment)
    meta = {key: plan[key] for key in ("name", "purpose", "viewer", "screen", "direction")}
    meta["design"] = {key: draft[key] for key in ("name", "layout", "mood", "density")}
    meta["baseline"] = baseline
    return page(meta, fragments, data)

