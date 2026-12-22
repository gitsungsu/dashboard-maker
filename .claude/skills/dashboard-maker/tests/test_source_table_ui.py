"""Stage 2 tests covering all 11 acceptance criteria from docs/stage-2-brief.md."""
import copy
import json
import time
from pathlib import Path

import pytest

import check
import drafts
import editor
import layout
import parts
import spec
import tables
from htmldoc import Document, atomic, digest, read
from test_browser import page, playwright
from test_handoff_v4 import make_server
from test_semiconductor import ROOT, load

METRO = ROOT / "metrology" / "1.html"
YIELD = ROOT / "yield" / "1.html"
NON_TABLE_SAMPLE = ROOT.parent / "sample" / "draft.html"


def make_cross_plan():
    """Synthetic month × market cross table with a connected filter-bar and date-range."""
    rows = [
        ["2026-01", "영국", 100], ["2026-01", "독일", 20],
        ["2026-02", "영국", 110], ["2026-02", "독일", 30],
        ["2026-03", "영국", 120], ["2026-03", "독일", 50],
    ]
    base_parts = [
        {"id": "hdr", "kind": "header", "variant": "rule", "size": {"columns": 6, "rows": 1},
         "slot": "1행 1열", "data": None, "reason": "머리말"},
        {"id": "flt", "kind": "filter-bar", "variant": "controls", "size": {"columns": 3, "rows": 1},
         "slot": "2행 1열", "data": None, "control": {"table": "sales", "column": "market"}, "reason": "시장 필터"},
        {"id": "rng", "kind": "date-range", "variant": "dates", "size": {"columns": 3, "rows": 1},
         "slot": "2행 4열", "data": None, "control": {"table": "sales", "column": "month"}, "reason": "기간 선택"},
        {"id": "total", "kind": "kpi", "variant": "basic", "size": {"columns": 2, "rows": 1},
         "slot": "3행 1열", "data": "total", "reason": "합계"},
        {"id": "trend", "kind": "trend", "variant": "line", "size": {"columns": 4, "rows": 1},
         "slot": "3행 3열", "data": "monthly", "reason": "월별 추세"},
        {"id": "rank", "kind": "bar-rank", "variant": "rank-bar", "size": {"columns": 6, "rows": 1},
         "slot": "4행 1열", "data": "by_market", "reason": "시장 순위"},
    ]
    p2 = copy.deepcopy(base_parts)
    p2[3], p2[5] = p2[5], p2[3]
    p2[3]["size"]["columns"], p2[3]["size"]["rows"] = 6, 2
    p2[4]["size"]["columns"], p2[5]["size"]["columns"] = 3, 3
    p3 = copy.deepcopy(base_parts)
    p3[0]["size"]["columns"] = 4
    p3[1]["size"]["columns"], p3[2]["size"]["columns"] = 2, 2
    p3[3], p3[4] = p3[4], p3[3]
    p3[3]["size"]["columns"], p3[3]["size"]["rows"] = 4, 2
    p3[4]["size"]["columns"], p3[5]["size"]["columns"] = 2, 2
    return {
        "name": "월×시장 합성 매출",
        "purpose": "시장별·월별 매출 확인",
        "viewer": "분석가",
        "screen": "PC",
        "direction": {"product": "매출 확인", "character": "담백", "world": "합성", "moments": "합계", "signature": "단위 표시"},
        "tables": {
            "sales": {
                "name": "판매",
                "grain": "월과 시장별 합계",
                "asof": "2026-01~2026-03",
                "columns": [
                    {"key": "month", "name": "월", "type": "time"},
                    {"key": "market", "name": "시장", "type": "category"},
                    {"key": "amount", "name": "매출", "type": "number", "unit": "원"},
                ],
                "rows": rows,
            }
        },
        "data": {
            "total": {"name": "전체 매출", "unit": "원", "shape": "single", "target": None,
                      "compute": {"table": "sales", "measure": {"op": "sum", "col": "amount"}}},
            "monthly": {"name": "월별 매출", "unit": "원", "shape": "series", "target": None,
                        "compute": {"table": "sales", "by": "month", "measure": {"op": "sum", "col": "amount"}}},
            "by_market": {"name": "시장별 매출", "unit": "원", "shape": "series", "target": None,
                          "compute": {"table": "sales", "by": "market", "measure": {"op": "sum", "col": "amount"}}},
        },
        "drafts": [
            {"name": "A", "layout": "numbers", "mood": "cool", "density": "standard",
             "difference": "기본", "good": "요약", "tradeoff": "없음", "parts": base_parts},
            {"name": "B", "layout": "issues", "mood": "warm", "density": "compact",
             "difference": "추세 우선", "good": "추세", "tradeoff": "없음", "parts": p2},
            {"name": "C", "layout": "wall", "mood": "ink", "density": "airy",
             "difference": "순위 우선", "good": "순위", "tradeoff": "없음", "parts": p3},
        ],
    }


def make_cross_html():
    plan = drafts.validate(make_cross_plan())
    return drafts.draft_page(plan, plan["drafts"][0])


