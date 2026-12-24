import json
import threading

import pytest

import check
import drafts
import editor
import inventory
import layout
import spec
from htmldoc import Document, ScopeError, atomic, digest, edit, guard, read
from test_browser import page, playwright
from test_editor import SAMPLE, draft, server

RETAIL = SAMPLE.parents[1] / "examples" / "retail" / "1.html"


@pytest.fixture
def retail_server(tmp_path):
    path = tmp_path / "소매 시안.html"
    atomic(path, read(RETAIL))
    instance = editor.EditorServer(("127.0.0.1", 0), editor.Handler)
    instance.host = f"127.0.0.1:{instance.server_port}"
    instance.origin = "http://" + instance.host
    instance.token = "retail-token"
    instance.editor = editor.Editor(path)
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance, path
    instance.shutdown()
    instance.server_close()
    thread.join()


def test_audit_api_and_part_id(draft):
    instance = editor.Editor(draft)
    res = instance.api("audit", {})
    assert isinstance(res["findings"], list)
    assert res["fix"] == sum(f["level"] == "고쳐야 함" for f in res["findings"])
    assert res["warn"] == sum(f["level"] != "고쳐야 함" for f in res["findings"])
    bad_source = read(draft).replace("가동률</h2>", "🚨 가동률</h2>", 1)
    findings = [f for f in check.static(bad_source) if f["rule"] == "emoji"]
    assert findings and findings[0]["part_id"] == "p2"


def test_all_6_palettes_pass_wcag_and_theme_restyle(tmp_path):
    assert set(drafts.MOODS) == {"cool", "warm", "ink", "forest", "slate", "plum"}
    for mood_id, (light, dark, _) in drafts.MOODS.items():
        for palette in (light, dark):
            bg, surface, ink, muted, _, accent, accent_text = [bytes.fromhex(s) for s in palette]
            for paper in (bg, surface):
                for fg in (ink, muted, accent):
                    assert check.contrast(paper, fg) >= 4.5, f"{mood_id} failed contrast"
            assert check.contrast(accent, accent_text) >= 4.5

    # Legacy sample has no dm-project theme metadata
    legacy = tmp_path / "legacy.html"
    atomic(legacy, read(SAMPLE))
    assert layout.theme_info(Document(read(legacy))) is None
    with pytest.raises(ValueError):
        editor.Editor(legacy).api("theme", {"version": digest(read(legacy)), "mood": "forest", "density": "compact"})

    # Planned draft supports all 6 moods & preserves <main> byte-for-byte
    path = tmp_path / "retail.html"
    before = read(RETAIL)
    atomic(path, before)
    doc_before = Document(before)
    info = layout.theme_info(doc_before)
    assert info and len(info["moods"]) == 6
    instance = editor.Editor(path)
    for target_mood in ("forest", "slate", "plum"):
        res = instance.api("theme", {"version": digest(instance.source), "mood": target_mood, "density": "compact"})
        assert res["name"] and res["sync"]["theme"]["mood"] == target_mood
        after = read(path)
        old_main = next(n for n in doc_before.nodes if n.tag == "main")
        new_doc = Document(after)
        new_main = next(n for n in new_doc.nodes if n.tag == "main")
        assert before[old_main.start:] == after[new_main.start:]
        assert list(new_doc.parts) == list(doc_before.parts)
        report = spec.collect(path, after)
        assert spec.signature(spec.rebuild(report)) == spec.signature(after)
    # Undo back to original
    for _ in range(3):
        instance.api("undo", {"version": digest(instance.source)})
    assert read(path) == before


