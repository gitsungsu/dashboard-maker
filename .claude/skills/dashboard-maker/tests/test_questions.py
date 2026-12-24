"""Stage 4 tests: large number formatting, question generation, recommendation verification."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import inventory  # noqa: E402
import part_charts as charts  # noqa: E402


# ---------- Part A: large number display & Trap 1 ----------

def test_large_number_fmt_commas_and_sci_bounds():
    assert charts.fmt(2049576) == "2,049,576"
    assert charts.fmt(1234567.89) == "1,234,567.89"
    assert charts.fmt(-1234567) == "-1,234,567"
    assert charts.fmt(999999999999999) == "999,999,999,999,999"
    assert "e+" in charts.fmt(1e15).lower()
    assert "e-" in charts.fmt(0.0005).lower()
    assert charts.fmt(None) == "값 없음"


def test_fmt_tick_shortens_10_plus_digits_only():
    assert charts.fmt_tick(2_049_576) == "2,049,576"
    assert charts.fmt_tick(999_999_999) == "999,999,999"
    assert charts.fmt_tick(2_090_000_000) == "20.9억"
    assert charts.fmt_tick(2_000_000_000) == "20억"
    assert charts.fmt_tick(1_500_000_000_000) == "1.5조"
    assert charts.fmt_tick(-1_500_000_000_000) == "-1.5조"
    assert charts.fmt_tick(None) == "값 없음"


def test_axis_uses_fmt_tick_while_aria_keeps_full():
    import parts
    svg_html = charts.trend({"series": [{"label": "A", "value": 2_090_000_000}, {"label": "B", "value": 1_000_000_000}], "unit": "원"}, "bar")
    assert "20.9억" in svg_html
    assert "2,090,000,000" in svg_html or "2,090,000,000" in parts.render(
        "ranking", "bar", part_id="p1", name="매출", slot="main",
        values={"series": [{"label": "A", "value": 2_090_000_000}, {"label": "B", "value": 1_000_000_000}], "unit": "원"},
    )


def test_trap1_legacy_sci_display_mismatch_allowed():
    meta = {"shape": "single"}
    values = {"value": 2049576, "unit": "회"}
    assert inventory.display_mismatch(meta, {"value": "2.05e+06", "unit": "회"}, values) is None
    assert inventory.display_mismatch(meta, {"value": "2.05E+06", "unit": "회"}, values) is None
    assert inventory.display_mismatch(meta, {"value": "2,049,576", "unit": "회"}, values) is None
    assert inventory.display_mismatch(meta, {"value": "2.00e+06", "unit": "회"}, values) is not None
    assert inventory.display_mismatch(meta, {"value": "999", "unit": "회"}, values) is not None
    assert inventory.display_mismatch(meta, {"value": "2.05e+06", "unit": "원"}, values) is not None


# ---------- Part B: question generation & Traps 4-5 ----------

def _month_market_data(*, missing_cell=False, new_market=False):
    rows = [
        ["2026-01", "한국", 100], ["2026-01", "미국", 50], ["2026-01", "독일", 40],
        ["2026-02", "한국", 105], ["2026-02", "미국", 55], ["2026-02", "독일", 50],
        ["2026-03", "한국", 110],
        ["2026-03", "미국", None if missing_cell else 60],
        ["2026-03", "독일", 70],
    ]
    if new_market:
        rows.append(["2026-03", "프랑스", 90])
    return {
        "version": 1,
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
                "rows": rows,
            }
        },
        "items": {
            "total": {"table": "sales", "shape": "single", "measure": {"op": "sum", "col": "sales"}},
            "by_month": {"table": "sales", "shape": "series", "by": "month", "measure": {"op": "sum", "col": "sales"}},
            "by_market": {"table": "sales", "shape": "series", "by": "market", "measure": {"op": "sum", "col": "sales"}},
        },
        "edits": [],
    }


def test_questions_metrology_merges_excursion_and_max():
    import questions
    source = (ROOT / "assets" / "semiconductor" / "metrology" / "1.html").read_text(encoding="utf-8")
    res = questions.from_draft(source)
    qs = res["questions"]
    assert 1 <= len(qs) <= 3
    first = qs[0]
    assert first["kind"] == "outside"
    assert "12:00" in first["answer"]
    assert "51.2" in first["answer"]
    assert "1건" in first["answer"]
    # CD 12:00 excursion and max must be merged, not two separate questions.
    assert not any(q["kind"] == "extremum" and q["evidence"].get("col") == "cd" for q in qs)
    # Trap 4: temperature must never produce a sum/change/concentration question.
    assert not any(q["kind"] in {"change", "concentration"} and q["evidence"].get("col") == "temp" for q in qs)
    assert any(q["kind"] == "missing" and "08:00" in q["answer"] for q in qs)


def test_questions_equipment_target_alarm_hourly():
    import questions
    source = (ROOT / "assets" / "semiconductor" / "equipment" / "1.html").read_text(encoding="utf-8")
    res = questions.from_draft(source)
    qs = res["questions"]
    assert len(qs) == 3
    kinds = {q["kind"] for q in qs}
    assert "target" in kinds
    assert "concentration" in kinds
    assert "extremum" in kinds
    target_q = next(q for q in qs if q["kind"] == "target")
    assert "81.25%" in target_q["answer"]
    assert "85%" in target_q["answer"]
    assert "3.75%p" in target_q["answer"]
    conc_q = next(q for q in qs if q["kind"] == "concentration")
    assert "RF Match" in conc_q["answer"]
    assert "4" in conc_q["answer"] and "7" in conc_q["answer"]
    assert "57.14%" in conc_q["answer"]
    ext_q = next(q for q in qs if q["kind"] == "extremum")
    assert "10:00" in ext_q["answer"] and "0분" in ext_q["answer"]


def test_questions_yield_bin_zone_wafer():
    import questions
    source = (ROOT / "assets" / "semiconductor" / "yield" / "1.html").read_text(encoding="utf-8")
    res = questions.from_draft(source)
    qs = res["questions"]
    assert len(qs) == 3
    joined = "\n".join(q["answer"] for q in qs)
    assert "BIN 04" in joined and "54.55%" in joined
    assert "3행 3열" in joined and "15" in joined and "40" in joined
    assert "W03" in joined and "90%" in joined


def test_questions_month_market_change_no_percent_share():
    import questions
    res = questions.from_data(_month_market_data())
    qs = res["questions"]
    change_q = next(q for q in qs if q["kind"] == "change")
    assert "독일" in change_q["answer"]
    assert "+20원" in change_q["answer"]
    assert "+30원" in change_q["answer"]
    assert "%" not in change_q["answer"]


def test_trap5_change_skips_missing_and_new_market():
    import questions
    res_miss = questions.from_data(_month_market_data(missing_cell=True))
    cq = next(q for q in res_miss["questions"] if q["kind"] == "change")
    assert "독일" in cq["answer"] and "+20원" in cq["answer"]
    assert "미국" in cq["limit"]
    assert "달라" in cq["limit"] or "일치하지 않" in cq["limit"]

    res_new = questions.from_data(_month_market_data(new_market=True))
    cq2 = next(q for q in res_new["questions"] if q["kind"] == "change")
    assert "프랑스" not in cq2["answer"]
    assert "프랑스" in cq2["limit"]


def test_trap4_standalone_table_cli_requires_sum_flag(tmp_path):
    import json
    import questions
    tbl_path = tmp_path / "sales.json"
    tbl = _month_market_data()["tables"]["sales"]
    tbl["columns"].append({"key": "temp", "name": "온도", "type": "number", "unit": "°C", "additive": False})
    tbl["rows"] = [[*r, 21.0] for r in tbl["rows"]]
    tbl_path.write_text(json.dumps(tbl, ensure_ascii=False), encoding="utf-8")

    no_sum = questions.from_path(tbl_path)
    assert not any(q["kind"] in {"change", "concentration"} for q in no_sum["questions"])
    assert any("더할 수 있는 열" in n or "--sum" in n for n in no_sum["notes"])

    with_sum = questions.from_path(tbl_path, sums=["매출"])
    assert any(q["kind"] == "change" and "독일" in q["answer"] for q in with_sum["questions"])

    with pytest.raises(ValueError):
        questions.from_path(tbl_path, sums=["온도"])


def test_unanswerable_cross_table_detected():
    import questions
    data = {
        "version": 1,
        "tables": {
            "by_m": {
                "name": "월별 판매", "grain": "월 1개", "asof": "2026-03",
                "columns": [
                    {"key": "month", "name": "월", "type": "time"},
                    {"key": "sales", "name": "매출", "type": "number", "unit": "원"},
                ],
                "rows": [["2026-01", 100], ["2026-02", 120]],
            },
            "by_c": {
                "name": "시장별 판매", "grain": "시장 1개", "asof": "2026-03",
                "columns": [
                    {"key": "market", "name": "시장", "type": "category"},
                    {"key": "sales", "name": "매출", "type": "number", "unit": "원"},
                ],
                "rows": [["한국", 100], ["독일", 120]],
            },
        },
        "items": {
            "m": {"table": "by_m", "shape": "series", "by": "month", "measure": {"op": "sum", "col": "sales"}},
            "c": {"table": "by_c", "shape": "series", "by": "market", "measure": {"op": "sum", "col": "sales"}},
        },
        "edits": [],
    }
    res = questions.from_data(data)
    assert res["unanswerable"]
    assert "월과 시장이 함께 있는 표가 필요해요" in res["unanswerable"][0]["reason"]


def test_editor_sync_recomputes_questions_and_undo_restores(tmp_path):
    import editor
    draft = tmp_path / "시안.html"
    draft.write_text((ROOT / "assets" / "semiconductor" / "metrology" / "1.html").read_text(encoding="utf-8"), encoding="utf-8")
    ed = editor.Editor(draft)
    st0 = ed.api("state", {})
    assert any(q["kind"] == "outside" for q in st0["questions"]["questions"])
    # Fix 12:00 CD from 51.2 to 50.5 -> excursion disappears.
    res = ed.api("rebind", {"version": st0["version"], "edits": [{"table": "cd", "row": 6, "col": "cd", "value": 50.5}]})
    assert not any(q["kind"] == "outside" for q in res["sync"]["questions"]["questions"])
    # Undo restores excursion.
    undone = ed.api("undo", {"version": res["version"]})
    assert any(q["kind"] == "outside" and "51.2" in q["answer"] for q in undone["sync"]["questions"]["questions"])


# ---------- Part C: Recommendation number verification, templates & Trap 3 ----------

def _start_editor_server(draft_path):
    import threading
    import editor
    lock = editor.state_dir(draft_path) / "lock.json"
    server, url = editor.start_server(draft_path, 6280, lock)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, url


def test_trap2_rejects_invented_number_and_supports_templates_and_live_recheck(tmp_path):
    import json
    from playwright.sync_api import sync_playwright

    draft = tmp_path / "시안.html"
    draft.write_text((ROOT / "assets" / "semiconductor" / "metrology" / "1.html").read_text(encoding="utf-8"), encoding="utf-8")
    ideas = [
        {
            "name": "이탈 확인",
            "first": "main",
            "width": 2,
            "why": "12:00 측정이 999nm로 튀었어요. 상위 3개 구역과 4열을 함께 보세요.",
        },
        {
            "name": "템플릿 확인",
            "first": "second",
            "width": 2,
            "why": "최고 이탈 시점 값은 {12:00}입니다.",
        },
        {
            "name": "추세 확인",
            "first": "feature",
            "width": 4,
            "why": "12:00의 51.2nm 값을 확인하세요.",
        },
    ]
    (tmp_path / "시안.ideas.json").write_text(json.dumps(ideas, ensure_ascii=False), encoding="utf-8")

    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 900})
            page.goto(url, wait_until="networkidle")
            host = page.locator("dashboard-maker-editor")
            host.locator(".ideas-open").click() if host.locator(".ideas-open").is_visible() else None
            host.locator(".idea-card").first.wait_for(state="visible", timeout=5000)

            cards_text = host.locator(".idea-card").all_inner_texts()
            # Card 1 had invented 999nm -> must be rejected with exact notice
            assert "추천 문구의 999nm을 확인할 수 없어 뺐어요" in cards_text[0]
            assert "자동" in cards_text[0]
            # Card 2 uses {12:00} template -> substituted with live 51.2nm!
            assert "51.2nm" in cards_text[1]
            # Card 3 matches real 12:00 & 51.2nm -> accepted as 에이전트
            assert "에이전트" in cards_text[2]

            # Edit CD 12:00 from 51.2 to 50.5 via API, wait for live sync -> Card 3 must reject stale 51.2nm without reload!
            st = server.editor.api("state", {})
            server.editor.api("rebind", {"version": st["version"], "edits": [{"table": "cd", "row": 6, "col": "cd", "value": 50.5}]})
            page.wait_for_function(
                """() => {
                    const ed = document.querySelector('dashboard-maker-editor');
                    return ed && ed.shadowRoot && ed.shadowRoot.textContent.includes('추천 문구의 51.2nm을 확인할 수 없어 뺐어요');
                }""",
                timeout=8000,
            )
            cards_after = host.locator(".idea-card").all_inner_texts()
            assert "추천 문구의 51.2nm을 확인할 수 없어 뺐어요" in cards_after[2]

            # Undo restores 51.2nm
            st2 = server.editor.api("state", {})
            server.editor.api("undo", {"version": st2["version"]})
            page.wait_for_function(
                """() => {
                    const ed = document.querySelector('dashboard-maker-editor');
                    return ed && ed.shadowRoot && !ed.shadowRoot.textContent.includes('추천 문구의 51.2nm을 확인할 수 없어 뺐어요');
                }""",
                timeout=8000,
            )
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_trap3_evaluate_evidence_checks_value_for_all_ops(tmp_path):
    import json
    from playwright.sync_api import sync_playwright

    draft = tmp_path / "시안.html"
    draft.write_text((ROOT / "assets" / "semiconductor" / "equipment" / "1.html").read_text(encoding="utf-8"), encoding="utf-8")
    ideas = [
        {"name": "거짓 최솟값", "first": "p1", "width": 2, "why": "최소값 확인", "evidence": {"op": "min", "value": 999}},
        {"name": "거짓 결측수", "first": "p2", "width": 2, "why": "결측 확인", "evidence": {"op": "missing", "value": 99}},
        {"name": "거짓 관측수", "first": "p3", "width": 4, "why": "관측 확인", "evidence": {"op": "count", "value": 999}},
    ]
    (tmp_path / "시안.ideas.json").write_text(json.dumps(ideas, ensure_ascii=False), encoding="utf-8")

    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 900})
            page.goto(url, wait_until="networkidle")
            host = page.locator("dashboard-maker-editor")
            host.locator(".ideas-open").click() if host.locator(".ideas-open").is_visible() else None
            host.locator(".idea-card").first.wait_for(state="visible", timeout=5000)
            badges = host.locator(".idea-card .idea-badge.is-agent").count()
            assert badges == 0
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_evidence_button_mouse_and_keyboard_and_responsive(tmp_path):
    from playwright.sync_api import sync_playwright

    draft = tmp_path / "시안.html"
    draft.write_text((ROOT / "assets" / "semiconductor" / "metrology" / "1.html").read_text(encoding="utf-8"), encoding="utf-8")
    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 900})
            page.goto(url, wait_until="networkidle")
            host = page.locator("dashboard-maker-editor")
            host.locator(".ideas-open").click() if host.locator(".ideas-open").is_visible() else None
            ev_btn = host.locator(".idea-evidence-btn").first
            ev_btn.wait_for(state="visible", timeout=5000)

            # Mouse click with 90ms+ press opens source drawer and highlights traced row
            ev_btn.click(delay=90)
            drawer = host.locator(".source-drawer")
            drawer.wait_for(state="visible", timeout=5000)
            drawer.locator("tr.st-traced").first.wait_for(state="visible", timeout=5000)

            # Close drawer and test keyboard Enter activation
            host.locator(".st-close").click(delay=90)
            drawer.wait_for(state="hidden", timeout=5000)
            ev_btn.focus()
            page.keyboard.press("Enter")
            drawer.wait_for(state="visible", timeout=5000)
            drawer.locator("tr.st-traced").first.wait_for(state="visible", timeout=5000)

            # Check 390px and 768px widths without horizontal page overflow
            for vw, vh in ((768, 900), (390, 844)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(150)
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
                assert not overflow, f"horizontal overflow at {vw}px"
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_sample_ideas_json_still_clean_on_non_table_draft(tmp_path):
    import json
    from playwright.sync_api import sync_playwright

    # Copy non-table example draft if available, else metrology with dm-data stripped
    src = (ROOT / "assets" / "examples" / "bikes" / "1.html").read_text(encoding="utf-8")
    draft = tmp_path / "시안.html"
    draft.write_text(src, encoding="utf-8")
    ideas = json.loads((ROOT / "assets" / "sample" / "draft.ideas.json").read_text(encoding="utf-8"))
    (tmp_path / "시안.ideas.json").write_text(json.dumps(ideas, ensure_ascii=False), encoding="utf-8")

    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 900})
            page.goto(url, wait_until="networkidle")
            host = page.locator("dashboard-maker-editor")
            host.locator(".ideas-open").click() if host.locator(".ideas-open").is_visible() else None
            host.locator(".idea-card").first.wait_for(state="visible", timeout=5000)
            # Zero false rejection notices
            assert host.locator(".idea-notice").count() == 0
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


# ---------- Review follow-ups ----------

SALES = [{"key": "month", "name": "월", "type": "time"}, {"key": "market", "name": "시장", "type": "category"},
         {"key": "amount", "name": "매출", "type": "number", "unit": "원"}]


def _ask(rows, columns=SALES, items=None):
    import questions
    data = {"version": 1, "edits": [], "tables": {"t": {"name": "판매", "grain": "g", "asof": "a", "columns": columns, "rows": rows}},
            "items": items or {"total": {"table": "t", "shape": "single", "measure": {"op": "sum", "col": "amount"}}}}
    return {q["kind"]: q for q in reversed(questions.from_data(data)["questions"])}


def test_change_follows_the_overall_direction_and_names_ties():
    q = _ask([["2026-02", "가", 100], ["2026-02", "나", 100], ["2026-03", "가", 150], ["2026-03", "나", 45], ["2026-02", "다", 100], ["2026-03", "다", 110]])["change"]
    assert q["answer"] == "가가 가장 많이 늘었어요(+50원, 전체 +5원)" and "나는 -55원" in q["limit"]
    q = _ask([["2026-02", "가", 10], ["2026-02", "나", 10], ["2026-03", "가", 30], ["2026-03", "나", 30]])["change"]
    assert q["answer"] == "가, 나가 가장 많이 늘었어요(각 +20원, 전체 +40원)"


def test_partly_blank_group_is_not_reported_as_a_drop():
    q = _ask([["2026-10", "독일", 30], ["2026-10", "독일", 20], ["2026-10", "영국", 10],
              ["2026-11", "독일", 20], ["2026-11", "독일", None], ["2026-11", "영국", 15]])["change"]
    assert "독일" not in q["answer"] and "독일" in q["limit"] and "+5원" in q["answer"]


def test_sum_questions_keep_the_conditions_of_the_draft():
    columns = [SALES[0], {"key": "kind", "name": "구분", "type": "category"}, *SALES[1:]]
    rows = [[m, k, c, v] for m, k, c, v in (
        ("2026-02", "매출", "영국", 100), ("2026-02", "매출", "독일", 50), ("2026-02", "비용", "영국", 300), ("2026-02", "비용", "독일", 150),
        ("2026-03", "매출", "영국", 110), ("2026-03", "매출", "독일", 80), ("2026-03", "비용", "영국", 200), ("2026-03", "비용", "독일", 90))]
    item = {"table": "t", "shape": "single", "where": [["kind", "=", "매출"]], "measure": {"op": "sum", "col": "amount"}}
    q = _ask(rows, columns, {"sales": item})["change"]
    assert q["answer"] == "독일이 가장 많이 늘었어요(+30원, 전체 +40원)" and "비용" not in q["question"]
    assert [rows[r][1] for r in q["evidence"]["rows"]] == ["매출", "매출"]


def test_extremum_shows_both_ends_without_guessing_which_is_good():
    columns = [{"key": "line", "name": "라인", "type": "category"}, {"key": "bad", "name": "불량", "type": "number", "unit": "%"}]
    item = {"r": {"table": "t", "shape": "series", "by": "line", "measure": {"op": "mean", "col": "bad"}}}
    q = _ask([["A", 1], ["B", 30], ["C", 1]], columns, item)["extremum"]
    assert q["answer"] == "B가 30%로 가장 높아요. A, C가 1%로 가장 낮아요"


@pytest.mark.parametrize("word, expected", [("영국", "이"), ("독일", "이"), ("W03", "이"), ("BIN 04", "가"), ("CD", "가"), ("RF Match", "가")])
def test_particles_follow_the_final_sound(word, expected):
    import questions
    assert questions.josa(word, "이", "가") == word + expected


def _cards(tmp_path, texts, width=1360):
    import json
    from playwright.sync_api import sync_playwright
    from test_source_table_ui import make_cross_html
    draft = tmp_path / "시안.html"
    draft.write_text(make_cross_html(), encoding="utf-8")
    first = [{"type": "time", "first": "trend", "width": 4}, {"type": "categories", "first": "rank", "width": 4}, {"type": "single", "first": "total", "width": 2}]
    ideas = [{**base, "name": name, "why": "봅니다.", **text} for base, name, text in zip(first, "가나다", texts)]
    (tmp_path / "시안.ideas.json").write_text(json.dumps(ideas, ensure_ascii=False), encoding="utf-8")
    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            page = p.chromium.launch().new_page(viewport={"width": width, "height": 900})
            page.goto(url, wait_until="networkidle")
            cards = page.locator(".idea-card")
            cards.first.wait_for(state="visible", timeout=5000)
            return [(c.inner_text(), c.locator(".idea-answer").is_visible() if c.locator(".idea-answer").count() else None) for c in cards.all()]
    finally:
        server.shutdown()
        server.server_close()


def test_wording_accepts_known_months_and_rejects_wrong_units(tmp_path):
    ok = _cards(tmp_path, [{"why": "2026년 3월은 170원, 1월은 120원입니다."}, {"why": "2월 흐름을 봅니다."}, {"why": "상위 3개 시장을 봅니다."}])
    assert all("확인할 수 없어" not in text for text, _ in ok)
    bad = _cards(tmp_path, [{"why": "12월은 120원입니다."}, {"why": "영국이 330%입니다."}, {"why": "매출이 2배입니다."}])
    for (text, _), token in zip(bad, ("12월을", "330%를", "2배를")):
        assert f"추천 문구의 {token} 확인할 수 없어 뺐어요" in text


def test_computed_answer_names_its_own_question_and_stays_visible_on_phones(tmp_path):
    asked = _cards(tmp_path, [{"question": "매출이 가장 컸던 달은?"}, {}, {}])
    assert "매출이 가장 컸던 달은?" in asked[0][0] and "표에서 계산 · 2026-02 → 2026-03" in asked[0][0]
    assert _cards(tmp_path, [{}, {}, {}], width=390)[0][1] is True


# ---------- Audit of 4ee5c9a follow-ups ----------

def test_audit_extremum_ignores_top_truncation():
    columns = [{"key": "c", "name": "매장", "type": "category"}, {"key": "v", "name": "점수", "type": "number", "unit": "점"}]
    item = {"r": {"table": "t", "shape": "series", "by": "c", "top": 2, "measure": {"op": "mean", "col": "v"}}}
    q = _ask([["A", 95], ["B", 90], ["C", 50], ["D", 10]], columns, item)["extremum"]
    assert "D가 10점으로 가장 낮아요" in q["answer"]
    assert "B가 90점으로 가장 낮아요" not in q["answer"]


def test_audit_scaled_sum_does_not_inherit_raw_unit():
    item = {"s": {"table": "t", "shape": "single", "measure": {"op": "sum", "col": "amount", "scale": 0.001}}}
    rows = [["2026-02", "한국", 100000], ["2026-02", "독일", 50000], ["2026-02", "미국", 50000],
            ["2026-03", "한국", 120000], ["2026-03", "독일", 90000], ["2026-03", "미국", 50000]]
    q = _ask(rows, items=item)["change"]
    assert "+40원" not in q["answer"] and "+40" in q["answer"] and "+60" in q["answer"]


def test_audit_merge_keeps_change_and_concentration_separate():
    import questions
    data = {
        "version": 1, "edits": [],
        "tables": {"t": {"name": "판매", "grain": "g", "asof": "a", "columns": SALES,
            "rows": [["2026-02", "한국", 100], ["2026-02", "독일", 20], ["2026-02", "미국", 20],
                     ["2026-03", "한국", 150], ["2026-03", "독일", 20], ["2026-03", "미국", 20]]}},
        "items": {"s": {"table": "t", "shape": "single", "measure": {"op": "sum", "col": "amount"}}},
    }
    qs = questions.from_data(data)["questions"]
    assert [q["kind"] for q in qs] == ["change", "concentration"]
    assert not any(f["label"] == "비중" for f in qs[0]["facts"])
    assert len([f for f in qs[0]["facts"] if f["label"] == "한국"]) == 1


def test_audit_ideas_rejects_sign_flip_and_unlisted_unit(tmp_path):
    import json
    import editor
    from playwright.sync_api import sync_playwright
    from test_source_table_ui import make_cross_html

    draft = tmp_path / "시안.html"
    draft.write_text(make_cross_html(), encoding="utf-8")
    ed = editor.Editor(draft)
    st = ed.api("state", {})
    col_key = ed.api("table", {})["tables"]["sales"]["columns"][2]["key"]
    ed.api("rebind", {"version": st["version"], "edits": [{"table": "sales", "row": 5, "col": col_key, "value": 5}]})

    ideas = [
        {"type": "time", "first": "trend", "width": 4, "name": "부호반전", "why": "독일이 +25원 늘었어요."},
        {"type": "categories", "first": "rank", "width": 4, "name": "미등록단위", "why": "매출이 120달러입니다."},
        {"type": "single", "first": "total", "width": 2, "name": "전체부호반전", "why": "전체가 +15원 늘었어요."},
    ]
    (tmp_path / "시안.ideas.json").write_text(json.dumps(ideas, ensure_ascii=False), encoding="utf-8")
    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            page = p.chromium.launch().new_page(viewport={"width": 1360, "height": 900})
            page.goto(url, wait_until="networkidle")
            cards = page.locator(".idea-card")
            cards.first.wait_for(state="visible", timeout=5000)
            texts = [c.inner_text() for c in cards.all()]
            assert "추천 문구의 +25원을 확인할 수 없어 뺐어요" in texts[0]
            assert "추천 문구의 120달러를 확인할 수 없어 뺐어요" in texts[1]
            assert "추천 문구의 +15원을 확인할 수 없어 뺐어요" in texts[2]
    finally:
        server.shutdown()
        server.server_close()


def test_audit_extremum_keeps_distinct_where_and_filters_evidence_rows():
    import questions
    cols = [{"key": "k", "name": "구분", "type": "category"}, {"key": "c", "name": "시장", "type": "category"},
            {"key": "v", "name": "금액", "type": "number", "unit": "원"}]
    data = {
        "version": 1, "edits": [],
        "tables": {"t": {"name": "손익", "grain": "g", "asof": "a", "columns": cols,
            "rows": [["매출", "A", 10], ["매출", "B", 100], ["비용", "A", 500], ["비용", "B", 10]]}},
        "items": {
            "rev": {"table": "t", "shape": "series", "by": "c", "where": [["k", "=", "매출"]], "measure": {"op": "mean", "col": "v"}},
            "cost": {"table": "t", "shape": "series", "by": "c", "where": [["k", "=", "비용"]], "measure": {"op": "mean", "col": "v"}},
        },
    }
    ext_qs = [q for q in questions.from_data(data)["questions"] if q["kind"] == "extremum"]
    assert len(ext_qs) == 2

    cols2 = [{"key": "d", "name": "날짜", "type": "time"}, {"key": "s", "name": "상태", "type": "category"},
             {"key": "v", "name": "시간", "type": "number", "unit": "분"}]
    data2 = {
        "version": 1, "edits": [],
        "tables": {"t": {"name": "상태", "grain": "g", "asof": "a", "columns": cols2,
            "rows": [["2026-01", "RUN", 60], ["2026-01", "PM", 10],
                     ["2026-02", "RUN", 20], ["2026-02", "PM", 50],
                     ["2026-03", "RUN", 55], ["2026-03", "PM", 5]]}},
        "items": {"run": {"table": "t", "shape": "series", "by": "d", "measure": {"op": "sum", "col": "v", "where": [["s", "=", "RUN"]]}}},
    }
    q2 = questions.from_data(data2)["questions"][0]
    assert q2["evidence"]["rows"] == [2]


def test_audit_concentration_active_categories_and_tuple_rows():
    import questions
    cols = [{"key": "k", "name": "구분", "type": "category"}, {"key": "c", "name": "시장", "type": "category"},
            {"key": "v", "name": "금액", "type": "number", "unit": "원"}]
    data = {
        "version": 1, "edits": [],
        "tables": {"t": {"name": "손익", "grain": "g", "asof": "a", "columns": cols,
            "rows": [["매출", "한국", 100], ["매출", "미국", 40], ["매출", "독일", 20],
                     ["비용", "한국", 500], ["비용", "미국", 300], ["비용", "독일", 200]]}},
        "items": {"s": {"table": "t", "shape": "single", "where": [["k", "=", "매출"]], "measure": {"op": "sum", "col": "v"}}},
    }
    q = questions.from_data(data)["questions"][0]
    assert q["answer"] == "한국에 160원 중 100원(62.5%)이 있어요"

    cols2 = [{"key": "a", "name": "구역", "type": "category"}, {"key": "b", "name": "세부", "type": "category"},
             {"key": "v", "name": "건수", "type": "number", "unit": "건"}]
    data2 = {
        "version": 1, "edits": [],
        "tables": {"t": {"name": "구역", "grain": "g", "asof": "a", "columns": cols2,
            "rows": [["A B", "C", 50], ["A", "B C", 10], ["D", "E", 10]]}},
        "items": {"s": {"table": "t", "shape": "single", "measure": {"op": "sum", "col": "v"}}},
    }
    q2 = questions.from_data(data2)["questions"][0]
    assert q2["evidence"]["rows"] == [0]


def test_audit_change_blank_category_reverse_time_and_opposite_ties():
    # Blank category excluded
    q_blank = _ask([["2026-02", None, 10], ["2026-02", "한국", 50], ["2026-02", "미국", 50],
                    ["2026-03", None, 100], ["2026-03", "한국", 55], ["2026-03", "미국", 52]])["change"]
    assert "한국이 가장 많이 늘었어요(+5원" in q_blank["answer"]
    assert "값 없음" in q_blank["limit"]

    # Reverse chronological table (newest first)
    q_rev = _ask([["2026-03", "한국", 110], ["2026-03", "독일", 70],
                  ["2026-02", "한국", 105], ["2026-02", "독일", 50],
                  ["2026-01", "한국", 100], ["2026-01", "독일", 40]])["change"]
    assert q_rev["answer"] == "독일이 가장 많이 늘었어요(+20원, 전체 +25원)"

    # Opposite-direction tie names both tied categories
    q_opp = _ask([["2026-02", "한국", 100], ["2026-02", "미국", 100], ["2026-02", "독일", 100],
                  ["2026-03", "한국", 200], ["2026-03", "미국", 70], ["2026-03", "독일", 70]])["change"]
    assert "미국, 독일은 각 -30원이에요" in q_opp["limit"]


def test_audit_unanswerable_cross_table_josa():
    import questions
    data = {
        "version": 1, "edits": [],
        "tables": {
            "a": {"name": "일별", "grain": "g", "asof": "a", "columns": [{"key": "d", "name": "날짜", "type": "time"}, {"key": "v", "name": "매출", "type": "number", "unit": "원"}], "rows": [["2026-01-01", 10], ["2026-01-02", 20]]},
            "b": {"name": "국가별", "grain": "g", "asof": "a", "columns": [{"key": "c", "name": "국가", "type": "category"}, {"key": "v", "name": "매출", "type": "number", "unit": "원"}], "rows": [["한국", 10], ["미국", 20]]},
        },
        "items": {
            "i1": {"table": "a", "shape": "series", "by": "d", "measure": {"op": "sum", "col": "v"}},
            "i2": {"table": "b", "shape": "series", "by": "c", "measure": {"op": "sum", "col": "v"}},
        },
    }
    assert questions.from_data(data)["unanswerable"][0]["reason"] == "날짜와 국가가 함께 있는 표가 필요해요"


# ---------- HANDOFF section 26 follow-ups ----------

MONTHLY = [{"key": "t", "name": "월", "type": "time"}, {"key": "e", "name": "장비", "type": "category"},
           {"key": "p", "name": "공정", "type": "category"}, {"key": "v", "name": "수량", "type": "number", "unit": "개"}]


def _moves(moves, process="CVD", months=("2026-01", "2026-02")):
    return [[m, e, process, pair[i]] for e, pair in moves.items() for i, m in enumerate(months)]


def _h26(rows, items, part_meta=None, columns=MONTHLY):
    import questions
    data = {"version": 1, "edits": [], "items": items,
            "tables": {"t": {"name": "생산", "grain": "g", "asof": "a", "columns": columns, "rows": rows}}}
    return questions.from_data(data, part_meta)["questions"]


def _sum_item(where=None, by=None, **measure):
    return {"table": "t", "shape": "series" if by else "single", **({"by": by} if by else {}),
            **({"where": where} if where else {}), "measure": {"op": "sum", "col": "v", **measure}}


def _facts(q):
    return {f["label"]: f["value"] for f in q["facts"]}


def _wide_alarm_draft(n):
    import tables
    from htmldoc import Document
    source = (ROOT / "assets" / "semiconductor" / "equipment" / "1.html").read_text(encoding="utf-8")
    data = tables.load(Document(source))
    alarm = data["tables"]["alarm"]
    alarm["columns"].append({"key": "step", "name": "공정", "type": "category"})
    alarm["rows"] = [[f"ALM{i}", 600 if i == 0 else 1, f"P{i}"] for i in range(n)]
    return tables.apply(source, data)[0]


@pytest.mark.parametrize("n", [50, 51])
def test_h26_wide_categories_do_not_block_the_editor(tmp_path, n):
    import urllib.request
    import questions
    draft = tmp_path / "시안.html"
    draft.write_text(_wide_alarm_draft(n), encoding="utf-8")
    server, url = _start_editor_server(draft)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            assert response.status == 200
        ed = server.editor
        state = ed.api("state", {})
        assert ed.api("sync", {})["questions"] == state["questions"]
        edited = ed.api("rebind", {"version": state["version"], "edits": [{"table": "alarm", "row": 1, "col": "count", "value": 2}]})
        assert f"{600 + n:,}건 중 600건" in str(edited["sync"]["questions"])
        assert ed.api("undo", {"version": edited["version"]})["sync"]["questions"] == state["questions"]
    finally:
        server.shutdown()
        server.server_close()
    found = {q["kind"]: q for q in state["questions"]["questions"]}
    assert set(found) == {"target", "concentration", "extremum"}
    q = found["concentration"]
    total = 599 + n
    assert q["answer"] == f"ALM0 P0에 {total}건 중 600건({round(60000 / total, 2)}%)이 있어요"
    assert q["evidence"]["rows"] == [0]


def test_h26_wide_grid_limit_stays_and_its_evidence_can_be_recomputed():
    import questions
    import tables
    from htmldoc import Document
    source = _wide_alarm_draft(51)
    data = tables.load(Document(source))
    with pytest.raises(ValueError, match="격자"):
        tables.compute(data, {"table": "alarm", "shape": "matrix", "by": "type", "across": "step", "measure": {"op": "sum", "col": "count"}})
    q = next(q for q in questions.from_draft(source)["questions"] if q["kind"] == "concentration")
    assert [tables.compute(data, rule)[0] for rule in q["evidence"]["rules"][:2]] == [{"value": 600}, {"value": 650}]


@pytest.mark.parametrize("scale, unit", [(1, "nL"), (1e-9, "L"), (1e-12, "kL")])
def test_h26_change_ranking_does_not_depend_on_the_unit(scale, unit):
    q = _h26(_moves({"A": (0, 1100), "B": (0, 1400)}), {"s": _sum_item(scale=scale)}, {"s": {"unit": unit}})[0]
    assert q["answer"].startswith("B가 가장 많이 늘었어요")
    facts = _facts(q)
    assert "A" not in facts
    assert facts["B"] == pytest.approx(1400 * scale, rel=1e-12, abs=0)
    assert facts["전체 증감"] == pytest.approx(2500 * scale, rel=1e-12, abs=0)
    assert facts["B 2026-02"] == pytest.approx(1400 * scale, rel=1e-12, abs=0)


@pytest.mark.parametrize("scale", [1, 1e-3, 1e-9])
def test_h26_equal_decimal_moves_stay_tied(scale):
    q = _h26(_moves({"A": (0.1, 0.3), "B": (0.2, 0.4), "C": (0.7, 0.8)}), {"s": _sum_item(scale=scale)})[0]
    assert q["answer"].startswith("A, B가 가장 많이 늘었어요(각 ")


def test_h26_change_uses_the_periods_inside_the_condition():
    rows = [*_moves({"A": (10, 40), "B": (6, 9)}), ["2026-03", "B", "CVD", 999]]
    where = [["t", "in", ["2026-01", "2026-02"]]]
    for item in (_sum_item(where, "t"), {**_sum_item(None, "t"), "measure": {"op": "sum", "col": "v", "where": where}}):
        q = next(q for q in _h26(rows, {"s": item}) if q["kind"] == "change")
        assert q["question"].startswith("2026-01 → 2026-02")
        assert q["answer"] == "A가 가장 많이 늘었어요(+30개, 전체 +33개)"
        assert q["evidence"]["rows"] == [0, 1]


def test_h26_one_time_condition_does_not_change_another():
    rows = [*_moves({"A": (10, 40), "B": (6, 9)}), ["2026-03", "A", "CVD", 41], ["2026-03", "B", "CVD", 999]]
    qs = [q for q in _h26(rows, {"all": _sum_item(), "early": _sum_item([["t", "in", ["2026-01", "2026-02"]]])}) if q["kind"] == "change"]
    assert {q["question"][:17]: _facts(q)["전체 증감"] for q in qs} == {"2026-02 → 2026-03": 991, "2026-01 → 2026-02": 33}


def test_h26_questions_with_different_scopes_are_not_merged():
    rows = _moves({"A": (0, 50), "B": (0, 10), "C": (0, 12)})
    qs = _h26(rows, {"all": _sum_item(), "ab": _sum_item([["e", "in", ["A", "B"]]]),
                       "ab2": {**_sum_item(None, "t"), "measure": {"op": "sum", "col": "v", "where": [["e", "in", ["A", "B"]]]}}})
    changes = [q for q in qs if q["kind"] == "change"]
    assert len(changes) == 2
    for q, total in zip(changes, (72, 60)):
        assert [f["value"] for f in q["facts"] if f["label"] == "전체 증감"] == [total]
        assert f"전체 +{total}개" in q["answer"]
        assert ("A/B" in q["question"]) == (total == 60)
        assert ("A/B" in q["evidence"]["formula"]) == (total == 60)


def test_h26_same_sum_in_two_units_is_one_question_with_one_unit():
    rows = _moves({"A": (0, 5000), "B": (0, 1000)})
    qs = [q for q in _h26(rows, {"a": _sum_item(), "b": _sum_item(scale=0.001)}, {"a": {"unit": "개"}, "b": {"unit": "천개"}}) if q["kind"] == "change"]
    assert len(qs) == 1
    assert len([f for f in qs[0]["facts"] if f["label"] == "전체 증감"]) == 1


def test_h26_each_question_points_at_the_part_with_its_own_condition():
    rows = [*_moves({"A": (6, 2), "B": (6, 5)}, "CVD"), *_moves({"A": (10, 40), "B": (6, 9)}, "ETCH")]
    items = {name: _sum_item([["p", "=", name]], "t") for name in ("CVD", "ETCH")}
    qs = [q for q in _h26(rows, items, {name: {"part": name.lower(), "unit": "개"} for name in items}) if q["kind"] == "change"]
    assert {q["part"]: (_facts(q)["A"], _facts(q)["전체 증감"]) for q in qs} == {"etch": (30, 33), "cvd": (-4, -5)}
    # A part with another condition must not stand in for a missing one.
    qs = [q for q in _h26(rows, items, {"CVD": {"part": "cvd", "unit": "개"}}) if q["kind"] == "change"]
    assert {q["part"]: _facts(q)["전체 증감"] for q in qs} == {None: 33, "cvd": -5}


def test_h26_extremum_keeps_different_calculations_and_drops_repeats():
    rows = _moves({"A": (1, 100), "B": (50, 50), "C": (60, 60)})
    def item(op):
        return {"table": "t", "shape": "series", "by": "e", "measure": {"op": op, "col": "v"}}
    qs = [q for q in _h26(rows, {"mean": item("mean"), "last": item("last")}) if q["kind"] == "extremum"]
    assert {(f["label"], f["value"]) for f in qs[0]["facts"]} == {("A", 100), ("B", 50)}
    assert {(f["label"], f["value"]) for f in qs[1]["facts"]} == {("C", 60), ("B", 50)}
    assert qs[0]["question"] != qs[1]["question"]
    # One row per group: mean, sum and last say the same thing, so they are asked once.
    single = [r for r in rows if r[0] == "2026-02"]
    assert len([q for q in _h26(single, {op: item(op) for op in ("mean", "last", "sum")}) if q["kind"] == "extremum"]) == 1


def test_h26_every_tied_item_is_named():
    q = _h26(_moves({e: (0, 10) for e in "ABCD"}), {"s": _sum_item()})[0]
    assert q["answer"] == "A, B, C, D가 가장 많이 늘었어요(각 +10개, 전체 +40개)"
    q = _h26(_moves({"A": (0, 100), **{e: (10, 0) for e in "BCDE"}}), {"s": _sum_item()})[0]
    assert "반대로 B, C, D, E는 각 -10개예요" in q["limit"]


def test_h26_yield_blank_uses_complete_wafers_only():
    """The EDS yield policy (HANDOFF 31): a wafer missing either count leaves both sums."""
    import copy
    import spec
    import tables
    from htmldoc import Document
    for n in (1, 2, 3):
        data = tables.load(Document((ROOT / "assets" / "semiconductor" / "yield" / f"{n}.html").read_text(encoding="utf-8")))
        cases, _ = spec.build_cases(data)
        assert cases[0]["expected"]["main"]["value"] == 96.15
        blank = next(c for c in cases if c["edits"])
        assert blank["edits"] == [{"table": "wafer", "row": 0, "col": "tested", "value": None}]
        assert (round(blank["expected"]["main"]["value"], 2), blank["expected"]["main"]["excluded"]) == (95.53, 1)
        assert blank["expected"]["comparison"]["series"][0] == {"label": "W01", "value": None}
        # Without the good count, or with every wafer incomplete, the same rule applies.
        edited = copy.deepcopy(data)
        edited["tables"]["wafer"]["rows"][0][2] = None
        assert round(tables.compute(edited, edited["items"]["main"])[0]["value"], 2) == 95.53
        for row in edited["tables"]["wafer"]["rows"]:
            row[1] = None
        assert tables.compute(edited, edited["items"]["main"]) == ({"value": None}, 4)
        assert "빈칸 있는 행 제외" in tables.explain(data, data["items"]["main"])


def test_h31_pair_is_opt_in_and_limited_to_matching_sums():
    import tables
    table = {"name": "t", "grain": "행", "asof": "", "columns": [
        {"key": "k", "name": "k", "type": "category"}, {"key": "a", "name": "a", "type": "number"},
        {"key": "b", "name": "b", "type": "number"}],
        "rows": [["x", 490, None], ["y", 90, 100], ["z", None, 50]]}
    rule = {"op": "ratio", "scale": 100, "num": {"op": "sum", "col": "a"}, "den": {"op": "sum", "col": "b"}}
    rows = range(3)
    assert tables.measure(table, rows, rule) == (round(580 / 150 * 100, 10), 1)
    assert tables.measure(table, rows, {**rule, "blank": "pair"}) == (90, 2)
    only_x = {**rule, "blank": "pair", "where": [["k", "in", ["x", "y"]]]}
    assert tables.measure(table, rows, only_x) == (90, 1)
    for bad in ({**rule, "blank": "zero"}, {**rule, "blank": None},
                {**rule, "blank": "pair", "num": {"op": "rows"}},
                {**rule, "blank": "pair", "num": {"op": "sum", "col": "a", "where": [["k", "=", "x"]]}},
                {"op": "sum", "col": "a", "blank": "pair"}):
        with pytest.raises(ValueError):
            tables.measure(table, rows, bad)


def _ideas_functions(page, body, arg):
    """Run the recommendation checks of ideas.js alone, without an editor."""
    source = (SCRIPTS / "editor_ui" / "ideas.js").read_text(encoding="utf-8")
    exposed = source.replace("return {show, hide,", "return {verifyIdeaText, evaluateEvidence, buildVerificationPool, setItems: v => { items = v; }, show, hide,")
    assert exposed != source
    return page.evaluate("""([source, body, arg]) => {
        const el = (tag, text) => Object.assign(document.createElement(tag), text === undefined ? {} : {textContent: text});
        const make = questions => new Function(source + "; return createIdeas;")()({
            config: {mode: "draft", questions: {questions}}, editor: document.body, el, button: (text) => el("button", text)});
        return new Function("make", "arg", body)(make, arg);
    }""", [exposed, body, arg])


def test_h26_wording_compares_the_whole_unit():
    from playwright.sync_api import sync_playwright
    cases = [
        (51.2, "nm", "51.2nm", True), (51.2, "nm", "51.2 nm에서", True), (51.2, "nm", "51.2", True), (51.2, "nm", "51.2nm.", True),
        (51.2, "nm", "51.2nm/min", False), (51.2, "nm", "51.2 nm / min", False), (51.2, "nm", "51.2nm/분", False),
        (51.2, "nm", "51.2Å", False), (51.2, "nm", "51.2nm²", False), (51.2, "nm", "51.2‰", False), (51.2, "nm", "51.2n", False),
        (51.2, "nm/min", "51.2nm/min", True), (51.2, "nm/min", "51.2nm", False), (51.2, "Å", "51.2Å", True), (51.2, "Å", "51.2Å", True),
        (48, "ms", "48ms", True), (48, "ms", "48 ms로", True), (48, "ms", "48m", False), (48, "ms", "48s", False), (48, "m", "48ms", False),
        (48, "m", "48m", True), (48, "mm", "48m", False), (48, "g", "48g", True), (48, "g", "48GHz", False),
        (5, "µm", "5μm", True), (5, "μm", "5µm", True), (5, "MPa", "5mPa", False), (5, "°C", "5℃", True), (5, "℃", "5°C", True),
        (3, "%", "3%", True), (3, "%", "3%p", False), (3, "%p", "3%p", True), (3, "%p", "3%", False),
        (3, "개", "3개월", False), (3, "개월", "3개월", True), (3, "원/건", "3원/건", True), (3, "원/건", "3원", False), (3, "원", "3원/건", False),
        (3, "층", "3층", True), (3, "W/cm²", "3W/cm²", True), (3, "W/cm²", "3W", False), (3, "dB(A)", "3dB(A)", True),
        (30000, "원", "3만원", True), (30000, "원", "3만 달러", False), (3, "", "3건", True), (3, "", "3nm", False),
        (1.4e-6, "L", "1.40e-6L", True), (1.4e-6, "L", "1.1e-6L", False), (1.4e-6, "L", "0.0000025L", False),
        (-25, "원", "-25원", True), (-25, "원", "+25원", False), (-25, "원", "25원", True),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const {verifyIdeaText} = make([]);
            return arg.map(([n, unit, why]) => verifyIdeaText({name: "", why},
              {nums: [{n, unit}], units: new Set([unit].filter(Boolean)), labels: new Set(), factsMap: new Map()}).valid);
        """, cases)
        browser.close()
    assert [c for c, ok in zip(cases, got) if ok is not c[3]] == []


