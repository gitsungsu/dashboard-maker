"""Code-computed, evidence-backed dashboard questions derived strictly via tables.compute()."""
import argparse
import json
import math
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path

import inventory
import part_charts as charts
import parts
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
    text = unicodedata.normalize("NFKC", str(word))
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


def exact(value):
    """A computed number as the decimal it stands for, so differences and ties need no rounding."""
    if isinstance(value, int):
        return Decimal(value)
    # 15 digits drop the noise of float sums, but only when nothing larger than that noise is lost.
    short = f"{value:.15g}"
    return Decimal(short if abs(float(short) - value) <= 2 * math.ulp(value) else repr(value))


def _exact_sums(table, item):
    """The totals of a series item added cell by cell as decimals: a large baseline must not blur a small change."""
    rows, at = tables.select(table, item.get("where", [])), tables.index(table, item["measure"]["col"])
    out = {}
    for name, members in tables.groups(table, rows, item["by"]).items():
        cells = [table["rows"][r][at] for r in tables.select(table, item["measure"].get("where", []), members)]
        known = [Decimal(repr(v)) for v in cells if v is not None]
        out[name] = sum(known) if known else None
    return out


def names(labels):
    """A shortened list. Tied leaders are never shortened; join them instead."""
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
            "unit": (part_meta.get(key) or {}).get("unit") or (col.get("unit") if measure.get("scale", 1) == 1 else None) or ""})
    return list(found.values())


def _plain_unit(unit):
    """℃ and °C, the two micro signs, or ㎕ and µL are one unit."""
    text = re.sub(r"\s", "", unicodedata.normalize("NFKC", str(unit or "")))
    return re.sub(r"^([fpnμmdkMGT]?)l$", r"\1L", text)


def _conditions(where):
    return sorted(json.dumps(c, ensure_ascii=False) for c in where)


def _scope(measure, where=(), by=()):
    """What a question measures, over which rows and grouped how. The scale only changes how it is written."""
    rule = {k: v for k, v in measure.items() if k not in {"where", "scale"}}
    return json.dumps([rule, _conditions([*where, *measure.get("where", [])]), list(by)], ensure_ascii=False, sort_keys=True)


def _part_for(data, part_meta, table_key, col_key, by=None, source=None):
    """The part that shows a table-level answer best: same column, then same grouping.

    With a source rule, only a part that measures the same rows the same way qualifies."""
    best = None
    for key, item in (data.get("items") or {}).items():
        rule = item.get("measure") or {}
        if (item.get("table") != table_key or not (part_meta.get(key) or {}).get("part")
                or col_key not in {rule.get("col"), item.get("y"), (rule.get("num") or {}).get("col")}):
            continue
        if source and (not rule or _scope(rule, item.get("where", [])) != _scope(source["measure"], source["where"])):
            continue
        score = (by is not None and by in (item.get("by"), item.get("across")),
                 bool(source) and rule.get("scale", 1) == source["measure"].get("scale", 1))
        if best is None or score > best[0]:
            best = score, part_meta[key]["part"]
    return best[1] if best else None


def _valid_time_order(table, col_key, rows):
    """Periods in time order among the given rows only."""
    opts = tables.control_options({**table, "rows": [table["rows"][r] for r in rows]}, col_key)
    if len(opts) < 2:
        return None
    analysis = inventory.analyze_time_labels(opts)
    if analysis["status"] == "valid":
        return opts
    if analysis["status"] == "reverse":
        return list(reversed(opts))
    return None