# --- Criterion 1 & 2: Source table drawer edit, validation, blank/0, undo ---
def test_source_table_edit_validation_and_undo(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_drawer.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    # Starts collapsed, button visible on drafts with tables
    expect(page.locator(".wb-table-btn")).to_be_visible()
    expect(page.locator(".source-drawer")).to_be_hidden()

    # Selecting main updates button badge WITHOUT auto-opening drawer
    page.locator('[data-part-id="main"] h2').click()
    expect(page.locator(".wb-table-btn")).to_contain_text("8행 사용")
    expect(page.locator(".source-drawer")).to_be_hidden()

    # Open drawer and verify traced rows + non-color badge
    page.locator(".wb-table-btn").click()
    expect(page.locator(".source-drawer")).to_be_visible()
    expect(page.locator(".st-traced")).to_have_count(8)
    expect(page.locator(".st-badge").first).to_have_text("사용")

    # Edit row 7 (index 6, 12:00) CD cell with invalid text -> rejected, input preserved
    cell_6 = page.locator('td[data-table="cd"][data-row="6"][data-col="cd"]')
    cell_6.click()
    inp = page.locator(".st-input")
    inp.fill("오십")
    inp.press("Enter")
    expect(page.locator(".st-err")).to_be_visible()
    expect(inp).to_have_value("오십")
    assert read(path) == original

    # Esc cancels without saving
    inp.press("Escape")
    expect(page.locator(".st-input")).to_have_count(0)
    assert read(path) == original

    # Same value -> 0 requests, no edit marker
    rebind_requests = []

    def on_rebind_req(req):
        if "/api/rebind" in req.url:
            rebind_requests.append(req.url)

    page.on("request", on_rebind_req)
    try:
        cell_6.click()
        page.locator(".st-input").fill("51.2")
        page.locator(".st-input").press("Enter")
        expect(page.locator(".st-input")).to_have_count(0)
        page.wait_for_timeout(150)
        expect(page.locator(".st-edited")).to_have_count(0)
        assert len(rebind_requests) == 0, f"Expected 0 rebind requests for unchanged value, got {rebind_requests}"
        assert read(path) == original

        # Change 12:00 CD to 50.5 -> main=0, trend/table/scatter all 50.5, 1 Undo restores exact bytes
        cell_6.click()
        page.locator(".st-input").fill("50.5")
        page.locator(".st-input").press("Enter")
        expect(page.locator('[data-part-id="main"] [data-field="value"]')).to_have_text("0")
        assert len(rebind_requests) == 1, f"Expected 1 rebind request after edit, got {rebind_requests}"
    finally:
        page.remove_listener("request", on_rebind_req)
    expect(page.locator('[data-part-id="comparison"]')).to_contain_text("50.5")
    doc = Document(read(path))
    assert parts.data(doc, doc.parts["feature"])[1]["series"][6]["value"] == 50.5
    assert parts.data(doc, doc.parts["extra"])[1]["points"][6]["y"] == 50.5
    expect(page.locator(".st-edited")).to_have_count(1)
    expect(page.locator(".st-revert")).to_be_visible()

    # Blank -> null (결측)
    cell_6.click()
    page.locator(".st-input").fill("")
    page.locator(".st-input").press("Enter")
    expect(page.locator('[data-part-id="second"] [data-field="value"]')).to_have_text("6")

    # 0 -> 0 (NOT null!)
    cell_6.click()
    page.locator(".st-input").fill("0")
    page.locator(".st-input").press("Enter")
    expect(page.locator('[data-part-id="second"] [data-field="value"]')).to_have_text("7")
    expect(page.locator('[data-part-id="main"] [data-field="value"]')).to_have_text("1")

    # Undo 3 times restores exact original bytes
    for _ in range(3):
        page.locator(".wb-undo").click()
        page.wait_for_timeout(180)
    assert read(path) == original


# --- Criterion 3: Keyboard-only flow ---
def test_source_table_keyboard_only_flow(page, make_server):
    srv, path = make_server(read(METRO), "cd_kbd.html")
    original = read(path)
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".wb-table-btn").focus()
    page.keyboard.press("Enter")
    expect(page.locator(".source-drawer")).to_be_visible()
    expect(page.locator('td[data-row="0"][data-col-idx="0"]')).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    expect(page.locator('td[data-row="1"][data-col-idx="1"]')).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".st-input")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(".st-input")).to_have_count(0)
    expect(page.locator('td[data-row="1"][data-col-idx="1"]')).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(".source-drawer")).to_be_hidden()
    expect(page.locator(".wb-table-btn")).to_be_focused()
    assert read(path) == original


# --- Criterion 4 & 6 (Traps 1–4): Live cross-table filter ---
def test_live_filter_cross_table_and_all_four_traps(page, make_server):
    source = make_cross_html()
    srv, path = make_server(source, "cross_filter.html")
    original = read(path)
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    # Trap 4: clicking connected <select> directly works without being swallowed by overlay
    sel = page.locator('select[data-filter-column="market"]')
    expect(sel).to_be_visible()
    sel.select_option("독일")
    expect(page.locator(".filter-banner")).to_contain_text("시장 독일만 보는 중")
    expect(page.locator('[data-part-id="total"] [data-field="value"]')).to_have_text("100")
    expect(page.locator('[data-part-id="trend"]')).to_contain_text("50")
    # File bytes and undo history MUST remain untouched during filter view
    assert read(path) == original
    assert page.locator(".wb-step").inner_text() == "1/1"

    # Clicking filter card heading (outside <select>) still selects the card
    page.locator('[data-part-id="flt"] h2').click()
    expect(page.locator(".panel h2")).to_contain_text("필터 바")

    # Turning filter off restores original total (430)
    page.locator(".filter-banner button").click()
    expect(page.locator(".filter-banner")).to_be_hidden()
    expect(page.locator('[data-part-id="total"] [data-field="value"]')).to_have_text("430")
    assert read(path) == original


