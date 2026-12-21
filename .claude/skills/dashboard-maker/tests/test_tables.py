"""Stage 1 of docs/live-data-design.md: one source table, computed parts, guarded edits."""
import copy
import json
import time

import pytest

import check
import drafts
import editor
import layout
import parts
import project
import spec
import tables
from htmldoc import Document, atomic, digest, edit, read
from test_browser import page, playwright
from test_handoff_v4 import RETAIL, make_server
from test_semiconductor import CASES, ROOT, load

METRO = ROOT / "metrology" / "1.html"
NOON = {"table": "cd", "row": 6, "col": "cd", "value": 50.5}


def data(source, part_id):
    doc = Document(source)
    return parts.data(doc, doc.parts[part_id])


def table(rows, *columns, **extra):
    return {"name": "표", "grain": "한 건", "asof": "2026년", "columns": list(columns), "rows": rows, **extra}


def col(key, kind="number", **extra):
    return {"key": key, "name": key, "type": kind, **extra}


def compute(source_table, **item):
    return tables.compute({"tables": {"t": source_table}}, {"table": "t", **item})


@pytest.fixture
def session(tmp_path):
    path = tmp_path / "시안.html"
    atomic(path, read(METRO))
    current = editor.Editor(path)

    def call(action, **values):
        return current.api(action, {"version": digest(current.source), **values})
    call.editor, call.path = current, path
    return call


# --- 계산 ---

@pytest.mark.parametrize("case", CASES)
def test_every_shipped_value_is_reproduced_from_its_table(case):
    plan = load(case, "plan")
    expected = {key: item.pop("sample") for key, item in plan["data"].items()}
    assert len(expected) == 5
    assert {key: item["sample"] for key, item in drafts.validate(plan)["data"].items()} == expected
    for number in (1, 2, 3):
        source = read(ROOT / case / f"{number}.html")
        assert len(list(tables.bound(Document(source), tables.load(Document(source))))) == 5
        assert not [f for f in check.static(source) if f["rule"] in {"derived", "contract", "shared"}]


def test_shipped_tables_match_raw_inputs():
    raw, stored = load("metrology", "input"), load("metrology", "plan")["tables"]["cd"]["rows"]
    assert stored == [list(r) for r in zip(raw["time"], raw["cd_nm"], raw["temperature_c"])]
    raw, stored = load("yield", "input"), load("yield", "plan")["tables"]
    assert {r[0]: r[1:] for r in stored["wafer"]["rows"]} == raw["tested_passed"]
    assert [r[2] for r in stored["zone"]["rows"]] == [n for line in raw["w03_fail_counts"] for n in line]
    raw, stored = load("equipment", "input"), load("equipment", "plan")["tables"]
    assert [r[:3] for r in stored["state"]["rows"]] == [[e["label"], e["start"], e["end"]] for e in raw["events"]]
    assert sum(r[1] for r in stored["hourly"]["rows"]) == sum(r[3] for r in stored["state"]["rows"] if r[0] == "RUN")


def test_ratio_uses_totals_not_the_mean_of_ratios():
    plan = drafts.validate(load("yield", "plan"))["data"]
    wafers = [row["value"] for row in plan["comparison"]["sample"]["series"]]
    assert plan["main"]["sample"]["value"] == 96.15
    assert sum(wafers) / len(wafers) == 95.75


def test_blanks_are_not_zero_and_are_counted():
    source = table([["가", 2], ["가", None], ["나", None]], col("k", "category"), col("v"))
    assert compute(source, shape="series", by="k", measure={"op": "mean", "col": "v"}) == (
        {"series": [{"label": "가", "value": 2}, {"label": "나", "value": None}]}, 1)
    assert compute(source, shape="single", measure={"op": "sum", "col": "v"}) == ({"value": 2}, 2)
    empty = table([[None]], col("v"))
    assert compute(empty, shape="single", measure={"op": "sum", "col": "v"}) == ({"value": None}, 1)
    zero = {"op": "ratio", "num": {"op": "sum", "col": "v"}, "den": {"op": "sum", "col": "v"}}
    assert compute(table([[0]], col("v")), shape="single", measure=zero)[0] == {"value": None}


