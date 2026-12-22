"""Stage 4 Part D tests: spec test oracle (cases), Trap 6 connected filter behavior, and independent calculator."""
import copy
import json
import math
import re
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


# ---------- Criterion 9: Zero-skill-import independent calculator ----------
# Uses ONLY Python stdlib (json, math, copy, re) following references/spec-format.md.

def _indep_whole(value):
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _indep_fmt(value):
    if value is None:
        return "값 없음"
    if abs(value) >= 1e15 or 0 < abs(value) < 0.001:
        return f"{value:.2e}"
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def _indep_label(value):
    if value is None:
        return "값 없음"
    if isinstance(value, str):
        return value
    return _indep_fmt(value)


def _indep_col_idx(table, key):
    for i, c in enumerate(table["columns"]):
        if c["key"] == key:
            return i
    raise KeyError(key)


def _indep_where(table, conditions, row_indices=None):
    rows = list(range(len(table["rows"]))) if row_indices is None else list(row_indices)
    for key, op, expected in conditions:
        at = _indep_col_idx(table, key)
        if op == "=":
            rows = [r for r in rows if table["rows"][r][at] == expected]
        elif op == "!=":
            rows = [r for r in rows if table["rows"][r][at] != expected]
        elif op == "in":
            rows = [r for r in rows if table["rows"][r][at] in expected]
        elif op == ">=":
            rows = [r for r in rows if table["rows"][r][at] is not None and table["rows"][r][at] >= expected]
        elif op == "<=":
            rows = [r for r in rows if table["rows"][r][at] is not None and table["rows"][r][at] <= expected]
        else:
            raise ValueError(op)
    return rows


def _indep_measure(table, rows, rule):
    op = rule["op"]
    rows = _indep_where(table, rule.get("where", []), rows)
    factor = rule.get("scale", 1)
    if op == "rows":
        return len(rows), 0
    if op == "ratio" and rule.get("blank") == "pair":
        if any(rule[k]["op"] != "sum" or rule[k].get("where") for k in ("num", "den")):
            raise ValueError("pair")
        blank = {r for r in rows for k in ("num", "den") if table["rows"][r][_indep_col_idx(table, rule[k]["col"])] is None}
        full = [r for r in rows if r not in blank]
        (top, _), (bottom, _) = (_indep_measure(table, full, rule[k]) for k in ("num", "den"))
        return (_indep_whole(round(top / bottom * factor, 10)) if top is not None and bottom else None), len(blank)
    if op == "ratio":
        top, st = _indep_measure(table, rows, rule["num"])
        bottom, sb = _indep_measure(table, rows, rule["den"])
        skipped = max(st, sb)
        if top is None or not bottom:
            return None, skipped
        return _indep_whole(round(top / bottom * factor, 10)), skipped
    at = _indep_col_idx(table, rule["col"])
    col = table["columns"][at]
    vals = [table["rows"][r][at] for r in rows if table["rows"][r][at] is not None]
    skipped = len(rows) - len(vals)
    if op == "valid":
        return len(vals), 0
    if op == "outside":
        lo, hi = col["limits"]["lower"], col["limits"]["upper"]
        return sum(not (lo <= v <= hi) for v in vals), skipped
    if not vals:
        return None, skipped
    if op == "sum":
        if col.get("additive") is False and len(vals) > 1:
            raise ValueError("non-additive")
        res = math.fsum(vals)
    elif op == "mean":
        res = math.fsum(vals) / len(vals)
    elif op == "min":
        res = min(vals)
    elif op == "max":
        res = max(vals)
    elif op == "last":
        res = vals[-1]
    else:
        raise ValueError(op)
    return _indep_whole(round(res * factor, 10)), skipped