def test_h26_delta_means_the_latest_change_of_the_same_part():
    from playwright.sync_api import sync_playwright
    import parts
    catalog = parts.catalog()
    def profile(values, labels=("2026-01", "2026-02", "2026-03"), unit="nm"):
        return inventory.profile("series", {"unit": unit, "series": [{"label": l, "value": v} for l, v in zip(labels, values)]}, "두께", catalog)
    steps = profile((100, 30, 40))
    assert (steps["stats"]["change"], steps["stats"]["previous_label"]) == (10, "2026-02")
    single = inventory.profile("single", {"value": 337, "unit": "개"}, "합계", catalog)
    question = {"kind": "change", "part": "other", "question": "2026-02 → 2026-03 수량 변화는?", "facts": [{"label": "전체 증감", "value": 77, "unit": "개"}]}
    cases = [
        (steps, "p", {"value": 10}, True), (steps, "p", {"value": 70}, False), (steps, "p", {"value": 77}, False),
        (steps, "p", {"value": -10}, False), (steps, "p", {"value": -60}, False), (steps, "p", {"value": 10, "unit": "nm"}, True),
        (steps, "p", {"value": 10, "unit": "개"}, False),
        (steps, "p", {"value": 10, "period": "2026-02–2026-03"}, True), (steps, "p", {"value": 10, "period": "2026-02 → 2026-03"}, True),
        (steps, "p", {"value": 10, "period": "2026-03"}, True), (steps, "p", {"value": 10, "period": "2026-01–2026-03"}, False),
        (steps, "p", {"value": 10, "period": "2026-01–2026-02"}, False),
        (profile((100, None, 40)), "p", {"value": -60, "period": "2026-01–2026-03"}, True),
        (profile((51.2, 50.9)), "p", {"value": -0.3}, True), (profile((0, 1.1e-6)), "p", {"value": 1.4e-6}, False),
        (profile((100, 30, 40), ("A", "B", "C")), "p", {"value": 10}, False), (profile((40,)), "p", {"value": 40}, False),
        # A single number has no series: only the change question of that very part can confirm it.
        (single, "other", {"value": 77}, True), (single, "p", {"value": 77}, False), (single, "other", {"value": 77, "period": "2026-01–2026-02"}, False),
        (steps, "p", {"op": "range", "value": 70}, True), (steps, "p", {"op": "range", "value": 10}, False),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const {evaluateEvidence} = make([arg.question]);
            return arg.cases.map(([profile, id, ev]) => evaluateEvidence({op: "delta", ...ev}, profile, id).valid);
        """, {"question": question, "cases": cases})
        browser.close()
    assert [(c[1:], ok) for c, ok in zip(cases, got) if ok is not c[3]] == []


def test_h26_delta_evidence_on_cards(tmp_path):
    texts = _cards(tmp_path, [{"evidence": {"op": "delta", "value": 30, "unit": "원"}}, {}, {"evidence": {"op": "delta", "id": "trend", "value": 30}}])
    assert "에이전트" in texts[0][0] and "에이전트" in texts[2][0]
    texts = _cards(tmp_path, [{"evidence": {"op": "delta", "value": 50, "unit": "원"}}, {}, {"evidence": {"op": "delta", "id": "trend", "value": -30}}])
    assert "에이전트" not in texts[0][0] and "에이전트" not in texts[2][0]


# ---------- HANDOFF section 28: question scope, grouping, targets ----------

def test_h28_wording_takes_numbers_only_from_its_own_question(tmp_path):
    # February is 140원 and belongs to the monthly trend only; the total is 430원.
    own = _cards(tmp_path, [{"why": "2월은 140원입니다."}, {}, {"why": "합계는 430원입니다."}])
    assert all("확인할 수 없어" not in text for text, _ in own)
    other = _cards(tmp_path, [{}, {}, {"why": "합계는 140원입니다."}])
    assert "추천 문구의 140원을 확인할 수 없어 뺐어요" in other[2][0]
    # A {label} of another card's question is not filled in either.
    other = _cards(tmp_path, [{}, {}, {"why": "{전체 증감} 늘었어요."}])
    assert "추천 문구의 {전체 증감}을 확인할 수 없어 뺐어요" in other[2][0]


def test_h28_questions_by_another_grouping_stay_apart():
    # A is the only equipment of process CVD: both questions rest on exactly the same rows.
    rows = [["2026-01", "A", "CVD", 10], ["2026-02", "A", "CVD", 40], ["2026-01", "B", "ETCH", 6], ["2026-02", "B", "ETCH", 9]]
    qs = [q for q in _h26(rows, {"s": _sum_item()}) if q["kind"] == "change"]
    assert [q["question"].split("어느 ")[1] for q in qs] == ["장비에서 가장 컸나요?", "공정에서 가장 컸나요?"]
    assert [set(_facts(q)) & {"A", "B", "CVD", "ETCH"} for q in qs] == [{"A"}, {"CVD"}]


def _targets(meta_by_item, items):
    import questions
    data = {"version": 1, "edits": [], "items": items,
            "tables": {"t": {"name": "생산", "grain": "g", "asof": "a", "columns": MONTHLY,
                             "rows": [["2026-01", "A", "CVD", 1400]]}}}
    return [q for q in questions.from_data(data, meta_by_item)["questions"] if q["kind"] == "target"]


def test_h28_target_gap_survives_a_small_scale():
    q = _targets({"s": {"part": "p", "unit": "L", "target": 1e-6}}, {"s": _sum_item(scale=1e-9)})[0]
    assert "같아요" not in q["answer"] and "높아요" in q["answer"]
    assert _facts(q)["차이"] == pytest.approx(4e-7, rel=1e-9, abs=0)


def test_h28_target_with_another_unit_is_not_compared():
    assert _targets({"s": {"part": "p", "unit": "천개", "target": 2}}, {"s": _sum_item()}) == []
    assert _targets({"s": {"part": "p", "unit": "천개", "target": 2}}, {"s": _sum_item(scale=0.001)})[0]["answer"].startswith("1.4천개는")


def test_h28_same_target_number_in_another_scale_is_another_question():
    qs = _targets({"a": {"part": "a", "unit": "개", "target": 2}, "b": {"part": "b", "unit": "천개", "target": 2}},
                  {"a": _sum_item(), "b": _sum_item(scale=0.001)})
    assert sorted(q["part"] for q in qs) == ["a", "b"]
    assert all([f["label"] for f in q["facts"]] == ["현재 값", "목표", "차이"] for q in qs)


def test_h28_target_and_unit_come_from_the_same_part():
    import questions
    import tables
    from htmldoc import Document
    source = (ROOT / "assets" / "semiconductor" / "equipment" / "1.html").read_text(encoding="utf-8")
    doc = Document(source)
    data = tables.load(doc)
    node = next(n for n, v, _ in tables.bound(doc, data) if v.get("item") == "main")
    meta = questions._extract_part_meta(doc, data)["main"]
    assert meta["targets"] == [{"part": node.id, "title": meta["title"], "unit": "%", "target": 85}]


def test_h28_target_evidence_works_at_small_scales():
    from playwright.sync_api import sync_playwright
    profile = {"unit": "L", "target": 1e-6, "stats": {"value": 1.4e-6}}
    cases = [({"value": 4e-7}, True), ({"value": 0}, False), ({"value": 9e-7}, False),
             ({"value": 4e-7, "target": 1e-6}, True), ({"value": 4e-7, "target": 2e-6}, False), ({"value": 4e-7, "unit": "mL"}, False)]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const {evaluateEvidence} = make([]);
            return arg.cases.map(ev => evaluateEvidence({op: "target_gap", ...ev}, arg.profile, "p").valid);
        """, {"profile": profile, "cases": [c for c, _ in cases]})
        browser.close()
    assert got == [ok for _, ok in cases]


