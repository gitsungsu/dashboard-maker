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
    ok = _cards(tmp_path, [{"why": "2026년 3월은 170원입니다."}, {"why": "1월은 120원입니다."}, {"why": "상위 3개 시장을 봅니다."}])
    assert all("확인할 수 없어" not in text for text, _ in ok)
    bad = _cards(tmp_path, [{"why": "12월은 120원입니다."}, {"why": "영국이 330%입니다."}, {"why": "매출이 2배입니다."}])
    for (text, _), token in zip(bad, ("12월을", "330%를", "2배를")):
        assert f"추천 문구의 {token} 확인할 수 없어 뺐어요" in text


def test_computed_answer_names_its_own_question_and_stays_visible_on_phones(tmp_path):
    asked = _cards(tmp_path, [{"question": "매출이 가장 컸던 달은?"}, {}, {}])
    assert "매출이 가장 컸던 달은?" in asked[0][0] and "표에서 계산 · 2026-02 → 2026-03" in asked[0][0]
    assert _cards(tmp_path, [{}, {}, {}], width=390)[0][1] is True
