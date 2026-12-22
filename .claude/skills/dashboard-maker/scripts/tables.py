"""One source table per draft: import it, compute every bound part from it, and edit it."""
import argparse
import copy
import csv
import io
import json
import math
import re
import sys
from pathlib import Path

import part_charts as charts
import parts
from htmldoc import Document, atomic, data_fragment, edit, guard, read, splice

MAX_ROWS = 2000
MAX_BYTES = 200_000
MAX_CELLS = 2500
TYPES = {"time", "category", "number"}
WHERE = {
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "in": lambda a, b: a in b,
    ">=": lambda a, b: a is not None and a >= b,
    "<=": lambda a, b: a is not None and a <= b,
}
SIMPLE = {"sum": "합계", "mean": "평균", "min": "최솟값", "max": "최댓값", "last": "마지막 값",
          "valid": "값이 있는 행 수", "outside": "한계를 벗어난 행 수"}
DIRECT = {"sum", "mean", "min", "max", "last"}
BLANK = {"", "-", "—", "–", "n/a", "na", "null", "값 없음"}
PERSONAL = re.compile(r"^(?:이름|성명|주소|생년월일|담당자)$|(?:고객|회원|환자|직원|사원|담당자|구매자)\s*(?:이름|성명|명|번호|코드|id)$"
                      r"|전화|휴대폰|연락처|이메일|주민|계좌|카드\s*번호|customer|e-?mail|phone|address|passport", re.I)
TIME_NAME = re.compile(r"날짜|일자|일시|시각|시간대|연도|년도|^(?:연|년|월|일|분기)$|date|time|year|month", re.I)


class DerivedValue(ValueError):
    """The value on screen is computed from several cells, so it has no single place to edit."""


def require(condition, message):
    if not condition:
        raise ValueError(message)


# ---------- 표 검증 ----------

def column(table, key):
    found = next((c for c in table["columns"] if c["key"] == key), None)
    require(found, f"‘{table['name']}’ 표에서 ‘{key}’ 열을 찾을 수 없어요.")
    return found


def index(table, key):
    return table["columns"].index(column(table, key))


def check_table(table):
    require(isinstance(table, dict), "표를 읽을 수 없어요.")
    for key in ("name", "grain", "asof"):
        require(isinstance(table.get(key), str) and table[key].strip(), f"표의 {key} 내용을 적어 주세요.")
    columns, rows = table.get("columns"), table.get("rows")
    require(isinstance(columns, list) and columns and all(isinstance(c, dict) for c in columns)
            and isinstance(rows, list), "표의 열과 행을 확인해 주세요.")
    keys = [c.get("key") for c in columns]
    require(all(isinstance(k, str) and re.fullmatch(r"[\w-]{1,40}", k) for k in keys) and len(set(keys)) == len(keys),
            "열 이름이 겹치거나 읽기 어려워요.")
    for c in columns:
        require(isinstance(c.get("name"), str) and c.get("type") in TYPES, f"‘{c['key']}’ 열의 이름과 종류를 확인해 주세요.")
        limits = c.get("limits")
        if limits is not None:
            require(isinstance(limits, dict) and all(charts.number(limits.get(k)) is not None for k in ("lower", "upper"))
                    and limits["lower"] <= limits["upper"], f"‘{c['name']}’ 열의 한계를 확인해 주세요.")
    require(len(rows) <= MAX_ROWS, f"표는 {MAX_ROWS:,}행까지 넣을 수 있어요. 필요한 열로 묶어 요약해 주세요.")
    for number, row in enumerate(rows, 1):
        require(isinstance(row, list) and len(row) == len(columns), f"{number}행의 칸 수가 열 수와 달라요.")
        for c, value in zip(columns, row):
            check_cell(c, value, number)
    require(len(json.dumps(rows, ensure_ascii=False).encode()) <= MAX_BYTES, "표가 200KB보다 커요. 필요한 열로 묶어 요약해 주세요.")


def check_cell(c, value, number):
    if c["type"] == "number":
        ok = value is None or charts.number(value) is not None
    else:
        ok = value is None or isinstance(value, str) and len(value) <= 100
    require(ok, f"{number}행 ‘{c['name']}’ 칸에는 {'숫자' if c['type'] == 'number' else '100자 이내의 글자'}나 빈칸만 넣을 수 있어요.")


def check_data(data):
    require(isinstance(data, dict) and isinstance(data.get("tables"), dict) and isinstance(data.get("items"), dict),
            "시안의 원본 표를 읽을 수 없어요.")
    for table in data["tables"].values():
        check_table(table)
    for item in data["items"].values():
        compute(data, item)
    return data


# ---------- 계산 ----------

def select(table, conditions, rows=None):
    require(isinstance(conditions, list), "고르는 조건을 확인해 주세요.")
    chosen = range(len(table["rows"])) if rows is None else rows
    for condition in conditions:
        require(isinstance(condition, list) and len(condition) == 3 and condition[1] in WHERE, "고르는 조건을 확인해 주세요.")
        key, op, expected = condition
        at, kind = index(table, key), column(table, key)["type"]
        require(op != "in" or isinstance(expected, list), "여러 값을 고를 때는 목록으로 적어 주세요.")
        require(op not in {">=", "<="} or kind == "number" and charts.number(expected) is not None,
                "크기 비교는 숫자 열에서만 할 수 있어요.")
        chosen = [r for r in chosen if WHERE[op](table["rows"][r][at], expected)]
    return list(chosen)