# ---------- HANDOFF section 29: second review by Codex ----------

def _notices(tmp_path, draft_name, ideas):
    import json
    from playwright.sync_api import sync_playwright
    draft = tmp_path / "시안.html"
    draft.write_text((ROOT / "assets" / "semiconductor" / draft_name / "1.html").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "시안.ideas.json").write_text(json.dumps([{"name": f"제안 {'가나다'[i]}", "width": 2, **idea} for i, idea in enumerate(ideas)], ensure_ascii=False), encoding="utf-8")
    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 900})
            page.goto(url, wait_until="networkidle")
            cards = page.locator(".idea-card")
            cards.first.wait_for(state="visible", timeout=5000)
            texts = [c.inner_text() for c in cards.all()]
            browser.close()
            return texts
    finally:
        server.shutdown()
        server.server_close()


def test_h29_real_drafts_refuse_bookkeeping_counts_and_accept_scatter_points(tmp_path):
    defects = {"type": "single", "first": "second"}
    texts = _notices(tmp_path, "yield", [{**defects, "why": "불량 0개입니다."}, {**defects, "why": "불량 1개입니다."}, {**defects, "why": "불량 77개입니다."}])
    assert "추천 문구의 0개를 확인할 수 없어 뺐어요" in texts[0]
    assert "추천 문구의 1개를 확인할 수 없어 뺐어요" in texts[1]
    assert "확인할 수 없어" not in texts[2]
    scatter = {"type": "points", "first": "extra"}
    texts = _notices(tmp_path, "metrology", [{**scatter, "why": "21.1°C에서 50.1nm입니다."}, {**scatter, "why": "21.1nm입니다."}, {"type": "time", "first": "feature", "why": "결측 1개가 있는 8개 시점입니다."}])
    assert "확인할 수 없어" not in texts[0] and "확인할 수 없어" not in texts[2]
    assert "추천 문구의 21.1nm을 확인할 수 없어 뺐어요" in texts[1]