def test_values_that_cannot_be_added_again_are_refused():
    source = table([["1월", 10], ["2월", 12]], col("month", "time"), col("customers", additive=False))
    assert compute(source, shape="series", by="month", measure={"op": "sum", "col": "customers"})[0]["series"][1]["value"] == 12
    with pytest.raises(ValueError, match="다시 더할 수 없는"):
        compute(source, shape="single", measure={"op": "sum", "col": "customers"})


def test_last_needs_a_known_order():
    rule = {"shape": "single", "measure": {"op": "last", "col": "v"}}
    assert compute(table([["1월", 1], ["2월", 3]], col("m", "time"), col("v")), **rule)[0] == {"value": 3}
    for rows in ([["2월", 1], ["1월", 3]], [["1월", 1], ["1월", 3]]):
        with pytest.raises(ValueError, match="시간 순서"):
            compute(table(rows, col("m", "time"), col("v")), **rule)


def test_contribution_question_needs_the_cross_table():
    rows = [[m, c, v] for m, line in (("10월", (100, 20, 5)), ("11월", (104, 21, 15)))
            for c, v in zip(("영국", "프랑스", "독일"), line)]
    source = table(rows, col("month", "time"), col("market", "category"), col("sales"))
    before, after = ({r["label"]: r["value"] for r in compute(source, shape="series", by="market",
                      where=[["month", "=", m]], measure={"op": "sum", "col": "sales"})[0]["series"]} for m in ("10월", "11월"))
    assert max(before, key=lambda c: after[c] - before[c]) == "독일"
    monthly = table([["10월", 125], ["11월", 140]], col("month", "time"), col("sales"))
    with pytest.raises(ValueError, match="market"):
        compute(monthly, shape="series", by="market", measure={"op": "sum", "col": "sales"})


@pytest.mark.parametrize("item", [
    {"shape": "single", "measure": {"op": "median", "col": "v"}},
    {"shape": "single", "measure": {"op": "sum", "col": "__class__"}},
    {"shape": "single", "measure": {"op": "sum", "col": "k"}},
    {"shape": "single", "where": [["v", "like", 1]], "measure": {"op": "rows"}},
    {"shape": "single", "where": [["k", ">=", "가"]], "measure": {"op": "rows"}},
    {"shape": "single", "measure": {"op": "outside", "col": "v"}},
    {"shape": "rows", "measure": {"op": "rows"}},
    {"shape": "series", "by": "k", "top": 0, "measure": {"op": "rows"}},
])
def test_unregistered_calculations_are_refused(item):
    with pytest.raises(ValueError):
        compute(table([["가", 1]], col("k", "category"), col("v")), **item)


def test_plan_rejects_units_and_limits_that_disagree_with_the_table():
    plan = load("metrology", "plan")
    wrong = copy.deepcopy(plan)
    wrong["data"]["feature"]["unit"] = "µm"
    with pytest.raises(ValueError, match="단위"):
        drafts.validate(wrong)
    wrong = copy.deepcopy(plan)
    wrong["data"]["feature"]["limits"]["upper"] = 52
    with pytest.raises(ValueError, match="한계"):
        drafts.validate(wrong)


# --- 편집 ---

def test_one_cell_updates_every_part_and_one_undo_restores_bytes(session):
    original = read(session.path)
    started = time.perf_counter()
    result = session("rebind", edits=[NOON])
    elapsed = time.perf_counter() - started
    source = read(session.path)
    assert set(result["changed"]) == {"main", "feature", "comparison", "extra"}
    assert data(source, "main")[0]["value"] == "0"
    assert data(source, "feature")[1]["series"][6]["value"] == 50.5
    assert data(source, "comparison")[1]["series"][6]["value"] == 50.5
    assert data(source, "extra")[1]["points"][6]["y"] == 50.5
    assert not check.static(source)
    assert elapsed < 3
    session("undo")
    assert read(session.path) == original