def _indep_compute(data, item):
    table = data["tables"][item["table"]]
    rows = _indep_where(table, item.get("where", []))
    shape = item["shape"]
    if shape in {"points", "events"}:
        names = ("x", "y") if shape == "points" else ("start", "end", "label")
        at = {n: _indep_col_idx(table, item[n]) for n in names}
        res = {shape: [{n: table["rows"][r][i] for n, i in at.items()} for r in rows]}
        if shape == "points" and table["columns"][at["x"]].get("unit"):
            res["x_unit"] = table["columns"][at["x"]]["unit"]
        return res, 0
    rule = item["measure"]
    if shape == "single":
        v, skipped = _indep_measure(table, rows, rule)
        return {"value": v}, skipped
    by_at = _indep_col_idx(table, item["by"])
    by = {}
    for r in rows:
        by.setdefault(_indep_label(table["rows"][r][by_at]), []).append(r)
    if shape == "matrix":
        ac_at = _indep_col_idx(table, item["across"])
        across = {}
        for r in rows:
            across.setdefault(_indep_label(table["rows"][r][ac_at]), []).append(r)
        col_of = {r: name for name, mem in across.items() for r in mem}
        cells = []
        for mem in by.values():
            split = {name: [] for name in across}
            for r in mem:
                split[col_of[r]].append(r)
            cells.append([_indep_measure(table, chosen, rule) for chosen in split.values()])
        return {"matrix": [[v for v, _ in line] for line in cells]}, sum(
            s for line in cells for v, s in line if v is not None
        )
    series, skipped = [], 0
    for name, mem in by.items():
        v, blanks = _indep_measure(table, mem, rule)
        series.append({"label": name, "value": v})
        skipped += blanks if v is not None else 0
    if item.get("top") is not None:
        series = sorted(series, key=lambda x: (x["value"] is None, -(x["value"] or 0)))[:item["top"]]
    return {"series": series}, skipped


def _indep_eval_case(source_data, case):
    data = copy.deepcopy(source_data)
    for ed in case.get("edits", []):
        tbl = data["tables"][ed["table"]]
        at = _indep_col_idx(tbl, ed["col"])
        tbl["rows"][ed["row"]][at] = ed["value"]
    filters = case.get("filters", [])
    resolved = []
    for f in filters:
        src_tbl = data["tables"][f["table"]]
        col = src_tbl["columns"][_indep_col_idx(src_tbl, f["column"])]
        resolved.append({**f, "col_name": col["name"], "col_type": col["type"]})
    out = {}
    for ikey, item in data["items"].items():
        tbl = data["tables"][item["table"]]
        if resolved:
            extra_where = []
            for f in resolved:
                if f["table"] == item["table"]:
                    extra_where.append([f["column"], "in", f["in"]])
                else:
                    match = next((c for c in tbl["columns"] if c["name"] == f["col_name"] and c["type"] == f["col_type"]), None)
                    if match:
                        extra_where.append([match["key"], "in", f["in"]])
            if not extra_where:
                out[ikey] = {"skipped": True}
                continue
            eff = {**item, "where": [*item.get("where", []), *extra_where]}
        else:
            eff = item
        matched = _indep_where(tbl, eff.get("where", []))
        if eff["shape"] == "single" and eff.get("measure", {}).get("where"):
            matched = _indep_where(tbl, eff["measure"]["where"], matched)
        try:
            sample, excluded = _indep_compute(data, eff)
        except ValueError as err:
            out[ikey] = {"error": str(err)}
            continue
        if resolved and len(matched) == 0 and eff["shape"] == "single":
            out[ikey] = {"value": None, "shown": "해당 자료 없음", "excluded": 0}
        elif eff["shape"] == "single":
            out[ikey] = {"value": sample["value"], "shown": _indep_fmt(sample["value"]), "excluded": excluded}
        else:
            out[ikey] = {**sample, "excluded": excluded}
    return out


# ---------- Tests ----------

def test_trap6_connected_filter_view_behavior(tmp_path):
    import drafts
    import spec
    import tables
    from htmldoc import Document

    src = (ROOT / "assets" / "semiconductor" / "equipment" / "1.html").read_text(encoding="utf-8")
    # Add a filter-bar connected to state.state
    doc = Document(src)
    with_bar = src
    import parts
    from htmldoc import splice
    bar_html = parts.render(
        "filter-bar", "controls", part_id="flt1", name="상태 필터", slot="toolbar",
        fields={"title": "상태 필터"},
        values=tables.control_values(tables.load(doc), {"table": "state", "column": "state"}),
    )
    main_close = with_bar.rfind("</main>")
    with_bar = with_bar[:main_close] + bar_html + with_bar[main_close:]
    draft = tmp_path / "시안.html"
    draft.write_text(with_bar, encoding="utf-8")

    collected = spec.collect(draft, with_bar)
    flt_part = next(p for p in collected["parts"] if p["id"] == "flt1")
    joined = " ".join(flt_part["interactions"])
    assert "시안에서 실제 자료를 불러오거나 바꾸지는 않습니다." not in joined
    assert "상태" in joined
    assert "거릅니다" in joined