def measure(table, rows, rule):
    """Return (value, number of blank cells left out)."""
    require(isinstance(rule, dict), "계산 방법을 적어 주세요.")
    op = rule.get("op")
    rows = select(table, rule.get("where", []), rows)
    factor = rule.get("scale", 1)
    require(charts.number(factor) is not None, "배율은 숫자로 적어 주세요.")
    if op == "rows":
        return len(rows), 0
    if op == "ratio":
        (top, skipped_top), (bottom, skipped_bottom) = (measure(table, rows, rule.get(k)) for k in ("num", "den"))
        skipped = max(skipped_top, skipped_bottom)
        return (None if top is None or not bottom else parts.whole(round(top / bottom * factor, 10))), skipped
    require(op in SIMPLE, f"‘{op}’ 계산은 쓸 수 없어요.")
    c, at = column(table, rule.get("col")), index(table, rule.get("col"))
    require(c["type"] == "number", f"‘{c['name']}’ 열은 숫자가 아니라서 계산할 수 없어요.")
    known = [r for r in rows if table["rows"][r][at] is not None]
    values, skipped = [table["rows"][r][at] for r in known], len(rows) - len(known)
    if op == "valid":
        return len(values), 0
    if op == "outside":
        limits = c.get("limits")
        require(limits, f"‘{c['name']}’ 열에 한계가 없어요.")
        return sum(not limits["lower"] <= v <= limits["upper"] for v in values), skipped
    if not values:
        return None, skipped
    if op == "sum":
        require(c.get("additive") is not False or len(values) == 1,
                f"‘{c['name']}’은 다시 더할 수 없는 값이에요. 이 기준으로 집계한 표가 필요해요.")
        result = math.fsum(values)
    elif op == "last":
        require(len(known) == 1 or ordered(table, known), "마지막 값을 고르려면 시간 순서가 확인된 열이 필요해요.")
        result = values[-1]
    else:
        result = {"mean": lambda v: math.fsum(v) / len(v), "min": min, "max": max}[op](values)
    return parts.whole(round(result * factor, 10)), skipped


def ordered(table, rows):
    import inventory
    return any(inventory.analyze_time_labels([table["rows"][r][i] for r in rows])["status"] == "valid"
               for i, c in enumerate(table["columns"]) if c["type"] == "time")


def label(value):
    return "값 없음" if value is None else value if isinstance(value, str) else charts.fmt(value)


def groups(table, rows, key):
    at, found = index(table, key), {}
    for r in rows:
        found.setdefault(label(table["rows"][r][at]), []).append(r)
    return found


def source_table(data, item):
    require(isinstance(item, dict) and item.get("table") in data["tables"], "계산에 쓸 표를 찾을 수 없어요.")
    return data["tables"][item["table"]]


def unit_of(table, rule):
    """The unit a rule inherits from its column, or None when the plan has to name it."""
    if rule.get("op") in DIRECT and "scale" not in rule:
        return column(table, rule["col"]).get("unit")
    return None


def compute(data, item):
    """Values in the format the existing parts read, plus the number of blank cells left out."""
    table = source_table(data, item)
    rows = select(table, item.get("where", []))
    shape = item.get("shape")
    if shape in {"points", "events"}:
        names = ("x", "y") if shape == "points" else ("start", "end", "label")
        at = {name: index(table, item.get(name)) for name in names}
        require(all(table["columns"][at[n]]["type"] == "number" for n in names[:2]), "가로·세로나 시작·끝에는 숫자 열이 필요해요.")
        result = {shape: [{n: table["rows"][r][i] for n, i in at.items()} for r in rows]}
        if shape == "points" and table["columns"][at["x"]].get("unit"):
            result["x_unit"] = table["columns"][at["x"]]["unit"]
        return result, 0
    rule = item.get("measure")
    if shape == "single":
        value, skipped = measure(table, rows, rule)
        return {"value": value}, skipped
    require(shape in {"series", "matrix"}, "이 모양은 원본 표에서 계산할 수 없어요.")
    by = groups(table, rows, item.get("by"))
    if shape == "matrix":
        across = groups(table, rows, item.get("across"))
        require(len(by) * len(across) <= MAX_CELLS, f"격자는 {MAX_CELLS:,}칸까지 만들 수 있어요. 구분을 줄여 주세요.")
        column_of = {r: name for name, members in across.items() for r in members}
        cells = []
        for members in by.values():
            split = {name: [] for name in across}
            for r in members:
                split[column_of[r]].append(r)
            cells.append([measure(table, chosen, rule) for chosen in split.values()])
        return {"matrix": [[v for v, _ in line] for line in cells]}, sum(
            s for line in cells for v, s in line if v is not None)
    result, skipped = [], 0
    for name, members in by.items():
        value, blanks = measure(table, members, rule)
        result.append({"label": name, "value": value})
        # A wholly blank group is already drawn as a gap.
        skipped += blanks if value is not None else 0
    top = item.get("top")
    if top is not None:
        require(type(top) is int and top > 0, "상위 개수는 1 이상의 정수로 적어 주세요.")
        result = sorted(result, key=lambda x: (x["value"] is None, -(x["value"] or 0)))[:top]
    return {"series": result}, skipped


