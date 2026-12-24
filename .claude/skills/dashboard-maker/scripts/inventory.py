"""Read-only dashboard inventory shared by the editor and recommendation agents."""
import argparse
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import re
import sys

import part_charts as charts
import part_data
import parts
from htmldoc import Document, read

TIME_LIKE = re.compile(
    r"(?:\d{4}[-./])?\d{1,2}[-./]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?"
    r"|\d{4}[-./]\d{1,2}|\d{1,2}:\d{2}(?::\d{2})?"
    r"|\d{4}\s*년(?:\s*\d+\s*월(?:\s*\d+\s*일)?)?"
    r"|\d+\s*월(?:\s*\d+\s*일)?"
    r"|\d+\s*일"
    r"|\d+\s*시(?:\s*\d+\s*분(?:\s*\d+\s*초)?)?"
    r"|(?:19|20)\d{2}|(?:\d{4}\s*)?Q[1-4]|\d{4}\s*년?\s*[1-4]\s*분기", re.I)


def display_mismatch(meta, fields, values):
    """Shared display-vs-stored check for single-value parts."""
    if not meta or meta.get("shape") != "single" or not isinstance(fields, dict) or "value" not in fields:
        return None
    shown_raw = str(fields.get("value", "")).strip()
    actual_num = part_data.scalar(values)
    stored_unit = str(values.get("unit") or "").strip()
    shown_unit = str(fields.get("unit", stored_unit)).strip()
    if actual_num is None:
        value_diff = shown_raw not in {"값 없음", "해당 자료 없음", "-", "—", "–", ""}
        stored_text = "값 없음"
    else:
        stored_text = charts.fmt(actual_num)
        if shown_raw.replace(",", "") == stored_text.replace(",", ""):
            value_diff = False
        elif abs(actual_num) >= 1e6 and shown_raw.lower() == f"{actual_num:.2e}".lower():
            value_diff = False
        else:
            try:
                shown_num = float(shown_raw.replace(",", ""))
                value_diff = abs(shown_num - actual_num) > 1e-9
            except ValueError:
                value_diff = True
    unit_diff = (shown_unit != stored_unit) and not (stored_unit == "단위 없음" and shown_unit == "")
    if not value_diff and not unit_diff:
        return None
    return {
        "shown_value": shown_raw,
        "stored_value": stored_text,
        "stored_num": actual_num,
        "shown_unit": shown_unit,
        "stored_unit": stored_unit,
        "value_diff": value_diff,
        "unit_diff": unit_diff,
    }


def _valid_date(year, month, day):
    try:
        datetime(year, month, day)
        return True
    except ValueError:
        return False


def _valid_clock(hour, minute, second=0):
    if hour == 24:
        return minute == 0 and second == 0
    return 0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59