def test_h29_what_a_number_is_about_decides_whether_it_is_known():
    from playwright.sync_api import sync_playwright
    import parts
    catalog = parts.catalog()
    def part(shape, values, title="두께"):
        return {"values": values, "profile": inventory.profile(shape, values, title, catalog), "title": title}
    steps = part("series", {"unit": "nm", "series": [{"label": f"2026-0{i}", "value": v} for i, v in enumerate((100, 30, None, 40), 1)]})
    rate = part("single", {"value": 81.25, "target": 85, "unit": "%"}, "가동률")
    kilo = part("single", {"value": 1.4, "unit": "천개"}, "생산")
    states = part("events", {"unit": "분", "events": [{"start": 150, "end": 180, "label": "FAULT"}]}, "상태")
    cases = [
        (steps, "변동 폭 70nm", True), (steps, "범위는 70nm", True), (steps, "두께 70nm", False), (steps, "변동 폭 60nm", False),
        (steps, "10nm 늘었어요", True), (steps, "직전보다 +10nm", True), (steps, "두께 10nm", False), (steps, "두께 40nm", True),
        (steps, "결측 1개", True), (steps, "결측은 1개", True), (steps, "1개가 비었어요", True), (steps, "불량 1개", False),
        (steps, "결측은 없고 불량 1개", False), (steps, "관측 4개", True), (steps, "4개 시점", True), (steps, "불량 4개", False), (steps, "불량 4", False),
        (rate, "목표보다 3.75%p 낮아요", True), (rate, "목표까지 3.75%p", True), (rate, "가동률 3.75%", False), (rate, "가동률 81.25%", True),
        (kilo, "1.4천개", True), (kilo, "1.4천 개", True), (kilo, "1,400개", True), (kilo, "1.4개", False), (kilo, "1.4만개", False),
        (states, "150분부터 180분까지", True), (states, "30분 멈췄어요", True), (states, "40분 멈췄어요", False),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const f = make([]);
            return arg.map(([part, why]) => {
              document.body.replaceChildren();
              const node = document.createElement("div");
              node.setAttribute("data-values", JSON.stringify(part.values));
              document.body.append(node);
              f.setItems([{id: "p", title: part.title, node, profile: part.profile}]);
              return f.verifyIdeaText({name: "", why}, f.buildVerificationPool({first: "p"}, null)).valid;
            });
        """, [c[:2] for c in cases])
        browser.close()
    assert [(c[1], ok) for c, ok in zip(cases, got) if ok is not c[2]] == []


def test_h29_range_evidence_and_unit_spelling():
    from playwright.sync_api import sync_playwright
    profile = {"unit": "℃", "stats": {"min": 30, "max": 100}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const f = make([]);
            return arg.units.map(unit => f.evaluateEvidence({op: "range", value: 70, unit}, arg.profile, "p").valid);
        """, {"profile": profile, "units": ["°C", "℃", "nm"]})
        browser.close()
    assert got == [True, True, False]


