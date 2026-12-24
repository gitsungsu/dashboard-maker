"""Stage 3 Part A (refresh) and Part C (given) tests covering traps 1-5, 7 and criteria 1-6."""
import copy
import json
from pathlib import Path

import pytest

import check
import drafts
import editor
import inventory
import parts
import project
import spec
import tables
from htmldoc import Document, atomic, digest, read
from test_source_table_ui import make_cross_html, make_cross_plan
from test_semiconductor import ROOT

METRO = ROOT / "metrology" / "1.html"
EQUIP = ROOT / "equipment" / "1.html"


def make_cd_next_day_csv(include_blank_num=False):
    header = "시각,CD(nm),온도(°C)"
    rows = [
        "06:00,50.2,21.0",
        "07:00,50.4,21.2",
        "08:00,51.5,21.4",
        "09:00,48.7,21.1",
        "10:00,50.0,21.5",
        "11:00,,21.3",
        "12:00,50.8,21.6",
        "13:00,50.6,21.7",
    ]
    if include_blank_num:
        return header + "\n" + "\n".join(
            f"{r.split(',')[0]},,{r.split(',')[2]}" for r in rows
        ) + "\n"
    return header + "\n" + "\n".join(rows) + "\n"


def independent_cd_stats(csv_text):
    lines = [ln.strip() for ln in csv_text.strip().splitlines()[1:] if ln.strip()]
    cds, temps, times = [], [], []
    for ln in lines:
        t, cd, tp = ln.split(",")
        times.append(t)
        cds.append(None if cd == "" else float(cd))
        temps.append(None if tp == "" else float(tp))
    valid_cds = [v for v in cds if v is not None]
    outside = sum(not (49.0 <= v <= 51.0) for v in valid_cds)
    return {
        "outside": outside,
        "valid": len(valid_cds),
        "missing": len(cds) - len(valid_cds),
        "series": [{"label": t, "value": v} for t, v in zip(times, cds)],
        "points": [{"x": x, "y": y} for x, y in zip(temps, cds)],
    }


def make_cross_public_source(asof="2026-01~2026-03"):
    plan = make_cross_plan()
    plan["tables"]["sales"]["asof"] = asof
    plan["tables"]["sales"]["source"] = {
        "name": "합성 공개 매출",
        "url": "https://example.org/sales",
        "license": "CC0",
        "method": "합성 시험",
    }
    plan = drafts.validate(plan)
    return drafts.draft_page(plan, plan["drafts"][0])


def make_cross_next_quarter_csv():
    return "\n".join([
        "월,시장,매출(원)",
        "2026-04,영국,150",
        "2026-04,독일,40",
        "2026-05,영국,160",
        "2026-05,독일,60",
        "2026-06,영국,170",
        "2026-06,독일,80",
    ]) + "\n"


# --- Trap 1: asof updates values.asof, part asof line, AND header asof line ---
def test_trap1_refresh_updates_asof_everywhere():
    source = make_cross_html()
    new_csv = make_cross_next_quarter_csv()
    after, preview = tables.refresh_draft(
        source, {"sales": new_csv}, asof="2026-04~2026-06", apply_changes=True
    )
    doc = Document(after)
    assert tables.load(doc)["tables"]["sales"]["asof"] == "2026-04~2026-06"
    total_fields, total_vals = parts.data(doc, doc.parts["total"])
    assert total_vals["asof"] == "2026-04~2026-06"
    assert "2026-04~2026-06" in total_fields["asof"]
    assert "2026-01~2026-03" not in total_fields["asof"]
    hdr_fields, _ = parts.data(doc, doc.parts["hdr"])
    assert "2026-04~2026-06" in hdr_fields["asof"]
    assert "2026-01~2026-03" not in hdr_fields["asof"]