def parse_time_label(label):
    """Return (family, sort_key) if label is a valid calendar/clock point, else None."""
    text = str(label or "").strip()
    if not text:
        return None
    # Reject bare durations like "10분", "20분", "3시간", "15초".
    if re.fullmatch(r"\d+\s*(?:시간|분|초)", text):
        return None
    # Full date/datetime: YYYY-MM-DD[ HH:MM[:SS]]
    m = re.fullmatch(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?", text)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        h, mi, s = int(m[4] or 0), int(m[5] or 0), int(m[6] or 0)
        if _valid_date(y, mo, d) and _valid_clock(h, mi, s):
            return ("ymd", (y, mo, d, h, mi, s))
        return None
    # Year-Month: YYYY-MM / YYYY.MM / YYYY/MM
    m = re.fullmatch(r"(\d{4})[-./](\d{1,2})", text)
    if m:
        y, mo = int(m[1]), int(m[2])
        if 1 <= mo <= 12:
            return ("ym", (y, mo))
        return None
    # Month-Day: MM-DD / MM/DD / MM.DD
    m = re.fullmatch(r"(\d{1,2})[-./](\d{1,2})", text)
    if m:
        mo, d = int(m[1]), int(m[2])
        if _valid_date(2024, mo, d):
            return ("md", (mo, d))
        return None
    # Clock time: HH:MM[:SS]
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", text)
    if m:
        h, mi, s = int(m[1]), int(m[2]), int(m[3] or 0)
        if _valid_clock(h, mi, s):
            return ("clock", h * 3600 + mi * 60 + s)
        return None
    # Korean date: YYYY년 M월 D일 / YYYY년 M월 / M월 D일 / M월 / D일
    m = re.fullmatch(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일", text)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        return ("ymd", (y, mo, d, 0, 0, 0)) if _valid_date(y, mo, d) else None
    m = re.fullmatch(r"(\d{4})\s*년\s*(\d{1,2})\s*월", text)
    if m:
        y, mo = int(m[1]), int(m[2])
        return ("ym", (y, mo)) if 1 <= mo <= 12 else None
    m = re.fullmatch(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", text)
    if m:
        mo, d = int(m[1]), int(m[2])
        return ("md", (mo, d)) if _valid_date(2024, mo, d) else None
    m = re.fullmatch(r"(\d{1,2})\s*월", text)
    if m:
        mo = int(m[1])
        return ("month", mo) if 1 <= mo <= 12 else None
    m = re.fullmatch(r"(\d{1,2})\s*일", text)
    if m:
        d = int(m[1])
        return ("day", d) if 1 <= d <= 31 else None
    # Korean clock time: H시 [M분 [S초]]
    m = re.fullmatch(r"(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분(?:\s*(\d{1,2})\s*초)?)?", text)
    if m:
        h, mi, s = int(m[1]), int(m[2] or 0), int(m[3] or 0)
        if _valid_clock(h, mi, s):
            return ("clock", h * 3600 + mi * 60 + s)
        return None
    # Quarter: YYYY Q[1-4] / Q[1-4] / YYYY년 [1-4]분기
    m = re.fullmatch(r"(?:(\d{4})\s*)?Q([1-4])", text, re.I)
    if m:
        return ("quarter", (int(m[1] or 0), int(m[2])))
    m = re.fullmatch(r"(\d{4})\s*년?\s*([1-4])\s*분기", text)
    if m:
        return ("quarter", (int(m[1]), int(m[2])))
    # Year: 19xx / 20xx / YYYY년
    m = re.fullmatch(r"((?:19|20)\d{2})(?:\s*년)?", text)
    if m:
        return ("year", int(m[1]))
    return None


def analyze_time_labels(labels):
    """Classify a sequence of labels for time validity, duplicates, order, and spacing."""
    if len(labels) < 2:
        return {"status": "none"}
    parsed = [parse_time_label(label) for label in labels]
    if any(p is None for p in parsed):
        if all(TIME_LIKE.fullmatch(str(label or "").strip()) for label in labels):
            return {"status": "invalid"}
        return {"status": "none"}
    families = {p[0] for p in parsed}
    if len(families) != 1:
        return {"status": "mixed"}
    family = next(iter(families))
    keys = [p[1] for p in parsed]
    if len(set(keys)) != len(keys):
        return {"status": "duplicate", "family": family}
    if all(keys[i] < keys[i + 1] for i in range(len(keys) - 1)):
        spacing = None
        if family in {"clock", "month", "day", "year"}:
            diffs = [keys[i + 1] - keys[i] for i in range(len(keys) - 1)]
            spacing = "regular" if len(set(diffs)) == 1 else "irregular"
        elif family == "ym":
            months = [y * 12 + mo for y, mo in keys]
            diffs = [months[i + 1] - months[i] for i in range(len(months) - 1)]
            spacing = "regular" if len(set(diffs)) == 1 else "irregular"
        elif family == "quarter":
            qs = [y * 4 + q for y, q in keys]
            diffs = [qs[i + 1] - qs[i] for i in range(len(qs) - 1)]
            spacing = "regular" if len(set(diffs)) == 1 else "irregular"
        return {"status": "valid", "family": family, "spacing": spacing}
    if all(keys[i] > keys[i + 1] for i in range(len(keys) - 1)):
        return {"status": "reverse", "family": family}
    return {"status": "unordered", "family": family}


def series_fingerprint(shape, values):
    """Canonical fingerprint of underlying observation values for missing-count deduplication."""
    unit = str(values.get("unit") or "").strip()
    if shape == "series":
        raw = charts.items(values, "series")
        pairs = [
            (str(r.get("label", "")).strip(), charts.number(r.get("value")))
            if isinstance(r, dict) else (str(i), charts.number(r))
            for i, r in enumerate(raw)
        ]
        payload = json.dumps(["series", unit, pairs], ensure_ascii=False, separators=(",", ":"))
    elif shape == "points":
        raw = charts.items(values, "points")
        pairs = [
            (charts.number(r.get("x")), charts.number(r.get("y")))
            if isinstance(r, dict) else (None, None)
            for r in raw
        ]
        payload = json.dumps(["points", unit, pairs], ensure_ascii=False, separators=(",", ":"))
    else:
        return None
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def profile(shape, values, title, catalog, source=None):
    unit = str(values.get("unit") or "")[:24]
    result = {"type": "unknown", "summary": "값 확인 필요", "unit": unit,
              "count": 0, "missing": 0, "suggestions": []}

    excluded = int(charts.number(values.get("excluded")) or 0)

    def describe(category, summary, count, missing, *kinds):
        if missing:
            summary += f" · 결측 {missing}개"
        # Source rows left out of the calculation. The values themselves may all be there.
        if excluded:
            summary += f" · 결측 {excluded}개 제외"
            result["excluded"] = excluded
        result.update(type=category, summary=summary, count=count, missing=missing)
        for kind in kinds:
            target = catalog[kind]
            if source and parts.incompatibility(source, target, values):
                continue
            result["suggestions"].append({"kind": kind, "name": target["name"]})
        return result

    def valid_numbers(numbers):
        return [x for x in numbers if x is not None]

    if shape == "single":
        value = part_data.scalar(values)
        target = charts.number(values.get("target"))
        if value is None:
            result["stats"] = {"value": None, "target": target}
            return describe("empty", "현재 값 없음", 1, 1)
        result["stats"] = {"value": value, "target": target}
        text = f"현재 {charts.fmt(value)}{unit}"
        if target is not None:
            result["target"] = target
            kinds = ["progress", "bullet"] if 0 <= value <= target and target > 0 else ["bullet"]
            return describe("target", text + f" · 목표 {charts.fmt(target)}{unit}", 1, 0, *kinds)
        return describe("single", text, 1, 0, "kpi")

    data = charts.items(values, shape)
    size = len(data)
    if shape == "unknown":
        return result
    if not size:
        return describe("empty", "자료 없음", 0, 0)
    if shape == "series":
        labels = [str(row.get("label", "")).strip() if isinstance(row, dict) else "" for row in data]
        raw = [row.get("value") if isinstance(row, dict) else row for row in data]
        numbers = valid_numbers(map(charts.number, raw))
        missing = sum(value is None for value in raw)
        if missing == size:
            return describe("empty", f"관측 {size}개", size, missing)
        if len(numbers) + missing != size:
            if source and source["kind"] == "alert-list":
                return describe("alerts", f"문자 알림 {size}건", size, missing, "alert-list")
            return describe("unknown", f"문자 포함 {size}건 · 값 형식 확인 필요", size, missing)
        pairs = [(labels[i], charts.number(raw[i])) for i in range(size)]
        valid_pairs = [(lbl, val) for lbl, val in pairs if val is not None]
        min_lbl, min_val = min(valid_pairs, key=lambda p: p[1])
        max_lbl, max_val = max(valid_pairs, key=lambda p: p[1])
        last_lbl, last_val = valid_pairs[-1]
        top_labels = [lbl for lbl, _ in sorted(valid_pairs, key=lambda p: -p[1])[:3] if lbl]
        stats = {
            "min": min_val, "min_label": min_lbl,
            "max": max_val, "max_label": max_lbl,
            "latest": last_val, "latest_label": last_lbl,
            "valid_count": len(valid_pairs),
            "missing_labels": [lbl for lbl, val in pairs if val is None],
            "top_labels": top_labels,
        }
        lims = values.get("limits")
        if isinstance(lims, dict):
            lo = charts.number(lims.get("lower"))
            hi = charts.number(lims.get("upper"))
            if lo is not None or hi is not None:
                stats["limits"] = {"lower": lo, "upper": hi}
                stats["excursion_count"] = sum(
                    (lo is not None and v < lo) or (hi is not None and v > hi)
                    for _, v in valid_pairs
                )
        result["stats"] = stats
        limits = f"{charts.fmt(min(numbers))}~{charts.fmt(max(numbers))}{unit}"
        time_check = analyze_time_labels(labels)
        if time_check["status"] == "valid":
            result["axis"] = [labels[0], labels[-1]]
            if len(valid_pairs) > 1:
                previous_lbl, previous = valid_pairs[-2]
                stats.update(previous_label=previous_lbl,
                             change=parts.whole(float(Decimal(str(last_val)) - Decimal(str(previous)))))
            if time_check.get("spacing"):
                result["spacing"] = time_check["spacing"]
            return describe("time", f"{size}개 시점 · {limits}", size, missing,
                            *(["trend", "table"] if len(numbers) > 1 else ["table"]))
        if time_check["status"] == "invalid":
            result["time_issue"] = "invalid"
            return describe("table", f"시각·날짜 형식 확인 필요 · {size}개 · {limits}", size, missing, "table")
        if time_check["status"] == "duplicate":
            result["time_issue"] = "duplicate"
            return describe("table", f"중복 시점 {size}개 · 확인 필요 · {limits}", size, missing, "table")
        if time_check["status"] in {"reverse", "unordered"}:
            result["time_issue"] = "order"
            result["time_order"] = time_check["status"]
            order_label = "역순 시점" if time_check["status"] == "reverse" else "순서 섞인 시점"
            return describe("table", f"{order_label} {size}개 · 순서 확인 필요 · {limits}", size, missing, "table")
        if not any(labels):
            kinds = ["histogram", "table"] if len(numbers) >= 5 else ["table"]
            return describe("sample", f"관측 {size}개 · {limits}", size, missing, *kinds)
        if (source and source["kind"] == "alert-list") or re.search(
                r"알림|경보|미처리|이상|경고|alert|incident", title, re.I):
            return describe("alerts", f"알림 {size}종 · {limits}", size, missing, "alert-list", "table")
        kinds = ["bar-rank", "table"] if 1 < len(numbers) <= 7 else ["table", "rank-list"]
        return describe("categories", f"항목 {size}개 · {limits}", size, missing, *kinds)
    if shape == "matrix":
        cells = [charts.number(x) for row in data if isinstance(row, list) for x in row]
        count = len(cells)
        missing = count - len(valid_numbers(cells))
        return describe("matrix" if count > missing else "empty", f"{size}행 · {count}칸 {unit}",
                        count, missing, *(["heatmap"] if count > missing else []))
    if shape in {"points", "events"}:
        points = shape == "points"
        a, b = ("x", "y") if points else ("start", "end")
        pairs = [(charts.number(row.get(a)), charts.number(row.get(b)))
                 for row in data if isinstance(row, dict)]
        usable = sum(x is not None and y is not None and (points or x <= y) for x, y in pairs)
        if not usable:
            return describe("empty", "유효한 쌍 없음", size, size)
        caption = f"두 변수 {size}쌍" if points else f"시간 구간 {size}개"
        return describe(shape, caption + f" {unit}", size, size - usable,
                        "scatter" if points else "state-timeline")
    if shape == "rows" and all(isinstance(row, dict) for row in data):
        if all(isinstance(row.get("segments"), dict) for row in data):
            values_list = [v for row in data for v in row["segments"].values()]
            valid = sum(charts.number(v) is not None for v in values_list)
            if valid:
                return describe("segments", f"구성 비교 {size}행", size, len(values_list) - valid, "stacked-bar")
            return describe("empty", "구성 값 없음", size, len(values_list))
        rows = [row.get("value") for row in data]
        missing = rows.count(None)
        if missing == size:
            return describe("empty", "기록 값 없음", size, missing)
        numeric = all(charts.number(x) is not None for x in rows if x is not None)
        return describe("records", f"기록 {size}건", size, missing, "kpi-strip" if numeric else "activity-log")
    return result


def inventory(doc):
    catalog = parts.catalog()
    result = {}
    for node in doc.parts.values():
        meta = catalog.get(node.attrs.get("data-part"))
        if not meta or meta["shape"] == "none":
            continue
        try:
            fields, values = parts.data(doc, node)
            title = fields.get("title") or node.name
            item = profile(meta["shape"], values, title, catalog, meta)
            item.update(title=title, current=meta["kind"], shape=meta["shape"], key=values.get("item"),
                        asof=str(values.get("asof") or fields.get("asof", ""))[:100],
                        sample=bool(values.get("fake") or "가짜 데이터" in fields.get("asof", "")),
                        given=bool(values.get("given") and not values.get("fake")),
                        user_modified=bool(values.get("user_modified")))
            fp = series_fingerprint(meta["shape"], values)
            if fp:
                item["series_fingerprint"] = fp
            if isinstance(values.get("source"), dict):
                item["source"] = values["source"].get("name")
            mm = display_mismatch(meta, fields, values)
            if mm:
                item.update(type="unknown", summary="표시값과 저장값 확인 필요", suggestions=[], mismatch=mm)
            result[node.id] = item
        except (TypeError, ValueError, AttributeError):
            result[node.id] = {"type": "unknown", "title": node.name, "summary": "자료 형식 확인 필요",
                               "suggestions": []}
    return result



LENGTH_UNITS = {"nm", "µm", "μm", "um", "Å"}
MEASURE = re.compile(r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(%|원|만원|억원|건|대|명|개|회|일|분|초|시간|점|달러|℃|°C|kg|km|kWh|ms|원/건|(?-i:nm|µm|μm|um|Å))?", re.I)


def measure(text):
    match = MEASURE.fullmatch(text.strip())
    if match:
        value = charts.number(float(match[1].replace(",", "")))
        if value is not None:
            return value, match[2] or ""
    return None


def visible(item, catalog):
    """Only use the bounded text extract supplied by the local screen overlay."""
    title = str(item.get("title", ""))[:100]
    result = profile("unknown", {}, title, catalog)
    rows = item.get("rows", [])
    headers = item.get("headers", [])
    if rows and all(isinstance(row, list) and len(row) >= 2 for row in rows):
        records, units = [], set()
        suffix = re.search(r"[(（]([^()（）]{1,12})[)）]$", str(headers[1])) if len(headers) == 2 else None
        header_unit = suffix[1].strip() if suffix else ""
        bare_number = False
        for row in rows[:100]:
            if len(row) != 2:
                break
            value = measure(str(row[1])[:64])
            if value:
                if value[1]:
                    units.add(value[1])
                else:
                    bare_number = True
            elif str(row[1]).strip() not in {"", "-", "—", "–", "N/A", "값 없음"}:
                break
            records.append({"label": str(row[0])[:60], "value": value[0] if value else None})
        # Never infer a length scale for an unlabelled value from a neighbouring cell.
        ambiguous = (bool(units & LENGTH_UNITS) or header_unit in LENGTH_UNITS) and (
            (header_unit and units and header_unit not in units) or
            (bare_number and units and not header_unit))
        if len(records) == len(rows) and len(units) <= 1 and not ambiguous:
            unit = next(iter(units), header_unit)
            result = profile("series", {"series": records, "unit": unit}, title, catalog)
        else:
            result.update(type="table", count=len(rows), summary=f"표 {len(rows)}행 · {len(rows[0])}열",
                          suggestions=[{"kind": "table", "name": catalog["table"]["name"]}])
        result["columns"] = [str(h)[:40] for h in headers[:12]]
        if item.get("partial"):
            result["summary"] = "일부 행 · " + result["summary"]
    else:
        value = measure(str(item.get("metric", ""))[:80])
        if value:
            result = profile("single", {"value": value[0], "unit": value[1]}, title, catalog)
    result.update(title=title, source="visible", id=str(item.get("id", ""))[:120])
    return result


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="시안에 들어 있는 데이터와 추천 부품을 확인합니다.")
    parser.add_argument("draft")
    print(json.dumps(inventory(Document(read(parser.parse_args().draft))), ensure_ascii=False, indent=2))