def test_parts_outside_the_change_keep_their_bytes(session):
    before = Document(read(session.path))
    session("rebind", edits=[{**NOON, "col": "temp", "value": 22}])
    after = Document(read(session.path))
    for key in ("title", "main", "second", "feature", "comparison"):
        assert before.fragment(before.parts[key]) == after.fragment(after.parts[key])
    assert before.fragment(before.parts["extra"]) != after.fragment(after.parts["extra"])


def test_restoring_a_cell_restores_the_file_and_the_edit_log(session):
    original = read(session.path)
    session("rebind", edits=[NOON])
    assert tables.load(Document(read(session.path)))["edits"] == [
        {"table": "cd", "row": 6, "col": "cd", "from": 51.2, "to": 50.5}]
    session("rebind", edits=[{**NOON, "value": 51.2}])
    assert read(session.path) == original


def test_blank_cell_is_reported_on_the_card(session):
    assert "결측 1개 제외" in data(read(session.path), "main")[0]["asof"]
    session("rebind", edits=[{**NOON, "value": None}])
    fields, values = data(read(session.path), "main")
    assert values["value"] == 0 and values["excluded"] == 2
    assert fields["asof"].endswith("결측 2개 제외")
    assert data(read(session.path), "second")[1]["value"] == 6
    session("rebind", edits=[{**NOON, "value": 50}, {**NOON, "row": 2, "value": 50}])
    assert "결측" not in data(read(session.path), "main")[0]["asof"]


@pytest.mark.parametrize("change", [{"row": 99}, {"row": True}, {"row": -1}, {"col": "없음"}, {"table": "없음"}, {"value": "50"}])
def test_bad_cell_edits_change_nothing(session, change):
    original = read(session.path)
    with pytest.raises(ValueError):
        session("rebind", edits=[NOON, {**NOON, **change}])
    assert read(session.path) == original


def test_chart_edit_goes_to_its_single_cell(session):
    values = copy.deepcopy(session("part", id="feature")["values"])
    values["series"][6]["value"] = 50.5
    session("set_data", id="feature", args={"values": values})
    source = read(session.path)
    assert data(source, "main")[0]["value"] == "0"
    assert data(source, "extra")[1]["points"][6]["y"] == 50.5
    points = copy.deepcopy(data(source, "extra")[1])
    points["points"][0]["x"] = 20
    session("set_data", id="extra", args={"values": points})
    assert tables.load(Document(read(session.path)))["tables"]["cd"]["rows"][0][2] == 20


def test_aggregate_edit_is_refused_until_the_part_is_detached(session):
    original = read(session.path)
    values = {**session("part", id="main")["values"], "value": 5}
    with pytest.raises(tables.DerivedValue, match="8개 행"):
        session("set_data", id="main", args={"values": values})
    assert read(session.path) == original
    session("detach", id="main")
    session("set_data", id="main", args={"values": {**session("part", id="main")["values"], "value": 5}})
    session("rebind", edits=[NOON])
    source = read(session.path)
    assert data(source, "main")[1]["value"] == 5
    assert [f["rule"] for f in check.static(source) if f["part_id"] == "main"] == ["detached"]


def test_rows_and_units_stay_with_the_table(session):
    values = copy.deepcopy(session("part", id="feature")["values"])
    with pytest.raises(ValueError, match="단위"):
        session("set_data", id="feature", args={"values": {**values, "unit": "µm"}})
    with pytest.raises(tables.DerivedValue):
        session("set_data", id="feature", args={"values": {**values, "series": values["series"][:-1]}})


def test_target_can_change_without_touching_the_table(session):
    values = {**session("part", id="main")["values"], "target": 0}
    session("set_data", id="main", args={"values": values})
    source = read(session.path)
    assert data(source, "main")[1]["target"] == 0
    assert tables.load(Document(source))["edits"] == []


def test_trace_and_formula(session):
    assert session("trace", id="feature", at="12:00") == {
        "table": "cd", "rows": [6], "cell": {"table": "cd", "row": 6, "col": "cd"},
        "formula": "마지막 값(CD) · 시각별 · 표 ‘CD 계측’"}
    found = session("trace", id="main")
    assert found["rows"] == list(range(8)) and found["cell"] is None
    assert "한계 49~51" in session("table")["formulas"]["main"]