# --- Trap 2: refresh public source does NOT mark user_modified and clears stale user_modified ---
def test_trap2_refresh_public_source_does_not_mark_user_modified():
    source = make_cross_public_source()
    # First simulate a manual edit so user_modified is currently attached
    edited, _ = tables.set_cells(source, [{"table": "sales", "row": 0, "col": "amount", "value": 999}])
    assert "공개 자료 기반 · 사용자 수정" in edited

    new_csv = make_cross_next_quarter_csv()
    after, _ = tables.refresh_draft(
        edited, {"sales": new_csv}, asof="2026-04~2026-06",
        same_source=True, apply_changes=True,
    )
    doc = Document(after)
    total_fields, total_vals = parts.data(doc, doc.parts["total"])
    assert not total_vals.get("user_modified")
    assert "공개 자료 기반 · 사용자 수정" not in total_fields["asof"]
    assert "공개 자료 · 합성 공개 매출" in total_fields["asof"]

    # Also verify missing --same-source is rejected on public source table
    with pytest.raises(ValueError, match="same-source|공개 자료"):
        tables.refresh_draft(source, {"sales": new_csv}, asof="2026-04~2026-06", apply_changes=False)


# --- Trap 3: missing where condition values are reported and block --apply unless --force ---
def test_trap3_refresh_detects_missing_where_condition():
    plan = make_cross_plan()
    plan["data"]["march"] = {
        "name": "3월 매출", "unit": "원", "shape": "single", "target": None,
        "compute": {"table": "sales", "where": [["month", "=", "2026-03"]], "measure": {"op": "sum", "col": "amount"}},
    }
    plan["drafts"][0]["parts"].append({
        "id": "march", "kind": "kpi", "variant": "basic", "size": {"columns": 2, "rows": 1},
        "slot": "5행 1열", "data": "march", "reason": "3월 확인",
    })
    for d in plan["drafts"][1:]:
        d["parts"].append({
            "id": "march", "kind": "kpi", "variant": "basic", "size": {"columns": 2, "rows": 1},
            "slot": "5행 1열", "data": "march", "reason": "3월 확인",
        })
    plan = drafts.validate(plan)
    source = drafts.draft_page(plan, plan["drafts"][0])
    new_csv = make_cross_next_quarter_csv()

    _, preview = tables.refresh_draft(source, {"sales": new_csv}, asof="2026-04~2026-06", apply_changes=False)
    assert preview["missing_conditions"]
    assert any("2026-03" in str(m) for m in preview["missing_conditions"])
    assert preview["fixed_time_conditions"]

    with pytest.raises(ValueError):
        tables.refresh_draft(source, {"sales": new_csv}, asof="2026-04~2026-06", apply_changes=True)

    after, _ = tables.refresh_draft(source, {"sales": new_csv}, asof="2026-04~2026-06", apply_changes=True, force=True)
    doc = Document(after)
    assert parts.data(doc, doc.parts["march"])[1]["value"] is None


# --- Trap 4: dropped edits are cleared and listed with row number + first column ---
def test_trap4_refresh_clears_edits_and_lists_dropped():
    source = read(METRO)
    edited, _ = tables.set_cells(source, [{"table": "cd", "row": 6, "col": "cd", "value": 50.5}])
    short_csv = "\n".join([
        "시각,CD(nm),온도(°C)",
        "06:00,50.1,21.0",
        "07:00,50.2,21.1",
        "08:00,50.3,21.2",
    ]) + "\n"
    after, preview = tables.refresh_draft(edited, {"cd": short_csv}, asof="12월 17일 06:00–08:00", apply_changes=True)
    assert tables.load(Document(after)).get("edits") == []
    assert preview["dropped_edits"]
    assert any("7행(12:00)" in line and "51.2" in line and "50.5" in line for line in preview["dropped_edits"])