def _extract_part_meta(doc, data):
    meta = {}
    for node, values, item in tables.bound(doc, data):
        key = values.get("item")
        if not key:
            continue
        fields = {}
        try:
            fields, _ = parts.data(doc, node)
        except (TypeError, ValueError, KeyError, AttributeError):
            pass
        entry = meta.setdefault(key, {"part": node.id, "title": fields.get("title") or node.name, "unit": "", "targets": []})
        unit = str(values.get("unit") or "")
        if unit and not entry["unit"]:
            entry["unit"] = unit
        # A target means something only in the unit of the part that states it.
        if values.get("target") is not None:
            entry["targets"].append({"part": node.id, "title": fields.get("title") or node.name,
                                     "unit": unit, "target": values["target"]})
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
        table = data["tables"][item["table"]]
        rule = item.get("measure") or {}
        # The unit the value is really in: unknown once a scale has converted it.
        column_unit = (tables.column(table, rule["col"]).get("unit") or ""
                       if rule.get("op") in tables.DIRECT and rule.get("scale", 1) == 1 else "")
        for stated in meta.get("targets") or ([meta] if meta.get("target") is not None else []):
            target = stated["target"]
            unit = column_unit or stated.get("unit") or ""
            if (isinstance(target, bool) or not isinstance(target, (int, float))
                    or _plain_unit(stated.get("unit") or unit) != _plain_unit(unit)):
                continue
            out.extend(_target_question(data, item_key, item, stated, target, unit))
    return out


def _target_question(data, item_key, item, stated, target, unit):
    sample, skipped = tables.compute(data, item)
    val = sample.get("value")
    if val is None:
        return []
    gap = parts.whole(float(exact(val) - exact(target)))
    gap_unit = "%p" if unit == "%" else unit
    shown = _fmt_num(val, unit)
    if gap == 0:
        answer = f"{by_value(shown)} 목표와 같아요"
    else:
        answer = f"{josa(shown, '은', '는')} 목표 {_fmt_num(target, unit)}보다 {_fmt_num(abs(gap), gap_unit)} {'낮아요' if gap < 0 else '높아요'}"
    rows = tables.trace(data, item).get("rows", [])
    title = stated.get("title") or item_key
    limit_parts = ["목표치 대비 방향과 차이만 표시합니다."]
    if skipped:
        limit_parts.append(f"결측 {skipped}개 제외.")
    return [{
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
        "scope": json.dumps([_scope(item.get("measure") or {}, item.get("where", [])),
                             item.get("measure", {}).get("scale", 1), _plain_unit(unit), target], ensure_ascii=False),
        "part": stated.get("part"),
    }]