def test_filter_traps_backend_unit():
    # Trap 1: Public data filtered does NOT mark user_modified
    plan = make_cross_plan()
    origin = {"name": "합성 공개", "url": "https://example.org", "license": "CC0", "method": "시험"}
    plan["tables"]["sales"]["source"] = origin
    plan = drafts.validate(plan)
    src = drafts.draft_page(plan, plan["drafts"][0])
    res = tables.view(src, [{"table": "sales", "column": "market", "in": ["독일"]}])
    assert "user_modified" not in res["parts"]["total"]
    assert "사용자 수정" not in res["parts"]["total"]

    # Trap 2: Hand-written delta hidden during filter view
    src_delta = src.replace('<span class="dm-delta" data-field="delta"></span>',
                            '<span class="dm-delta" data-field="delta">직전보다 +2%</span>')
    res2 = tables.view(src_delta, [{"table": "sales", "column": "market", "in": ["독일"]}])
    assert "직전보다 +2%" not in res2["parts"]["total"]

    # Trap 3: 0 matching rows shows "해당 자료 없음", never "0"
    res3 = tables.view(src, [{"table": "sales", "column": "market", "in": ["없는나라"]}])
    assert "해당 자료 없음" in res3["parts"]["total"]
    assert "해당 자료 없음" in res3["parts"]["trend"]

    # Spec records connected filter metadata & check catches broken filter target
    s_doc = spec.collect(Path("dummy.html"), src)
    assert "필터 · 표 ‘판매’의 시장 열" in spec.markdown(s_doc)
    broken = src.replace('&quot;column&quot;:&quot;market&quot;', '&quot;column&quot;:&quot;missing_col&quot;')
    assert broken != src
    assert [f for f in check.static(broken) if f["rule"] == "contract"]


# --- Criterion 5: Skipped filter on yield & ratio-of-sums ---
def test_yield_skipped_filter_and_ratio_of_sums():
    source = read(YIELD)
    connected, _ = tables.connect_control(source, "main", "wafer", "wafer") if False else (source, None)
    res = tables.view(source, [{"table": "wafer", "column": "wafer", "in": ["W01", "W02"]}])
    # main & comparison use wafer table; second (bin) & feature (zone) do not have wafer column
    assert "main" in res["parts"]
    assert "extra" in res["skipped"] and "웨이퍼 필터 적용 안 됨" in res["skipped"]["extra"]
    assert "feature" in res["skipped"]
    # Ratio of sums for W01 (490/500) + W02 (485/500) = 975/1000 = 97.5%
    w_doc = Document(res["parts"]["main"])
    assert parts.data(w_doc, w_doc.parts["main"])[1]["value"] == 97.5


# --- Criterion 7: Table-cell hypothesis in layout-preview never persisted ---
def test_table_cell_hypothesis_in_mix_browser(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_hyp.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".idea").nth(1).click()
    page.locator(".whatif-box summary").click()
    expect(page.locator(".whatif-box summary")).to_contain_text("원본 표")
    page.get_by_label("가정 실험 행").select_option("6")  # 7행 · 12:00
    page.get_by_label("가정 칸 값").fill("50.5")
    page.get_by_label("가정 칸 값").press("Tab")
    expect(page.locator(".whatif-banner")).to_contain_text("가정 실험 중")
    expect(page.locator(".whatif-banner")).to_contain_text("연결 부품")
    if page.locator(".accept").is_enabled():
        page.locator(".accept").click()
        expect(page.locator(".toast")).to_contain_text("가정 실험 값은 저장하지 않고")
    # Stored table cell 12:00 CD MUST still be 51.2
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][6][1] == 51.2