def comparison(data, item, unit):
    """Code-written text for compare: "previous"."""
    if item.get("compare") is None:
        return None
    rule, table = item.get("measure", {}), source_table(data, item)
    require(item["compare"] == "previous" and item.get("shape") == "single" and rule.get("op") == "last",
            "직전 비교는 마지막 값을 보여 주는 숫자에만 쓸 수 있어요.")
    at = index(table, rule["col"])
    known = [r for r in select(table, rule.get("where", []), select(table, item.get("where", [])))
             if table["rows"][r][at] is not None]
    if len(known) < 2:
        return ""
    change = round((table["rows"][known[-1]][at] - table["rows"][known[-2]][at]) * rule.get("scale", 1), 10)
    return f"직전보다 {'+' if change > 0 else ''}{charts.fmt(change)}{'%p' if unit == '%' else unit}"


def explain(data, item):
    """Readable formula for the inspector and the specification."""
    table = source_table(data, item)
    name = lambda key: column(table, key)["name"]
    def conditions(where):
        return ", ".join(f"{name(k)} {op} {'/'.join(map(label, v)) if isinstance(v, list) else label(v)}" for k, op, v in where)
    def text(rule):
        op, scope = rule["op"], conditions(rule.get("where", []))
        if op == "ratio":
            body = f"{text(rule['num'])} ÷ {text(rule['den'])}"
        elif op == "rows":
            body = "행 수"
        else:
            body = f"{SIMPLE[op]}({name(rule['col'])}{' · ' + scope if scope else ''})"
            if op == "outside":
                limits = column(table, rule["col"])["limits"]
                body += f" [한계 {charts.fmt(limits['lower'])}~{charts.fmt(limits['upper'])}]"
        return body + (f" × {charts.fmt(rule['scale'])}" if rule.get("scale", 1) != 1 else "")
    shape = item["shape"]
    if shape in {"points", "events"}:
        pieces = [" · ".join(name(item[k]) for k in (("x", "y") if shape == "points" else ("start", "end", "label"))) + " 그대로"]
    else:
        pieces = [text(item["measure"])]
    pieces += [f"{name(item[k])}별" for k in ("by", "across") if k in item]
    if item.get("where"):
        pieces.append("조건 " + conditions(item["where"]))
    if item.get("top"):
        pieces.append(f"상위 {item['top']}개")
    return " · ".join([*pieces, f"표 ‘{table['name']}’"])


# ---------- 계획과 시안 ----------

def fill(plan):
    """Return the plan with every computed sample refreshed from its table."""
    computed = {k: v for k, v in plan.get("data", {}).items() if isinstance(v, dict) and "compute" in v}
    if not computed and "tables" not in plan:
        return plan
    plan = copy.deepcopy(plan)
    require(isinstance(plan.get("tables"), dict) and plan["tables"], "계산에 쓸 표를 적어 주세요.")
    for table in plan["tables"].values():
        check_table(table)
    for key in computed:
        entry = plan["data"][key]
        rule = {**entry["compute"], "shape": entry.get("shape")}
        table = source_table(plan, rule)
        entry["sample"], skipped = compute(plan, rule)
        entry.pop("excluded", None)
        if skipped:
            entry["excluded"] = skipped
        entry.setdefault("asof", table["asof"])
        if table.get("source"):
            entry["source"] = table["source"]
        measured = rule.get("measure") or {"op": "last", "col": rule["y"]} if rule["shape"] != "events" else {}
        expected = unit_of(table, measured)
        entry.setdefault("unit", expected)
        require(not expected or entry["unit"] == expected,
                f"{entry.get('name', key)}의 단위 {entry['unit']}가 표의 단위 {expected}와 달라요.")
        if entry.get("limits") is not None and measured.get("col"):
            require(entry["limits"] == column(table, measured["col"]).get("limits"),
                    f"{entry.get('name', key)}의 한계가 표의 한계와 달라요.")
    return plan


def embedded(plan):
    if not plan.get("tables"):
        return None
    return {"version": 1, "tables": plan["tables"], "items": {
        key: {**item["compute"], "shape": item["shape"]} for key, item in plan["data"].items() if "compute" in item},
        "edits": []}


def script(doc):
    return next((n for n in doc.nodes if n.tag == "script" and n.attrs.get("id") == "dm-data"
                 and n.attrs.get("type") == "application/json"), None)


def load(doc):
    node = script(doc)
    return json.loads(doc.source[node.body:node.close]) if node else None


def bound(doc, data):
    """Yield (node, values, item) for every part computed from the embedded table."""
    for node in doc.parts.values():
        values = json.loads(node.attrs.get("data-values", "{}"))
        item = data["items"].get(values.get("item")) if isinstance(values, dict) else None
        if item:
            yield node, values, item