def test_spec_cases_generate_verify_and_legacy(tmp_path):
    import spec

    draft = tmp_path / "시안.html"
    draft.write_text((ROOT / "assets" / "semiconductor" / "metrology" / "1.html").read_text(encoding="utf-8"), encoding="utf-8")
    written = spec.write(draft)
    assert "cases" in written
    assert len(written["cases"]) >= 2
    assert written["cases"][0]["name"] == "그대로"
    assert any(c.get("edits") for c in written["cases"])

    md_text = (tmp_path / "설계서.md").read_text(encoding="utf-8")
    assert "## 검증 사례" in md_text

    spec_file = tmp_path / "설계서.json"
    assert spec.verify(spec_file, draft) is True

    # Tampering with an expected value in cases must fail verification.
    tampered = json.loads(spec_file.read_text(encoding="utf-8"))
    tampered["cases"][0]["expected"]["main"]["value"] = 999999
    spec_file.write_text(json.dumps(tampered, ensure_ascii=False, indent=2), encoding="utf-8")
    details = spec.verify_details(spec_file, draft)
    assert details["ok"] is False

    # Legacy spec without cases must still pass.
    legacy = json.loads(spec_file.read_text(encoding="utf-8"))
    legacy.pop("cases", None)
    spec_file.write_text(json.dumps(legacy, ensure_ascii=False, indent=2), encoding="utf-8")
    assert spec.verify(spec_file, draft) is True


def test_spec_omits_cases_for_non_table_draft(tmp_path):
    import spec
    import tables

    src = (ROOT / "assets" / "semiconductor" / "metrology" / "1.html").read_text(encoding="utf-8")
    stripped = re.sub(r'<script id="dm-data" type="application/json">.*?</script>', "", src, flags=re.S)
    draft = tmp_path / "시안.html"
    draft.write_text(stripped, encoding="utf-8")
    collected = spec.collect(draft, stripped)
    assert "cases" not in collected


def test_independent_pair_follows_part_scales_rounding_and_limits():
    import tables
    table = {"name": "t", "grain": "g", "asof": "a", "columns": [
        {"key": "good", "name": "양품", "type": "number"}, {"key": "all", "name": "검사", "type": "number"}], "rows": [[90, 100], [490, None]]}
    rule = {"op": "ratio", "blank": "pair", "scale": 100, "num": {"op": "sum", "col": "good"}, "den": {"op": "sum", "col": "all"}}
    half = {**rule, "num": {**rule["num"], "scale": 0.5}}
    tiny = {**table, "rows": [[1e-11, 1e-11]]}
    for t, r, expected in ((table, rule, (90, 1)), (table, half, (45, 1)), (tiny, rule, (None, 0))):
        rows = range(len(t["rows"]))
        assert tables.measure(t, rows, r) == _indep_measure(t, rows, r) == expected
    limited = {**rule, "num": {**rule["num"], "where": [["good", ">=", 1]]}}
    for calculate in (tables.measure, _indep_measure):
        with pytest.raises(ValueError):
            calculate(table, range(2), limited)


