"""Code-computed, evidence-backed dashboard questions derived strictly via tables.compute()."""
import argparse
import json
import re
import sys
from pathlib import Path

import inventory
import part_charts as charts
import tables
from htmldoc import Document, read

PRIORITY = {
    "outside": 1,
    "target": 2,
    "change": 3,
    "concentration": 4,
    "extremum": 5,
    "missing": 6,
}


def final_sound(word):
    """'' after a vowel, 'ㄹ', or another consonant. Digits and Latin letters are read by name (삼, 엠)."""
    text = str(word)
    last = re.sub(r"[^0-9A-Za-z가-힣%°]", "", text)[-1:].lower()
    if re.search(r"\d:\d{2}$", text):
        return ""
    if "가" <= last <= "힣":
        code = (ord(last) - 0xAC00) % 28
        return "ㄹ" if code == 8 else "받침" if code else ""
    return "ㄹ" if last in {"1", "7", "8", "l", "r"} else "받침" if last in {"0", "3", "6", "m", "n"} else ""


def josa(word, after_consonant, after_vowel):
    return f"{word}{after_consonant if final_sound(word) else after_vowel}"


def by_value(word):
    return f"{word}{'으로' if final_sound(word) == '받침' else '로'}"


def names(labels):
    return ", ".join(labels[:3]) + (f" 외 {len(labels) - 3}개" if len(labels) > 3 else "")


def _fmt_num(val, unit=""):
    if val is None:
        return "값 없음"
    text = charts.fmt(val)
    return f"{text}{unit}" if unit else text


def _fmt_signed(val, unit=""):
    if val is None:
        return "값 없음"
    sign = "+" if val > 0 else ""
    text = charts.fmt(val)
    return f"{sign}{text}{unit}" if unit else f"{sign}{text}"


def _row_label(table, row_idx):
    row = table["rows"][row_idx]
    for idx, col in enumerate(table["columns"]):
        if col["type"] in {"time", "category"} and row[idx] is not None:
            return str(row[idx])
    return f"{row_idx + 1}행"


def _col_by_key_or_name(table, name_or_key):
    for col in table["columns"]:
        if col["key"] == name_or_key or col["name"] == name_or_key:
            return col
    return None


def _summable_cols(data, table_key, table, explicit_sums=None):
    """Return column keys verified as summable from existing items or explicit --sum."""
    verified = set()
    if explicit_sums is not None:
        for req in explicit_sums:
            col = _col_by_key_or_name(table, req)
            if col is None:
                continue
            if col["type"] != "number":
                raise ValueError(f"‘{col['name']}’ 열은 숫자 열이 아니라 더할 수 없어요.")
            if col.get("additive") is False:
                raise ValueError(f"‘{col['name']}’ 열은 다시 더할 수 없는 값(additive: false)이에요.")
            verified.add(col["key"])
        return verified

    for item in (data.get("items") or {}).values():
        if item.get("table") == table_key and isinstance(item.get("measure"), dict):
            m = item["measure"]
            # Only treat direct top-level sum measures as summable breakdown candidates
            # (components of a ratio like passed/tested belong to rate analysis, not share concentration).
            if m.get("op") == "sum" and isinstance(m.get("col"), str):
                col = _col_by_key_or_name(table, m["col"])
                if col and col["type"] == "number" and col.get("additive") is not False:
                    verified.add(col["key"])
    return verified


def _sum_rules(data, table_key, table, part_meta, explicit_sums=None):
    """Sums the draft already uses, each with its own row conditions and scale."""
    if explicit_sums is not None:
        return [{"measure": {"op": "sum", "col": key}, "where": [], "name": tables.column(table, key)["name"],
                 "unit": tables.column(table, key).get("unit") or ""}
                for key in sorted(_summable_cols(data, table_key, table, explicit_sums))]
    found = {}
    for key, item in (data.get("items") or {}).items():
        rule = item.get("measure")
        if item.get("table") != table_key or not isinstance(rule, dict) or rule.get("op") != "sum":
            continue
        col = tables.column(table, rule["col"])
        if col["type"] != "number" or col.get("additive") is False:
            continue
        where = [*item.get("where", []), *rule.get("where", [])]
        measure = {k: v for k, v in rule.items() if k != "where"}
        scope = ", ".join(
            f"{tables.column(table, c)['name']} {'' if op == '=' else op + ' '}"
            + ("/".join(map(tables.label, v)) if isinstance(v, list) else tables.label(v)) for c, op, v in where)
        found.setdefault(json.dumps([measure, where], ensure_ascii=False, sort_keys=True), {
            "measure": measure, "where": where, "name": col["name"] + (f"({scope})" if scope else ""),
            "unit": (part_meta.get(key) or {}).get("unit") or col.get("unit") or ""})
    return list(found.values())