def test_h29_target_accepts_another_spelling_of_the_same_unit():
    import questions
    columns = [{"key": "v", "name": "온도", "type": "number", "unit": "°C"}]
    data = {"version": 1, "edits": [], "tables": {"t": {"name": "온도", "grain": "g", "asof": "a", "columns": columns, "rows": [[50.5]]}},
            "items": {"s": {"table": "t", "shape": "single", "measure": {"op": "mean", "col": "v"}}}}
    q = questions.from_data(data, {"s": {"part": "p", "unit": "℃", "target": 50}})["questions"][0]
    assert q["kind"] == "target" and "50.5°C는 목표 50°C보다 0.5°C 높아요" == q["answer"]


@pytest.mark.parametrize("scale", [1, 0.001, 1e-9, 1e-12])
def test_h29_change_evidence_recomputes_to_the_answer(scale):
    import tables
    rows = _moves({"A": (0, 11), "B": (0, 14)})
    q = _h26(rows, {"s": _sum_item(scale=scale)})[0]
    data = {"tables": {"t": {"name": "생산", "grain": "g", "asof": "a", "columns": MONTHLY, "rows": rows}}}
    def series(rule):
        return {p["label"]: p["value"] * rule.get("scale_after", 1) for p in tables.compute(data, rule)[0]["series"]}
    total, before, after = map(series, q["evidence"]["rules"])
    assert after["B"] - before["B"] == pytest.approx(_facts(q)["B"], rel=1e-9, abs=0) == pytest.approx(14 * scale, rel=1e-9, abs=0)
    assert total["2026-02"] - total["2026-01"] == pytest.approx(_facts(q)["전체 증감"], rel=1e-9, abs=0)