def issues(doc):
    """Bound parts whose stored values differ from the embedded table."""
    data = load(doc)
    if not data:
        return []
    check_data(data)
    different = []
    for node, values, item in bound(doc, data):
        expected, _ = compute(data, item)
        if parts.payload(item["shape"], values, tuple(expected)) != parts.payload(item["shape"], expected, tuple(expected)):
            different.append(node)
    return different


def note_excluded(text, count):
    text = re.sub(r" · 결측 \d+개 제외", "", text)
    return text + (f" · 결측 {count}개 제외" if count else "")


def apply(source, data):
    """Write new table contents and recompute every bound part as one guarded change."""
    check_data(data)
    original, changed = Document(source), set()
    before = load(original)
    current, pending = source, None
    while pending is None or pending:
        doc = Document(current)
        pending = {}
        for node, values, item in bound(doc, data):
            if node.id in changed:
                continue
            sample, skipped = compute(data, item)
            next_values = {**values, **sample}
            next_values.pop("excluded", None)
            if skipped:
                next_values["excluded"] = skipped
            fields = {}
            shown = parts.data(doc, node)[0]
            if "asof" in shown:
                fields["asof"] = note_excluded(shown["asof"], skipped)
            text = comparison(data, item, str(values.get("unit") or ""))
            if text is not None:
                fields["delta"] = text
            fields = {k: v for k, v in fields.items() if shown.get(k) != v}
            if parts.payload(item["shape"], next_values) != parts.payload(item["shape"], values) or fields:
                pending[node.id] = (node, data_fragment(doc, node, next_values, fields))
        # A changed part may contain another changed part: finish the inner one first.
        ready = {key: change for key, change in pending.items()
                 if not any(child.id in pending for child in doc.descendants(change[0]))}
        current = splice(current, [(node.start, node.end, fragment) for node, fragment in ready.values()])
        changed.update(ready)
    # Refresh any connected filter controls whose option list changed after cell edits.
    doc_ctrl = Document(current)
    ctrl_changes = []
    for node in doc_ctrl.parts.values():
        vals = json.loads(node.attrs.get("data-values", "{}"))
        ctrl = vals.get("control") if isinstance(vals, dict) else None
        if not isinstance(ctrl, dict):
            continue
        tbl = data["tables"].get(ctrl.get("table"))
        if not tbl:
            continue
        col_def = next((c for c in tbl["columns"] if c["key"] == ctrl.get("column")), None)
        if not col_def:
            continue
        next_opts = control_options(tbl, col_def["key"])
        if next_opts != vals.get("control_options") or col_def["name"] != vals.get("control_label"):
            fields, _ = parts.data(doc_ctrl, node)
            updated_vals = {**vals, "control_label": col_def["name"], "control_options": next_opts}
            fragment = parts.render(
                node.attrs["data-part"], node.attrs["data-variant"],
                part_id=node.id, name=node.name, slot=node.attrs["data-slot"],
                style=node.attrs.get("style", ""), fields=fields, values=updated_vals,
            )
            if node.attrs.get("data-user-choice") == "true":
                from htmldoc import with_attrs
                root = Document(fragment).parts[node.id]
                fragment = with_attrs(fragment[:root.body], {"data-user-choice": "true"}) + fragment[root.body:]
            ctrl_changes.append((node.start, node.end, fragment))
            changed.add(node.id)
    if ctrl_changes:
        current = splice(current, ctrl_changes)
    # Everything but the table and the recomputed parts must stay byte for byte.
    guard(source, current, changed)
    if data != before:
        node = script(Document(current))
        current = splice(current, [(node.body, node.close, encode(data))])
    require(not issues(Document(current)), "표를 고친 뒤 계산이 맞지 않아서 적용하지 않았어요.")
    return current, sorted(changed)


# ---------- 필터 연결과 실시간 필터 보기 ----------

CONTROL_TARGETS = {
    ("filter-bar", "controls"): "category",
    ("date-range", "dates"): "time",
}


def control_options(table, col_key):
    at = index(table, col_key)
    seen = []
    for row in table["rows"]:
        val = row[at]
        if val is not None and val not in seen:
            seen.append(val)
    return seen


def validate_control(data, kind, variant, control):
    import inventory
    expected_type = CONTROL_TARGETS.get((kind, variant))
    require(expected_type, "이 부품에는 필터를 연결할 수 없어요.")
    require(isinstance(data, dict) and data.get("tables"), "원본 표가 있는 시안에서만 필터를 연결할 수 있어요.")
    require(isinstance(control, dict) and isinstance(control.get("table"), str)
            and isinstance(control.get("column"), str), "필터로 쓸 표와 열을 골라 주세요.")
    table = data["tables"].get(control["table"])
    require(table, f"‘{control['table']}’ 표를 찾을 수 없어요.")
    col = column(table, control["column"])
    require(col["type"] == expected_type,
            f"이 부품은 {'구분' if expected_type == 'category' else '시간'} 열에만 연결할 수 있어요.")
    opts = control_options(table, col["key"])
    if expected_type == "time":
        require(inventory.analyze_time_labels(opts)["status"] == "valid",
                f"‘{col['name']}’ 열의 시간 순서가 확인되지 않아 기간 필터에 연결할 수 없어요.")
    return table, col, opts