def _part_for(data, part_meta, table_key, col_key, by=None):
    """The part that shows a table-level answer best: same column, then same grouping."""
    best = None
    for key, item in (data.get("items") or {}).items():
        rule = item.get("measure") or {}
        if (item.get("table") != table_key or not (part_meta.get(key) or {}).get("part")
                or col_key not in {rule.get("col"), item.get("y"), (rule.get("num") or {}).get("col")}):
            continue
        score = by is not None and by in (item.get("by"), item.get("across"))
        if best is None or score > best[0]:
            best = score, part_meta[key]["part"]
    return best[1] if best else None


def _valid_time_order(table, col_key):
    opts = tables.control_options(table, col_key)
    if len(opts) < 2:
        return None
    analysis = inventory.analyze_time_labels(opts)
    if analysis["status"] != "valid":
        return None
    if analysis.get("ordered"):
        return list(analysis["ordered"])
    return opts


def _extract_part_meta(doc, data):
    meta = {}
    for node, values, item in tables.bound(doc, data):
        key = values.get("item")
        if not key:
            continue
        fields = {}
        try:
            import parts
            fields, _ = parts.data(doc, node)
        except (TypeError, ValueError, KeyError, AttributeError):
            pass
        entry = meta.setdefault(key, {"part": node.id, "title": fields.get("title") or node.name, "unit": "", "target": None})
        if values.get("unit") and not entry["unit"]:
            entry["unit"] = str(values["unit"])
        if values.get("target") is not None and entry["target"] is None:
            entry["target"] = values["target"]
    return meta


def _outside_candidates(data, table_key, table, part_meta):
    out = []
    for col in table["columns"]:
        if col["type"] != "number" or not isinstance(col.get("limits"), dict):
            continue
        rule = {"table": table_key, "shape": "single", "measure": {"op": "outside", "col": col["key"]}}
        sample, skipped = tables.compute(data, rule)
        count = sample.get("value") or 0
        if count <= 0:
            continue
        lo, hi = col["limits"]["lower"], col["limits"]["upper"]
        unit = col.get("unit") or ""
        cidx = tables.index(table, col["key"])
        bad_rows = []
        worst = None
        for ridx, row in enumerate(table["rows"]):
            val = row[cidx]
            if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
            if val < lo or val > hi:
                dist = max(lo - val, val - hi)
                lbl = _row_label(table, ridx)
                bad_rows.append((ridx, lbl, val, dist))
                if worst is None or dist > worst[3]:
                    worst = (ridx, lbl, val, dist)
        row_ids = [r[0] for r in bad_rows]
        facts = [
            {"label": "규격 이탈", "value": count, "unit": "건"},
            {"label": "하한", "value": lo, "unit": unit},
            {"label": "상한", "value": hi, "unit": unit},
        ]
        bad_rows.sort(key=lambda r: (-r[3], r[0]))
        facts += [{"label": lbl, "value": val, "unit": unit} for _, lbl, val, _ in bad_rows[:3]]
        answer = f"규격 이탈 {charts.fmt(count)}건: " + ", ".join(f"{lbl} {_fmt_num(val, unit)}" for _, lbl, val, _ in bad_rows[:3])
        if len(bad_rows) > 3:
            answer += f" 외 {len(bad_rows) - 3}건"
        limit_parts = [f"규격 {charts.fmt(lo)}~{charts.fmt(hi)}{unit} 기준입니다."]
        if skipped:
            limit_parts.append(f"결측 {skipped}개는 판정에서 뺐습니다.")
        out.append({
            "kind": "outside",
            "priority": PRIORITY["outside"],
            "magnitude": float(count) + (worst[3] if worst else 0.0),
            "question": f"규격을 벗어난 {josa(col['name'], '은', '는')} 언제, 어디인가요?",
            "answer": answer,
            "facts": facts,
            "limit": " ".join(limit_parts),
            "evidence": {
                "table": table_key,
                "rows": row_ids,
                "col": col["key"],
                "formula": tables.explain(data, rule),
                "rules": [rule],
            },
            "part": _part_for(data, part_meta, table_key, col["key"]),
        })
    return out