# ---------- HANDOFF section 30: §29 re-audit fixes ----------

def test_h30_question_facts_change_and_target_gap_require_context(tmp_path):
    import json
    import editor
    from playwright.sync_api import sync_playwright
    from test_source_table_ui import make_cross_html

    draft = tmp_path / "시안.html"
    draft.write_text(make_cross_html(), encoding="utf-8")
    ed = editor.Editor(draft)
    st = ed.api("state", {})
    col_key = ed.api("table", {})["tables"]["sales"]["columns"][2]["key"]
    ed.api("rebind", {"version": st["version"], "edits": [{"table": "sales", "row": 5, "col": col_key, "value": 55}]})

    ideas = [
        {"type": "time", "first": "trend", "width": 4, "name": "가", "why": "독일 매출이 25원입니다."},
        {"type": "time", "first": "trend", "width": 4, "name": "나", "why": "전체 매출이 35원입니다."},
        {"type": "time", "first": "trend", "width": 4, "name": "다", "why": "독일이 +25원 늘었어요."},
    ]
    (tmp_path / "시안.ideas.json").write_text(json.dumps(ideas, ensure_ascii=False), encoding="utf-8")
    server, url = _start_editor_server(draft)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 900})
            page.goto(url, wait_until="networkidle")
            cards = page.locator(".idea-card")
            cards.first.wait_for(state="visible", timeout=5000)
            texts = [c.inner_text() for c in cards.all()]
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    assert "추천 문구의 25원을 확인할 수 없어 뺐어요" in texts[0]
    assert "추천 문구의 35원을 확인할 수 없어 뺐어요" in texts[1]
    assert "확인할 수 없어" not in texts[2]

    # Equipment target question: gap fact 3.75%p requires target/gap wording.
    eq_texts = _notices(tmp_path, "equipment", [
        {"type": "target", "first": "main", "why": "현재 가동률 3.75%p입니다."},
        {"type": "target", "first": "main", "why": "목표보다 3.75%p 낮아요."},
        {"type": "target", "first": "main", "why": "목표에 3.75%p 못 미쳐요."},
    ])
    assert "추천 문구의 3.75%p" in eq_texts[0] and "확인할 수 없어" in eq_texts[0]
    assert "확인할 수 없어" not in eq_texts[1]
    assert "확인할 수 없어" not in eq_texts[2]