# --- Trap 5: existing column types are preserved (never re-inferred) ---
def test_trap5_refresh_uses_existing_column_types():
    source = read(METRO)
    # All-blank numeric column stays type "number"
    all_blank_csv = make_cd_next_day_csv(include_blank_num=True)
    after, _ = tables.refresh_draft(source, {"cd": all_blank_csv}, asof="12월 17일", apply_changes=True)
    cd_col = tables.column(tables.load(Document(after))["tables"]["cd"], "cd")
    assert cd_col["type"] == "number"

    # Non-numeric text "측정중" in numeric column is rejected with row & value
    bad_csv = "\n".join([
        "시각,CD(nm),온도(°C)",
        "06:00,50.1,21.0",
        "07:00,측정중,21.1",
    ]) + "\n"
    with pytest.raises(ValueError) as exc:
        tables.refresh_draft(source, {"cd": bad_csv}, asof="12월 17일", apply_changes=False)
    assert "측정중" in str(exc.value)
    assert "3행" in str(exc.value)

    # Numeric-looking category column stays "category" (strings)
    plan = make_cross_plan()
    plan["tables"]["sales"]["rows"] = [["2026-01", "100", 10], ["2026-02", "200", 20]]
    plan = drafts.validate(plan)
    src_cat = drafts.draft_page(plan, plan["drafts"][0])
    cat_csv = "월,시장,매출(원)\n2026-03,300,30\n2026-04,400,40\n"
    after_cat, _ = tables.refresh_draft(src_cat, {"sales": cat_csv}, asof="2026-03~2026-04", apply_changes=True)
    tbl = tables.load(Document(after_cat))["tables"]["sales"]
    assert tables.column(tbl, "market")["type"] == "category"
    assert tbl["rows"][0][1] == "300"


# --- Trap 7: given=True renders "받은 자료", checks properly, rejects source+given, mixed-sample ---
def test_trap7_given_provenance_rules(tmp_path):
    plan = make_cross_plan()
    plan["tables"]["sales"]["given"] = True
    plan = drafts.validate(plan)
    html = drafts.draft_page(plan, plan["drafts"][0])
    doc = Document(html)
    total_fields, total_vals = parts.data(doc, doc.parts["total"])
    assert total_vals.get("fake") is False
    assert total_vals.get("given") is True
    assert "받은 자료" in total_fields["asof"]
    assert "가짜 데이터" not in total_fields["asof"]
    hdr_fields, _ = parts.data(doc, doc.parts["hdr"])
    assert "받은 자료" in hdr_fields["asof"]

    # Static check passes with "받은 자료"
    assert not [f for f in check.static(html) if f["rule"] == "fake"]

    # Removing "받은 자료" fails fake rule
    broken = html.replace("받은 자료", "미상 자료")
    assert any(f["rule"] == "fake" for f in check.static(broken))

    # Spec records given=True
    s_doc = spec.collect(tmp_path / "given.html", html)
    assert s_doc["parts"][3]["data"]["given"] is True
    assert "받은 자료" in spec.markdown(s_doc)

    # source + given together must be rejected
    bad_plan = make_cross_plan()
    bad_plan["tables"]["sales"]["given"] = True
    bad_plan["tables"]["sales"]["source"] = {
        "name": "공개", "url": "https://example.org", "license": "CC0", "method": "시험"
    }
    with pytest.raises(ValueError):
        drafts.validate(bad_plan)

    # Mixing given part with fake/sample part triggers mixed-sample
    fake_part = parts.render(
        "kpi", "basic", part_id="fake_kpi", name="가짜 지표", slot="5행 1열",
        style="grid-column:span 2",
        fields={"title": "가짜 지표", "value": "5", "unit": "건", "delta": "", "asof": "가짜 데이터 · 단위 건 · 기준 2026-01"},
        values={"value": 5, "unit": "건", "fake": True, "asof": "2026-01"},
    )
    mixed = html.replace("</main>", fake_part + "</main>", 1)
    assert any(f["rule"] == "mixed-sample" for f in check.static(mixed))

    # tables.py import --given sets given=True
    csv_file = tmp_path / "data.csv"
    atomic(csv_file, "월,시장,매출(원)\n2026-01,영국,100\n")
    out_json = tmp_path / "out.json"
    rc = tables.main(["import", str(csv_file), "--grain", "월별", "--asof", "2026-01", "--given", "--out", str(out_json)])
    assert rc == 0
    assert json.loads(read(out_json))["given"] is True