def _target_candidates(data, part_meta):
    out = []
    for item_key, item in (data.get("items") or {}).items():
        if item.get("shape") != "single":
            continue
        meta = part_meta.get(item_key) or {}
        target = meta.get("target")
        if target is None or isinstance(target, bool) or not isinstance(target, (int, float)):
            continue
        sample, skipped = tables.compute(data, item)
        val = sample.get("value")
        if val is None:
            continue
        table = data["tables"][item["table"]]
        unit = meta.get("unit") or tables.unit_of(table, item.get("measure") or {}) or ""
        gap = round(val - target, 6)
        gap_unit = "%p" if unit == "%" else unit
        shown = _fmt_num(val, unit)
        if gap == 0:
            answer = f"{by_value(shown)} 목표와 같아요"
        else:
            answer = f"{josa(shown, '은', '는')} 목표 {_fmt_num(target, unit)}보다 {_fmt_num(abs(gap), gap_unit)} {'낮아요' if gap < 0 else '높아요'}"
        rows = tables.trace(data, item).get("rows", [])
        title = meta.get("title") or item_key
        limit_parts = ["목표치 대비 방향과 차이만 표시합니다."]
        if skipped:
            limit_parts.append(f"결측 {skipped}개 제외.")
        out.append({
            "kind": "target",
            "priority": PRIORITY["target"],
            "magnitude": abs(gap),
            "question": f"{josa(title, '은', '는')} 목표와 얼마나 차이 나나요?",
            "answer": answer,
            "facts": [
                {"label": "현재 값", "value": val, "unit": unit},
                {"label": "목표", "value": target, "unit": unit},
                {"label": "차이", "value": abs(gap), "unit": gap_unit},
            ],
            "limit": " ".join(limit_parts),
            "evidence": {
                "table": item["table"],
                "rows": rows,
                "col": (item.get("measure") or {}).get("col"),
                "formula": tables.explain(data, item),
                "rules": [item],
            },
            "part": meta.get("part"),
        })
    return out