def control_values(data, control):
    table, col, opts = validate_control(data, "filter-bar" if column(data["tables"][control["table"]], control["column"])["type"] == "category" else "date-range",
                                        "controls" if column(data["tables"][control["table"]], control["column"])["type"] == "category" else "dates",
                                        control)
    return {
        "control": {"table": control["table"], "column": col["key"]},
        "control_label": col["name"],
        "control_options": opts,
    }


def filterable_columns(data):
    import inventory
    out = {"category": [], "time": []}
    for t_key, table in (data or {}).get("tables", {}).items():
        for col in table["columns"]:
            if col["type"] == "category":
                out["category"].append({"table": t_key, "table_name": table["name"],
                                        "column": col["key"], "column_name": col["name"]})
            elif col["type"] == "time":
                opts = control_options(table, col["key"])
                if inventory.analyze_time_labels(opts)["status"] == "valid":
                    out["time"].append({"table": t_key, "table_name": table["name"],
                                        "column": col["key"], "column_name": col["name"]})
    return out


def connect_control(source, part_id, table_key, col_key):
    from htmldoc import with_attrs
    doc = Document(source)
    data = load(doc)
    require(data, "이 시안에는 원본 표가 없어요.")
    node = doc.parts[part_id]
    kind, variant = node.attrs["data-part"], node.attrs["data-variant"]
    require((kind, variant) in CONTROL_TARGETS, "이 부품에는 필터를 연결할 수 없어요.")
    fields, values = parts.data(doc, node)
    next_values = {k: v for k, v in values.items() if k not in {"control", "control_label", "control_options"}}
    if col_key is not None:
        _, col, opts = validate_control(data, kind, variant, {"table": table_key, "column": col_key})
        next_values.update({"control": {"table": table_key, "column": col["key"]},
                            "control_label": col["name"], "control_options": opts})
    fragment = parts.render(
        kind, variant, part_id=node.id, name=node.name, slot=node.attrs["data-slot"],
        style=node.attrs.get("style", ""), fields=fields, values=next_values,
    )
    if node.attrs.get("data-user-choice") == "true":
        root = Document(fragment).parts[node.id]
        fragment = with_attrs(fragment[:root.body], {"data-user-choice": "true"}) + fragment[root.body:]
    after = splice(source, [(node.start, node.end, fragment)])
    count = guard(source, after, {part_id})
    return after, {"name": node.name, "selected": part_id, "count": count}


def view(source, filters):
    """Compute filtered part fragments purely in memory without modifying source or provenance."""
    doc = Document(source)
    data = load(doc)
    require(data, "이 시안에는 원본 표가 없어요.")
    require(isinstance(filters, list), "필터 조건 형식이 올바르지 않아요.")
    resolved = []
    for f in filters:
        require(isinstance(f, dict) and isinstance(f.get("table"), str)
                and isinstance(f.get("column"), str) and isinstance(f.get("in"), list),
                "필터 조건을 확인해 주세요.")
        src_table = data["tables"].get(f["table"])
        require(src_table, f"‘{f['table']}’ 표를 찾을 수 없어요.")
        src_col = column(src_table, f["column"])
        resolved.append({**f, "col_name": src_col["name"], "col_type": src_col["type"]})
    if not resolved:
        return {"parts": {}, "skipped": {}, "errors": {}}
    rendered, skipped, errors, bound_ids = {}, {}, {}, set()
    for node, values, item in bound(doc, data):
        bound_ids.add(node.id)
        part_table = data["tables"][item["table"]]
        extra_where = []
        skipped_names = []
        for f in resolved:
            if f["table"] == item["table"]:
                extra_where.append([f["column"], "in", f["in"]])
            else:
                match_col = next(
                    (c for c in part_table["columns"]
                     if c["name"] == f["col_name"] and c["type"] == f["col_type"]),
                    None,
                )
                if match_col:
                    extra_where.append([match_col["key"], "in", f["in"]])
                else:
                    skipped_names.append(f"{f['col_name']} 필터 적용 안 됨")
        if skipped_names:
            skipped[node.id] = " · ".join(skipped_names)
        if not extra_where:
            continue
        eff_item = {**item, "where": [*item.get("where", []), *extra_where]}
        matched = select(part_table, eff_item["where"])
        if item["shape"] == "single" and item.get("measure", {}).get("where"):
            matched = select(part_table, item["measure"]["where"], matched)
        try:
            sample, blanks = compute(data, eff_item)
        except ValueError as err:
            errors[node.id] = str(err)
            continue
        shown = parts.data(doc, node)[0]
        next_values = {**values, **sample}
        next_values.pop("excluded", None)
        if blanks:
            next_values["excluded"] = blanks
        extra_fields = {}
        if "asof" in shown:
            extra_fields["asof"] = note_excluded(shown["asof"], blanks)
        # Trap 2: recompute code-written comparison; hide stale hand-written delta during filter view.
        if item.get("compare"):
            comp_text = comparison(data, eff_item, str(values.get("unit") or ""))
            extra_fields["delta"] = comp_text or ""
        elif shown.get("delta"):
            extra_fields["delta"] = ""
        # Trap 3: 0 matching rows must show "해당 자료 없음", never "0".
        no_rows = len(matched) == 0
        if no_rows and item["shape"] == "single":
            next_values["value"] = None
            extra_fields["value"] = "해당 자료 없음"
            extra_fields["unit"] = ""
        # Trap 1: mark_modified=False keeps provenance untouched during filter view.
        fragment = data_fragment(doc, node, next_values, extra_fields, mark_modified=False)
        if no_rows and item["shape"] != "single":
            fragment = fragment.replace("표시할 값이 없어요.", "해당 자료 없음")
        rendered[node.id] = fragment
    all_skipped = " · ".join(dict.fromkeys(f"{f['col_name']} 필터 적용 안 됨" for f in resolved))
    cat = parts.catalog()
    for node in doc.parts.values():
        if node.id in bound_ids:
            continue
        meta = cat.get(node.attrs.get("data-part"))
        if not meta or meta.get("shape", "none") == "none":
            continue
        skipped[node.id] = all_skipped
    return {"parts": rendered, "skipped": skipped, "errors": errors}


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def set_cells(source, edits):
    """edits: [{"table", "row" (0-based), "col", "value"}]"""
    data = load(Document(source))
    require(data, "이 시안에는 원본 표가 없어요.")
    require(isinstance(edits, list) and edits and all(isinstance(e, dict) for e in edits), "고칠 칸을 알려 주세요.")
    for change in edits:
        table = data["tables"].get(change.get("table"))
        require(table, "고칠 표를 찾을 수 없어요.")
        row, value = change.get("row"), change.get("value")
        require(type(row) is int and 0 <= row < len(table["rows"]), "고칠 행을 찾을 수 없어요.")
        c, at = column(table, change.get("col")), index(table, change.get("col"))
        check_cell(c, value, row + 1)
        old = table["rows"][row][at]
        if old == value:
            continue
        table["rows"][row][at] = value
        log = data.setdefault("edits", [])
        same = next((e for e in log if (e["table"], e["row"], e["col"]) == (change["table"], row, c["key"])), None)
        if same is None:
            log.append({"table": change["table"], "row": row, "col": c["key"], "from": old, "to": value})
        elif same["from"] == value:
            log.remove(same)
        else:
            same["to"] = value
    return apply(source, data)


