"""Export layout and data from the current draft, including the editor's changes."""
import argparse
import copy
import json
import re
import sys
from pathlib import Path

import drafts
import editor
import inventory
import parts
import questions
import tables
import terms
from htmldoc import Document, atomic, digest, read, projected


def repeat_span(style, axis):
    match = re.search(rf"\bgrid-{axis}\s*:\s*span\s+(\d+)", style)
    return int(match[1]) if match else 1


def view_behavior(doc, node, values=None, data=None):
    ctrl = (values or {}).get("control") if isinstance(values, dict) else None
    if isinstance(ctrl, dict) and data:
        src_tbl = data.get("tables", {}).get(ctrl.get("table"), {})
        t_name = src_tbl.get("name", ctrl.get("table", ""))
        c_name = next(
            (c["name"] for c in src_tbl.get("columns", []) if c["key"] == ctrl.get("column")),
            ctrl.get("column", ""),
        )
        return [f"표 ‘{t_name}’의 {c_name} 열을 기준으로 연결된 부품을 거릅니다. 필터를 켜면 편집이 잠시 잠기고, 끄면 원래 값으로 돌아옵니다."]
    events = []
    for item in doc.nodes:
        if item is node or not (node.body <= item.start < item.end <= node.close):
            continue
        nearest = item.parent
        while nearest and not nearest.id:
            nearest = nearest.parent
        if nearest is not node:
            continue
        if item.tag == "title" and item.parent.tag in {"svg", "circle", "rect", "path"}:
            events.append("마우스를 올리면 " + "".join(parts.FieldText(doc.source[item.body:item.close]).fragments) + " 안내가 보입니다.")
        elif item.tag == "details":
            events.append("접힌 제목을 누르면 설명을 펴거나 접습니다.")
        elif item.tag in {"input", "select", "button"}:
            events.append("입력하거나 고를 수 있습니다. 시안에서 실제 자료를 불러오거나 바꾸지는 않습니다.")
    return list(dict.fromkeys(events)) or ["마우스를 올리거나 눌러도 따로 바뀌는 내용이 없습니다."]


def evaluate_case(source_data, edits=None, filters=None, item_units=None):
    """Evaluate all items in source_data under the given cell edits and filters."""
    data = copy.deepcopy(source_data)
    for ed in edits or []:
        tbl = data["tables"][ed["table"]]
        at = tables.index(tbl, ed["col"])
        tbl["rows"][ed["row"]][at] = ed["value"]
    resolved = tables.resolve_filters(data, filters or [])
    expected = {}
    for ikey, item in data.get("items", {}).items():
        outcome = tables.apply_filters_to_item(data, item, resolved)
        if resolved and not outcome["applied"]:
            expected[ikey] = {"skipped": True}
            continue
        if outcome["error"] is not None:
            expected[ikey] = {"error": outcome["error"]}
            continue
        eff_item = outcome["eff_item"]
        sample = outcome["sample"]
        excluded = outcome["excluded"]
        if resolved and outcome["no_rows"] and item["shape"] == "single":
            entry = {"value": None, "shown": "해당 자료 없음", "excluded": 0}
        elif item["shape"] == "single":
            entry = {
                "value": sample["value"],
                "shown": parts.charts.fmt(sample["value"]),
                "excluded": excluded,
            }
        else:
            entry = {**sample, "excluded": excluded}
        if item.get("compare"):
            unit = (item_units or {}).get(ikey, "")
            comp = tables.comparison(data, eff_item, unit)
            if comp is not None:
                entry["delta"] = comp
        expected[ikey] = entry
    return expected