# --- Criterion 1, 2, 3, 4: CD replacement, preview, undo, rejections ---
def test_cd_refresh_preview_apply_and_undo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    proj = tmp_path / "대시보드 시안" / "cd"
    proj.mkdir(parents=True)
    chosen = proj / "시안.html"
    original = read(METRO)
    atomic(chosen, original)
    project.save(proj, {"stage": "chosen", "chosen": 1, "chosen_hash": digest(original)})

    csv_path = tmp_path / "cd_next.csv"
    csv_text = make_cd_next_day_csv()
    atomic(csv_path, csv_text)
    expected = independent_cd_stats(csv_text)

    # Preview without --apply changes ZERO files and creates NO undo.json
    rc = project.main(["refresh", str(csv_path), "--asof", "12월 17일 06:00–13:00", "--given", "--project", "cd"])
    assert rc == 0
    assert read(chosen) == original
    assert not (editor.state_dir(chosen) / "undo.json").exists()

    # Apply via project.py refresh
    rc = project.main(["refresh", str(csv_path), "--asof", "12월 17일 06:00–13:00", "--given", "--apply", "--project", "cd"])
    assert rc == 0
    after = read(chosen)
    assert after != original
    doc = Document(after)
    assert parts.data(doc, doc.parts["main"])[1]["value"] == expected["outside"]
    assert parts.data(doc, doc.parts["second"])[1]["value"] == expected["valid"]
    assert parts.data(doc, doc.parts["feature"])[1]["series"] == expected["series"]
    assert parts.data(doc, doc.parts["extra"])[1]["points"] == expected["points"]
    hdr_node = next(n for n in doc.parts.values() if n.attrs.get("data-part") == "header")
    assert "12월 17일 06:00–13:00" in parts.data(doc, hdr_node)[0]["asof"]
    assert "받은 자료" in parts.data(doc, doc.parts["main"])[0]["asof"]
    assert "가짜 데이터" not in parts.data(doc, doc.parts["main"])[0]["asof"]

    # Single Undo restores exact original bytes
    sess = editor.Editor(chosen)
    sess.api("undo", {"version": digest(sess.source)})
    assert read(chosen) == original


def test_refresh_rejections(tmp_path):
    source = read(METRO)
    # Missing required column
    with pytest.raises(ValueError, match="온도"):
        tables.refresh_draft(source, {"cd": "시각,CD(nm)\n06:00,50.1\n"}, asof="12월 17일")

    # Changed unit in header (nm -> um)
    with pytest.raises(ValueError, match="단위"):
        tables.refresh_draft(source, {"cd": "시각,CD(um),온도(°C)\n06:00,50.1,21.0\n"}, asof="12월 17일")

    # Changed unit inline in cell
    with pytest.raises(ValueError, match="단위"):
        tables.refresh_draft(source, {"cd": "시각,CD,온도\n06:00,50.1um,21.0\n"}, asof="12월 17일")

    # Row limit exceeded (> 2000 rows)
    big = "시각,CD(nm),온도(°C)\n" + "\n".join("06:00,50.1,21.0" for _ in range(2001)) + "\n"
    with pytest.raises(ValueError, match="2,000행"):
        tables.refresh_draft(source, {"cd": big}, asof="12월 17일")

    # Column order reversed + extra personal column ignored + assumed unit noted
    reordered = "온도,이름,CD,시각\n21.0,홍길동,50.1,06:00\n21.2,김철수,50.2,07:00\n"
    _, preview = tables.refresh_draft(source, {"cd": reordered}, asof="12월 17일", apply_changes=False)
    assert "이름" in preview["extra_columns"]
    assert preview["assumed_units"]
    assert preview["given_warning"]