def trace(data, item, at=None):
    """Rows behind a value. `at` is a label, a [row, column] pair, or a point index."""
    table = source_table(data, item)
    rows, shape = select(table, item.get("where", [])), item["shape"]
    if shape in {"points", "events"}:
        rows = rows if at is None else [rows[at]]
        return {"table": item["table"], "rows": rows, "cell": None}
    if shape == "series" and at is not None:
        rows = groups(table, rows, item["by"]).get(at, [])
    elif shape == "matrix" and at is not None:
        line, across = (list(groups(table, rows, item[k]).values()) for k in ("by", "across"))
        rows = [r for r in line[at[0]] if r in across[at[1]]]
    rule = item["measure"]
    rows = select(table, rule.get("where", []), rows)
    cell = None
    if rule["op"] in DIRECT and rule.get("scale", 1) == 1 and (shape == "single" or at is not None):
        known = [r for r in rows if table["rows"][r][index(table, rule["col"])] is not None]
        target = rows if len(rows) == 1 else known[-1:] if rule["op"] == "last" else []
        if target:
            cell = {"table": item["table"], "row": target[0], "col": rule["col"]}
    return {"table": item["table"], "rows": rows, "cell": cell}


def cell_changes(data, item, old, new):
    """Translate an edit made on a chart or card into edits of single source cells."""
    shape = item["shape"]
    pairs = []
    if shape == "single":
        pairs.append((None, parts.readings.scalar(old), parts.readings.scalar(new)))
    else:
        before, after = old.get(shape), new.get(shape)
        aligned = isinstance(after, list) and len(before) == len(after)
        if aligned and shape == "series":
            aligned = all(isinstance(b, dict) and a["label"] == b.get("label") for a, b in zip(before, after))
            pairs = [(a["label"], a["value"], b.get("value")) for a, b in zip(before, after)] if aligned else []
        elif aligned and shape == "matrix":
            aligned = all(isinstance(b, list) and len(a) == len(b) for a, b in zip(before, after))
            pairs = [([i, j], x, y) for i, (a, b) in enumerate(zip(before, after))
                     for j, (x, y) in enumerate(zip(a, b))] if aligned else []
        elif aligned:
            rows = trace(data, item)["rows"]
            return [{"table": item["table"], "row": row, "col": item[k], "value": b.get(k)}
                    for row, a, b in zip(rows, before, after) for k in a if a[k] != b.get(k)]
        if not aligned:
            raise DerivedValue("원본 표에서 만든 항목이에요. 항목을 더하거나 빼려면 원본 표를 고쳐 주세요.")
    result = []
    for at, a, b in pairs:
        if a == b:
            continue
        found = trace(data, item, at)
        if not found["cell"]:
            raise DerivedValue(f"원본 표의 {len(found['rows'])}개 행으로 계산한 값이에요. 원본 표에서 고치거나 이 부품만 따로 써 주세요.")
        result.append({**found["cell"], "value": b})
    return result