def _change_candidates(data, table_key, table, sum_rules, part_meta):
    out = []
    for source in sum_rules:
        measure, unit, where = source["measure"], source["unit"], source["where"]
        col_key = measure["col"]
        in_scope = tables.select(table, where)
        t_col, order = next(((c, found) for c in table["columns"] if c["type"] == "time"
                             and (found := _valid_time_order(table, c["key"], in_scope))), (None, None))
        if not t_col:
            continue
        periods = order[-2:]
        prev_p, curr_p = periods
        t_idx = tables.index(table, t_col["key"])
        # Compare in the table's own unit and scale afterwards: a small scale must not blur ranks or ties.
        raw = {k: v for k, v in measure.items() if k != "scale"}
        scale = exact(measure.get("scale", 1))

        def scaled(item):
            return {name: None if total is None else total * scale for name, total in _exact_sums(table, item).items()}

        def number(value):
            return parts.whole(float(value))

        total_rule = {"table": table_key, "shape": "series", "by": t_col["key"], "measure": measure, **({"where": where} if where else {})}
        totals = scaled({**total_rule, "measure": raw})
        if totals.get(prev_p) is None or totals.get(curr_p) is None:
            continue
        overall = totals[curr_p] - totals[prev_p]
        for c_col in (c for c in table["columns"] if c["type"] == "category"):
            def split(period, rule):
                return {"table": table_key, "shape": "series", "by": c_col["key"],
                        "where": [*where, [t_col["key"], "=", period]], "measure": rule}

            def count(period, rule):
                return {p["label"]: p["value"] for p in tables.compute(data, split(period, rule))[0]["series"]}
            before, after = (scaled(split(p, raw)) for p in periods)

            def _close(got_v, exp_v):
                if exp_v == 0:
                    return got_v == 0
                return abs(got_v - exp_v) <= abs(exp_v) * Decimal("1e-9")

            def checkable_total(rule, expected):
                """Preserve both period levels and overall delta when rounding after scale would erase the change."""
                if "scale" not in measure:
                    return rule
                got = {p["label"]: p["value"] for p in tables.compute(data, rule)[0]["series"]}
                levels_ok = all(v is None or (got.get(g) is not None and _close(exact(got[g]), v)) for g, v in expected.items())
                delta_ok = (got.get(prev_p) is not None and got.get(curr_p) is not None
                            and _close(exact(got[curr_p]) - exact(got[prev_p]), overall))
                return rule if (levels_ok and delta_ok) else {**rule, "measure": raw, "scale_after": measure["scale"]}

            def checkable_pair(p_rule, c_rule):
                """Keep both period rules consistent: add scale_after to both if any comparable delta loses precision."""
                if "scale" not in measure:
                    return p_rule, c_rule
                got_b = {p["label"]: p["value"] for p in tables.compute(data, p_rule)[0]["series"]}
                got_a = {p["label"]: p["value"] for p in tables.compute(data, c_rule)[0]["series"]}
                levels_ok = (
                    all(v is None or (got_b.get(g) is not None and _close(exact(got_b[g]), v)) for g, v in before.items())
                    and all(v is None or (got_a.get(g) is not None and _close(exact(got_a[g]), v)) for g, v in after.items())
                )
                deltas_ok = all(
                    got_b.get(g) is not None and got_a.get(g) is not None
                    and _close(exact(got_a[g]) - exact(got_b[g]), d)
                    for g, d in moved.items()
                )
                if levels_ok and deltas_ok:
                    return p_rule, c_rule
                return ({**p_rule, "measure": raw, "scale_after": measure["scale"]},
                        {**c_rule, "measure": raw, "scale_after": measure["scale"]})
            # A group with even one blank row has an incomplete total, so its change is unknown.
            partial = set()
            for period in periods:
                filled = count(period, {"op": "valid", "col": col_key})
                partial |= {g for g, rows in count(period, {"op": "rows"}).items() if filled[g] != rows}
            groups = list(dict.fromkeys([*before, *after]))
            c_idx = tables.index(table, c_col["key"])
            has_blank_cat = any(
                table["rows"][r][t_idx] in periods and table["rows"][r][c_idx] is None
                for r in in_scope
            )
            left_out = [g for g in groups if g in partial or before.get(g) is None or after.get(g) is None
                        or (has_blank_cat and g == "값 없음")]
            moved = {g: after[g] - before[g] for g in groups if g not in left_out}
            if len(groups) < 2 or not any(moved.values()):
                continue
            # Follow the overall direction; without such a group, report the largest move that can be compared.
            same_way = [d for d in moved.values() if d * overall > 0]
            top = max(same_way or moved.values(), key=abs)
            leaders = [g for g, d in moved.items() if d == top]
            limit = [f"{josa(prev_p, '과', '와')} {curr_p}만 비교했어요. 원인은 알 수 없어요."]
            opposite = [(g, d) for g, d in moved.items() if d * top < 0]
            if opposite:
                opp_top = max((d for _, d in opposite), key=abs)
                opp_leaders = [g for g, d in opposite if d == opp_top]
                limit.append(f"반대로 {josa(', '.join(opp_leaders), '은', '는')} "
                             f"{'각 ' if len(opp_leaders) > 1 else ''}{josa(_fmt_signed(number(opp_top), unit), '이에요', '예요')}.")
            if left_out:
                limit.append(f"빈칸이 있거나 한쪽에만 있는 {josa(names(left_out), '은', '는')} 비교에서 뺐어요.")
            compared = sum(moved.values())
            if left_out and compared != overall:
                limit.append(f"비교한 항목의 합({_fmt_signed(number(compared), unit)})과 전체 변화가 달라요.")
            ev_total = checkable_total(total_rule, totals)
            ev_prev, ev_curr = checkable_pair(split(prev_p, measure), split(curr_p, measure))
            out.append({
                "kind": "change",
                "priority": PRIORITY["change"],
                "magnitude": abs(number(top)),
                "question": f"{prev_p} → {curr_p} {source['name']} 변화는 어느 {c_col['name']}에서 가장 컸나요?",
                "answer": f"{josa(', '.join(leaders), '이', '가')} 가장 많이 {'늘었어요' if top > 0 else '줄었어요'}"
                          f"({'각 ' if len(leaders) > 1 else ''}{_fmt_signed(number(top), unit)}, 전체 {_fmt_signed(number(overall), unit)})",
                "facts": [*({"label": g, "value": number(top), "unit": unit} for g in leaders),
                          {"label": "전체 증감", "value": number(overall), "unit": unit},
                          *({"label": f"{g} {p}", "value": number(m[g]), "unit": unit}
                            for g in leaders for p, m in ((prev_p, before), (curr_p, after)))],
                "limit": " ".join(limit),
                "evidence": {
                    "table": table_key,
                    "rows": [r for r in in_scope
                             if table["rows"][r][t_idx] in periods and tables.label(table["rows"][r][c_idx]) in leaders],
                    "col": col_key,
                    "formula": tables.explain(data, total_rule),
                    "rules": [ev_total, ev_prev, ev_curr],
                },
                "scope": _scope(measure, where, [c_col["key"]]),
                "part": _part_for(data, part_meta, table_key, col_key, t_col["key"], source),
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
        # Ignore category columns fixed to a single value by the rule's where clause.
        active_cats = [c for c in cats if len(tables.groups(table, rows, c["key"])) >= 2]
        # Two active categories are read as a grid (3행 3열); otherwise each active category is its own question.
        for keys in ([active_cats] if len(active_cats) == 2 else [[c] for c in active_cats]):
            at = [tables.index(table, c["key"]) for c in keys]
            if len(keys) == 2:
                rule = {**base, "shape": "matrix", "by": keys[0]["key"], "across": keys[1]["key"]}
                lines, columns = (tables.groups(table, rows, c["key"]) for c in keys)
                column_of = {r: b for b, members in columns.items() for r in members}
                # Only pairs that occur in the table: a wide grid is mostly empty and may exceed the grid limit.
                pairs = {}
                for a, members in lines.items():
                    for r in members:
                        pairs.setdefault((a, column_of[r]), []).append(r)
                cells = [(pair, " ".join(pair), v) for pair, members in pairs.items()
                         if (v := tables.measure(table, members, measure)[0]) is not None]
            else:
                rule = {**base, "shape": "series", "by": keys[0]["key"]}
                cells = [((p["label"],), p["label"], p["value"]) for p in tables.compute(data, rule)[0]["series"] if p["value"] is not None]
            if len(cells) < 3:
                continue
            top = max(v for _, _, v in cells)
            leaders = [name for _, name, v in cells if v == top]
            leader_tuples = {key_tuple for key_tuple, _, v in cells if v == top}
            evidence_rows = [r for r in rows if tuple(tables.label(table["rows"][r][i]) for i in at) in leader_tuples]
            formula, rules = tables.explain(data, rule), [rule]
            if len(keys) == 2 and len(lines) * len(columns) > tables.MAX_CELLS:
                # The grid itself cannot be computed, so point at the leading cells one by one.
                found = dict.fromkeys(tuple(table["rows"][r][i] for i in at) for r in evidence_rows)
                rules = [{**total_rule, "where": [*where, *([c["key"], "=", v] for c, v in zip(keys, cell))]} for cell in found]
            share = round(100 * top / total, 2)
            if share < (25 if len(keys) == 2 else 30):
                continue
            out.append({
                "kind": "concentration",
                "priority": PRIORITY["concentration"],
                "magnitude": share,
                "question": f"{table['name']}의 {josa(source['name'], '은', '는')} 어디에 가장 몰려 있나요?",
                "answer": f"{', '.join(leaders)}에 {'각각 ' if len(leaders) > 1 else ''}{charts.fmt(total)}{unit} 중 "
                          f"{josa(f'{charts.fmt(top)}{unit}', f'({charts.fmt(share)}%)이', f'({charts.fmt(share)}%)가')} 있어요",
                "facts": [*({"label": name, "value": top, "unit": unit} for name in leaders),
                          {"label": "전체", "value": total, "unit": unit}, {"label": "비중", "value": share, "unit": "%"}],
                "limit": f"결측 {skipped}개는 뺐어요." if skipped else "표에 있는 자료만 더한 비중이에요.",
                "evidence": {
                    "table": table_key,
                    "rows": evidence_rows,
                    "col": col_key,
                    "formula": formula,
                    "rules": [*rules, total_rule],
                },
                "scope": _scope(measure, where, [c["key"] for c in keys]),
                "part": _part_for(data, part_meta, table_key, col_key, keys[0]["key"], source),
            })
    return out


def _calculation(table, measure):
    if measure["op"] == "ratio":
        return "비율"
    return f"{tables.column(table, measure['col'])['name']} {tables.SIMPLE[measure['op']]}"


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
        # Evaluate without top truncation so extremum always reports the true min/max of the underlying data.
        eval_item = {k: v for k, v in item.items() if k != "top"}
        sample, skipped = tables.compute(data, eval_item)
        valid = [(pt["label"], pt["value"]) for pt in sample.get("series", []) if pt.get("value") is not None]
        if len(valid) < 2:
            continue
        # Another calculation over the same rows is a new question only when it gives other values.
        plain = {**eval_item, "measure": {k: v for k, v in measure.items() if k != "scale"}}
        dedup_key = json.dumps([
            table_key, col_key, item["by"], _conditions([*item.get("where", []), *measure.get("where", [])]),
            [(pt["label"], pt["value"]) for pt in tables.compute(data, plain)[0]["series"]],
        ], ensure_ascii=False)
        if dedup_key in seen_tc:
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
        said = {end: f"{josa(', '.join(at_edge[end]), '이', '가')} {by_value(_fmt_num(edge, unit))} 가장 {end}" for end, edge in edges.items()}
        seen_tc.add(dedup_key)
        out.append({
            "kind": "extremum",
            "side": "최고값" if lead == "높아요" else "최저값",
            "priority": PRIORITY["extremum"],
            "magnitude": max(vals) - min(vals),
            "question": f"{meta.get('title') or table['name'] + ' ' + _calculation(table, measure)}에서 가장 높거나 낮은 것은 무엇인가요?",
            "answer": f"{said[lead]}. {said[other]}",
            "facts": [{"label": lbl, "value": edges[end], "unit": unit} for end in (lead, other) for lbl in at_edge[end]],
            "limit": f"결측 {skipped}개는 뺐어요." if skipped else "표에 있는 자료만 비교했어요.",
            "evidence": {
                "table": table_key,
                "rows": sorted(r for lbl in at_edge[lead] for r in tables.trace(data, eval_item, lbl)["rows"]),
                "col": col_key,
                "formula": tables.explain(data, eval_item),
                "rules": [eval_item],
            },
            "scope": _scope(measure, item.get("where", []), [item["by"]]),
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
                "reason": f"{josa(te[3], '과', '와')} {josa(ce[4], '이', '가')} 함께 있는 표가 필요해요",
                "tables": [te[0], ce[0]],
            })
    return out


def _same_answer(anchor, c):
    """Whether c only repeats the anchor: the same rows are not enough, the scope has to match too."""
    if anchor["kind"] == c["kind"] or (anchor["kind"], c["kind"]) == ("concentration", "extremum"):
        return anchor.get("scope") == c.get("scope")
    if (anchor["kind"], c["kind"]) == ("outside", "extremum"):
        # Limits are checked over the whole table, so the extremum must be too, and show the very same value.
        rule, lead = c["evidence"]["rules"][0], c["facts"][0]
        return not rule.get("where") and not rule["measure"].get("where") and any(
            (f["value"], f["unit"]) == (lead["value"], lead["unit"]) for f in anchor["facts"])
    return False


def _merge_candidates(candidates):
    """Merge candidates that rest on the same (table, rows, col) and say the same thing."""
    merged = {}
    order = []
    # Sort so higher-priority items become the anchor for merging.
    ranked = sorted(candidates, key=lambda c: (c["priority"], -c["magnitude"]))
    for c in ranked:
        ev = c["evidence"]
        anchors = merged.setdefault((ev["table"], tuple(sorted(ev["rows"])), ev.get("col")), [])
        anchor = next((a for a in anchors if _same_answer(a, c)), None) if ev["rows"] else None
        if anchor is None:
            anchors.append(c)
            order.append(c)
            continue
        # One label keeps one value, even when the same sum is also written in another unit.
        known = {f["label"] for f in anchor["facts"]}
        anchor["facts"].extend(f for f in c["facts"] if f["label"] not in known)
        if anchor["kind"] == "outside":
            anchor["answer"] += f" ({c['side']})" if c["kind"] == "extremum" else ""
        anchor["evidence"]["rules"].extend(c["evidence"]["rules"])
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