def test_h30_checkable_preserves_small_delta_on_large_baseline():
    import questions
    import tables
    cases = [
        (1e-12, [["2026-01", "A", "CVD", 1_000_000_000_000], ["2026-01", "B", "CVD", 1_000_000_000_000],
                 ["2026-02", "A", "CVD", 1_000_000_000_011], ["2026-02", "B", "CVD", 1_000_000_000_014]], 1.4e-11, 2.5e-11),
        (1e-9, [["2026-01", "A", "CVD", 1e9], ["2026-01", "B", "CVD", 1e9],
                ["2026-02", "A", "CVD", 1e9 + 0.04], ["2026-02", "B", "CVD", 1e9 + 0.06]], 6e-11, 1e-10),
    ]
    for scale, rows, exp_b, exp_ov in cases:
        q = _h26(rows, {"s": _sum_item(scale=scale)})[0]
        data = {"tables": {"t": {"name": "생산", "grain": "g", "asof": "a", "columns": MONTHLY, "rows": rows}}}
        def series(rule):
            s = questions.exact(rule.get("scale_after", 1))
            return {p["label"]: questions.exact(p["value"]) * s for p in tables.compute(data, rule)[0]["series"]}
        total, before, after = map(series, q["evidence"]["rules"])
        assert "scale_after" in q["evidence"]["rules"][1] and "scale_after" in q["evidence"]["rules"][2]
        assert float(after["B"] - before["B"]) == pytest.approx(exp_b, rel=1e-6, abs=0)
        assert float(total["2026-02"] - total["2026-01"]) == pytest.approx(exp_ov, rel=1e-6, abs=0)


def test_h30_word_boundaries_and_natural_korean_wording():
    import parts
    from playwright.sync_api import sync_playwright
    catalog = parts.catalog()
    def part(shape, values, title="두께"):
        return {"values": values, "profile": inventory.profile(shape, values, title, catalog), "title": title}
    steps = part("series", {"unit": "nm", "series": [{"label": f"2026-0{i}", "value": v} for i, v in enumerate((100, 30, None, 40), 1)]})
    met = part("series", {"unit": "nm", "limits": {"lower": 49, "upper": 51},
                          "series": [{"label": f"{i:02d}:00", "value": v} for i, v in enumerate((50.1, 50.0, None, 50.3, 50.6, 50.7, 51.2, 50.9), 6)]})
    temp = part("single", {"value": 50.5, "target": 50, "unit": "°C"}, "온도")
    cool = part("single", {"value": 49.5, "target": 50, "unit": "°C"}, "온도")
    cases = [
        # P1-3: 1-syllable substring false positives must be rejected
        (steps, "선폭 70nm입니다", False), (met, "선폭 1.2nm입니다", False),
        (steps, "오늘 10nm입니다", False), (met, "오늘의 값은 0.3nm입니다", False),
        (steps, "한 줄 10nm입니다", False),
        # P2-5: natural Korean wording must be accepted
        (steps, "빠진 값이 1개 있어요", True), (steps, "비어 있는 값이 1개 있어요", True),
        (steps, "빈 값이 1개 있어요", True), (steps, "측정값 1개 빠졌어요", True),
        (steps, "70nm만큼 흔들렸어요", True), (steps, "70nm만큼 변동했어요", True),
        (met, "최고와 최저 사이 1.2nm입니다", True),
        (steps, "10nm만큼 늘었어요", True), (steps, "10nm 정도 올랐어요", True),
        (met, "0.3nm만큼 줄었어요", True), (met, "규격 외 1건입니다", True),
        (temp, "목표에 0.5°C 못 미쳐요", False), (cool, "목표에 0.5°C 못 미쳐요", True), (temp, "현재 온도가 0.5°C입니다", False),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const f = make([]);
            return arg.map(([part, why]) => {
              document.body.replaceChildren();
              const node = document.createElement("div");
              node.setAttribute("data-values", JSON.stringify(part.values));
              document.body.append(node);
              f.setItems([{id: "p", title: part.title, node, profile: part.profile}]);
              return f.verifyIdeaText({name: "", why}, f.buildVerificationPool({first: "p"}, null)).valid;
            });
        """, [c[:2] for c in cases])
        browser.close()
    assert [(c[1], ok) for c, ok in zip(cases, got) if ok is not c[2]] == []


def test_h30_null_event_end_does_not_add_negative_duration():
    import parts
    from playwright.sync_api import sync_playwright
    ev_vals = {"unit": "분", "events": [{"start": 0, "end": 60, "label": "RUN"}, {"start": 100, "end": None, "label": "PM"}]}
    ev_prof = inventory.profile("events", ev_vals, "상태", parts.catalog())
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const f = make([]);
            document.body.replaceChildren();
            const node = document.createElement("div");
            node.setAttribute("data-values", JSON.stringify(arg.values));
            document.body.append(node);
            f.setItems([{id: "ev", title: "상태", node, profile: arg.profile}]);
            const pool = f.buildVerificationPool({first: "ev"}, null);
            return [
              f.verifyIdeaText({name: "", why: "구간이 -100분입니다."}, pool).valid,
              f.verifyIdeaText({name: "", why: "구간이 60분입니다."}, pool).valid,
            ];
        """, {"values": ev_vals, "profile": ev_prof})
        browser.close()
    assert got == [False, True]


def test_h30_scale_unit_handles_jo_shift_and_million_won():
    import parts
    from playwright.sync_api import sync_playwright
    catalog = parts.catalog()
    shift = {"values": {"value": 3, "unit": "조"}, "profile": inventory.profile("single", {"value": 3, "unit": "조"}, "근무", catalog)}
    mill = {"values": {"value": 1.5, "unit": "백만원"}, "profile": inventory.profile("single", {"value": 1.5, "unit": "백만원"}, "매출", catalog)}
    cases = [
        (shift, "근무가 3조입니다.", True),
        (shift, "불량이 3,000,000,000,000개입니다.", False),
        (mill, "매출이 1.5백만원입니다.", True),
        (mill, "매출이 150만원입니다.", True),
        (mill, "매출이 1,500,000원입니다.", True),
        (mill, "매출이 1.5원입니다.", False),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const f = make([]);
            return arg.map(([part, why]) => {
              document.body.replaceChildren();
              const node = document.createElement("div");
              node.setAttribute("data-values", JSON.stringify(part.values));
              document.body.append(node);
              f.setItems([{id: "p", title: "지표", node, profile: part.profile}]);
              return f.verifyIdeaText({name: "", why}, f.buildVerificationPool({first: "p"}, null)).valid;
            });
        """, [c[:2] for c in cases])
        browser.close()
    assert [(c[1], ok) for c, ok in zip(cases, got) if ok is not c[2]] == []


def test_h30_target_unit_spelling_merges_and_fixes_particle():
    import questions
    assert questions.josa("101℃", "은", "는") == "101℃는"
    assert questions._plain_unit("㎕") == questions._plain_unit("µL")
    assert questions._plain_unit("㎖") == questions._plain_unit("mL")
    cols = [{"key": "tm", "name": "시각", "type": "time"}, {"key": "temp", "name": "온도", "type": "number", "unit": "°C"}]
    data = {"version": 1, "edits": [], "tables": {"t": {"name": "챔버", "grain": "1회", "asof": "14:00", "columns": cols, "rows": [["14:00", 50.5]]}},
            "items": {"cur": {"table": "t", "shape": "single", "measure": {"op": "last", "col": "temp", "scale": 2}}}}
    meta = {"cur": {"part": "p1", "title": "온도", "unit": "°C", "targets": [
        {"part": "p1", "title": "온도A", "unit": "°C", "target": 100},
        {"part": "p2", "title": "온도B", "unit": "℃", "target": 100},
    ]}}
    qs = [q for q in questions.from_data(data, meta)["questions"] if q["kind"] == "target"]
    assert len(qs) == 1
    assert qs[0]["answer"] == "101°C는 목표 100°C보다 1°C 높아요"


def test_h31_target_gap_is_not_accepted_as_the_target_itself():
    from playwright.sync_api import sync_playwright
    cases = [
        ("목표는 1.2nm인가?", False), ("목표 1.2nm를 넘었나?", False), ("목표값 1.2nm", False), ("1.2nm 목표를 넘었나?", False),
        ("1.2nm 목표보다 높은 이유는?", False), ("1.2nm 목표와 비교하면?", False), ("1.2nm 목표에서 벗어난 이유는?", False),
        ("목표는 50nm인가?", True), ("목표보다 1.2nm 높은 이유는?", True), ("목표 50nm 대비 1.2nm 차이", True),
        ("목표 대비 1.2nm", True), ("목표값보다 1.2nm", True), ("목표와 1.2nm 차이", True), ("목표까지 1.2nm", True),
        ("목표에 1.2nm 못 미친 이유는?", False), ("1.2nm 초과한 이유는?", True), ("목표 미달 1.2nm", False),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const ideas = make([]);
            ideas.setItems([{id: "p", title: "카드", node: document.createElement("div"), profile: {
                type: "target", shape: "single", axis: [], missing: 0, count: 1, unit: "nm", target: 50, stats: {value: 51.2}}}]);
            return arg.map(question => {
                const idea = {first: "p", question};
                return ideas.verifyIdeaText(idea, ideas.buildVerificationPool(idea, null)).valid;
            });""", [text for text, _ in cases])
        browser.close()
    assert dict(zip([text for text, _ in cases], got)) == dict(cases)


def _yield(n=1):
    import tables
    from htmldoc import Document
    source = (ROOT / "assets" / "semiconductor" / "yield" / f"{n}.html").read_text(encoding="utf-8")
    return source, tables.load(Document(source))


def test_h32_grouped_replacement_never_splits_a_yield_pair():
    import tables
    source, _ = _yield()
    head = "웨이퍼,검사,양품\n"
    refresh = lambda text, **k: tables.refresh_draft(source, {"wafer": head + text}, same_source=True, force=True, apply_changes=True, **k)
    grouped = {"by": ["웨이퍼"], "sums": ["검사", "양품"]}
    with pytest.raises(ValueError, match="W01"):
        refresh("W01,,490\nW01,500,450\nW02,500,485\nW03,400,360\n", **grouped)
    # Nothing is lost when a group is complete, or is one row that keeps its blank.
    after, _ = refresh("W01,250,240\nW01,250,250\nW02,,485\nW03,400,360\n", **grouped)
    from htmldoc import Document
    data = tables.load(Document(after))
    assert tables.compute(data, data["items"]["main"]) == ({"value": round(850 / 900 * 100, 10)}, 1)
    plain, _ = refresh("W01,,490\nW01,500,450\nW02,500,485\nW03,400,360\n")
    data = tables.load(Document(plain))
    assert tables.compute(data, data["items"]["main"]) == ({"value": 92.5}, 1)
    assert tables.compute(data, data["items"]["comparison"])[0]["series"][0] == {"label": "W01", "value": 90}