def edit_data(source, part_id, **args):
    """Route a data edit through the table when the part is bound to one."""
    doc = Document(source)
    data = load(doc)
    node = doc.parts[part_id]
    link = next((b for b in bound(doc, data) if b[0] is node), None) if data else None
    if not link:
        return edit(source, "set_data", part_id, **args)
    _, old, item = link
    new = args.get("values")
    require(isinstance(new, dict), "데이터 형식이 올바르지 않아요.")
    require(new.get("unit", old.get("unit")) == old.get("unit"), "단위는 원본 표의 열을 따라요. 표의 단위를 확인해 주세요.")
    changes = cell_changes(data, item, old, new)
    changed = []
    if changes:
        source, changed = set_cells(source, changes)
        doc = Document(source)
        fresh = parts.data(doc, doc.parts[part_id])[1]
        sample = compute(data, item)[0]
        new = {k: v for k, v in new.items() if k != "excluded"}
        args = {**args, "values": {**new, **{k: v for k, v in fresh.items() if k in {*sample, "excluded", "user_modified"}}}}
    # Targets and notes belong to the part, not to the table.
    result_source, result = edit(source, "set_data", part_id, **args)
    return result_source, {**result, "changed": sorted({*changed, part_id})}


def detach(source, part_id):
    doc = Document(source)
    data, node = load(doc), doc.parts[part_id]
    link = next((b for b in bound(doc, data) if b[0] is node), None) if data else None
    require(link, "원본 표와 연결된 부품이 아니에요.")
    values = {k: v for k, v in link[1].items() if k != "item"}
    values["detached"] = link[1]["item"]
    from htmldoc import with_attrs
    after = splice(source, [(node.start, node.body, with_attrs(
        source[node.start:node.body], {"data-values": parts.json_attr(values)}))])
    count = guard(source, after, {part_id})
    return after, {"name": node.name, "selected": part_id, "count": count}


# ---------- 가져오기 ----------

def decode(raw):
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("글자를 읽을 수 없어요. UTF-8이나 한국어 엑셀 CSV로 저장해 주세요.")


def parse_number(text):
    """Return (number, unit). Codes with leading zeros stay text."""
    import inventory
    text = text.strip()
    if re.match(r"[+-]?0\d", text):
        return None
    try:
        if re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)?(?:\.\d+)?(?:e[+-]?\d+)?", text, re.I):
            value = float(text.replace(",", ""))
            return (value, "") if math.isfinite(value) else None
    except ValueError:
        return None
    return inventory.measure(text)


def from_text(text, name, *, keep=()):
    """Read CSV or cells copied from a spreadsheet. Return (table, names of columns left out)."""
    import inventory
    lines = text.strip("\r\n")
    require(lines.strip(), "표에 읽을 내용이 없어요.")
    first = lines.splitlines()[0]
    delimiter = max("\t,;", key=first.count)
    require(first.count(delimiter), "열이 나뉜 표를 넣어 주세요.")
    grid = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(lines), delimiter=delimiter) if any(c.strip() for c in row)]
    header, body = [h or f"열 {i}" for i, h in enumerate(grid[0], 1)], grid[1:]
    require(body, "제목 줄 아래에 자료가 없어요.")
    require(len(set(header)) == len(header), "이름이 같은 열이 있어요.")
    for number, row in enumerate(body, 2):
        require(len(row) == len(header), f"{number}번째 줄의 칸 수가 제목 줄과 달라요.")
    unknown = [k for k in keep if k not in header]
    require(not unknown, f"‘{', '.join(unknown)}’ 열을 찾을 수 없어요.")
    columns, cells, left_out = [], [], []
    for title, raw in zip(header, zip(*body)):
        if PERSONAL.search(title) and title not in keep:
            left_out.append(title)
            continue
        suffix = re.search(r"\s*[(（\[]([^()（）\[\]]{1,12})[)）\]]$", title)
        plain, unit = (title[:suffix.start()] or title, suffix[1].strip()) if suffix else (title, "")
        blank = [c.lower() in BLANK for c in raw]
        known = [c for c, empty in zip(raw, blank) if not empty]
        times = bool(known) and all(inventory.parse_time_label(c) for c in known)
        numbers = [parse_number(c) for c in known]
        entry = {"key": f"c{len(columns) + 1}", "name": plain}
        if known and all(numbers) and not (times and TIME_NAME.search(plain)):
            units = {u for _, u in numbers if u}
            require(len(units | ({unit} if unit else set())) <= 1, f"‘{title}’ 열에 단위가 섞여 있어요.")
            entry["type"] = "number"
            if unit or units:
                entry["unit"] = unit or units.pop()
            values = iter(int(v) if v.is_integer() and abs(v) < 1e15 else v for v, _ in numbers)
        else:
            entry["type"] = "time" if times else "category"
            values = iter(known)
        columns.append(entry)
        cells.append([None if empty else next(values) for empty in blank])
    require(columns, "쓸 수 있는 열이 없어요.")
    return {"name": name, "columns": columns, "rows": [list(row) for row in zip(*cells)]}, left_out