def test_swapped_and_copied_parts_stay_connected(session):
    session("swap", id="feature", args={"kind": "table", "variant": "plain"})
    added = session("add", id="feature", args={"kind": "trend", "variant": "line", "data_from": "feature"})["selected"]
    session("rebind", edits=[NOON])
    source = read(session.path)
    assert data(source, "feature")[1]["series"][6]["value"] == data(source, added)[1]["series"][6]["value"] == 50.5
    assert not check.static(source)


def test_hand_edited_value_is_reported(session):
    values = {**data(read(METRO), "main")[1], "value": 7}
    source, _ = edit(read(METRO), "set_data", "main", values=values)
    assert "derived" in [f["rule"] for f in check.static(source) if f["part_id"] == "main"]


def test_hypothesis_reaches_every_part_but_is_never_saved(session):
    original = read(session.path)
    values = copy.deepcopy(session("part", id="feature")["values"])
    values["series"][6]["value"] = 50.5
    plan = [{"id": s["id"], "width": s["width"]} for s in layout.describe(Document(original))["slots"]]
    preview = session("layout-preview", plan=plan, hypothesis={"part_id": "feature", "values": values})["html"]
    assert data(preview, "main")[0]["value"] == "0"
    assert data(preview, "extra")[1]["points"][6]["y"] == 50.5
    assert read(session.path) == original


def test_nested_parts_are_both_recomputed():
    source = read(METRO)
    doc = Document(source)
    main, child = doc.parts["main"], doc.parts["second"]
    inner = doc.fragment(child)
    nested = source.replace(inner, "", 1)
    close = Document(nested).parts["main"].close
    nested = nested[:close] + inner + nested[close:]
    after, changed = tables.set_cells(nested, [{**NOON, "value": None}])
    assert {"main", "second"} <= set(changed)
    assert data(after, "main")[1]["value"] == 0 and data(after, "second")[1]["value"] == 6
    doc = Document(after)
    assert doc.parts["second"].parent is doc.parts["main"]


def test_public_table_edit_keeps_its_source(tmp_path):
    plan = load("metrology", "plan")
    origin = {"name": "공개 측정", "url": "https://example.org", "license": "CC0", "method": "시험용"}
    plan["tables"]["cd"]["source"] = origin
    plan = drafts.validate(plan)
    source = drafts.draft_page(plan, plan["drafts"][0])
    assert "공개 자료 · 공개 측정" in data(source, "feature")[0]["asof"]
    after, _ = tables.set_cells(source, [NOON])
    fields, values = data(after, "feature")
    assert values["user_modified"] and values["source"] == origin
    assert "공개 자료 기반 · 사용자 수정" in fields["asof"]


def test_previous_comparison_is_written_by_code(tmp_path):
    plan = load("metrology", "plan")
    main = plan["data"]["main"]
    main.update(name="최근 CD", unit="nm", compute={"table": "cd", "measure": {"op": "last", "col": "cd"}, "compare": "previous"})
    plan = drafts.validate(plan)
    source = drafts.draft_page(plan, plan["drafts"][0])
    assert data(source, "main")[0]["delta"] == "직전보다 -0.3nm"
    after, _ = tables.set_cells(source, [{**NOON, "row": 7, "value": 51.5}])
    assert data(after, "main")[0]["delta"] == "직전보다 +0.3nm"
    assert not [f for f in check.static(after) if f["rule"] == "stale"]