def test_h32_yield_drafts_pair_every_yield_and_mixed_groups_show_it():
    import json
    import tables
    plan = json.loads((ROOT / "assets" / "semiconductor" / "yield" / "plan.json").read_text(encoding="utf-8"))
    wanted = {"main", "comparison"}
    assert {k for k, v in plan["data"].items() if v.get("compute", {}).get("measure", {}).get("blank") == "pair"} == wanted
    for n in (1, 2, 3):
        _, data = _yield(n)
        assert {k for k, v in data["items"].items() if v.get("measure", {}).get("blank") == "pair"} == wanted
        data["tables"]["wafer"]["rows"] = [["W01", None, 490], ["W01", 500, 485], ["W02", 500, 450]]
        assert tables.compute(data, data["items"]["comparison"]) == (
            {"series": [{"label": "W01", "value": 97}, {"label": "W02", "value": 90}]}, 1)


def test_h32_excluded_rows_are_the_missing_count_of_a_computed_number():
    import parts
    from playwright.sync_api import sync_playwright
    catalog = parts.catalog()
    def card(values):
        values = {"unit": "%", **values}
        return {"values": values, "profile": inventory.profile("single", values, "수율", catalog), "title": "수율"}
    left, whole = card({"value": 95.5333, "excluded": 1}), card({"value": 96.15})
    cases = [(left, "결측 1개 제외", 1, True), (left, "결측 0개 제외", 0, False), (left, "결측 2개 제외", 2, False),
             (whole, "결측 0개", 0, True), (whole, "결측 1개 제외", 1, False)]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const ideas = make([]);
            return arg.map(([part, why, value]) => {
                document.body.innerHTML = "";
                const node = document.createElement("div");
                node.setAttribute("data-values", JSON.stringify(part.values));
                document.body.append(node);
                ideas.setItems([{id: "p", node, ...part}]);
                const idea = {first: "p", why};
                return [ideas.verifyIdeaText(idea, ideas.buildVerificationPool(idea, null)).valid,
                        ideas.evaluateEvidence({op: "missing", value}, part.profile, "p").valid];
            });""", [[a, b, c] for a, b, c, _ in cases])
        browser.close()
    assert got == [[ok, ok] for *_, ok in cases]
    assert "결측 1개" in left["profile"]["summary"]


def test_h32_a_blank_in_the_draft_reaches_the_suggestion_profile():
    import inventory as inv
    import tables
    from htmldoc import Document
    source, data = _yield()
    data["tables"]["wafer"]["rows"][0][1] = None
    changed = tables.apply(source, data)
    changed = changed if isinstance(changed, str) else changed[0]
    main = [p for p in inv.inventory(Document(changed)).values() if p.get("key") == "main"]
    assert main and all((p.get("excluded"), p["missing"]) == (1, 0) for p in main)


def test_h32_evidence_rows_are_the_rows_that_were_counted():
    import questions
    import tables
    _, data = _yield()
    data["tables"]["wafer"]["rows"][0][1] = None
    item = data["items"]["main"]
    assert tables.trace(data, item)["rows"] == [1, 2, 3]
    # With nothing left to count, point at the rows whose blanks explain it.
    assert tables.trace(data, data["items"]["comparison"], "W01")["rows"] == [0]
    data["tables"]["wafer"]["rows"] = [["W01", None, 490], ["W01", 500, 490], ["W02", 500, 450]]
    q = next(q for q in questions.from_data(data)["questions"] if q["kind"] == "extremum")
    assert q["evidence"]["rows"] == [1]


def test_h32_formula_names_the_conditions_of_ratios_and_row_counts():
    import tables
    _, data = _yield()
    item = data["items"]["main"]
    item["measure"]["where"] = [["wafer", "!=", "W01"]]
    assert "웨이퍼 != W01" in tables.explain(data, item)
    count = {"table": "wafer", "shape": "single", "measure": {"op": "rows", "where": [["wafer", "=", "W02"]]}}
    assert tables.explain(data, count) == "행 수(웨이퍼 = W02) · 표 ‘웨이퍼 검사’"


def test_h32_change_is_exact_on_a_huge_baseline():
    import random
    from fractions import Fraction
    base = 10_000_000_000_000
    q = _h26([["2026-01", "A", "CVD", base], ["2026-01", "B", "CVD", base],
              ["2026-02", "A", "CVD", base + 0.06], ["2026-02", "B", "CVD", base + 0.09]], {"s": _sum_item(scale=1e-6)})[0]
    assert [(f["label"], f["value"]) for f in q["facts"][:2]] == [("B", 9e-8), ("전체 증감", 1.5e-7)]
    rng = random.Random(32)
    for _ in range(60):
        base, scale = rng.choice([0, 10**6, 10**12, 10**13]), rng.choice([1, 1e-9, 0.001, 100])
        rows = [[m, g, "CVD", base + rng.randint(0, 99) / 100] for m in ("2026-01", "2026-02") for g in "ABC"]
        q = next((q for q in _h26(rows, {"s": _sum_item(scale=scale)}) if q["kind"] == "change"), None)
        cell = {(m, g): Fraction(repr(v)) for m, g, _, v in rows}
        moved = {g: (cell["2026-02", g] - cell["2026-01", g]) * Fraction(repr(scale)) for g in "ABC"}
        total = sum(moved.values())
        if not total or q is None:
            continue
        top = max((d for d in moved.values() if d * total > 0), key=abs)
        *leaders, overall = [f for f in q["facts"] if f["label"] in {*moved, "전체 증감"}]
        assert overall["value"] == float(total)
        assert {f["label"]: f["value"] for f in leaders} == {g: float(d) for g, d in moved.items() if d == top}


def test_h32_target_gap_on_a_huge_value_is_not_rounded_away():
    import questions
    assert questions.exact(10_000_000_000_000.06) - questions.exact(10_000_000_000_000) == questions.Decimal("0.06")
    assert questions.exact(12345678.300000001) == questions.Decimal("12345678.3")


def test_h32_target_words_name_the_right_number():
    import parts
    from playwright.sync_api import sync_playwright
    catalog = parts.catalog()
    def card(value, target, unit):
        values = {"value": value, "target": target, "unit": unit}
        return {"values": values, "profile": inventory.profile("single", values, "카드", catalog), "title": "카드"}
    above, below = card(51.2, 50, "nm"), card(81.25, 85, "%")
    cases = [
        # The gap or the current value stated as the target, and the target stated as the gap or the current value.
        (above, "목표 1.2nm와의 차이는 얼마인가요?", False), (above, "목표 1.2nm와의 차이는 50nm입니다", False),
        (above, "목표는 51.2nm입니다", False), (above, "목표 50nm와의 차이는 50nm입니다", False),
        (above, "목표보다 51.2nm 높아요", False), (above, "현재 값은 50nm입니다", False), (above, "1.2nm는 목표보다 높아요", False),
        (above, "목표는 50nm, 현재 51.2nm입니다", True), (above, "목표 50nm와의 차이는 1.2nm입니다", True),
        (above, "51.2nm로 목표보다 높아요", True), (above, "목표 50nm를 넘은 51.2nm입니다", True),
        (above, "51.2nm는 목표 대비 초과분입니다", False), (below, "85%는 목표 미달이에요", False),
        (below, "가동률 81.25%는 목표 미달이에요", True), (above, "51.2nm는 목표 초과예요", True), (above, "1.2nm는 목표 초과예요", True),
        (below, "현재 3.75%p 부족해요", True), (above, "지금 1.2nm 초과했어요", True),
        (below, "목표까지 3.75%p 높이려면?", True), (above, "목표까지 1.2nm 낮추려면?", True),
        # The wrong direction.
        (above, "목표보다 1.2nm 낮아요", False), (above, "목표에 1.2nm 못 미쳐요", False), (above, "목표 미달 1.2nm", False),
        (above, "목표보다 1.2nm 더 높아요", True), (above, "목표를 1.2nm 넘었어요", True), (above, "1.2nm 초과했어요", True),
        (below, "목표보다 3.75%p 높아요", False), (below, "목표에 3.75%p 못 미쳐요", True), (below, "목표 3.75%p 미달", True),
        # Natural wording, including the sentence the code itself writes.
        (above, "1.2nm만큼 목표를 초과했어요", True), (above, "1.2nm가 목표와의 차이입니다", True),
        (above, "1.2nm는 목표 대비 초과분입니다", True), (above, "1.2nm만큼 목표보다 높아요", True),
        (below, "81.25%는 목표 85%보다 3.75%p 낮아요", True), (above, "51.2nm는 목표 50nm보다 1.2nm 높아요", True),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const ideas = make([]);
            return arg.map(([part, why]) => {
                ideas.setItems([{id: "p", node: document.createElement("div"), ...part}]);
                const idea = {first: "p", why};
                return ideas.verifyIdeaText(idea, ideas.buildVerificationPool(idea, null)).valid;
            });""", [[part, text] for part, text, _ in cases])
        # The sentences of the target questions pass against their own facts.
        import questions
        table = {"name": "t", "grain": "g", "asof": "a", "columns": [{"key": "v", "name": "값", "type": "number", "unit": "%"}], "rows": [[81.25]]}
        data = {"tables": {"t": table}, "items": {"m": {"table": "t", "shape": "single", "measure": {"op": "last", "col": "v"}}}}
        qs = questions.from_data(data, {"m": {"part": "p", "title": "가동률", "unit": "%", "target": 85,
                                              "targets": [{"part": "p", "title": "가동률", "unit": "%", "target": 85}]}})["questions"]
        q = next(q for q in qs if q["kind"] == "target")
        own = _ideas_functions(browser.new_page(), """
            const ideas = make([arg.q]);
            ideas.setItems([{id: "p", node: document.createElement("div"), ...arg.part}]);
            return [arg.q.answer, arg.q.answer.replace("낮아요", "높아요"), "목표 {차이}와의 차이는 {목표}입니다"].map(why => {
                const idea = {first: "p", why};
                return ideas.verifyIdeaText(idea, ideas.buildVerificationPool(idea, arg.q)).valid;
            });""", {"q": q, "part": below})
        browser.close()
    assert [(text, ok) for (_, text, _), ok in zip(cases, got)] == [(text, ok) for _, text, ok in cases]
    assert own == [True, False, False]


def test_h32_compatibility_units_are_read_as_units():
    from playwright.sync_api import sync_playwright
    cases = [("5㎕", True), ("5 ㎕", True), ("5µL", True), ("5", True), ("5mL", False), ("5㎖", False), ("5㎎", False), ("5㎚", False)]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        got = _ideas_functions(browser.new_page(), """
            const ideas = make([]);
            ideas.setItems([{id: "p", title: "주입량", node: document.createElement("div"), profile: {
                type: "single", shape: "single", axis: [], missing: 0, count: 1, unit: "µL", stats: {value: 5}}}]);
            return arg.map(why => {
                const idea = {first: "p", why};
                return ideas.verifyIdeaText(idea, ideas.buildVerificationPool(idea, null)).valid;
            });""", [text for text, _ in cases])
        browser.close()
    assert list(zip([text for text, _ in cases], got)) == cases
