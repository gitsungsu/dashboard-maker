"""Stage 3 Part B (export.py interactive HTML) tests covering trap 6 and criteria 7-10, 12."""
import json
import time
from pathlib import Path

import pytest

import check
import drafts
import editor
import export
import parts
import tables
from htmldoc import Document, atomic, read, splice
from test_browser import page, playwright
from test_handoff_v4 import make_server
from test_semiconductor import ROOT
from test_source_table_ui import make_cross_html, make_cross_plan

METRO = ROOT / "metrology" / "1.html"
YIELD = ROOT / "yield" / "1.html"


# --- Trap 6: naive splice triggers `derived`, export.py verification passes ---
def test_trap6_naive_splice_fails_derived_while_export_passes():
    source = make_cross_html()
    res = tables.view(source, [{"table": "sales", "column": "market", "in": ["독일"]}])
    doc = Document(source)
    node = doc.parts["total"]
    naive = splice(source, [(node.start, node.end, res["parts"]["total"])])
    assert any(f["rule"] == "derived" for f in check.static(naive))

    html, info = export.build_interactive(source)
    assert info["state_count"] == 18
    assert not [f for f in check.static(html) if f["level"] == "고쳐야 함"]


# --- Criterion 8: state limit compaction & --without ---
def test_state_limit_compaction_and_without():
    # 6 months × 2 markets => 21 * 3 = 63 > 36 => compacted to 3 * 3 = 9
    plan = make_cross_plan()
    plan["tables"]["sales"]["rows"] = [
        [f"2026-{m:02d}", mkt, m * 10 + (1 if mkt == "영국" else 0)]
        for m in range(1, 7) for mkt in ("영국", "독일")
    ]
    plan = drafts.validate(plan)
    src = drafts.draft_page(plan, plan["drafts"][0])
    html, info = export.build_interactive(src)
    assert info["raw_states"] == 63
    assert info["compact_time"] is True
    assert info["state_count"] == 9
    assert 'data-filter-role="half"' in html

    # 12 markets × 3 months => 13 * 3 = 39 > 36 even after compaction => blocked
    plan12 = make_cross_plan()
    plan12["tables"]["sales"]["rows"] = [
        [f"2026-{m:02d}", f"M{i:02d}", 10]
        for m in range(1, 4) for i in range(1, 13)
    ]
    plan12 = drafts.validate(plan12)
    src12 = drafts.draft_page(plan12, plan12["drafts"][0])
    with pytest.raises(ValueError, match="39|36"):
        export.build_interactive(src12)

    # Excluding date-range ("rng") succeeds with 13 states
    html12, info12 = export.build_interactive(src12, without=["rng"])
    assert info12["state_count"] == 13
    assert "이 파일에서는 전체로 고정" in html12


# --- Criterion 7, 9, 10: file:// offline playback, sequential 90ms+ clicks, keyboard, responsive ---
def test_interactive_export_file_url_offline_and_sequential(page, tmp_path):
    source = make_cross_html()
    html, info = export.build_interactive(source)
    out = tmp_path / "움직이는 매출.html"
    atomic(out, html)
    assert info["state_count"] == 18

    # Reject opening exported HTML in editor
    with pytest.raises(ValueError, match="내보낸|원래 시안"):
        editor.Editor(out)

    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(out.as_uri())
    expect = playwright.expect

    market = page.locator('select[data-filter-column="market"]')
    start = page.locator('select[data-filter-role="start"]')
    total = page.locator('[data-part-id="total"] [data-field="value"]')
    banner = page.locator(".dm-filter-banner")

    expect(total).to_have_text("430")
    market.select_option("독일")
    expect(total).to_have_text("100")
    expect(banner).to_contain_text("시장 독일")

    market.select_option("영국")
    expect(total).to_have_text("330")
    expect(market).to_have_value("영국")

    start.select_option("2026-02")
    expect(total).to_have_text("230")
    expect(market).to_have_value("영국")

    market.select_option("")
    expect(total).to_have_text("310")
    expect(start).to_have_value("2026-02")

    # Click 필터 끄기 with 120ms human hold -> restores exact initial screen
    banner.locator("button").click(delay=120)
    expect(banner).to_be_hidden()
    expect(total).to_have_text("430")
    expect(market).to_have_value("")
    expect(start).to_have_value("2026-01")

    # Zero network requests (only file:// document itself)
    assert all(url.startswith("file://") for url in requests)

    # Responsive checks: 390, 768, 1360 x light/dark
    for width in (390, 768, 1360):
        page.set_viewport_size({"width": width, "height": 840})
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


# --- Criterion 12: CD 36-state export completes in < 10s ---
def test_cd_36_states_export_under_10s(tmp_path):
    base = read(METRO)
    data = tables.load(Document(base))
    # Connect a date-range control to CD time column
    rng = parts.render(
        "date-range", "dates", part_id="rng", name="기간 선택기", slot="2행 1열",
        style="grid-column: span 6",
        fields={"title": "기간 선택기"},
        values=tables.control_values(data, {"table": "cd", "column": "time"}),
    )
    src = base.replace("</main>", rng + "</main>", 1)
    t0 = time.perf_counter()
    html, info = export.build_interactive(src)
    elapsed = time.perf_counter() - t0
    assert info["state_count"] == 36
    assert elapsed < 10.0, f"CD 36-state export took {elapsed:.2f}s"
    assert not [f for f in check.static(html) if f["level"] == "고쳐야 함"]


# --- Review follow-ups ---
def test_export_never_overwrites_the_draft_or_other_files(tmp_path):
    source = make_cross_html()
    draft, other, out = tmp_path / "시안.html", tmp_path / "다른 파일.html", tmp_path / "움직임.html"
    atomic(draft, source)
    atomic(other, "그대로 둘 내용")
    assert export.main([str(draft), "--out", str(draft)]) == 1
    assert export.main([str(draft), "--out", str(other)]) == 1
    assert read(draft) == source and read(other) == "그대로 둘 내용"
    assert export.main([str(draft), "--out", str(out)]) == 0
    assert export.main([str(draft), "--out", str(out)]) == 0


def test_going_back_shows_numbers_for_the_restored_choice(page, tmp_path):
    out = tmp_path / "움직임.html"
    atomic(out, export.build_interactive(make_cross_html())[0])
    page.goto(out.as_uri())
    page.locator('select[data-filter-role="category"]').select_option("독일")
    page.goto("about:blank")
    page.go_back()
    chosen = page.locator('select[data-filter-role="category"]').input_value()
    value = page.locator('[data-part-id="total"] [data-field="value"]')
    playwright.expect(value).to_have_text("100" if chosen == "독일" else "430")
    page.locator('select[data-filter-role="category"]').select_option("영국")
    page.locator(".dm-filter-banner button").focus()
    page.keyboard.press("Enter")
    playwright.expect(value).to_have_text("430")
    assert page.evaluate("document.activeElement.tagName") == "SELECT"


@pytest.mark.parametrize("name", ["설계서.md", "깨끗한 HTML", "움직이는 HTML"])
def test_download_buttons_really_save_a_file(page, make_server, name):
    srv, _ = make_server(make_cross_html(), "download.html")
    page.goto(srv.origin + "/?token=" + srv.token)
    page.get_by_role("button", name="설계서", exact=True).first.click()
    button = page.get_by_role("button", name=name)
    playwright.expect(button).to_be_enabled()
    with page.expect_download(timeout=10_000) as saved:
        button.click(delay=90)
    text = Path(saved.value.path()).read_text(encoding="utf-8")
    assert "월×시장 합성 매출" in text
    assert ("dm-views" in text) == (name == "움직이는 HTML")