def build_cases(source_data, item_units=None):
    """Generate baseline, highest-impact blank-cell, and filter verification cases."""
    cases = []
    baseline_expected = evaluate_case(source_data, [], [], item_units=item_units)
    cases.append({
        "name": "그대로",
        "edits": [],
        "filters": [],
        "expected": baseline_expected,
    })

    def values_only(expected):
        return {k: {n: v for n, v in e.items() if n != "excluded"} for k, e in expected.items()}

    # Scan first 200 non-null numeric cells across tables; pick the one that changes the most item values.
    checked = 0
    best = None
    for t_key, table in source_data.get("tables", {}).items():
        num_cols = [(i, c) for i, c in enumerate(table["columns"]) if c["type"] == "number"]
        for r_idx, row in enumerate(table["rows"]):
            for c_idx, col in num_cols:
                if row[c_idx] is None:
                    continue
                if checked >= 200:
                    break
                checked += 1
                edits = [{"table": t_key, "row": r_idx, "col": col["key"], "value": None}]
                cand = evaluate_case(source_data, edits, [], item_units=item_units)
                before, after = values_only(baseline_expected), values_only(cand)
                diff_count = sum(after[k] != before[k] for k in before)
                if best is None or diff_count > best[0]:
                    row_lbl = next(
                        (str(row[j]) for j, cc in enumerate(table["columns"])
                         if cc["type"] in {"time", "category"} and row[j] is not None),
                        f"{r_idx + 1}행",
                    )
                    best = (diff_count, f"{row_lbl}의 {questions.josa(col['name'], '이', '가')} 비었을 때", edits, cand)
            if checked >= 200:
                break
        if checked >= 200:
            break
    if best is not None:
        cases.append({
            "name": best[1],
            "edits": best[2],
            "filters": [],
            "expected": best[3],
        })

    # Filter case: first category column with >=2 distinct values, else second half of first valid time col.
    filter_case = None
    for t_key, table in source_data.get("tables", {}).items():
        for col in table["columns"]:
            if col["type"] == "category":
                opts = tables.control_options(table, col["key"])
                if len(opts) >= 2:
                    flts = [{"table": t_key, "column": col["key"], "in": [opts[0]]}]
                    filter_case = {
                        "name": f"{col['name']} = {opts[0]}",
                        "edits": [],
                        "filters": flts,
                        "expected": evaluate_case(source_data, [], flts, item_units=item_units),
                    }
                    break
        if filter_case:
            break
    if not filter_case:
        for t_key, table in source_data.get("tables", {}).items():
            for col in table["columns"]:
                if col["type"] == "time":
                    opts = tables.control_options(table, col["key"])
                    if len(opts) >= 2 and inventory.analyze_time_labels(opts)["status"] == "valid":
                        second_half = opts[len(opts) // 2:]
                        flts = [{"table": t_key, "column": col["key"], "in": second_half}]
                        filter_case = {
                            "name": f"{col['name']} 뒤쪽 절반 ({second_half[0]}~{second_half[-1]})",
                            "edits": [],
                            "filters": flts,
                            "expected": evaluate_case(source_data, [], flts, item_units=item_units),
                        }
                        break
            if filter_case:
                break
    cases_note = None
    if filter_case:
        cases.append(filter_case)
    else:
        cases_note = "값이 2개 이상인 구분·시간 열이 없어 필터 검증 사례를 생략했어요."
    return cases, cases_note


def collect(path, source, decisions=None):
    doc = Document(source)
    meta = drafts.metadata(doc)
    if not meta:
        raise ValueError("계획에서 만든 시안의 화면 정보가 없어요.")
    design = meta["design"]
    columns = drafts.LAYOUTS[design["layout"]][0]
    notes = editor.notes_at(editor.state_dir(path))
    library = parts.catalog()
    data = tables.load(doc)
    links = {node.id: tables.explain(data, item) for node, _, item in tables.bound(doc, data)} if data else {}
    items = []
    for index, node in enumerate(doc.parts.values()):
        attrs = node.attrs
        kind, variant_id = attrs["data-part"], attrs["data-variant"]
        definition = library[kind]
        variant = next(v for v in definition["variants"] if v["id"] == variant_id)
        word = terms.by_id()[definition["term"]]
        style = attrs.get("style", "")
        fields, values = parts.data(doc, node)
        saved = meta.get("baseline", {}).get(node.id, {})
        requests = [note["request"] for note in notes
                    if note.get("part_id") == node.id and note.get("status") == "done"]
        own = projected(doc, {child.id for child in doc.descendants(node)}, node, own=True)
        unchanged = saved.get("hash") == digest(own) and saved.get("order") == index
        reason = saved["reason"] if unchanged else "에디터에서 바꿈 · " + (" / ".join(requests) if requests else variant["when"])
        parent = node.parent
        while parent and not parent.id:
            parent = parent.parent
        states = dict(drafts.STATES)
        if kind == "loading":
            states["로딩"] = fields.get("description") or fields.get("title", states["로딩"])
        if kind == "empty-state":
            states["빈 화면"] = fields.get("description") or fields.get("title", states["빈 화면"])
        if kind == "error-state":
            states["오류"] = fields.get("description") or fields.get("title", states["오류"])
        rendered_text = "".join(parts.FieldText(doc.fragment(node)).fragments)
        missing = re.search(r"값 없음 \d+개", rendered_text)
        if missing:
            states["값이 없을 때"] = missing[0]
        items.append({"id": node.id, "name": node.name, "kind": kind, "variant": variant_id,
                      "terms": {"ko": definition["name"], "en": definition["en"],
                                "dictionary": word["name"]},
                      "variant_name": variant["name"], "slot": attrs["data-slot"], "order": index + 1,
                      "parent": parent.id if parent else None,
                      "size": {"columns": repeat_span(style, "column"), "rows": repeat_span(style, "row")},
                      "fields": fields, "visible_fields": list(doc.own_fields(node)),
                      "values": values, "style": style, "reason": reason,
                      "data": {"name": values.get("label", fields.get("title", node.name)), "unit": values.get("unit"),
                               "shape": definition["shape"], "target": values.get("target"), "limits": values.get("limits"),
                               "asof": values.get("asof", fields.get("asof", "")), "fake": bool(values.get("fake") or "가짜 데이터" in fields.get("asof", "")),
                               "given": bool(values.get("given") and not values.get("fake")),
                               "user_modified": bool(values.get("user_modified")),
                               "sample": {key: values[key] for key in ("value", "series", "rows", "matrix", "points", "events") if key in values}},
                      "states": states, "interactions": view_behavior(doc, node, values, data),
                      "override": attrs.get("data-user-choice") == "true",
                      "warning": variant.get("warn", {}).get("why"),
                      **({"formula": links[node.id]} if node.id in links else {})})
    tops = [part for part in items if not part["parent"]]
    sizes = [(part["size"]["columns"], part["size"]["rows"]) for part in tops]
    for part, (row, column) in zip(tops, drafts.position_grid(sizes, columns)):
        part["position"] = {"row": row, "column": column}
    for part in items:
        part.setdefault("position", {"inside": part["parent"]})
    item_units = {}
    if data:
        for node, values, _ in tables.bound(doc, data):
            ikey = values.get("item")
            if ikey and values.get("unit") and ikey not in item_units:
                item_units[ikey] = str(values["unit"])
        cases, cases_note = build_cases(data, item_units)
    else:
        cases, cases_note = None, None
    return {"version": 1, **{k: meta[k] for k in ("name", "purpose", "viewer", "screen", "direction")},
            "design": design, "tokens": drafts.tokens(design),
            "grid": {"columns": columns, "tracks": drafts.tracks(design), "gap": drafts.tokens(design)["gap"], "min_row_height": 88,
                     "max_width": 1440, "mobile": {"at": 390, "breakpoint": 720, "columns": 1,
                                                  "gap": 12, "edge": 12, "padding": 16, "title": 24,
                                                  "order": [part["id"] for part in tops]}},
            "parts": items,
            **({"source_data": data, "cases": cases} if data else {}),
            **({"cases_note": cases_note} if cases_note else {}),
            "decisions": decisions or {}}


def sample_text(value):
    if value is None:
        return "값 없음"
    if isinstance(value, dict):
        labels = {"x": "가로", "y": "세로", "start": "시작", "end": "끝",
                  "value": "값", "detail": "설명", "segments": "구성"}
        pieces = [str(value["label"])] if "label" in value else []
        pieces += [f"{labels.get(k, k)} {sample_text(v)}" for k, v in value.items() if k != "label"]
        return " ".join(pieces) or "없음"
    if isinstance(value, list):
        return " / ".join(map(sample_text, value)) or "없음"
    return str(value)


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def markdown(spec):
    grid = spec["grid"]
    t = spec["tokens"]
    out = [f"# {spec['name']} 설계서", "", f"- 목적 · {spec['purpose']}", f"- 보는 사람 · {spec['viewer']}",
           f"- 화면 · {spec['screen']}", "", "## 화면 배치", "",
           f"넓은 화면은 {grid['columns']}열, 간격 {grid['gap']}px, 한 줄 최소 높이 {grid['min_row_height']}px입니다.",
           "폭 390px에서는 읽는 순서대로 한 열에 놓고, 바깥 여백과 부품 사이 간격을 각각 12px로 둡니다.",
           "", "~~~text"]
    top = [part for part in spec["parts"] if not part["parent"]]
    count = max((p["position"]["row"] + p["size"]["rows"] - 1 for p in top), default=0)
    for row in range(1, count + 1):
        labels = ["·"] * grid["columns"]
        for p in top:
            r, c = p["position"]["row"], p["position"]["column"]
            if r <= row < r + p["size"]["rows"]:
                labels[c-1] = p["id"] if r == row else "↑"
                for j in range(c, min(len(labels), c - 1 + p["size"]["columns"])):
                    labels[j] = "─"
        out.append(" | ".join(labels))
    out += ["~~~", ""]
    if spec["design"]["layout"] == "menu":
        out += ["왼쪽 첫 두 열의 폭은 각각 최대 124px입니다. 나머지 네 열은 남은 폭을 똑같이 나눕니다.", ""]
    elif spec["design"]["layout"] == "focus":
        out += ["오른쪽 두 열의 폭은 각각 최대 144px입니다. 나머지 네 열은 남은 폭을 똑같이 나눕니다.", ""]
    out += ["## 색과 글자", "", "| 쓰임 | 밝은 화면 | 어두운 화면 |", "|---|---|---|"]
    roles = ("화면 바탕", "부품 바탕", "주요 글자", "보조 글자", "테두리", "강조", "강조 바탕 위 글자")
    for key, label in zip(drafts.ROLES, roles):
        a, b = t["colours"][key]
        out.append(f"| {label} | #{a} | #{b} |")
    out += ["", f"글꼴은 {t['font']} 순서로 고릅니다. 기본 {t['body']}px, 제목 {t['title']}px, 주요 숫자 {t['number']}px, 줄 높이 {t['line_height']}배입니다.",
            f"간격은 {t['grid_step']}px 단위로 잡습니다. 부품 안쪽 여백은 {t['padding']}px, 모서리는 {t['radius']}px입니다.",
            "", "## 부품", ""]
    for p in spec["parts"]:
        pos, data = p["position"], p["data"]
        place = f"{pos['inside']} 안쪽" if "inside" in pos else f"{pos['row']}행 {pos['column']}열 시작"
        out += [f"### {p['name']} ({p['id']})", "",
                f"- 종류와 모양 · {p['terms']['ko']} / {p['terms']['en']} · {p['variant_name']}",
                f"- 자리와 크기 · {p['slot']}, {place}, 열 {p['size']['columns']}칸 × 행 {p['size']['rows']}칸, 읽는 순서 {p['order']}",
                f"- 고른 이유 · {p['reason']}"]
        field_labels = {"title": "제목", "description": "설명", "first": "첫 항목", "second": "둘째 항목",
                        "third": "셋째 항목", "action": "버튼", "delta": "비교 값", "value": "표시 값", "unit": "표시 단위"}
        visible = [f"{label} ‘{p['fields'][key]}’" for key, label in field_labels.items()
                   if key in p["visible_fields"] and p["fields"].get(key)]
        if visible:
            out.append("- 화면에 보이는 글자 · " + ", ".join(visible))
        if data["shape"] != "none":
            sample = " / ".join(sample_text(v) for v in data["sample"].values()) or "없음"
            shape = {"single": "숫자 하나", "series": "값의 순서", "rows": "항목 목록",
                     "matrix": "격자", "points": "가로·세로 값", "events": "시작·끝 시각"}[data["shape"]]
            target = data["target"] if data["target"] is not None else "없음"
            limits = data["limits"] if data["limits"] is not None else "없음"
            out += [f"- 데이터 · {data['name']} · 단위 {data['unit'] or '기록 없음'} · 형식 {shape}",
                    f"- 기준과 한계 · {data['asof'] or '기록 없음'} · 목표 {target} · 한계 {limits}",
                    f"- 예시 값{' (가짜 데이터)' if data['fake'] else (' (받은 자료)' if data.get('given') else '')} · {sample}"]
            if p.get("formula"):
                out.append(f"- 계산식 · {p['formula']}")
            if p["values"].get("detached"):
                out.append("- 계산식 · 원본 표와 연결을 끊고 따로 정한 값")
            provenance = p["values"].get("source")
            if isinstance(provenance, dict) and provenance.get("name"):
                modified_note = " · 공개 자료 기반 · 사용자 수정" if p["data"].get("user_modified") else ""
                out.append(f"- 출처 · {provenance['name']} · {provenance.get('license', '')} · {provenance.get('url', '')}{modified_note}")
                out.append(f"- 집계 방식 · {provenance.get('method', '')}")
        if p["style"]:
            style = dict(rule.strip().split(":", 1) for rule in p["style"].split(";") if ":" in rule)
            labels = {"min-height": "최소 높이", "font-size": "글자 크기", "background": "부품 바탕",
                      "color": "글자 색", "--dm-accent": "강조 색"}
            changes = [f"{label} {style[key].strip()}" for key, label in labels.items() if key in style]
            if changes:
                out.append("- 부품 모양 값 · " + ", ".join(changes))
        out += [f"- {label} · {message}" for label, message in p["states"].items()]
        out += ["- 마우스 및 클릭 · " + " ".join(p["interactions"])]
        if p["values"].get("control"):
            ctrl = p["values"]["control"]
            src_tbl = spec.get("source_data", {}).get("tables", {}).get(ctrl.get("table"), {})
            t_name = src_tbl.get("name", ctrl.get("table", ""))
            c_name = next((c["name"] for c in src_tbl.get("columns", []) if c["key"] == ctrl.get("column")), ctrl.get("column", ""))
            out.append(f"- 필터 · 표 ‘{t_name}’의 {c_name} 열")
        if p["override"]:
            out.append("- 직접 고른 부품 · " + (p["warning"] or "그대로 넣기를 선택했어요."))
        out.append("")
    for table in spec.get("source_data", {}).get("tables", {}).values():
        out += [f"## 원본 표 · {cell(table['name'])}", "", f"- 한 행의 뜻 · {table['grain']}", f"- 기준 · {table['asof']} · {len(table['rows'])}행"]
        for c in table["columns"]:
            if c.get("limits"):
                out.append(f"- {c['name']}의 한계 · {parts.charts.fmt(c['limits']['lower'])}~{parts.charts.fmt(c['limits']['upper'])}{c.get('unit', '')}")
            if c.get("additive") is False:
                out.append(f"- {c['name']} · 다시 더할 수 없는 값")
        edited = [e for e in spec["source_data"].get("edits", []) if spec["source_data"]["tables"][e["table"]] is table]
        if edited:
            out.append("- 직접 고친 칸 · " + ", ".join(
                f"{e['row'] + 1}행 {tables.column(table, e['col'])['name']} {tables.label(e['from'])} → {tables.label(e['to'])}" for e in edited))
        heads = [cell(c["name"] + (f" ({c['unit']})" if c.get("unit") else "")) for c in table["columns"]]
        out += ["", "| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
        out += ["| " + " | ".join(cell(tables.label(v)) for v in row) + " |" for row in table["rows"][:30]]
        if len(table["rows"]) > 30:
            out += ["", f"처음 30행입니다. 전체 {len(table['rows'])}행은 설계서.json의 source_data에 있습니다."]
        out.append("")
    if spec.get("cases"):
        out += ["## 검증 사례", "", "| 사례 | 변경 입력 | 주요 기대값 |", "|---|---|---|"]
        for c in spec["cases"]:
            inp_parts = []
            for ed in c.get("edits", []):
                tbl = spec.get("source_data", {}).get("tables", {}).get(ed["table"], {})
                col_name = next((cc["name"] for cc in tbl.get("columns", []) if cc["key"] == ed["col"]), ed["col"])
                inp_parts.append(f"{tbl.get('name', ed['table'])} {ed['row'] + 1}행 {col_name} → 비움")
            for f in c.get("filters", []):
                tbl = spec.get("source_data", {}).get("tables", {}).get(f["table"], {})
                col_name = next((cc["name"] for cc in tbl.get("columns", []) if cc["key"] == f["column"]), f["column"])
                inp_parts.append(f"{col_name} ∈ {', '.join(map(str, f['in']))}")
            inp_text = ", ".join(inp_parts) if inp_parts else "없음"
            vals = []
            for ikey, exp in list(c.get("expected", {}).items())[:3]:
                if exp.get("skipped"):
                    vals.append(f"{ikey}: 적용 안 됨")
                elif exp.get("error"):
                    vals.append(f"{ikey}: 오류")
                elif "shown" in exp:
                    vals.append(f"{ikey}: {exp['shown']}")
                elif "series" in exp:
                    vals.append(f"{ikey}: {len(exp['series'])}개")
                elif "matrix" in exp:
                    vals.append(f"{ikey}: {len(exp['matrix'])}행")
            out.append(f"| {cell(c['name'])} | {cell(inp_text)} | {cell(' · '.join(vals))} |")
        if spec.get("cases_note"):
            out += ["", f"- 참고 · {spec['cases_note']}"]
        out.append("")
    elif spec.get("cases_note"):
        out += ["## 검증 사례", "", f"- {spec['cases_note']}", ""]
    if spec["decisions"].get("confirmed_with_findings"):
        out += ["## 확정할 때의 선택", "", "검사 결과와 열린 메모를 확인하고 현재 시안으로 확정했어요.", ""]
        out += [f"- {item['message']}" for item in spec["decisions"].get("findings", [])]
        out += [f"- 열린 메모 · {note['name']} · {note['request']}" for note in spec["decisions"]["open_notes"]]
    return "\n".join(out) + "\n"


def write(path, *, source=None, decisions=None):
    source = read(path) if source is None else source
    spec = collect(path, source, decisions)
    for filename, content in (("설계서.md", markdown(spec)),
                              ("설계서.json", json.dumps(spec, ensure_ascii=False, indent=2, allow_nan=False) + "\n")):
        output = path.parent / filename
        if output.resolve() != output.absolute():
            raise ValueError("설계서 경로가 다른 폴더를 가리켜요.")
        atomic(output, content)
    return spec


def rebuild(spec):
    def render_children(parent):
        return [drafts.render_part(p, children=render_children(p["id"]))
                for p in spec["parts"] if p["parent"] == parent]
    meta = {key: spec[key] for key in ("name", "purpose", "viewer", "screen", "direction", "design")}
    return drafts.page(meta, render_children(None), spec.get("source_data"))


def signature(source):
    doc = Document(source)
    design = drafts.metadata(doc).get("design", {})
    def parts_in_order():
        for node in doc.parts.values():
            attrs = node.attrs
            style = attrs.get("style", "")
            parent = node.parent
            while parent and not parent.id:
                parent = parent.parent
            yield (node.id, attrs["data-part"], attrs["data-variant"], attrs["data-slot"],
                   repeat_span(style, "column"), repeat_span(style, "row"), parent.id if parent else None)
    return design.get("layout"), list(parts_in_order())


def data_signature(source):
    doc = Document(source)
    records = {}
    for node in doc.parts.values():
        fields, values = parts.data(doc, node)
        records[node.id] = {
            "values": json.loads(json.dumps(values, ensure_ascii=False, sort_keys=True)),
            "value_field": fields.get("value"),
            "unit_field": fields.get("unit"),
            "asof_field": fields.get("asof"),
            "source": values.get("source"),
            "user_modified": bool(values.get("user_modified")),
        }
    return records


def verify_details(spec_file, draft):
    saved = json.loads(read(spec_file))
    rebuilt = rebuild(saved)
    actual_source = read(draft)
    actual = signature(actual_source)
    rebuilt_layout = signature(rebuilt)
    expected = [(p["id"], p["kind"], p["variant"], p["slot"], p["size"]["columns"],
                 p["size"]["rows"], p["parent"]) for p in saved["parts"]]
    sequential = [p["order"] for p in saved["parts"]] == list(range(1, len(expected) + 1))
    layout_ok = (sequential and actual == rebuilt_layout and expected == rebuilt_layout[1]
                 and saved["grid"]["columns"] == drafts.LAYOUTS[actual[0]][0])
    warnings = []
    mismatches = []
    is_legacy = any("values" not in p for p in saved["parts"])
    if is_legacy:
        scope = "layout-only"
        data_ok = True
        warnings.append("구버전 설계서예요. 배치만 검증했고 저장 데이터 값은 비교하지 않았어요.")
    else:
        scope = "layout+data"
        actual_data = data_signature(actual_source)
        for p in saved["parts"]:
            pid = p["id"]
            cur = actual_data.get(pid)
            if cur is None:
                mismatches.append(pid)
                continue
            saved_vals = json.loads(json.dumps(p.get("values", {}), ensure_ascii=False, sort_keys=True))
            if cur["values"] != saved_vals:
                mismatches.append(pid)
                continue
            saved_fields = p.get("fields", {})
            for fkey, ckey in (("value", "value_field"), ("unit", "unit_field"), ("asof", "asof_field")):
                if fkey in saved_fields and saved_fields.get(fkey) != cur[ckey]:
                    mismatches.append(pid)
                    break
        tables_ok = saved.get("source_data") == tables.load(Document(actual_source))
        if not tables_ok:
            warnings.append("원본 표나 계산식이 설계서와 달라요.")
        cases_ok = True
        if saved.get("cases") and saved.get("source_data"):
            saved_units = {
                (p.get("values") or {}).get("item"): str(p["values"]["unit"])
                for p in saved["parts"]
                if isinstance(p.get("values"), dict) and p["values"].get("item") and p["values"].get("unit")
            }
            for c in saved["cases"]:
                recomputed = evaluate_case(saved["source_data"], c.get("edits"), c.get("filters"), item_units=saved_units)
                if recomputed != c.get("expected"):
                    cases_ok = False
                    warnings.append(f"검증 사례 ‘{c.get('name', '')}’의 기대값이 다시 계산한 값과 달라요.")
        data_ok = len(mismatches) == 0 and tables_ok and cases_ok
    return {
        "ok": layout_ok and data_ok,
        "layout_ok": layout_ok,
        "data_ok": data_ok,
        "scope": scope,
        "warnings": warnings,
        "mismatches": mismatches,
    }


def verify(spec_file, draft):
    return verify_details(spec_file, draft)["ok"]


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="설계서 만들기. 다시 맞춰 보려면 verify 설계서.json 시안.html을 적으세요.")
    if args and args[0] == "verify":
        parser.prog += " verify"
        parser.add_argument("spec", type=Path)
        parser.add_argument("draft", type=Path)
        parsed = parser.parse_args(args[1:])
    else:
        parser.add_argument("draft", type=Path)
        parsed = parser.parse_args(args)
    try:
        if hasattr(parsed, "spec"):
            details = verify_details(parsed.spec, parsed.draft)
            for msg in details["warnings"]:
                print(msg)
            if details["ok"]:
                print("배치와 저장 데이터가 모두 같아요." if details["scope"] == "layout+data"
                      else "부품의 번호, 종류, 모양, 순서, 자리, 크기가 모두 같아요.")
            elif not details["layout_ok"]:
                print("시안과 설계서의 배치가 달라요.")
            else:
                print("시안과 설계서의 데이터가 달라요." + (
                    " 부품: " + ", ".join(details["mismatches"]) if details["mismatches"] else ""))
            return 0 if details["ok"] else 1
        write(parsed.draft.resolve())
        print("설계서.md와 설계서.json을 만들었어요.")
    except (ValueError, OSError, KeyError, TypeError, StopIteration) as error:
        print(f"설계서를 처리하지 못했어요. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