def summarize(table, by, sums):
    """Group a large table before it goes into the draft."""
    def find(title):
        found = next((i for i, c in enumerate(table["columns"]) if title in (c["name"], c["key"])), None)
        require(found is not None, f"‘{title}’ 열을 찾을 수 없어요.")
        return found
    keys, amounts = [find(t) for t in by], [find(t) for t in sums]
    require(keys and all(table["columns"][i]["type"] == "number" for i in amounts), "묶을 열과 더할 숫자 열을 골라 주세요.")
    found = {}
    for row in table["rows"]:
        found.setdefault(tuple(row[i] for i in keys), []).append(row)
    rows = []
    for key, members in found.items():
        totals = []
        for i in amounts:
            known = [m[i] for m in members if m[i] is not None]
            totals.append(round(math.fsum(known), 10) if known else None)
        rows.append([*key, *totals, len(members)])
    columns = [table["columns"][i] for i in [*keys, *amounts]] + [{"key": "rows", "name": "행 수", "type": "number", "unit": "건"}]
    return {**table, "columns": columns, "rows": rows}


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="시안의 원본 표")
    commands = parser.add_subparsers(dest="action", required=True)
    cmd = commands.add_parser("import", help="CSV나 복사한 표를 계획에 넣을 JSON으로 바꿔요.")
    cmd.add_argument("file", type=Path)
    cmd.add_argument("--name")
    cmd.add_argument("--grain", required=True, help="한 행이 뜻하는 것. 예: 시각별 측정 1회")
    cmd.add_argument("--asof", required=True, help="자료의 기준 시점")
    cmd.add_argument("--keep", nargs="+", default=[], help="개인정보로 보여 뺀 열 가운데 남길 열")
    cmd.add_argument("--by", nargs="+", default=[], help="묶을 열")
    cmd.add_argument("--sum", nargs="+", default=[], help="더할 숫자 열")
    cmd.add_argument("--out", type=Path)
    for action, text in (("show", "표와 부품별 계산식을 보여 줘요."), ("set", "표의 한 칸을 고치고 다시 계산해요.")):
        cmd = commands.add_parser(action, help=text)
        cmd.add_argument("draft", type=Path)
        if action == "set":
            cmd.add_argument("table")
            cmd.add_argument("row", type=int, help="1부터 세는 행 번호")
            cmd.add_argument("column")
            cmd.add_argument("value", help="비우려면 빈 따옴표")
    args = parser.parse_args(argv)
    try:
        if args.action == "import":
            table, left_out = from_text(decode(args.file.read_bytes()), args.name or args.file.stem, keep=args.keep)
            if args.by or args.sum:
                table = summarize(table, args.by, args.sum)
            table = {"name": table["name"], "grain": args.grain, "asof": args.asof, "columns": table["columns"], "rows": table["rows"]}
            check_table(table)
            text = json.dumps(table, ensure_ascii=False, indent=2) + "\n"
            if args.out:
                require(not args.out.exists(), "같은 이름의 파일이 이미 있어요.")
                atomic(args.out, text)
                print(f"{args.out}\n{len(table['rows'])}행 · " + ", ".join(
                    f"{c['key']} {c['name']}({c['type']}{' ' + c['unit'] if c.get('unit') else ''})" for c in table["columns"]))
            else:
                print(text, end="")
            if left_out:
                print(f"개인정보로 보여 뺀 열: {', '.join(left_out)}", file=sys.stderr)
            return 0
        source = read(args.draft)
        doc = Document(source)
        data = load(doc)
        require(data, "이 시안에는 원본 표가 없어요.")
        if args.action == "show":
            print(json.dumps({"tables": data["tables"], "edits": data.get("edits", []), "parts": {
                node.id: {"name": node.name, "formula": explain(data, item)} for node, _, item in bound(doc, data)}},
                ensure_ascii=False, indent=2))
            return 0
        import editor
        table = data["tables"].get(args.table)
        require(table, "표를 찾을 수 없어요. show로 이름을 확인해 주세요.")
        c = next((c for c in table["columns"] if args.column in (c["key"], c["name"])), None)
        require(c, "열을 찾을 수 없어요. show로 이름을 확인해 주세요.")
        value = None if args.value.strip().lower() in BLANK else args.value
        if value is not None and c["type"] == "number":
            parsed = parse_number(value)
            require(parsed and parsed[1] in ("", c.get("unit", "")), "이 열에는 숫자만 넣을 수 있어요.")
            value = parsed[0]
        draft = args.draft.resolve()
        edits = [{"table": args.table, "row": args.row - 1, "col": c["key"], "value": value}]
        running = editor.existing(editor.state_dir(draft) / "lock.json")
        if running:
            version = editor.call(running, "state", {}, 10)["version"]
            result = editor.call(running, "rebind", {"version": version, "edits": edits}, 30)
        else:
            session = editor.Editor(draft)
            result = session.api("rebind", {"version": editor.digest(session.source), "edits": edits})
        print(f"표를 고치고 부품 {len(result['changed'])}개를 다시 계산했어요. {', '.join(result['changed'])}")
    except (ValueError, OSError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