def _change_candidates(data, table_key, table, sum_rules, part_meta):
    out = []
    t_col = next((c for c in table["columns"] if c["type"] == "time" and _valid_time_order(table, c["key"])), None)
    if not t_col:
        return out
    periods = _valid_time_order(table, t_col["key"])[-2:]
    prev_p, curr_p = periods
    t_idx = tables.index(table, t_col["key"])
    for source in sum_rules:
        measure, unit, where = source["measure"], source["unit"], source["where"]
        col_key = measure["col"]
        total_rule = {"table": table_key, "shape": "series", "by": t_col["key"], "measure": measure, **({"where": where} if where else {})}
        totals = {p["label"]: p["value"] for p in tables.compute(data, total_rule)[0]["series"]}
        if totals.get(prev_p) is None or totals.get(curr_p) is None:
            continue
        overall = round(totals[curr_p] - totals[prev_p], 6)
        for c_col in (c for c in table["columns"] if c["type"] == "category"):
            def split(period, rule):
                full = {"table": table_key, "shape": "series", "by": c_col["key"],
                        "where": [*where, [t_col["key"], "=", period]], "measure": rule}
                return full, {p["label"]: p["value"] for p in tables.compute(data, full)[0]["series"]}
            (prev_rule, before), (curr_rule, after) = (split(p, measure) for p in periods)
            # A group with even one blank row has an incomplete total, so its change is unknown.
            partial = set()
            for period in periods:
                filled = split(period, {"op": "valid", "col": col_key})[1]
                partial |= {g for g, count in split(period, {"op": "rows"})[1].items() if filled[g] != count}
            groups = list(dict.fromkeys([*before, *after]))
            left_out = [g for g in groups if g in partial or before.get(g) is None or after.get(g) is None]
            moved = {g: round(after[g] - before[g], 6) for g in groups if g not in left_out}
            if len(groups) < 2 or not any(moved.values()):
                continue
            # Follow the overall direction; without such a group, report the largest move that can be compared.
            same_way = [d for d in moved.values() if d * overall > 0]
            top = max(same_way or moved.values(), key=abs)
            leaders = [g for g, d in moved.items() if d == top]
            limit = [f"{josa(prev_p, '과', '와')} {curr_p}만 비교했어요. 원인은 알 수 없어요."]
            opposite = [(g, d) for g, d in moved.items() if d * top < 0]
            if opposite:
                g, d = max(opposite, key=lambda x: abs(x[1]))
                limit.append(f"반대로 {josa(g, '은', '는')} {josa(_fmt_signed(d, unit), '이에요', '예요')}.")
            if left_out:
                limit.append(f"빈칸이 있거나 한쪽에만 있는 {josa(names(left_out), '은', '는')} 비교에서 뺐어요.")
            compared = round(sum(moved.values()), 6)
            if abs(compared - overall) > 1e-6:
                limit.append(f"비교한 항목의 합({_fmt_signed(compared, unit)})과 전체 변화가 달라요.")
            c_idx = tables.index(table, c_col["key"])
            out.append({
                "kind": "change",
                "priority": PRIORITY["change"],
                "magnitude": abs(top),
                "question": f"{prev_p} → {curr_p} {source['name']} 변화는 어느 {c_col['name']}에서 가장 컸나요?",
                "answer": f"{josa(names(leaders), '이', '가')} 가장 많이 {'늘었어요' if top > 0 else '줄었어요'}"
                          f"({'각 ' if len(leaders) > 1 else ''}{_fmt_signed(top, unit)}, 전체 {_fmt_signed(overall, unit)})",
                "facts": [*({"label": g, "value": top, "unit": unit} for g in leaders),
                          {"label": "전체 증감", "value": overall, "unit": unit},
                          *({"label": f"{g} {p}", "value": m[g], "unit": unit}
                            for g in leaders for p, m in ((prev_p, before), (curr_p, after)))],
                "limit": " ".join(limit),
                "evidence": {
                    "table": table_key,
                    "rows": [r for r in tables.select(table, where)
                             if table["rows"][r][t_idx] in periods and tables.label(table["rows"][r][c_idx]) in leaders],
                    "col": col_key,
                    "formula": tables.explain(data, total_rule),
                    "rules": [total_rule, prev_rule, curr_rule],
                },
                "part": _part_for(data, part_meta, table_key, col_key, t_col["key"]),
            })
    return out