def test_editor_updates_linked_parts_and_detaches(page, make_server):
    srv, path = make_server(read(METRO))
    page.set_viewport_size({"width": 1360, "height": 900})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect
    page.locator('[data-part-id="feature"]').click(position={"x": 20, "y": 20})
    expect(page.locator(".data-formula")).to_contain_text("마지막 값(CD) · 시각별")
    page.get_by_label("7행 값", exact=True).fill("50.5")
    page.get_by_role("button", name="데이터 반영").click()
    expect(page.locator('[data-part-id="main"] [data-field="value"]')).to_have_text("0")
    expect(page.locator('[data-part-id="comparison"]')).to_contain_text("50.5")
    expect(page.locator(".toast")).to_contain_text("데이터를 반영했어요")
    expect(page.locator(".data-pill")).to_have_class("health-pill data-pill ok")

    page.locator('[data-part-id="main"]').click(position={"x": 20, "y": 20})
    page.get_by_label("현재 값", exact=True).fill("5")
    page.get_by_role("button", name="데이터 반영").click()
    expect(page.locator(".data-err")).to_contain_text("8개 행으로 계산한 값")
    expect(page.locator('[data-part-id="main"] [data-field="value"]')).to_have_text("0")
    page.get_by_role("button", name="이 부품만 따로 쓰기").click()
    expect(page.locator(".data-formula")).to_have_count(0)
    page.get_by_label("현재 값", exact=True).fill("5")
    page.get_by_role("button", name="데이터 반영").click()
    expect(page.locator('[data-part-id="main"] [data-field="value"]')).to_have_text("5")
    assert data(read(path), "main")[1]["detached"] == "main"


# --- 기록, 설계서, 프로젝트 ---

def test_history_keeps_one_copy_of_the_table_and_survives_reopening(session):
    for number in range(20):
        session("set_field", id="title", args={"field": "title", "value": f"제목 {number}"})
    session("rebind", edits=[NOON])
    stored = read(session.editor.journal)
    assert stored.count("시각별 측정 1회") == len(json.loads(stored)["tables"]) == 2
    reopened = editor.Editor(session.path)
    assert reopened.state["snapshots"] == session.editor.state["snapshots"]
    for _ in range(21):
        reopened.api("undo", {"version": digest(reopened.source)})
    assert read(session.path) == read(METRO)


def test_pending_save_with_a_table_recovers(session):
    after, _ = tables.set_cells(read(METRO), [NOON])
    state = session.editor.state
    pending = {**state, "index": 1, "labels": ["처음 상태", "원본 표 수정"], "snapshots": [state["snapshots"][0], after]}
    editor.save_json(session.editor.journal, editor.pack({**state, "pending": pending}))
    atomic(session.path, after)
    assert editor.Editor(session.path).state["index"] == 1


def test_spec_carries_table_and_formula_and_detects_changes(session):
    report = spec.write(session.path)
    text = read(session.path.parent / "설계서.md")
    assert "계산식 · 한계를 벗어난 행 수(CD) [한계 49~51]" in text
    assert "| 12:00 | 51.2 | 21.8 |" in text and "| 08:00 | 값 없음 | 21.2 |" in text
    assert report["source_data"] == tables.load(Document(read(session.path)))
    target = session.path.parent / "설계서.json"
    assert spec.verify(target, session.path)
    rebuilt = spec.rebuild(report)
    assert tables.load(Document(rebuilt)) == report["source_data"] and not tables.issues(Document(rebuilt))
    session("rebind", edits=[NOON])
    details = spec.verify_details(target, session.path)
    assert not details["ok"] and "main" in details["mismatches"] and details["layout_ok"]


def test_project_builds_from_a_table_and_keeps_editing(tmp_path):
    command = lambda *args: project.main(list(args), cwd=tmp_path)
    assert command("new", "계측") == 0
    folder = tmp_path / project.ROOT / "계측"
    plan = load("metrology", "plan")
    for item in plan["data"].values():
        del item["sample"]
    atomic(folder / "초안.json", json.dumps(plan, ensure_ascii=False))
    assert command("build", str(folder / "초안.json")) == 0
    assert command("choose", "1") == 0
    assert tables.main(["set", str(folder / "시안.html"), "cd", "7", "CD", "50.5"]) == 0
    assert data(read(folder / "시안.html"), "main")[0]["value"] == "0"
    assert tables.main(["set", str(folder / "시안.html"), "cd", "7", "CD", "오십"]) == 1
    assert command("confirm") == 0
    assert spec.verify(folder / "설계서.json", folder / "시안.html")


def test_drafts_without_a_table_behave_as_before():
    source = read(RETAIL)
    assert tables.load(Document(source)) is None and not tables.issues(Document(source))
    values = copy.deepcopy(data(source, "main")[1])
    values["value"] = 1
    assert tables.edit_data(source, "main", values=values)[0] == edit(source, "set_data", "main", values=copy.deepcopy(values))[0]
    with pytest.raises(ValueError, match="원본 표가 없어요"):
        tables.set_cells(source, [NOON])