def test_set_data_single_and_series_with_scope_guard(draft):
    before = read(draft)
    instance = editor.Editor(draft)
    # Single KPI data edit
    res = instance.api("set_data", {
        "id": "p2",
        "version": digest(before),
        "args": {"values": {"value": 98, "unit": "%", "series": [90, 93, 95, 98]}},
    })
    after_kpi = read(draft)
    assert guard(before, after_kpi, {"p2"}) == len(Document(before).parts) - 1
    assert res["sync"]["inventory"]["p2"]["summary"] == "현재 98%"
    # Series trend data edit
    res2 = instance.api("set_data", {
        "id": "p6",
        "version": digest(after_kpi),
        "args": {"values": {"unit": "%", "series": [
            {"label": "08시", "value": 81},
            {"label": "09시", "value": 88},
            {"label": "10시", "value": 95},
        ]}},
    })
    after_trend = read(draft)
    assert guard(after_kpi, after_trend, {"p6"}) == len(Document(before).parts) - 1
    assert res2["sync"]["inventory"]["p6"]["count"] == 3
    assert "08시" in after_trend
    # Invalid data rejected without modifying disk
    with pytest.raises(ValueError):
        instance.api("set_data", {
            "id": "p6",
            "version": digest(after_trend),
            "args": {"values": {"unit": "%", "series": [{"label": "08시", "value": "숫자아님"}]}},
        })
    assert read(draft) == after_trend
    # Undo twice restores exact original bytes
    instance.api("undo", {"version": digest(after_trend)})
    instance.api("undo", {"version": digest(after_kpi)})
    assert read(draft) == before


def test_batch_edit_and_autofix_api(draft):
    before = read(draft)
    instance = editor.Editor(draft)
    # Batch resize 2 parts in 1 atomic snapshot
    res = instance.api("batch", {
        "op": "set_style",
        "ids": ["p2", "p3"],
        "version": digest(before),
        "args": {"property": "grid-column", "value": "span 2"},
    })
    after_batch = read(draft)
    doc = Document(after_batch)
    assert "grid-column: span 2" in doc.parts["p2"].attrs["style"]
    assert "grid-column: span 2" in doc.parts["p3"].attrs["style"]
    assert res["sync"]["index"] == 1
    instance.api("undo", {"version": digest(after_batch)})
    assert read(draft) == before

    # Autofix strips emoji, snaps min-height to 4px multiple, and clears secondary accent
    dirty = before.replace("가동률</h2>", "🚨 가동률</h2>", 1)
    dirty, _ = edit(dirty, "set_style", "p3", property="min-height", value="103px")
    dirty, _ = edit(dirty, "set_style", "p4", property="--dm-accent", value="#e40084")
    atomic(draft, dirty)
    fixer = editor.Editor(draft)
    fix_res = fixer.api("autofix", {"version": digest(dirty)})
    assert fix_res["fixed"] >= 2
    cleaned = read(draft)
    assert "🚨" not in cleaned
    assert "min-height: 104px" in cleaned
    assert "#e40084" not in cleaned


def test_spec_api_and_history_jump(tmp_path):
    path = tmp_path / "retail.html"
    original = read(RETAIL)
    atomic(path, original)
    instance = editor.Editor(path)
    spec_res = instance.api("spec", {})
    assert "## " in spec_res["markdown"]
    assert spec_res["summary"]["parts"] == len(Document(original).parts)
    assert spec_res["diff"]["steps"] == 0

    first_id = next(iter(Document(original).parts))
    v1 = instance.api("set_field", {"id": first_id, "version": digest(instance.source),
                                    "args": {"field": "title", "value": "제목 수정 1"}})["version"]
    snap1 = read(path)
    v2 = instance.api("set_field", {"id": first_id, "version": v1,
                                    "args": {"field": "title", "value": "제목 수정 2"}})["version"]
    state = instance.api("state", {})
    assert len(state["history"]) == 3 and state["index"] == 2
    assert state["history"][2]["current"] is True
    instance.api("jump", {"version": v2, "index": 0})
    assert read(path) == original
    instance.api("jump", {"version": digest(original), "index": 1})
    assert read(path) == snap1