# --- Criterion 8: Selection race fix (Step E) ---
def test_selection_race_keeps_latest_click(page, make_server):
    srv, path = make_server(read(METRO), "cd_race.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    # Delay /api/rebind slightly so we can click another part while save is in flight
    def slow_part(route):
        time.sleep(0.15)
        route.continue_()
    page.route("**/api/rebind", slow_part)
    page.locator(".wb-table-btn").click()
    page.locator('td[data-table="cd"][data-row="6"][data-col="cd"]').click()
    page.locator(".st-input").fill("50.5")
    page.locator(".st-input").press("Enter")
    # Immediately click "second" card while rebind is still in flight
    page.locator('[data-part-id="second"] h2').click()
    expect(page.locator(".panel h2")).to_contain_text("유효 측정")
    page.wait_for_timeout(450)
    expect(page.locator(".panel h2")).to_contain_text("유효 측정")


# --- Criterion 9: Responsive 390/768/1360 light & dark ---
@pytest.mark.parametrize("width,scheme", [(1360, "light"), (1360, "dark"), (768, "light"), (390, "light"), (390, "dark")])
def test_source_table_drawer_responsive(page, make_server, width, scheme):
    srv, _ = make_server(read(METRO), f"cd_{width}_{scheme}.html")
    page.set_viewport_size({"width": width, "height": 840})
    page.emulate_media(color_scheme=scheme)
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect
    if width >= 700:
        page.locator(".wb-table-btn").click()
    else:
        page.locator(".ideas .quick-table-btn").click()
    expect(page.locator(".source-drawer")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    box = page.locator(".source-drawer").bounding_box()
    assert box["height"] <= 840 * 0.42
    assert box["y"] + box["height"] <= 840


# --- Criterion 10: Non-table draft hides button & existing parts re-render identically ---
def test_non_table_draft_hides_table_button(page, make_server):
    srv, _ = make_server(read(NON_TABLE_SAMPLE), "sample_no_table.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    playwright.expect(page.locator(".wb-table-btn")).to_be_hidden()


def test_shipped_drafts_rerender_identically():
    assets = Path(__file__).resolve().parents[1] / "assets"
    plans = [assets / "sample" / "장비 상태 계획.json", *sorted((assets / "examples").glob("*/plan.json")),
             *sorted((assets / "semiconductor").glob("*/plan.json"))]
    total_parts = 0
    for p in plans:
        plan = json.loads(read(p))
        for i, design in enumerate(plan["drafts"], 1):
            html_path = p.parent / f"{i}.html"
            if not html_path.is_file():
                continue
            saved = read(html_path)
            rebuilt = drafts.draft_page(plan, design)
            assert rebuilt == saved, f"Changed HTML in {html_path}"
            total_parts += len(Document(saved).parts)
    total_parts += len(Document(read(NON_TABLE_SAMPLE)).parts)
    assert total_parts == 214


# --- Criterion 11: Performance (< 0.3s server-side rebind and view) ---
def test_rebind_and_view_under_300ms(tmp_path):
    path = tmp_path / "cd_perf.html"
    atomic(path, read(METRO))
    inst = editor.Editor(path)
    t0 = time.perf_counter()
    inst.api("rebind", {"version": digest(inst.source), "edits": [{"table": "cd", "row": 6, "col": "cd", "value": 50.5}]})
    rebind_sec = time.perf_counter() - t0
    assert rebind_sec < 0.3, f"rebind took {rebind_sec:.3f}s"

    t1 = time.perf_counter()
    inst.api("view", {"version": digest(inst.source), "filters": [{"table": "cd", "column": "time", "in": ["06:00", "07:00"]}]})
    view_sec = time.perf_counter() - t1
    assert view_sec < 0.3, f"view took {view_sec:.3f}s"


# =====================================================================
# Stage 2 Fixes Reproduction Tests (docs/stage-2-fixes.md #1–#8)
# =====================================================================

# --- Fix #1: Sequential filter changes & stale response race ---
def test_filter_sequential_changes_and_race(page, make_server):
    source = make_cross_html()
    srv, path = make_server(source, "cross_seq_filter.html")
    original = read(path)
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    market = page.locator('select[data-filter-column="market"]')
    start = page.locator('select[data-filter-role="start"]')
    end = page.locator('select[data-filter-role="end"]')
    total = page.locator('[data-part-id="total"] [data-field="value"]')
    banner = page.locator(".filter-banner")

    # Step 1: 시장 = 독일 -> 100
    market.select_option("독일")
    expect(total).to_have_text("100")
    expect(market).to_have_value("독일")
    expect(banner).to_contain_text("시장 독일")

    # Step 2: 시장 = 영국 -> 330 (select must stay 영국)
    market.select_option("영국")
    expect(total).to_have_text("330")
    expect(market).to_have_value("영국")
    expect(banner).to_contain_text("시장 영국")

    # Step 3: 시작 = 2026-02 -> 230 (110 + 120), both selects retained
    start.select_option("2026-02")
    expect(total).to_have_text("230")
    expect(market).to_have_value("영국")
    expect(start).to_have_value("2026-02")
    expect(banner).to_contain_text("시장 영국")
    expect(banner).to_contain_text("2026-02~2026-03")

    # Step 4: reset market to 전체 -> start stays 2026-02, total = 310 (110+30+120+50)
    market.select_option("")
    expect(total).to_have_text("310")
    expect(market).to_have_value("")
    expect(start).to_have_value("2026-02")
    expect(banner).to_contain_text("2026-02~2026-03")
    expect(banner).not_to_contain_text("시장")

    # Reset back before race check
    banner.locator("button").click()
    expect(total).to_have_text("430")

    # Step 5: slow response for 독일 must not overwrite newer 영국
    def slow_germany(route):
        body = route.request.post_data or ""
        if "독일" in body:
            time.sleep(0.35)
        route.continue_()

    page.route("**/api/view", slow_germany)
    try:
        market.select_option("독일")
        page.wait_for_timeout(30)
        market.select_option("영국")
        page.wait_for_timeout(550)
        expect(market).to_have_value("영국")
        expect(banner).to_contain_text("시장 영국")
        expect(total).to_have_text("330")
    finally:
        page.unroute("**/api/view", slow_germany)

    # Step 6: turning filter off resets all selects and restores original screen
    banner.locator("button").click()
    expect(banner).to_be_hidden()
    expect(market).to_have_value("")
    expect(start).to_have_value("2026-01")
    expect(end).to_have_value("2026-03")
    expect(total).to_have_text("430")
    assert read(path) == original


# --- Fix #2: Consecutive cell edits at 4 speeds + mid-typing render + failed save ---
@pytest.mark.parametrize("interval_ms", [0, 250, 600, 1500])
def test_source_table_consecutive_cell_edits_all_speeds(page, make_server, interval_ms):
    original = read(METRO)
    srv, path = make_server(original, f"cd_seq_{interval_ms}.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".wb-table-btn").click()
    expect(page.locator(".source-drawer")).to_be_visible()

    cell_0 = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"]')
    cell_1 = page.locator('td[data-table="cd"][data-row="1"][data-col="cd"]')

    cell_0.click(delay=30)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.4", delay=20)
    if interval_ms > 0:
        page.wait_for_timeout(interval_ms)
    cell_1.click(delay=30)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.7", delay=20)
    page.keyboard.press("Enter")

    expect(page.locator(".st-edited")).to_have_count(2)
    rows = tables.load(Document(read(path)))["tables"]["cd"]["rows"]
    assert rows[0][1] == 50.4
    assert rows[1][1] == 50.7

    # Undo twice restores exact original file
    page.locator(".wb-undo").click()
    expect(page.locator(".wb-step")).to_have_text("2/3")
    page.locator(".wb-undo").click()
    expect(page.locator(".wb-step")).to_have_text("1/3")
    assert read(path) == original


def test_source_table_rerender_preserves_active_input(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_rerender_preserve.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    calls = {"n": 0}

    def delay_first(route):
        calls["n"] += 1
        if calls["n"] == 1:
            time.sleep(0.25)
        route.continue_()

    page.route("**/api/rebind", delay_first)
    try:
        page.locator(".wb-table-btn").click()
        cell_0 = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"]')
        cell_1 = page.locator('td[data-table="cd"][data-row="1"][data-col="cd"]')
        cell_0.click(delay=20)
        page.keyboard.press("Control+a")
        page.keyboard.type("50.4", delay=15)
        cell_1.click(delay=20)
        page.keyboard.press("Control+a")
        page.keyboard.type("50.", delay=15)
        # Wait long enough for first rebind to finish and trigger reload/render mid-typing
        page.wait_for_timeout(450)
        inp = page.locator('td[data-table="cd"][data-row="1"][data-col="cd"] .st-input')
        expect(inp).to_be_focused()
        expect(inp).to_have_value("50.")
        page.keyboard.type("7", delay=15)
        page.keyboard.press("Enter")
        expect(page.locator(".st-edited")).to_have_count(2)
        rows = tables.load(Document(read(path)))["tables"]["cd"]["rows"]
        assert rows[0][1] == 50.4
        assert rows[1][1] == 50.7
    finally:
        page.unroute("**/api/rebind", delay_first)


def test_source_table_failed_save_preserves_input(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_failed_save.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    def fail_rebind(route):
        route.fulfill(
            status=400,
            content_type="application/json",
            body=json.dumps({"error": "저장 실패 시험"}, ensure_ascii=False),
        )

    page.route("**/api/rebind", fail_rebind)
    try:
        page.locator(".wb-table-btn").click()
        cell_0 = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"]')
        cell_0.click(delay=20)
        page.keyboard.press("Control+a")
        page.keyboard.type("50.9", delay=15)
        page.keyboard.press("Enter")
        inp = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"] .st-input')
        expect(inp).to_have_value("50.9")
        expect(page.locator('td[data-table="cd"][data-row="0"][data-col="cd"] .st-err')).to_contain_text("저장 실패 시험")
        assert read(path) == original
    finally:
        page.unroute("**/api/rebind", fail_rebind)


# --- Fix #3: Strict number parsing in source table & single-field panel ---
def test_strict_number_parsing_table_and_panel(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_strict_num.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".wb-table-btn").click()
    cell_6 = page.locator('td[data-table="cd"][data-row="6"][data-col="cd"]')
    for bad in ("51,2", "0x10", "1,2,3"):
        cell_6.click(delay=20)
        page.keyboard.press("Control+a")
        page.keyboard.type(bad, delay=15)
        page.keyboard.press("Enter")
        expect(page.locator(".st-err")).to_be_visible()
        expect(page.locator(".st-input")).to_have_value(bad)
        assert read(path) == original
        page.keyboard.press("Escape")

    cell_6.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("1,050.5", delay=15)
    page.keyboard.press("Enter")
    expect(page.locator(".st-edited")).to_have_count(1)
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][6][1] == 1050.5

    # Panel commitSingleField path on a non-table single KPI draft
    sample_orig = read(NON_TABLE_SAMPLE)
    srv2, path2 = make_server(sample_orig, "sample_strict_num.html")
    page.goto(srv2.origin + "/?token=" + srv2.token)
    kpi_node = page.locator('[data-part="kpi"][data-part-id]').first
    kpi_id = kpi_node.get_attribute("data-part-id")
    kpi_node.click()
    val_input = page.locator('.panel section[data-sec="style"] label:has-text("값") input').first
    expect(val_input).to_be_visible()

    for bad in ("51,2", "0x10"):
        val_input.fill(bad)
        val_input.dispatch_event("change")
        expect(page.locator(".toast")).to_contain_text("숫자")
        assert read(path2) == sample_orig

    val_input.fill("1,050.5")
    val_input.dispatch_event("change")
    page.wait_for_timeout(200)
    doc2 = Document(read(path2))
    assert parts.data(doc2, doc2.parts[kpi_id])[1]["value"] == 1050.5


# --- Fix #4: Keyboard flow after Enter + Ctrl+Z / Ctrl+Y with drawer open ---
def test_source_table_keyboard_flow_and_undo_while_open(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_kbd_flow.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".wb-table-btn").focus()
    page.keyboard.press("Enter")
    expect(page.locator(".source-drawer")).to_be_visible()
    expect(page.locator('td[data-row="0"][data-col-idx="0"]')).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(page.locator('td[data-row="0"][data-col-idx="1"]')).to_be_focused()

    # Edit row 0 CD -> Enter -> focus must return to (0, 1)
    page.keyboard.press("Enter")
    page.keyboard.press("Control+a")
    page.keyboard.type("50.4", delay=15)
    page.keyboard.press("Enter")
    expect(page.locator(".st-edited")).to_have_count(1)
    expect(page.locator('td[data-row="0"][data-col-idx="1"]')).to_be_focused()

    # ArrowDown -> (1, 1) -> Enter -> edit -> Enter -> focus returns to (1, 1)
    page.keyboard.press("ArrowDown")
    expect(page.locator('td[data-row="1"][data-col-idx="1"]')).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("Control+a")
    page.keyboard.type("50.7", delay=15)
    page.keyboard.press("Enter")
    expect(page.locator(".st-edited")).to_have_count(2)
    expect(page.locator('td[data-row="1"][data-col-idx="1"]')).to_be_focused()

    rows = tables.load(Document(read(path)))["tables"]["cd"]["rows"]
    assert rows[0][1] == 50.4 and rows[1][1] == 50.7

    # Ctrl+Z / Ctrl+Y work while drawer stays open
    page.keyboard.press("Control+z")
    expect(page.locator(".source-drawer")).to_be_visible()
    expect(page.locator(".st-edited")).to_have_count(1)
    rows = tables.load(Document(read(path)))["tables"]["cd"]["rows"]
    assert rows[0][1] == 50.4 and rows[1][1] == 50.0

    page.keyboard.press("Control+y")
    expect(page.locator(".source-drawer")).to_be_visible()
    expect(page.locator(".st-edited")).to_have_count(2)
    rows = tables.load(Document(read(path)))["tables"]["cd"]["rows"]
    assert rows[1][1] == 50.7

    page.keyboard.press("Control+z")
    expect(page.locator(".st-edited")).to_have_count(1)
    page.keyboard.press("Control+z")
    expect(page.locator(".st-edited")).to_have_count(0)
    expect(page.locator(".source-drawer")).to_be_visible()
    assert read(path) == original

    # While editing an input, Ctrl+Z must keep the input open (native text undo)
    page.keyboard.press("Enter")
    expect(page.locator(".st-input")).to_be_focused()
    page.keyboard.type("99", delay=15)
    page.keyboard.press("Control+z")
    expect(page.locator(".st-input")).to_have_count(1)
    assert read(path) == original


# --- Fix #5: Detached & unbound data parts show "필터 적용 안 됨" ---
def test_filter_skipped_notice_for_detached_and_unbound_parts(page, make_server):
    base = make_cross_html()
    manual = parts.render(
        "kpi", "basic",
        part_id="manual_kpi",
        name="수동 지표",
        slot="5행 1열",
        style="grid-column:span 2",
        fields={"title": "수동 지표", "value": "77", "unit": "건", "delta": "", "asof": "수동 입력"},
        values={"value": 77, "unit": "건"},
    )
    source = base.replace("</main>", manual + "</main>", 1)
    assert source != base
    srv, _ = make_server(source, "cross_skipped.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    # Detach rank (시장별 매출)
    page.locator('[data-part-id="rank"] h2').click()
    page.locator(".data-detach").click()
    expect(page.locator(".toast")).to_contain_text("연결을 끊었어요")

    # Apply 시장 = 독일
    page.locator('select[data-filter-column="market"]').select_option("독일")
    expect(page.locator('[data-part-id="total"] [data-field="value"]')).to_have_text("100")
    expect(page.locator('[data-part-id="rank"] .dm-filter-note')).to_contain_text("시장 필터 적용 안 됨")
    expect(page.locator('[data-part-id="manual_kpi"] .dm-filter-note')).to_contain_text("시장 필터 적용 안 됨")
    # Non-data parts must NOT show the notice
    expect(page.locator('[data-part-id="hdr"] .dm-filter-note')).to_have_count(0)
    expect(page.locator('[data-part-id="flt"] .dm-filter-note')).to_have_count(0)
    expect(page.locator('[data-part-id="rng"] .dm-filter-note')).to_have_count(0)


# --- Fix #6: Turning off editor clears active filter ---
def test_editor_toggle_off_clears_active_filter(page, make_server):
    source = make_cross_html()
    srv, path = make_server(source, "cross_toggle_off.html")
    original = read(path)
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    market = page.locator('select[data-filter-column="market"]')
    total = page.locator('[data-part-id="total"] [data-field="value"]')

    market.select_option("독일")
    expect(total).to_have_text("100")
    expect(page.locator(".filter-banner")).to_be_visible()

    page.locator(".toggle").click()
    expect(page.locator(".filter-banner")).to_be_hidden()
    expect(total).to_have_text("430")
    expect(market).to_have_value("")
    expect(page.locator("[data-dm-view-note]")).to_have_count(0)
    assert read(path) == original


# --- Fix #7: Invalid input stays on cell when clicking another cell ---
def test_source_table_invalid_input_stays_on_cell_when_clicking_another(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_invalid_stay.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".wb-table-btn").click()
    cell_6 = page.locator('td[data-table="cd"][data-row="6"][data-col="cd"]')
    cell_5 = page.locator('td[data-table="cd"][data-row="5"][data-col="cd"]')

    cell_6.click(delay=30)
    page.keyboard.press("Control+a")
    page.keyboard.type("오십", delay=20)
    cell_5.click(delay=30)

    expect(cell_6.locator(".st-input")).to_have_count(1)
    expect(cell_6.locator(".st-input")).to_have_value("오십")
    expect(cell_6.locator(".st-err")).to_be_visible()
    expect(cell_5.locator(".st-input")).to_have_count(0)
    assert read(path) == original


# --- Fix #8: What-if table hypothesis allows selecting rows beyond 200 ---
def test_whatif_table_allows_rows_beyond_200(page, make_server):
    from datetime import date, timedelta
    start_day = date(2026, 1, 1)
    plan = make_cross_plan()
    plan["tables"]["sales"]["rows"] = [
        [(start_day + timedelta(days=i)).isoformat(), "영국" if i % 2 == 0 else "독일", 500 if i == 249 else 10]
        for i in range(250)
    ]
    plan = drafts.validate(plan)
    source = drafts.draft_page(plan, plan["drafts"][0])
    srv, path = make_server(source, "cross_250rows.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".idea").nth(1).click()
    page.locator(".whatif-box summary").click()
    expect(page.locator(".whatif-box")).to_contain_text("250")

    row_num = page.get_by_label("행 번호 바로 이동")
    row_num.fill("250")
    row_num.press("Enter")

    expect(page.get_by_label("가정 실험 행")).to_have_value("249")
    expect(page.get_by_label("가정 칸 값")).to_have_value("500")

    page.get_by_label("가정 칸 값").fill("999")
    page.get_by_label("가정 칸 값").press("Tab")
    expect(page.locator(".whatif-banner")).to_contain_text("가정 실험 중")
    assert tables.load(Document(read(path)))["tables"]["sales"]["rows"][249][2] == 500


# =====================================================================
# Stage 2 Round 2 Fixes Reproduction Tests (docs/stage-2-fixes.md A, B, C)
# =====================================================================

# --- Fix A: Long-press clicks (0, 30, 90, 200, 400ms) ---
@pytest.mark.parametrize("hold_ms", [0, 30, 90, 200, 400])
def test_source_table_long_press_cell_edits(page, make_server, hold_ms):
    original = read(METRO)
    srv, path = make_server(original, f"cd_hold_{hold_ms}.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".wb-table-btn").click()
    expect(page.locator(".source-drawer")).to_be_visible()

    cell_0 = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"]')
    cell_1 = page.locator('td[data-table="cd"][data-row="1"][data-col="cd"]')

    cell_0.click(delay=30)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.4", delay=15)

    cell_1.click(delay=hold_ms)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.7", delay=15)
    page.keyboard.press("Enter")

    expect(page.locator(".st-edited")).to_have_count(2)
    rows = tables.load(Document(read(path)))["tables"]["cd"]["rows"]
    assert rows[0][1] == 50.4
    assert rows[1][1] == 50.7

    page.locator(".wb-undo").click()
    expect(page.locator(".wb-step")).to_have_text("2/3")
    page.locator(".wb-undo").click()
    expect(page.locator(".wb-step")).to_have_text("1/3")
    assert read(path) == original


def test_source_table_long_press_buttons_and_outside_release(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_hold_btns.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    cell_0 = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"]')
    cell_1 = page.locator('td[data-table="cd"][data-row="1"][data-col="cd"]')
    cell_2 = page.locator('td[data-table="cd"][data-row="2"][data-col="cd"]')
    cell_3 = page.locator('td[data-table="cd"][data-row="3"][data-col="cd"]')
    cell_4 = page.locator('td[data-table="cd"][data-row="4"][data-col="cd"]')

    # 닫기 with 90ms hold while editing cell_0
    page.locator(".wb-table-btn").click()
    cell_0.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.4", delay=15)
    page.locator(".st-close").click(delay=90)
    expect(page.locator(".source-drawer")).to_be_hidden()
    expect(page.locator(".wb-step")).to_have_text("2/2")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][0][1] == 50.4

    # 닫기 with 200ms hold while editing cell_1
    page.locator(".wb-table-btn").click()
    cell_1.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.7", delay=15)
    page.locator(".st-close").click(delay=200)
    expect(page.locator(".source-drawer")).to_be_hidden()
    expect(page.locator(".wb-step")).to_have_text("3/3")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][1][1] == 50.7

    # 되돌리기 on another cell with 90ms and 200ms hold while editing
    page.locator(".wb-table-btn").click()
    cell_2.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.2", delay=15)
    cell_0.locator(".st-revert").click(delay=90)
    expect(cell_0).not_to_have_class("st-edited")
    expect(cell_0.locator(".st-revert")).to_have_count(0)
    expect(cell_2).to_contain_text("50.2")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][2][1] == 50.2

    cell_3.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.6", delay=15)
    cell_1.locator(".st-revert").click(delay=200)
    expect(cell_1).not_to_have_class("st-edited")
    expect(cell_1.locator(".st-revert")).to_have_count(0)
    expect(cell_3).to_contain_text("50.6")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][3][1] == 50.6

    # Press inside drawer, release outside drawer -> drawer still updates afterward
    cell_0.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.8", delay=15)
    box = cell_4.bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(180)
    page.mouse.move(20, 20)
    page.mouse.up()
    expect(cell_0).to_contain_text("50.8")
    expect(cell_0).to_contain_text("수정됨")


# --- Fix B: Closing drawer or turning off editor commits or blocks edit ---
def test_source_table_close_and_toggle_off_commit_or_block_edit(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_close_commit.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    cell_0 = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"]')
    cell_1 = page.locator('td[data-table="cd"][data-row="1"][data-col="cd"]')

    # Valid edit + 0ms 닫기 -> drawer closes AND edit is saved
    page.locator(".wb-table-btn").click()
    cell_0.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.4", delay=15)
    page.locator(".st-close").click(delay=0)
    expect(page.locator(".source-drawer")).to_be_hidden()
    expect(page.locator(".wb-step")).to_have_text("2/2")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][0][1] == 50.4

    # Invalid edit + 0ms 닫기 -> stays open with error & input preserved
    page.locator(".wb-table-btn").click()
    cell_1.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("오십", delay=15)
    page.locator(".st-close").click(delay=0)
    expect(page.locator(".source-drawer")).to_be_visible()
    expect(cell_1.locator(".st-input")).to_have_value("오십")
    expect(cell_1.locator(".st-err")).to_be_visible()

    # Invalid edit + 0ms 에디터 끄기 -> editor stays on, drawer stays visible
    page.locator(".toggle").click(delay=0)
    expect(page.locator(".toggle")).to_have_text("에디터 끄기")
    expect(page.locator(".source-drawer")).to_be_visible()
    expect(cell_1.locator(".st-input")).to_have_value("오십")
    expect(cell_1.locator(".st-err")).to_be_visible()

    # Valid edit + 0ms 에디터 끄기 -> turns off, closes drawer, and saves edit
    cell_1.locator(".st-input").fill("50.7")
    page.locator(".toggle").click(delay=0)
    expect(page.locator(".toggle")).to_have_text("에디터 켜기")
    expect(page.locator(".source-drawer")).to_be_hidden()
    deadline = time.time() + 3.0
    while time.time() < deadline:
        if tables.load(Document(read(path)))["tables"]["cd"]["rows"][1][1] == 50.7:
            break
        page.wait_for_timeout(50)
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][1][1] == 50.7


# --- Fix C: Failed first cell stays visible with error while editing second cell ---
def test_source_table_failed_first_cell_persists_while_editing_second(page, make_server):
    original = read(METRO)
    srv, path = make_server(original, "cd_fail_first.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    calls = {"n": 0}

    def fail_first_delayed(route):
        calls["n"] += 1
        if calls["n"] == 1:
            time.sleep(0.4)
            route.fulfill(
                status=400,
                content_type="application/json",
                body=json.dumps({"error": "첫 칸 저장 실패"}, ensure_ascii=False),
            )
            return
        route.continue_()

    page.route("**/api/rebind", fail_first_delayed)
    try:
        page.locator(".wb-table-btn").click()
        cell_0 = page.locator('td[data-table="cd"][data-row="0"][data-col="cd"]')
        cell_1 = page.locator('td[data-table="cd"][data-row="1"][data-col="cd"]')

        cell_0.click(delay=20)
        page.keyboard.press("Control+a")
        page.keyboard.type("50.4", delay=15)

        cell_1.click(delay=20)
        page.keyboard.press("Control+a")
        page.keyboard.type("50.", delay=15)

        # Wait for first /api/rebind to fail while cell_1 is actively being edited
        page.wait_for_timeout(550)
        expect(cell_1.locator(".st-input")).to_be_focused()
        expect(cell_1.locator(".st-input")).to_have_value("50.")
        expect(cell_0).to_contain_text("50.4")
        expect(cell_0.locator(".st-err")).to_contain_text("첫 칸 저장 실패")

        # Finish cell_1 and verify cell_0's failed input & error survive the re-render
        page.keyboard.type("7", delay=15)
        page.keyboard.press("Enter")
        expect(cell_1).to_contain_text("수정됨")
        expect(cell_0).to_contain_text("50.4")
        expect(cell_0.locator(".st-err")).to_contain_text("첫 칸 저장 실패")
        rows = tables.load(Document(read(path)))["tables"]["cd"]["rows"]
        assert rows[0][1] == 50.1
        assert rows[1][1] == 50.7
    finally:
        page.unroute("**/api/rebind", fail_first_delayed)


def open_cd_table(page, make_server, name):
    srv, path = make_server(read(METRO), name)
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    page.locator(".wb-table-btn").click()
    page.locator('td[data-row="0"][data-col="cd"]').click()
    page.keyboard.press("Control+a")
    page.keyboard.type("50.4", delay=15)
    return path


@pytest.mark.parametrize("hold", [0, 90, 200, 400])
def test_close_button_stays_under_the_pointer(page, make_server, hold):
    path = open_cd_table(page, make_server, f"cd_close_{hold}.html")
    page.locator(".st-close").click(delay=hold)
    playwright.expect(page.locator(".source-drawer")).to_be_hidden()
    playwright.expect(page.locator(".wb-step")).to_have_text("2/2")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][0][1] == 50.4


def test_release_over_a_part_keeps_the_table_updating(page, make_server):
    path = open_cd_table(page, make_server, "cd_release_part.html")
    cell = page.locator('td[data-row="0"][data-col="cd"]')
    start = page.locator('td[data-row="2"][data-col="cd"]').bounding_box()
    part = page.locator('[data-part-id="second"]').bounding_box()
    page.mouse.move(start["x"] + 20, start["y"] + 8)
    page.mouse.down()
    page.wait_for_timeout(120)
    page.mouse.move(part["x"] + part["width"] / 2, part["y"] + part["height"] / 2, steps=5)
    page.mouse.up()
    playwright.expect(cell).to_contain_text("수정됨")
    page.locator(".wb-undo").focus()
    page.keyboard.press("Enter")
    playwright.expect(cell).to_have_text("50.1")
    assert read(path) == read(METRO)


def test_retyping_the_old_value_during_a_slow_save_is_kept(page, make_server):
    srv, path = make_server(read(METRO), "cd_slow_retype.html")
    api = srv.editor.api

    def slow(action, data):
        if action == "rebind":
            time.sleep(0.6)
        return api(action, data)

    srv.editor.api = slow
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    page.locator(".wb-table-btn").click()
    page.locator('td[data-row="0"][data-col="cd"]').click()
    for value in ("50.4", "50.1"):
        page.keyboard.press("Control+a")
        page.keyboard.type(value)
        page.keyboard.press("Enter")
        page.wait_for_timeout(100)
        page.keyboard.press("Enter")
    page.keyboard.press("Escape")
    playwright.expect(page.locator(".wb-step")).to_have_text("3/3")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][0][1] == 50.1


# --- Stage 3 Step-0 Bug Fixes ---
def test_tab_switch_commits_or_blocks_open_edit(page, make_server):
    expect = playwright.expect
    for hold in (0, 120):
        srv, path = make_server(read(YIELD), f"yield_tab_{hold}.html")
        page.set_viewport_size({"width": 1360, "height": 860})
        page.goto(srv.origin + "/?token=" + srv.token)
        page.locator(".wb-table-btn").click()
        cell = page.locator('td[data-row="0"][data-col-idx="1"]')
        tkey = cell.get_attribute("data-table")
        cell.click(delay=20)
        page.keyboard.press("Control+a")
        page.keyboard.type("480", delay=15)
        page.locator(".st-tab").nth(1).click(delay=hold)
        expect(page.locator(".wb-step")).to_have_text("2/2")
        assert tables.load(Document(read(path)))["tables"][tkey]["rows"][0][1] == 480

    # Invalid input blocks tab switch and keeps error visible
    srv, path = make_server(read(YIELD), "yield_tab_invalid.html")
    page.goto(srv.origin + "/?token=" + srv.token)
    page.locator(".wb-table-btn").click()
    cell = page.locator('td[data-row="0"][data-col-idx="1"]')
    cell.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("오십", delay=15)
    page.locator(".st-tab").nth(1).click(delay=120)
    expect(page.locator(".st-tab").nth(0)).to_have_attribute("aria-selected", "true")
    expect(page.locator(".st-err")).to_be_visible()
    expect(page.locator(".st-input")).to_have_value("오십")


def test_reopening_saving_cell_shows_pending_value_and_enter_keeps_it(page, make_server):
    srv, path = make_server(read(METRO), "cd_reopen_saving.html")
    orig_api = srv.editor.api

    def slow(action, data):
        if action == "rebind":
            time.sleep(0.5)
        return orig_api(action, data)

    srv.editor.api = slow
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".wb-table-btn").click()
    c0 = page.locator('td[data-row="0"][data-col="cd"]')
    c0.click(delay=20)
    page.keyboard.press("Control+a")
    page.keyboard.type("50.4", delay=10)
    page.keyboard.press("Enter")
    page.wait_for_timeout(80)
    c0.click(delay=20)
    expect(page.locator(".st-input")).to_have_value("50.4")
    page.keyboard.press("Enter")
    page.wait_for_timeout(900)
    expect(page.locator(".wb-step")).to_have_text("2/2")
    assert tables.load(Document(read(path)))["tables"]["cd"]["rows"][0][1] == 50.4