def test_table_text_cannot_leave_its_script_block(session):
    plan = load("yield", "plan")
    plan["tables"]["bin"]["rows"][0][0] = "</script><img src=x onerror=alert(1)>"
    plan = drafts.validate(plan)
    source = drafts.draft_page(plan, plan["drafts"][0])
    doc = Document(source)
    assert not [n for n in doc.nodes if n.tag == "img"]
    assert tables.load(doc)["tables"]["bin"]["rows"][0][0].startswith("</script>")


# --- 가져오기 ---

def imported(text, **options):
    result, left_out = tables.from_text(text, "자료", **options)
    return [(c["name"], c["type"], c.get("unit")) for c in result["columns"]], result["rows"], left_out


def test_import_spreadsheet_paste_and_csv():
    columns, rows, _ = imported("시각\tCD(nm)\t비고\n06:00\t1,050.5\t정상\n07:00\t\t-\n")
    assert columns == [("시각", "time", None), ("CD", "number", "nm"), ("비고", "category", None)]
    assert rows == [["06:00", 1050.5, "정상"], ["07:00", None, None]]
    columns, rows, _ = imported('시장,금액,비중\n"서울, 강남",1200원,12%\n부산,-30원,8%')
    assert columns[1:] == [("금액", "number", "원"), ("비중", "number", "%")]
    assert rows == [["서울, 강남", 1200, 12], ["부산", -30, 8]]


def test_import_keeps_codes_years_and_decimals_apart():
    columns, rows, _ = imported("제품코드,연도,배율\n00123,2024,1.5\n00456,2025,2.3")
    assert [c[1] for c in columns] == ["category", "time", "number"]
    assert rows[0] == ["00123", "2024", 1.5]


def test_import_leaves_personal_columns_out_unless_asked():
    text = "고객명,이메일,월,금액\n홍길동,a@example.com,1월,10"
    columns, rows, left_out = imported(text)
    assert left_out == ["고객명", "이메일"] and rows == [["1월", 10]]
    assert "홍길동" not in json.dumps([columns, rows], ensure_ascii=False)
    assert imported(text, keep=["고객명"])[2] == ["이메일"]
    assert imported("제품명,고객 만족도,회원수,고객 수\n가,3,4,5")[2] == []
    assert imported("월,직원번호,담당자\n1월,17,김")[2] == ["직원번호", "담당자"]


def test_large_grid_is_refused_quickly():
    source = table([[f"a{i}", f"b{i}", 1] for i in range(2000)], col("a", "category"), col("b", "category"), col("v"))
    with pytest.raises(ValueError, match="2,500칸"):
        compute(source, shape="matrix", by="a", across="b", measure={"op": "sum", "col": "v"})


@pytest.mark.parametrize("text", ["", "제목만\n1", "가,가\n1,2", "가,나\n1", "가,나", "금액,이름표\n10원,가\n10달러,나"])
def test_import_rejects_unclear_tables(text):
    with pytest.raises(ValueError):
        tables.from_text(text, "자료")


def test_large_file_must_be_summarized(tmp_path, capsys):
    rows = "\n".join(f"{i % 3 + 1}월,{'서울' if i % 2 else '부산'},{'' if i == 0 else 1}" for i in range(6000))
    path = tmp_path / "판매.csv"
    path.write_bytes(("월,지역,금액(원)\n" + rows).encode("cp949"))
    options = ["--grain", "월과 지역별 합계", "--asof", "2026년 1~3월", "--out", str(tmp_path / "표.json")]
    assert tables.main(["import", str(path), *options]) == 1
    assert "2,000행" in capsys.readouterr().err
    assert tables.main(["import", str(path), *options, "--by", "월", "지역", "--sum", "금액"]) == 0
    result = json.loads(read(tmp_path / "표.json"))
    assert len(result["rows"]) == 6 and sum(r[2] for r in result["rows"]) == 5999
    assert sum(r[3] for r in result["rows"]) == 6000
    tables.check_table(result)