def test_independent_oracle_all_9_semiconductor_drafts_and_month_market(tmp_path):
    import drafts
    import spec

    draft_paths = [
        ROOT / "assets" / "semiconductor" / domain / f"{n}.html"
        for domain in ("equipment", "yield", "metrology")
        for n in (1, 2, 3)
    ]
    for path in draft_paths:
        work = tmp_path / f"{path.parent.name}_{path.name}"
        work.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        collected = spec.collect(work, work.read_text(encoding="utf-8"))
        assert collected.get("cases"), f"missing cases for {path}"
        for case in collected["cases"]:
            indep = _indep_eval_case(collected["source_data"], case)
            for ikey, expected in case["expected"].items():
                actual = indep[ikey]
                # Compare core keys (ignore optional delta text computed by tables.comparison)
                for k in ("value", "shown", "excluded", "series", "matrix", "points", "events", "skipped", "error"):
                    if k in expected:
                        assert actual.get(k) == expected.get(k), (
                            f"{path.parent.name}/{path.name} case={case['name']} item={ikey} key={k}: "
                            f"indep={actual.get(k)!r} != spec={expected.get(k)!r}"
                        )

    # Month x Market draft
    plan = {
        "name": "월별 시장 매출",
        "purpose": "어느 시장이 매출을 끌어올렸나?",
        "viewer": "경영진",
        "screen": "PC",
        "direction": {"product": "매출 요약", "character": "차분함", "world": "보고", "moments": "증감", "signature": "시장 비교"},
        "tables": {
            "sales": {
                "name": "판매",
                "grain": "월·시장 1건",
                "asof": "2026-03",
                "columns": [
                    {"key": "month", "name": "월", "type": "time"},
                    {"key": "market", "name": "시장", "type": "category"},
                    {"key": "sales", "name": "매출", "type": "number", "unit": "원"},
                ],
                "rows": [
                    ["2026-01", "한국", 100], ["2026-01", "미국", 50], ["2026-01", "독일", 40],
                    ["2026-02", "한국", 105], ["2026-02", "미국", 55], ["2026-02", "독일", 50],
                    ["2026-03", "한국", 110], ["2026-03", "미국", 60], ["2026-03", "독일", 70],
                ],
            }
        },
        "data": {
            "main": {"name": "총매출", "unit": "원", "shape": "single", "target": None, "sample": {"value": 0}, "compute": {"table": "sales", "measure": {"op": "sum", "col": "sales"}}},
            "second": {"name": "월별 매출", "unit": "원", "shape": "series", "target": None, "sample": {"series": []}, "compute": {"table": "sales", "by": "month", "measure": {"op": "sum", "col": "sales"}}},
            "feature": {"name": "시장별 매출", "unit": "원", "shape": "series", "target": None, "sample": {"series": []}, "compute": {"table": "sales", "by": "market", "measure": {"op": "sum", "col": "sales"}}},
        },
        "drafts": [
            {"name": "요약형", "layout": "numbers", "mood": "cool", "density": "standard", "difference": "a", "good": "a", "tradeoff": "a", "parts": [
                {"id": "p1", "kind": "kpi", "variant": "basic", "slot": "main", "reason": "r", "size": {"columns": 2, "rows": 1}, "data": "main"},
                {"id": "p2", "kind": "trend", "variant": "line", "slot": "main", "reason": "r", "size": {"columns": 4, "rows": 2}, "data": "second"},
                {"id": "p3", "kind": "bar-rank", "variant": "rank-bar", "slot": "main", "reason": "r", "size": {"columns": 4, "rows": 2}, "data": "feature"},
            ]},
            {"name": "표형", "layout": "table", "mood": "slate", "density": "standard", "difference": "b", "good": "b", "tradeoff": "b", "parts": [
                {"id": "p1", "kind": "bar-rank", "variant": "rank-bar", "slot": "main", "reason": "r", "size": {"columns": 4, "rows": 2}, "data": "feature"},
                {"id": "p2", "kind": "kpi", "variant": "basic", "slot": "main", "reason": "r", "size": {"columns": 2, "rows": 1}, "data": "main"},
                {"id": "p3", "kind": "trend", "variant": "line", "slot": "main", "reason": "r", "size": {"columns": 4, "rows": 2}, "data": "second"},
            ]},
            {"name": "집중형", "layout": "focus", "mood": "warm", "density": "standard", "difference": "c", "good": "c", "tradeoff": "c", "parts": [
                {"id": "p1", "kind": "trend", "variant": "bar", "slot": "main", "reason": "r", "size": {"columns": 4, "rows": 2}, "data": "second"},
                {"id": "p2", "kind": "kpi", "variant": "basic", "slot": "main", "reason": "r", "size": {"columns": 2, "rows": 1}, "data": "main"},
                {"id": "p3", "kind": "bar-rank", "variant": "rank-bar", "slot": "main", "reason": "r", "size": {"columns": 4, "rows": 2}, "data": "feature"},
            ]},
        ],
    }
    valid = drafts.validate(plan)
    mm_html = drafts.draft_page(valid, valid["drafts"][0])
    mm_path = tmp_path / "mm.html"
    mm_path.write_text(mm_html, encoding="utf-8")
    collected = spec.collect(mm_path, mm_html)
    assert len(collected["cases"]) == 3
    for case in collected["cases"]:
        indep = _indep_eval_case(collected["source_data"], case)
        for ikey, expected in case["expected"].items():
            actual = indep[ikey]
            for k in ("value", "shown", "excluded", "series", "matrix", "points", "events", "skipped", "error"):
                if k in expected:
                    assert actual.get(k) == expected.get(k)


def test_blank_case_picks_the_cell_that_changes_the_most_values(tmp_path):
    import spec
    source = (ROOT / "assets" / "semiconductor" / "metrology" / "1.html").read_text(encoding="utf-8")
    blank = spec.collect(tmp_path / "시안.html", source)["cases"][1]
    assert blank["name"] == "12:00의 CD가 비었을 때"
    assert blank["expected"]["main"] == {"value": 0, "shown": "0", "excluded": 2}