def _concentration_candidates(data, table_key, table, sum_rules, part_meta):
    out = []
    cats = [c for c in table["columns"] if c["type"] == "category"]
    for source in sum_rules:
        measure, unit, where = source["measure"], source["unit"], source["where"]
        col_key = measure["col"]
        base = {"table": table_key, "measure": measure, **({"where": where} if where else {})}
        rows, v_idx = tables.select(table, where), tables.index(table, col_key)
        if any((table["rows"][r][v_idx] or 0) < 0 for r in rows):
            continue
        total_rule = {**base, "shape": "single"}
        sample, skipped = tables.compute(data, total_rule)
        total = sample["value"]
        if not total or total < 0:
            continue
        # Two categories are read as a grid (3행 3열); otherwise each category is its own question.
        for keys in ([cats] if len(cats) == 2 else [[c] for c in cats]):
            at = [tables.index(table, c["key"]) for c in keys]
            if len(keys) == 2:
                rule = {**base, "shape": "matrix", "by": keys[0]["key"], "across": keys[1]["key"]}
                lines, columns = (list(tables.groups(table, rows, c["key"])) for c in keys)
                cells = [(f"{a} {b}", v) for a, line in zip(lines, tables.compute(data, rule)[0]["matrix"])
                         for b, v in zip(columns, line) if v is not None]
            else:
                rule = {**base, "shape": "series", "by": keys[0]["key"]}
                cells = [(p["label"], p["value"]) for p in tables.compute(data, rule)[0]["series"] if p["value"] is not None]
            if len(cells) < 3:
                continue
            top = max(v for _, v in cells)
            leaders, share = [name for name, v in cells if v == top], round(100 * top / total, 2)
            if share < (25 if len(keys) == 2 else 30):
                continue
            out.append({
                "kind": "concentration",
                "priority": PRIORITY["concentration"],
                "magnitude": share,
                "question": f"{table['name']}의 {josa(source['name'], '은', '는')} 어디에 가장 몰려 있나요?",
                "answer": f"{names(leaders)}에 {'각각 ' if len(leaders) > 1 else ''}{charts.fmt(total)}{unit} 중 "
                          f"{josa(f'{charts.fmt(top)}{unit}', f'({charts.fmt(share)}%)이', f'({charts.fmt(share)}%)가')} 있어요",
                "facts": [*({"label": name, "value": top, "unit": unit} for name in leaders),
                          {"label": "전체", "value": total, "unit": unit}, {"label": "비중", "value": share, "unit": "%"}],
                "limit": f"결측 {skipped}개는 뺐어요." if skipped else "표에 있는 자료만 더한 비중이에요.",
                "evidence": {
                    "table": table_key,
                    "rows": [r for r in rows if " ".join(tables.label(table["rows"][r][i]) for i in at) in leaders],
                    "col": col_key,
                    "formula": tables.explain(data, rule),
                    "rules": [rule, total_rule],
                },
                "part": _part_for(data, part_meta, table_key, col_key, keys[0]["key"]),
            })
    return out


def _extremum_candidates(data, part_meta):
    out = []
    seen_tc = set()
    for item_key, item in (data.get("items") or {}).items():
        if item.get("shape") != "series" or not item.get("by"):
            continue
        measure = item.get("measure") or {}
        op = measure.get("op")
        if op not in {"last", "ratio", "sum", "mean"}:
            continue
        table_key = item["table"]
        table = data["tables"][table_key]
        col_key = measure.get("col") or (measure.get("num") or {}).get("col")
        if (table_key, col_key) in seen_tc:
            continue
        sample, skipped = tables.compute(data, item)
        valid = [(pt["label"], pt["value"]) for pt in sample.get("series", []) if pt.get("value") is not None]
        if len(valid) < 2:
            continue
        vals = [v for _, v in valid]
        if max(vals) == min(vals):
            continue
        meta = part_meta.get(item_key) or {}
        unit = meta.get("unit") or tables.unit_of(table, measure) or ""
        edges = {"낮아요": min(vals), "높아요": max(vals)}
        at_edge = {end: [lbl for lbl, v in valid if v == edge] for end, edge in edges.items()}
        # Whether high or low is good is unknown: lead with the end further from the average, and show both.
        average = sum(vals) / len(vals)
        lead, other = ("낮아요", "높아요") if average - min(vals) > max(vals) - average else ("높아요", "낮아요")
        said = {end: f"{josa(names(at_edge[end]), '이', '가')} {by_value(_fmt_num(edge, unit))} 가장 {end}" for end, edge in edges.items()}
        by_idx = tables.index(table, item["by"])
        seen_tc.add((table_key, col_key))
        out.append({
            "kind": "extremum",
            "side": "최고값" if lead == "높아요" else "최저값",
            "priority": PRIORITY["extremum"],
            "magnitude": max(vals) - min(vals),
            "question": f"{meta.get('title') or table['name']}에서 가장 높거나 낮은 것은 무엇인가요?",
            "answer": f"{said[lead]}. {said[other]}",
            "facts": [{"label": lbl, "value": edges[end], "unit": unit} for end in (lead, other) for lbl in at_edge[end]],
            "limit": f"결측 {skipped}개는 뺐어요." if skipped else "표에 있는 자료만 비교했어요.",
            "evidence": {
                "table": table_key,
                "rows": [r for r in tables.select(table, item.get("where", []))
                         if tables.label(table["rows"][r][by_idx]) in at_edge[lead]],
                "col": col_key,
                "formula": tables.explain(data, item),
                "rules": [item],
            },
            "part": meta.get("part"),
        })
    return out