def test_zero_reload_live_dom_editing_and_data_editor_in_browser(page, server, draft):
    before = draft.read_bytes()
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    page.evaluate("window.__dmNoReload = true")
    # Select KPI card and edit title + live structured data without reloading page
    card = page.locator('[data-part-id="p2"]')
    card.click()
    expect(page.locator(".data-editor")).to_be_visible()
    page.get_by_label("현재 값").fill("97")
    page.get_by_role("button", name="데이터 반영").click()
    expect(card.locator('[data-field="value"]')).to_have_text("97")
    assert page.evaluate("window.__dmNoReload === true")
    # Edit title inline via panel input
    field = page.get_by_label("제목", exact=True)
    field.fill("실시간 가동률")
    field.press("Tab")
    expect(card.locator('[data-field="title"]')).to_have_text("실시간 가동률")
    assert page.evaluate("window.__dmNoReload === true")
    # Undo twice without reloading restores exact disk bytes
    page.locator(".wb-undo").click()
    expect(card.locator('[data-field="title"]')).to_have_text("가동률")
    page.locator(".wb-undo").click()
    expect(card.locator('[data-field="value"]')).to_have_text("94")
    assert page.evaluate("window.__dmNoReload === true")
    assert draft.read_bytes() == before


@pytest.mark.parametrize("width", [1360, 390])
def test_workbench_bar_viewport_grid_library_and_dual_audit_in_browser(page, server, draft, width):
    before = draft.read_bytes()
    page.set_viewport_size({"width": width, "height": 840})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    rail = page.locator(".ideas")
    expect(rail.locator(".quick-bar")).to_be_visible()
    # Color scheme preview injects style and cleans up on editor disable
    rail.locator(".scheme-cycle").click()
    assert page.evaluate("Boolean(document.getElementById('dm-preview-scheme'))")
    if width == 1360:
        expect(page.locator(".workbench-bar")).to_be_visible()
        page.locator(".wb-view button[data-view='768']").click()
        assert page.evaluate("Boolean(document.getElementById('dm-preview-viewport'))")
        page.locator(".wb-grid-btn").click()
        expect(page.locator(".grid-overlay")).to_be_visible()
    page.get_by_role("button", name="에디터 끄기").click()
    assert not page.evaluate("Boolean(document.getElementById('dm-preview-scheme'))")
    assert not page.evaluate("Boolean(document.getElementById('dm-preview-viewport'))")
    expect(page.locator(".workbench-bar")).to_be_hidden()
    expect(page.locator(".grid-overlay")).to_be_hidden()
    page.get_by_role("button", name="에디터 켜기").click()
    # Live dual-engine audit modal opens cleanly
    rail.get_by_role("button", name="품질 검사").click()
    expect(page.locator(".audit-modal")).to_be_visible()
    expect(page.locator(".audit-summary")).to_be_visible()
    page.locator(".audit-modal").get_by_role("button", name="닫기").click()
    # Component Library modal searches & inserts a part cleanly
    if width == 1360:
        page.locator(".workbench-bar").get_by_role("button", name="부품").click()
        expect(page.locator(".library-modal")).to_be_visible()
        page.get_by_label("부품 창고 검색").fill("동그란")
        expect(page.locator(".library-card").first).to_be_visible()
        page.locator(".library-modal").get_by_role("button", name="닫기").click()
    # Ctrl+K quick command palette navigates to a part
    page.keyboard.press("Control+k")
    expect(page.locator(".palette-modal")).to_be_visible()
    page.locator(".palette-modal .palette-input").fill("가동률")
    page.keyboard.press("Enter")
    expect(page.locator(".panel h2")).to_contain_text("가동률")
    expect(page.locator(".contrast-pill")).to_contain_text("대비")
    if width == 390:
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        assert page.locator(".panel").bounding_box()["width"] <= 390
    assert draft.read_bytes() == before


