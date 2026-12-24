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
    if "given" in table:
        require(isinstance(table["given"], bool), "given 값은 참/거짓으로 적어 주세요.")
    require(not (table.get("source") and table.get("given")), "공개 자료 출처(source)와 받은 자료(given)는 함께 쓸 수 없어요.")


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


def complete_pairs(table, rows, rule):
    """The rows a "blank": "pair" ratio counts: both of its columns are filled."""
    cells = [index(table, rule[k].get("col")) for k in ("num", "den")]
    return [r for r in rows if all(table["rows"][r][at] is not None for at in cells)]


def measure(table, rows, rule):
    """Return (value, number of blank cells left out)."""
    require(isinstance(rule, dict), "계산 방법을 적어 주세요.")
    op = rule.get("op")
    rows = select(table, rule.get("where", []), rows)
    factor = rule.get("scale", 1)
    require(charts.number(factor) is not None, "배율은 숫자로 적어 주세요.")
    paired = "blank" in rule
    if paired:
        require(op == "ratio" and rule["blank"] == "pair" and all(
            isinstance(rule.get(k), dict) and rule[k].get("op") == "sum" and not rule[k].get("where") for k in ("num", "den")),
            "빈칸 있는 행 제외는 조건 없는 합계끼리 나누는 비율에만 쓸 수 있어요.")
        complete = complete_pairs(table, rows, rule)
        left_out, rows = len(rows) - len(complete), complete
    if op == "rows":
        return len(rows), 0
    if op == "ratio":
        (top, skipped_top), (bottom, skipped_bottom) = (measure(table, rows, rule.get(k)) for k in ("num", "den"))
        skipped = left_out if paired else max(skipped_top, skipped_bottom)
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
            notes = ["빈칸 있는 행 제외"] if rule.get("blank") == "pair" else []
            notes += [f"조건 {scope}"] if scope else []
            if notes:
                body = f"({' · '.join([body, *notes])})"
        elif op == "rows":
            body = f"행 수({scope})" if scope else "행 수"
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
        elif table.get("given") is True:
            entry["given"] = True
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
        # One period has no order to confirm, e.g. a table that holds only the new month.
        require(len(opts) == 1 and inventory.parse_time_label(opts[0]) or inventory.analyze_time_labels(opts)["status"] == "valid",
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


def resolve_filters(data, filters):
    """Validate and resolve filter specifications once for view(), export, and spec cases."""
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
    return resolved


def apply_filters_to_item(data, item, resolved):
    """Apply resolved filters to one computed item (same table or matching name+type column)."""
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
    if resolved and not extra_where:
        return {
            "applied": False,
            "skipped": skipped_names,
            "eff_item": item,
            "no_rows": False,
            "sample": None,
            "excluded": 0,
            "error": None,
        }
    eff_item = {**item, "where": [*item.get("where", []), *extra_where]} if extra_where else item
    matched = select(part_table, eff_item.get("where", []))
    if item["shape"] == "single" and item.get("measure", {}).get("where"):
        matched = select(part_table, item["measure"]["where"], matched)
    try:
        sample, blanks = compute(data, eff_item)
    except ValueError as err:
        return {
            "applied": True,
            "skipped": skipped_names,
            "eff_item": eff_item,
            "no_rows": len(matched) == 0,
            "sample": None,
            "excluded": 0,
            "error": str(err),
        }
    return {
        "applied": True,
        "skipped": skipped_names,
        "eff_item": eff_item,
        "no_rows": len(matched) == 0,
        "sample": sample,
        "excluded": blanks,
        "error": None,
    }


def view(source, filters):
    """Compute filtered part fragments purely in memory without modifying source or provenance."""
    doc = Document(source)
    data = load(doc)
    require(data, "이 시안에는 원본 표가 없어요.")
    resolved = resolve_filters(data, filters)
    if not resolved:
        return {"parts": {}, "skipped": {}, "errors": {}}
    rendered, skipped, errors, bound_ids = {}, {}, {}, set()
    for node, values, item in bound(doc, data):
        bound_ids.add(node.id)
        outcome = apply_filters_to_item(data, item, resolved)
        if outcome["skipped"]:
            skipped[node.id] = " · ".join(outcome["skipped"])
        if not outcome["applied"]:
            continue
        if outcome["error"] is not None:
            errors[node.id] = outcome["error"]
            continue
        eff_item = outcome["eff_item"]
        sample = outcome["sample"]
        blanks = outcome["excluded"]
        no_rows = outcome["no_rows"]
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
    if rule.get("blank") == "pair":
        # With nothing left to count, keep the rows whose blanks explain it.
        rows = complete_pairs(table, rows, rule) or rows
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


def summarize(table, by, sums, pairs=()):
    """Group a large table before it goes into the draft. `pairs` names columns that must be blank together."""
    def find(title):
        found = next((i for i, c in enumerate(table["columns"]) if title in (c["name"], c["key"])), None)
        require(found is not None, f"‘{title}’ 열을 찾을 수 없어요.")
        return found
    keys, amounts = [find(t) for t in by], [find(t) for t in sums]
    require(keys and all(table["columns"][i]["type"] == "number" for i in amounts), "묶을 열과 더할 숫자 열을 골라 주세요.")
    found = {}
    for row in table["rows"]:
        found.setdefault(tuple(row[i] for i in keys), []).append(row)
    title_at = {c["name"]: i for i, c in enumerate(table["columns"])}
    for a, b in pairs:
        if title_at.get(a) not in amounts or title_at.get(b) not in amounts:
            continue
        broken = [key for key, members in found.items() if len(members) > 1
                  and any(m[title_at[a]] is None or m[title_at[b]] is None for m in members)]
        require(not broken, f"‘{a}’이나 ‘{b}’ 칸이 빈 행이 있어 묶어서 더할 수 없어요: "
                f"{', '.join(' · '.join(map(label, key)) for key in broken[:3])}{f' 외 {len(broken) - 3}개' if len(broken) > 3 else ''}. "
                "빈칸을 채우거나 묶지 않은 표로 바꿔 주세요.")
    rows = []
    for key, members in found.items():
        totals = []
        for i in amounts:
            known = [m[i] for m in members if m[i] is not None]
            totals.append(round(math.fsum(known), 10) if known else None)
        rows.append([*key, *totals, len(members)])
    columns = [table["columns"][i] for i in [*keys, *amounts]] + [{"key": "rows", "name": "행 수", "type": "number", "unit": "건"}]
    return {**table, "columns": columns, "rows": rows}


# ---------- 자료 교체 ----------

def _strip_unit_header(title):
    suffix = re.search(r"\s*[(（\[]([^()（）\[\]]{1,12})[)）\]]$", title)
    return (title[:suffix.start()].strip() or title, suffix[1].strip()) if suffix else (title.strip(), "")


def _parse_grid(text):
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
    return header, body


def _strict_num_cell(raw_val, expected_unit):
    """Parse a replacement cell as number without re-inferring type; return (value, unit_or_empty) or raise ValueError."""
    text = raw_val.strip()
    if text.lower() in BLANK:
        return None, ""
    parsed = parse_number(text)
    if parsed is None:
        return "INVALID", ""
    val, unit = parsed
    if unit and expected_unit and unit != expected_unit:
        raise ValueError(f"단위가 달라요. 기존 ‘{expected_unit}’, 새 값 ‘{unit}’ ({text}). 자동으로 환산하지 않아요.")
    if unit and not expected_unit:
        raise ValueError(f"단위가 달라요. 기존 열에는 단위가 없는데 새 값에 ‘{unit}’이 있어요 ({text}).")
    out = int(val) if float(val).is_integer() and abs(val) < 1e15 else val
    return out, unit


def read_replacement(text, existing_table, *, by=(), sums=(), pairs=()):
    """Read replacement CSV/TSV strictly using existing_table's column types, units, and keys."""
    if by or sums:
        raw_table, left_out = from_text(text, existing_table["name"])
        summarized = summarize(raw_table, list(by), list(sums), pairs)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([c["name"] + (f"({c['unit']})" if c.get("unit") else "") for c in summarized["columns"]])
        for r in summarized["rows"]:
            writer.writerow(["" if v is None else v for v in r])
        text = buf.getvalue()
    header, body = _parse_grid(text)
    by_name = {}
    for col_idx, title in enumerate(header):
        plain, unit = _strip_unit_header(title)
        require(plain not in by_name, f"‘{plain}’ 열 이름이 겹쳐요.")
        by_name[plain] = (col_idx, title, unit)

    existing_names = {c["name"] for c in existing_table["columns"]}
    missing = [c["name"] for c in existing_table["columns"] if c["name"] not in by_name]
    require(not missing, f"‘{existing_table['name']}’ 표에 필요한 열이 없어요: {', '.join(missing)}")

    extra_columns = [title for plain, (_, title, _) in by_name.items() if plain not in existing_names]
    assumed_units = []
    col_specs = []
    for c in existing_table["columns"]:
        col_idx, title, hdr_unit = by_name[c["name"]]
        exp_unit = str(c.get("unit") or "")
        if exp_unit and hdr_unit and hdr_unit != exp_unit:
            raise ValueError(f"‘{c['name']}’ 열의 단위가 달라요. 기존 ‘{exp_unit}’, 새 파일 ‘{hdr_unit}’. 자동으로 환산하지 않아요.")
        if not exp_unit and hdr_unit:
            raise ValueError(f"‘{c['name']}’ 열의 단위가 달라요. 기존 열에는 단위가 없는데 새 파일은 ‘{hdr_unit}’이에요.")
        if exp_unit and not hdr_unit and c["type"] == "number":
            assumed_units.append(f"{c['name']} ({exp_unit})")
        col_specs.append((c, col_idx, exp_unit))

    rows = []
    bad_cells = []
    for row_num, raw_row in enumerate(body, 2):
        row = []
        for c, col_idx, exp_unit in col_specs:
            raw_val = raw_row[col_idx]
            if c["type"] == "number":
                val, _ = _strict_num_cell(raw_val, exp_unit)
                if val == "INVALID":
                    bad_cells.append(f"{row_num}행({c['name']}): ‘{raw_val}’")
                    row.append(None)
                else:
                    row.append(val)
            else:
                val = None if raw_val.strip().lower() in BLANK else raw_val.strip()
                row.append(val)
        rows.append(row)

    if bad_cells:
        sample = ", ".join(bad_cells[:5])
        more = f" 외 {len(bad_cells) - 5}건" if len(bad_cells) > 5 else ""
        raise ValueError(f"숫자 열에 읽을 수 없는 값이 있어요: {sample}{more}")

    candidate = {**existing_table, "rows": rows}
    check_table(candidate)
    return rows, {"extra_columns": extra_columns, "assumed_units": assumed_units}


def _collect_where_conditions(item):
    """Yield (col_key, op, expected) from item-level, measure-level, and ratio rules."""
    for cond in item.get("where", []) or []:
        yield cond
    rule = item.get("measure")
    stack = [rule] if isinstance(rule, dict) else []
    while stack:
        cur = stack.pop()
        for cond in cur.get("where", []) or []:
            yield cond
        if cur.get("op") == "ratio":
            for k in ("num", "den"):
                if isinstance(cur.get(k), dict):
                    stack.append(cur[k])


def _threshold_alerts(part_name, old_val, new_val, target, limits):
    alerts = []
    if charts.number(old_val) is None or charts.number(new_val) is None:
        return alerts
    if charts.number(target) is not None:
        if old_val >= target and new_val < target:
            alerts.append(f"{part_name}: 목표({charts.fmt(target)})보다 낮아졌어요 ({charts.fmt(old_val)} → {charts.fmt(new_val)})")
        elif old_val <= target and new_val > target:
            alerts.append(f"{part_name}: 목표({charts.fmt(target)})보다 높아졌어요 ({charts.fmt(old_val)} → {charts.fmt(new_val)})")
    if isinstance(limits, dict):
        lo, hi = charts.number(limits.get("lower")), charts.number(limits.get("upper"))
        def inside(v):
            return (lo is None or v >= lo) and (hi is None or v <= hi)
        if inside(old_val) and not inside(new_val):
            alerts.append(f"{part_name}: 규격({charts.fmt(lo)}~{charts.fmt(hi)})을 새로 벗어났어요 ({charts.fmt(old_val)} → {charts.fmt(new_val)})")
    return alerts


def _apply_refresh_html(source, next_data, updated_keys):
    """Recompute parts bound to updated tables, update asof/origin/header, and refresh controls."""
    from htmldoc import with_attrs
    changed = set()
    current, pending = source, None
    while pending is None or pending:
        doc = Document(current)
        pending = {}
        for node, values, item in bound(doc, next_data):
            if node.id in changed or item["table"] not in updated_keys:
                continue
            tbl = next_data["tables"][item["table"]]
            sample, skipped = compute(next_data, item)
            next_values = {**values, **sample}
            next_values.pop("excluded", None)
            if skipped:
                next_values["excluded"] = skipped
            next_values.pop("user_modified", None)
            next_values["asof"] = tbl["asof"]
            if tbl.get("source"):
                next_values["source"] = tbl["source"]
                next_values["fake"] = False
            elif tbl.get("given"):
                next_values["given"] = True
                next_values["fake"] = False
            fields = {}
            shown = parts.data(doc, node)[0]
            if "asof" in shown:
                # data_fragment swaps the old reference time for the new one.
                fields["asof"] = note_excluded(shown["asof"], skipped)
            text = comparison(next_data, item, str(values.get("unit") or ""))
            if text is not None:
                fields["delta"] = text
            pending[node.id] = (node, data_fragment(doc, node, next_values, fields, mark_modified=True, track_provenance=False))
        ready = {key: change for key, change in pending.items()
                 if not any(child.id in pending for child in doc.descendants(change[0]))}
        current = splice(current, [(node.start, node.end, fragment) for node, fragment in ready.values()])
        changed.update(ready)

    # Refresh header asof line from every data part, including ones that kept their old numbers
    doc_hdr = Document(current)
    hdr_changes = []
    stored = [v for v in (parts.data(doc_hdr, n)[1] for n in doc_hdr.parts.values()) if isinstance(v, dict) and v.get("asof")]
    new_asofs = ", ".join(dict.fromkeys(v["asof"] for v in stored))
    origins = dict.fromkeys(
        "가짜 데이터" if v.get("fake") else "공개 자료" if v.get("source") else "받은 자료" if v.get("given") else "가짜 데이터"
        for v in stored
    )
    new_hdr_asof = f"{' / '.join(origins)} · 단위 항목별 표시 · 기준 {new_asofs}"
    for node in doc_hdr.parts.values():
        if node.attrs.get("data-part") != "header":
            continue
        fields_map = doc_hdr.own_fields(node)
        if "asof" in fields_map:
            asof_node = fields_map["asof"]
            from html import escape
            hdr_changes.append((asof_node.body, asof_node.close, escape(new_hdr_asof, quote=False)))
            changed.add(node.id)
    if hdr_changes:
        current = splice(current, hdr_changes)

    # Refresh connected filter controls whose option list changed
    doc_ctrl = Document(current)
    ctrl_changes = []
    for node in doc_ctrl.parts.values():
        vals = json.loads(node.attrs.get("data-values", "{}"))
        ctrl = vals.get("control") if isinstance(vals, dict) else None
        if not isinstance(ctrl, dict):
            continue
        tbl = next_data["tables"].get(ctrl.get("table"))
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
                root = Document(fragment).parts[node.id]
                fragment = with_attrs(fragment[:root.body], {"data-user-choice": "true"}) + fragment[root.body:]
            ctrl_changes.append((node.start, node.end, fragment))
            changed.add(node.id)
    if ctrl_changes:
        current = splice(current, ctrl_changes)

    guard(source, current, changed)
    node = script(Document(current))
    current = splice(current, [(node.body, node.close, encode(next_data))])
    require(not issues(Document(current)), "자료를 바꾼 뒤 계산이 맞지 않아서 적용하지 않았어요.")
    return current, sorted(changed)


def refresh_draft(source, file_texts, *, asof=None, given=False, same_source=False,
                  force=False, apply_changes=False, by=(), sums=()):
    """Preview or apply replacing one or more embedded tables with new CSV/TSV text."""
    import check
    import inventory
    doc = Document(source)
    data = load(doc)
    require(data, "이 시안에는 원본 표가 없어요.")
    require(isinstance(file_texts, dict) and file_texts, "바꿀 표 파일을 알려 주세요.")
    updated_keys = set(file_texts.keys())
    for t_key in updated_keys:
        require(t_key in data["tables"], f"‘{t_key}’ 표를 찾을 수 없어요.")
        old_tbl = data["tables"][t_key]
        if old_tbl.get("source"):
            require(not given, "공개 자료 표에는 --given을 함께 쓸 수 없어요.")
            require(same_source, f"‘{old_tbl['name']}’ 표는 공개 자료예요. 같은 출처의 새 자료라면 --same-source를 붙여 주세요.")

    next_data = copy.deepcopy(data)
    extra_columns, assumed_units, dropped_edits = [], [], []
    given_warning = False
    for t_key, csv_text in file_texts.items():
        old_tbl = data["tables"][t_key]
        pairs = {tuple(column(old_tbl, item["measure"][k]["col"])["name"] for k in ("num", "den"))
                 for item in data["items"].values() if item["table"] == t_key and item.get("measure", {}).get("blank") == "pair"}
        new_rows, meta = read_replacement(csv_text, old_tbl, by=by, sums=sums, pairs=sorted(pairs))
        extra_columns.extend(meta["extra_columns"])
        assumed_units.extend(meta["assumed_units"])
        next_tbl = next_data["tables"][t_key]
        next_tbl["rows"] = new_rows
        if asof:
            require(isinstance(asof, str) and asof.strip(), "기준 시각(--asof)을 적어 주세요.")
            next_tbl["asof"] = asof.strip()
        if given and not next_tbl.get("source"):
            next_tbl["given"] = True
        elif not next_tbl.get("source") and not next_tbl.get("given"):
            given_warning = True

    # Drop manual edits on updated tables and record human-readable summaries
    kept_edits = []
    for ed in data.get("edits", []):
        if ed["table"] in updated_keys:
            old_tbl = data["tables"][ed["table"]]
            col_name = column(old_tbl, ed["col"])["name"]
            r_idx = ed["row"]
            first_val = old_tbl["rows"][r_idx][0] if 0 <= r_idx < len(old_tbl["rows"]) else ""
            row_tag = f"{r_idx + 1}행({first_val})" if first_val not in ("", None) else f"{r_idx + 1}행"
            dropped_edits.append(f"{row_tag} {col_name} {label(ed['from'])} → {label(ed['to'])}")
        else:
            kept_edits.append(ed)
    next_data["edits"] = kept_edits

    # Validate table integrity & time-order rules (last / date-range)
    check_data(next_data)
    for node in doc.parts.values():
        vals = json.loads(node.attrs.get("data-values", "{}"))
        ctrl = vals.get("control") if isinstance(vals, dict) else None
        if isinstance(ctrl, dict) and ctrl.get("table") in updated_keys:
            validate_control(next_data, node.attrs["data-part"], node.attrs["data-variant"], ctrl)

    # Time columns that were in order before but are not now: line charts would run backwards
    time_order = []
    for t_key in sorted(updated_keys):
        for c in data["tables"][t_key]["columns"]:
            if c["type"] != "time":
                continue
            old_state, new_state = (inventory.analyze_time_labels(control_options(d["tables"][t_key], c["key"]))["status"] for d in (data, next_data))
            if old_state == "valid" and new_state != "valid" and len(control_options(next_data["tables"][t_key], c["key"])) > 1:
                time_order.append(f"{next_data['tables'][t_key]['name']} · {c['name']}: " + (
                    "최신순으로 정렬돼 있어요" if new_state == "reverse" else "시간 순서를 확인할 수 없어요"))

    # Detect missing where conditions & fixed time conditions
    missing_conditions, fixed_time_conditions = [], []
    for node, _, item in bound(doc, data):
        if item["table"] not in updated_keys:
            continue
        tbl = next_data["tables"][item["table"]]
        for cond in _collect_where_conditions(item):
            c_key, op, expected = cond
            c_def = column(tbl, c_key)
            c_idx = index(tbl, c_key)
            present = {row[c_idx] for row in tbl["rows"]}
            if c_def["type"] == "time":
                fixed_time_conditions.append(f"{node.name}: {c_def['name']} {op} {label(expected)}")
            if op == "=" and expected not in present:
                missing_conditions.append(f"{node.name}: {c_def['name']} = {label(expected)}")
            elif op == "in" and isinstance(expected, list):
                absent = [v for v in expected if v not in present]
                if absent:
                    missing_conditions.append(f"{node.name}: {c_def['name']} in {', '.join(map(label, absent))}")

    after_html, changed_ids = _apply_refresh_html(source, next_data, updated_keys)

    # Build change summary & threshold alerts
    changes, threshold_alerts, stale_wording = [], [], []
    after_doc = Document(after_html)
    for node, old_vals, item in bound(doc, data):
        if item["table"] not in updated_keys:
            continue
        new_node = after_doc.parts[node.id]
        _, new_vals = parts.data(after_doc, new_node)
        shape = item["shape"]
        if shape == "single":
            old_v = parts.readings.scalar(old_vals)
            new_v = parts.readings.scalar(new_vals)
            unit = str(old_vals.get("unit") or "")
            changes.append(f"{node.name}: {label(old_v)}{unit} → {label(new_v)}{unit}")
            threshold_alerts.extend(_threshold_alerts(node.name, old_v, new_v, old_vals.get("target"), old_vals.get("limits")))
        elif shape == "series":
            old_labels = [x.get("label") for x in old_vals.get("series", []) if isinstance(x, dict)]
            new_labels = [x.get("label") for x in new_vals.get("series", []) if isinstance(x, dict)]
            added = [x for x in new_labels if x not in old_labels]
            removed = [x for x in old_labels if x not in new_labels]
            detail = f"{len(old_labels)}개 → {len(new_labels)}개"
            if added:
                detail += f" · 추가 {', '.join(map(str, added[:5]))}"
            if removed:
                detail += f" · 사라짐 {', '.join(map(str, removed[:5]))}"
            changes.append(f"{node.name}: {detail}")
        else:
            changes.append(f"{node.name}: 갱신됨")
    for t_key in sorted(updated_keys):
        old_tbl, new_tbl = data["tables"][t_key], next_data["tables"][t_key]
        for at, c in enumerate(new_tbl["columns"]):
            if not c.get("limits"):
                continue
            lo, hi = c["limits"]["lower"], c["limits"]["upper"]
            def beyond(table):
                return [(label(r[0]), r[at]) for r in table["rows"] if r[at] is not None and not lo <= r[at] <= hi]
            before = beyond(old_tbl)
            fresh = [x for x in beyond(new_tbl) if x not in before]
            if fresh:
                more = f" 외 {len(fresh) - 5}건" if len(fresh) > 5 else ""
                threshold_alerts.append(f"{new_tbl['name']} · {c['name']}: 규격({charts.fmt(lo)}~{charts.fmt(hi)})을 새로 벗어난 값 "
                                        + ", ".join(f"{who} {charts.fmt(v)}" for who, v in fresh[:5]) + more)

    # Detect untouched tables and detached/unbound data parts
    untouched_tables = [t["name"] for k, t in data["tables"].items() if k not in updated_keys]
    bound_ids = {node.id for node, _, _ in bound(doc, data)}
    cat = parts.catalog()
    static_parts = []
    for node in doc.parts.values():
        if node.id in bound_ids:
            continue
        meta = cat.get(node.attrs.get("data-part"))
        if meta and meta.get("shape", "none") != "none":
            static_parts.append(node.name)

    # Check for stale old asof/time wording in titles, descriptions, deltas
    old_asofs = {data["tables"][k]["asof"] for k in updated_keys if data["tables"][k].get("asof")}
    old_counts = {len(data["tables"][k]["rows"]) for k in updated_keys
                  if len(data["tables"][k]["rows"]) != len(next_data["tables"][k]["rows"])}
    for node in doc.parts.values():
        own = parts.data(doc, node)[0]
        for fk in ("title", "description", "delta"):
            txt = str(own.get(fk) or "")
            if not txt:
                continue
            if any(oa != (asof or oa) and oa in txt for oa in old_asofs) or (
                fk in ("title", "description") and (inventory.TIME_LIKE.search(txt) or any(
                    re.search(rf"(?<![\d.,]){n}(?![\d.,])", txt) for n in old_counts))
            ):
                stale_wording.append(f"{node.name} ({fk}): ‘{txt}’")

    # Static check comparison: block new contract/derived/shared/mismatch
    blocked_rules = {"contract", "derived", "shared", "mismatch"}
    old_fix = {(f["rule"], f["part_id"], f["message"]) for f in check.static(source) if f["rule"] in blocked_rules}
    new_findings = check.static(after_html)
    new_blocked = [f for f in new_findings if f["rule"] in blocked_rules and (f["rule"], f["part_id"], f["message"]) not in old_fix]
    require(not new_blocked, "교체 후 검사 문제가 새로 생겨 적용하지 않았어요: " + "; ".join(f["message"] for f in new_blocked[:3]))
    stale_findings = [f["message"] for f in new_findings if f["rule"] == "stale"]

    preview = {
        "changes": changes,
        "threshold_alerts": threshold_alerts,
        "dropped_edits": dropped_edits,
        "missing_conditions": missing_conditions,
        "fixed_time_conditions": fixed_time_conditions,
        "time_order": time_order,
        "stale_wording": stale_wording,
        "stale_findings": stale_findings,
        "untouched_tables": untouched_tables,
        "static_parts": static_parts,
        "extra_columns": extra_columns,
        "assumed_units": assumed_units,
        "given_warning": "가짜 데이터를 쓰던 시안이에요. 받은 실제 자료라면 --given을 붙여 표시를 바꿔 주세요." if given_warning else "",
        "plan_note": "계획.json과 시안 1~3.html은 옛 자료로 남아요.",
        "changed": changed_ids,
    }

    if apply_changes:
        require(not missing_conditions or force,
                "새 자료에 없는 조건 값이 있어요. 확인하고 적용하려면 --force를 붙여 주세요: " + "; ".join(missing_conditions[:5]))
        return after_html, preview
    return source, preview


def format_refresh_preview(preview, *, applied=False):
    lines = ["자료를 교체했어요." if applied else "자료 교체 미리보기 (파일을 바꾸지 않았어요.)"]
    for title, key in (
        ("바뀌는 값", "changes"),
        ("목표·규격 확인", "threshold_alerts"),
        ("버려지는 손 수정", "dropped_edits"),
        ("새 자료에 없는 조건 값", "missing_conditions"),
        ("시간 열 고정 조건", "fixed_time_conditions"),
        ("시간 순서 확인", "time_order"),
        ("옛 기준·시점이 남은 문구", "stale_wording"),
        ("낡은 비교 문구", "stale_findings"),
        ("이번에 바꾸지 않은 표", "untouched_tables"),
        ("옛 숫자가 그대로 남는 부품", "static_parts"),
        ("표에 없어 뺀 열", "extra_columns"),
        ("기존 단위로 읽은 열", "assumed_units"),
    ):
        items = preview.get(key) or []
        if items:
            lines.append(f"\n[{title}]")
            lines.extend(f"- {item}" for item in items)
    if preview.get("given_warning"):
        lines.append(f"\n[출처 확인]\n- {preview['given_warning']}")
    if preview.get("plan_note"):
        lines.append(f"\n안내: {preview['plan_note']}")
    return "\n".join(lines)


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
    cmd.add_argument("--given", action="store_true", help="사용자가 건넨 받은 자료로 표시해요.")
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
            if args.given:
                table["given"] = True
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