def _missing_candidates(data, table_key, table, part_meta):
    out = []
    row_key = next((c["key"] for c in table["columns"] if c["type"] != "number"), None)
    rows_sample, _ = tables.compute(data, {"table": table_key, "shape": "single", "measure": {"op": "rows"}})
    total_rows = rows_sample.get("value") or 0
    for col in table["columns"]:
        if col["type"] != "number":
            continue
        rule = {"table": table_key, "shape": "single", "measure": {"op": "valid", "col": col["key"]}}
        sample, _ = tables.compute(data, rule)
        valid_count = sample.get("value") or 0
        count = total_rows - valid_count
        if count <= 0:
            continue
        cidx = tables.index(table, col["key"])
        miss_rows = [ridx for ridx, row in enumerate(table["rows"]) if row[cidx] is None]
        labels = [_row_label(table, ridx) for ridx in miss_rows[:3]]
        suffix = f" 외 {len(miss_rows) - 3}곳" if len(miss_rows) > 3 else ""
        out.append({
            "kind": "missing",
            "priority": PRIORITY["missing"],
            "magnitude": float(count),
            "question": f"{table['name']}의 {col['name']} 가운데 비어 있는 자료는?",
            "answer": f"결측 {charts.fmt(count)}건 ({', '.join(labels)}{suffix})",
            "facts": [{"label": "결측", "value": count, "unit": "건"}],
            "limit": "빈 값은 0으로 채우지 않고 계산에서 뺐습니다.",
            "evidence": {
                "table": table_key,
                "rows": miss_rows,
                "col": col["key"],
                "formula": tables.explain(data, rule),
                "rules": [rule],
            },
            "part": _part_for(data, part_meta, table_key, col["key"], row_key),
        })
    return out


def _unanswerable_cross_table(data, explicit_sums=None):
    out = []
    table_list = list((data.get("tables") or {}).items())
    # Map (col_name, unit) -> list of (table_key, has_time, has_cat, time_name, cat_name)
    by_metric = {}
    for t_key, table in table_list:
        sums = _summable_cols(data, t_key, table, explicit_sums=explicit_sums)
        time_col = next((c for c in table["columns"] if c["type"] == "time"), None)
        cat_col = next((c for c in table["columns"] if c["type"] == "category"), None)
        for col_key in sums:
            col = tables.column(table, col_key)
            mkey = (col["name"], col.get("unit") or "")
            by_metric.setdefault(mkey, []).append((
                t_key,
                time_col is not None,
                cat_col is not None,
                time_col["name"] if time_col else None,
                cat_col["name"] if cat_col else None,
            ))
    for (metric_name, _), entries in by_metric.items():
        if any(has_t and has_c for _, has_t, has_c, _, _ in entries):
            continue
        t_entries = [e for e in entries if e[1] and not e[2]]
        c_entries = [e for e in entries if e[2] and not e[1]]
        if t_entries and c_entries:
            te, ce = t_entries[0], c_entries[0]
            out.append({
                "question": f"{te[3]}별·{ce[4]}별 {metric_name} 변화를 볼 수 있나요?",
                "reason": f"{te[3]}과 {ce[4]}이 함께 있는 표가 필요해요",
                "tables": [te[0], ce[0]],
            })
    return out