# --- Criterion 6: Multi-table refresh warns about untouched tables & records 1 undo step ---
def test_multi_table_refresh_untouched_warning_and_single_undo(tmp_path):
    path = tmp_path / "equip.html"
    original = read(EQUIP)
    atomic(path, original)
    data = tables.load(Document(original))
    tkeys = list(data["tables"].keys())
    assert len(tkeys) >= 2

    def table_to_csv(tbl):
        head = ",".join(c["name"] + (f"({c['unit']})" if c.get("unit") else "") for c in tbl["columns"])
        body = "\n".join(",".join("" if v is None else str(v) for v in row) for row in tbl["rows"])
        return head + "\n" + body + "\n"

    # Refresh only 1 table -> untouched_tables lists the others
    one_key = tkeys[0]
    _, preview = tables.refresh_draft(
        original, {one_key: table_to_csv(data["tables"][one_key])}, asof="새 기준", apply_changes=False
    )
    assert set(preview["untouched_tables"]) == {data["tables"][k]["name"] for k in tkeys[1:]}

    # Refresh all tables together -> 1 undo step restores exact original bytes
    all_files = {k: table_to_csv(data["tables"][k]) for k in tkeys}
    sess = editor.Editor(path)
    res = sess.api("refresh", {"version": digest(sess.source), "files": all_files, "asof": "2026-12-17", "given": True, "apply": True})
    assert res["untouched_tables"] == []
    assert sess.state["index"] == 1
    sess.api("undo", {"version": digest(sess.source)})
    assert read(path) == original


# --- Review follow-ups ---
NEXT_MONTHS = "월,시장,매출 (원)\n2026-04,영국,130\n2026-04,독일,60\n2026-05,영국,140\n2026-05,독일,70\n"


def apply_cross(source, text, asof):
    return tables.refresh_draft(source, {"sales": text}, asof=asof, given=True, apply_changes=True)


def shown_asof(source, part_id):
    doc = Document(source)
    return parts.data(doc, doc.parts[part_id])[0]["asof"]


def test_new_reference_time_may_contain_the_old_one():
    after, _ = apply_cross(make_cross_html(), NEXT_MONTHS, "2026-01~2026-03 확정")
    assert shown_asof(after, "total") == "받은 자료 · 단위 원 · 기준 2026-01~2026-03 확정"


def test_header_still_names_sample_data_that_stays():
    detached, _ = tables.detach(make_cross_html(), "rank")
    after, preview = apply_cross(detached, NEXT_MONTHS, "2026-04~2026-05")
    header = shown_asof(after, "hdr")
    assert preview["static_parts"]
    assert "가짜 데이터" in header and "받은 자료" in header
    assert "2026-01~2026-03" in header and "2026-04~2026-05" in header


def test_preview_lists_values_outside_limits_and_old_row_count():
    text = "시각,CD (nm),온도 (°C)\n" + "".join(
        f"{hour:02}:00,{cd},21\n" for hour, cd in zip(range(6, 16), [50, 50.2, 52.5, 50, 48.1, 50, 50, 50, 50, 50]))
    _, preview = tables.refresh_draft(read(METRO), {"cd": text}, asof="12월 17일 06:00~15:00", given=True)
    alert = next(a for a in preview["threshold_alerts"] if "벗어난 값" in a)
    assert "08:00 52.5" in alert and "10:00 48.1" in alert
    assert any("총 8회" in w for w in preview["stale_wording"])


def test_single_month_is_accepted_and_newest_first_is_reported():
    after, _ = apply_cross(make_cross_html(), "월,시장,매출 (원)\n2026-04,영국,5\n2026-04,독일,6\n", "2026-04")
    doc = Document(after)
    assert parts.data(doc, doc.parts["total"])[0]["value"] == "11"
    assert parts.data(doc, doc.parts["rng"])[1]["control_options"] == ["2026-04"]
    plan = make_cross_plan()
    for draft in plan["drafts"]:
        draft["parts"] = [p for p in draft["parts"] if p["id"] != "rng"]
    source = drafts.draft_page(drafts.validate(plan), plan["drafts"][0])
    _, preview = apply_cross(source, "월,시장,매출 (원)\n2026-05,영국,5\n2026-04,독일,6\n", "2026-04~2026-05")
    assert preview["time_order"] == ["판매 · 월: 최신순으로 정렬돼 있어요"]