def test_canvas_multiselect_bulk_and_inline_dblclick_edit(page, server, draft):
    before = draft.read_bytes()
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    # Double-click inline title edit
    title_el = page.locator('[data-part-id="p2"] [data-field="title"]')
    title_el.dblclick()
    inline = page.locator(".inline-edit")
    expect(inline).to_be_visible()
    inline.fill("인라인 제목")
    inline.press("Enter")
    expect(title_el).to_have_text("인라인 제목")
    # Shift+Click multi-select 2 cards -> bulk bar resize -> undo
    page.locator('[data-part-id="p2"]').click(modifiers=["Shift"])
    page.locator('[data-part-id="p3"]').click(modifiers=["Shift"])
    expect(page.locator(".bulk-bar")).to_be_visible()
    expect(page.locator(".bulk-bar strong")).to_contain_text("2개 선택됨")
    page.locator(".bulk-bar").get_by_role("button", name="2열").click()
    expect(page.locator('[data-part-id="p2"]')).to_have_attribute("style", "grid-column: span 2")
    expect(page.locator('[data-part-id="p3"]')).to_have_attribute("style", "grid-column: span 2")
    # Undo twice restores exact bytes
    page.locator(".wb-undo").click()
    expect(page.locator('[data-part-id="p2"]')).to_have_attribute("style", "")
    page.locator(".wb-undo").click()
    expect(title_el).to_have_text("가동률")
    assert draft.read_bytes() == before


def test_mix_studio_split_compare_width_reorder_and_tablet_mobile(page, server, draft):
    before = draft.read_bytes()
    atomic(draft.with_suffix(".ideas.json"), read(SAMPLE.with_suffix(".ideas.json")))
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    page.locator(".idea").nth(1).click()
    expect(page.locator(".studio")).to_be_visible()
    # Split before/after compare mode renders 2 side-by-side iframes
    page.get_by_role("button", name="나란히 비교").click()
    expect(page.locator(".split-pane")).to_have_count(2)
    # Tablet 768px & Mobile 390px + Dark preview toggles
    page.get_by_role("button", name="태블릿 768px").click()
    expect(page.locator(".canvas-stage.tablet")).to_be_visible()
    page.get_by_role("button", name="휴대폰 390px").click()
    expect(page.locator(".canvas-stage.mobile")).to_be_visible()
    page.locator(".canvas-bar").get_by_role("button", name="어둡게").click()
    # Adjust width and reorder in .mix-adjust (outside .choices!)
    expect(page.locator(".mix-adjust")).to_be_visible()
    page.get_by_role("button", name="전체", exact=True).click()
    expect(page.locator(".mix-width")).to_contain_text("4 / 4열")
    page.get_by_role("button", name="같은 구역에서 아래로").click()
    # Apply closes studio, hides .ideas, and 1-click undo restores original bytes
    page.locator(".accept").click()
    expect(page.locator(".studio")).to_be_hidden()
    expect(page.locator(".ideas")).to_be_hidden()
    expect(page.locator(".toast button")).to_be_visible()
    assert draft.read_bytes() != before
    page.locator(".toast button").click()
    expect(page.locator(".toast")).to_contain_text("되돌렸어요")
    assert draft.read_bytes() == before


def test_theme_switcher_and_spec_dialog_in_browser(page, retail_server):
    srv, path = retail_server
    before = path.read_bytes()
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect
    page.locator(".ideas").get_by_role("button", name="설계서").click()
    expect(page.locator(".spec-modal")).to_be_visible()
    expect(page.locator(".spec-pre")).to_contain_text("온라인 소매 매출")
    page.locator(".spec-modal").get_by_role("button", name="닫기").click()
    page.get_by_role("button", name="메모 보기").click()
    expect(page.locator(".theme-box")).to_be_visible()
    expect(page.locator(".theme-box .swatch")).to_have_count(6)
    page.locator(".theme-box").get_by_role("button", name="깊은 포레스트").click()
    expect(page.locator(".toast")).to_contain_text("테마를 적용했어요")
    assert path.read_bytes() != before
    page.locator(".toast button").click()
    expect(page.locator(".toast")).to_contain_text("되돌렸어요")
    assert path.read_bytes() == before