def _merge_candidates(candidates):
    """Merge candidates sharing the exact same (table, tuple(sorted(rows)), col)."""
    merged = {}
    order = []
    # Sort so higher-priority items become the anchor for merging.
    ranked = sorted(candidates, key=lambda c: (c["priority"], -c["magnitude"]))
    for c in ranked:
        ev = c["evidence"]
        key = (ev["table"], tuple(sorted(ev["rows"])), ev.get("col"))
        if key in merged and ev["rows"]:
            anchor = merged[key]
            # Combine distinct facts
            seen_facts = {(f["label"], f["value"], f["unit"]) for f in anchor["facts"]}
            for f in c["facts"]:
                fk = (f["label"], f["value"], f["unit"])
                if fk not in seen_facts:
                    anchor["facts"].append(f)
                    seen_facts.add(fk)
            if anchor["kind"] == "outside" and c["kind"] == "extremum":
                anchor["answer"] += f" ({c['side']})"
            anchor["evidence"]["rules"].extend(c["evidence"]["rules"])
            continue
        merged[key] = c
        order.append(c)
    return order


def from_data(data, part_meta=None, *, sums=None):
    if not isinstance(data, dict) or not data.get("tables"):
        return {"questions": [], "unanswerable": [], "notes": []}
    part_meta = part_meta or {}
    candidates = []
    notes = []
    for t_key, table in data["tables"].items():
        candidates.extend(_outside_candidates(data, t_key, table, part_meta))
        sum_rules = _sum_rules(data, t_key, table, part_meta, sums)
        candidates.extend(_change_candidates(data, t_key, table, sum_rules, part_meta))
        candidates.extend(_concentration_candidates(data, t_key, table, sum_rules, part_meta))
        candidates.extend(_missing_candidates(data, t_key, table, part_meta))
    candidates.extend(_target_candidates(data, part_meta))
    candidates.extend(_extremum_candidates(data, part_meta))
    if not data.get("items") and sums is None:
        notes.append("단독 표에는 집계 규칙이 없어 규격 이탈·결측만 확인했어요. 더할 수 있는 열은 --sum 열이름으로 알려 주세요.")
    merged = _merge_candidates(candidates)
    chosen = []
    for item in merged[:3]:
        chosen.append({
            "kind": item["kind"],
            "question": item["question"],
            "answer": item["answer"],
            "facts": item["facts"],
            "limit": item["limit"],
            "evidence": item["evidence"],
            "part": item["part"],
        })
    return {
        "questions": chosen,
        "unanswerable": _unanswerable_cross_table(data, explicit_sums=sums),
        "notes": notes,
    }


def from_draft(source_or_doc):
    doc = source_or_doc if isinstance(source_or_doc, Document) else Document(source_or_doc)
    data = tables.load(doc)
    if not data:
        return {"questions": [], "unanswerable": [], "notes": []}
    return from_data(data, _extract_part_meta(doc, data))


def from_path(path, *, sums=None):
    target = Path(path)
    text = read(target)
    if target.suffix.lower() in {".html", ".htm"}:
        return from_draft(text)
    raw = json.loads(text)
    if isinstance(raw, dict) and "tables" in raw:
        return from_data(raw, sums=sums)
    if isinstance(raw, dict) and "columns" in raw and "rows" in raw:
        key = target.stem or "data"
        tables.check_table(raw)
        data = {"version": 1, "tables": {key: raw}, "items": {}, "edits": []}
        return from_data(data, sums=sums)
    raise ValueError("지원하지 않는 파일 형식이에요. HTML 시안이나 표 JSON을 넣어 주세요.")


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="원본 표에서 근거 있는 질문과 답을 뽑습니다.")
    parser.add_argument("target", type=Path, help="시안.html 또는 표.json")
    parser.add_argument("--sum", dest="sums", action="append", default=None, help="더할 수 있는 숫자 열(여러 번 지정 가능)")
    parser.add_argument("--json", action="store_true", help="JSON으로 출력")
    args = parser.parse_args(argv)
    try:
        res = from_path(args.target, sums=args.sums)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"질문을 만들지 못했어요. {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    for idx, q in enumerate(res["questions"], 1):
        print(f"{idx}. {q['question']}")
        print(f"   답: {q['answer']}")
        print(f"   한계: {q['limit']}")
    for u in res["unanswerable"]:
        print(f"! {u['question']} — {u['reason']}")
    for n in res["notes"]:
        print(f"참고: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
