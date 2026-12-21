"""Regression tests for HANDOFF.md §§8–14 (Dashboard Studio Pro v4)."""
import json
import threading
from pathlib import Path

import pytest

import check
import editor
import inventory
import layout
import parts
import spec
from htmldoc import Document, atomic, digest, edit, read, with_attrs
from test_browser import page, playwright
from test_editor import SAMPLE, draft, server

RETAIL = SAMPLE.parents[1] / "examples" / "retail" / "1.html"
METRO1 = SAMPLE.parents[1] / "semiconductor" / "metrology" / "1.html"
METRO2 = SAMPLE.parents[1] / "semiconductor" / "metrology" / "2.html"


@pytest.fixture
def make_server(tmp_path):
    servers = []

    def _start(source_text, name="시안.html"):
        path = tmp_path / name
        atomic(path, source_text)
        srv = editor.EditorServer(("127.0.0.1", 0), editor.Handler)
        srv.host = f"127.0.0.1:{srv.server_port}"
        srv.origin = "http://" + srv.host
        srv.token = "v4-token"
        srv.editor = editor.Editor(path)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        servers.append((srv, thread))
        return srv, path

    yield _start
    for srv, thread in servers:
        srv.shutdown()
        srv.server_close()
        thread.join()


# --- P0-1: Single-value init, no-op save, explicit null vs 0 ---
def test_p0_single_value_init_noop_null_and_zero(page, server, draft):
    before = draft.read_bytes()
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect

    card = page.locator('[data-part-id="p2"]')
    card.click()
    cur_inp = page.get_by_label("현재 값")
    expect(cur_inp).to_have_value("94")

    # Unchanged submit must be a 0-byte no-op with no undo step
    page.get_by_role("button", name="데이터 반영").click()
    expect(page.locator(".toast")).to_contain_text("이미 같은 내용이에요.")
    assert draft.read_bytes() == before
    assert page.locator(".wb-step").inner_text() == "1/1"

    # Explicitly clearing sets stored value: null and rendered "값 없음"
    cur_inp.fill("")
    page.get_by_role("button", name="데이터 반영").click()
    expect(card.locator('[data-field="value"]')).to_have_text("값 없음")
    doc_null = Document(read(draft))
    assert parts.data(doc_null, doc_null.parts["p2"])[1]["value"] is None

    # Setting 0 stores 0 (never null) and renders "0"
    cur_inp.fill("0")
    page.get_by_role("button", name="데이터 반영").click()
    expect(card.locator('[data-field="value"]')).to_have_text("0")
    doc_zero = Document(read(draft))
    assert parts.data(doc_zero, doc_zero.parts["p2"])[1]["value"] == 0

    # Undo twice restores exact bytes
    page.locator(".wb-undo").click()
    expect(card.locator('[data-field="value"]')).to_have_text("값 없음")
    page.locator(".wb-undo").click()
    expect(card.locator('[data-field="value"]')).to_have_text("94")
    assert draft.read_bytes() == before


# --- P0-2: Unified KPI value/unit edits & display-vs-stored mismatch check ---
def test_p0_kpi_field_edits_route_through_set_data(page, server, draft):
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect

    card = page.locator('[data-part-id="p2"]')
    card.click()
    val_field = page.locator(".panel").get_by_label("값", exact=True)
    val_field.fill("91")
    val_field.press("Tab")
    expect(card.locator('[data-field="value"]')).to_have_text("91")
    doc = Document(read(draft))
    assert parts.data(doc, doc.parts["p2"])[1]["value"] == 91

    # Inline dblclick on unit also routes through set_data
    unit_el = card.locator('[data-field="unit"]')
    unit_el.dblclick()
    inline = page.locator(".inline-edit")
    inline.fill("점")
    inline.press("Enter")
    expect(unit_el).to_have_text("점")
    doc2 = Document(read(draft))
    assert parts.data(doc2, doc2.parts["p2"])[1]["unit"] == "점"
    assert not [f for f in check.static(read(draft)) if f["rule"] == "mismatch"]


def test_p0_mismatch_commas_equal_and_real_diff_caught():
    meta = parts.catalog()["kpi"]
    assert inventory.display_mismatch(meta, {"value": "1,000", "unit": "건"}, {"value": 1000, "unit": "건"}) is None
    mm = inventory.display_mismatch(meta, {"value": "99", "unit": "%"}, {"value": 94, "unit": "%"})
    assert mm and mm["value_diff"] and mm["shown_value"] == "99" and mm["stored_value"] == "94"

    bad = read(SAMPLE).replace('<strong data-field="value">94</strong>', '<strong data-field="value">99</strong>', 1)
    rules = [f["rule"] for f in check.static(bad) if f.get("part_id") == "p2"]
    assert "mismatch" in rules


def test_p0_audit_resolves_mismatch_in_browser(page, make_server):
    bad = read(SAMPLE).replace('<strong data-field="value">94</strong>', '<strong data-field="value">99</strong>', 1)
    srv, path = make_server(bad, "불일치.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect
    page.locator(".data-pill").click()
    expect(page.locator(".audit-modal")).to_be_visible()
    expect(page.locator(".audit-resolve")).to_be_visible()
    page.get_by_role("button", name="저장값으로 맞추기").click()
    expect(page.locator('[data-part-id="p2"] [data-field="value"]')).to_have_text("94")
    assert not [f for f in check.static(read(path)) if f["rule"] == "mismatch"]


# --- P0-3: spec.verify catches data edits, legacy scope warning, user_modified provenance ---
def test_p0_spec_verify_data_and_legacy_scope(tmp_path):
    draft_path = tmp_path / "retail.html"
    source = read(RETAIL)
    atomic(draft_path, source)
    spec_path = tmp_path / "설계서.json"
    saved = spec.collect(draft_path, source)
    atomic(spec_path, json.dumps(saved, ensure_ascii=False))
    assert spec.verify(spec_path, draft_path) is True
    assert spec.verify_details(spec_path, draft_path)["scope"] == "layout+data"

    # Mutate stored numeric value -> verify MUST fail
    mutated, _ = edit(source, "set_data", "main", values={"value": 999.9, "unit": "만 GBP"})
    atomic(draft_path, mutated)
    assert spec.verify(spec_path, draft_path) is False
    details = spec.verify_details(spec_path, draft_path)
    assert details["layout_ok"] is True
    assert details["data_ok"] is False
    assert "main" in details["mismatches"]

    # Legacy spec without values -> layout-only warning
    atomic(draft_path, source)
    legacy = json.loads(read(spec_path))
    for p in legacy["parts"]:
        p.pop("values", None)
    legacy_path = tmp_path / "legacy.json"
    atomic(legacy_path, json.dumps(legacy, ensure_ascii=False))
    ld = spec.verify_details(legacy_path, draft_path)
    assert ld["ok"] is True and ld["scope"] == "layout-only" and ld["warnings"]


def test_p0_public_data_edit_marks_user_modified_and_undo_restores(tmp_path):
    path = tmp_path / "retail.html"
    before = read(RETAIL)
    atomic(path, before)
    inst = editor.Editor(path)
    res = inst.api("set_data", {
        "id": "main",
        "version": digest(before),
        "args": {"values": {"value": 950, "unit": "만 GBP"}},
    })
    after = read(path)
    doc = Document(after)
    flds, vals = parts.data(doc, doc.parts["main"])
    assert vals["user_modified"] is True
    assert vals["fake"] is False
    assert vals["source"]["name"] == "UCI · D. Chen"
    assert "공개 자료 기반 · 사용자 수정" in flds["asof"]
    assert not [f for f in check.static(after) if f["rule"] == "source"]

    inst.api("undo", {"version": res["version"]})
    assert read(path) == before


# --- P0-4: Strict calendar/clock time validation ---
@pytest.mark.parametrize("labels,expected_issue", [
    (["2024-15", "2024-16", "2024-17"], "invalid"),
    (["09:70", "09:85", "10:90"], "invalid"),
    (["06:00", "06:00", "07:00"], "duplicate"),
    (["12월", "11월", "10월"], "order"),
])
def test_p0_invalid_duplicate_reverse_time_labels(labels, expected_issue):
    catalog = parts.catalog()
    vals = {"unit": "건", "series": [{"label": lbl, "value": i + 1} for i, lbl in enumerate(labels)]}
    prof = inventory.profile("series", vals, "추이", catalog)
    assert prof["type"] != "time"
    assert prof["time_issue"] == expected_issue
    assert prof["suggestions"][0]["kind"] == "table"
    if expected_issue == "order":
        assert prof["time_order"] == "reverse"


def test_p0_bare_durations_not_clock_time():
    catalog = parts.catalog()
    vals = {"unit": "건", "series": [{"label": "10분", "value": 3}, {"label": "20분", "value": 5}, {"label": "30분", "value": 4}]}
    prof = inventory.profile("series", vals, "소요시간", catalog)
    assert prof["type"] != "time"
    assert prof["type"] == "categories"


# --- P0-5: Real-data binding on add & mixed-sample warning ---
def test_p0_add_real_data_binding_and_mixed_warning():
    source = read(RETAIL)
    bound, info = edit(source, "add", "main", kind="kpi", variant="inline", data_from="main")
    doc_bound = Document(bound)
    flds, vals = parts.data(doc_bound, doc_bound.parts[info["selected"]])
    assert vals["fake"] is False and vals["source"]["name"] == "UCI · D. Chen"
    assert "가짜 데이터" not in flds["asof"]
    assert not [f for f in check.static(bound) if f["rule"] == "mixed-sample"]

    mixed, _ = edit(source, "add", "main", kind="kpi", variant="basic")
    mixed_rules = [f for f in check.static(mixed) if f["rule"] == "mixed-sample"]
    assert mixed_rules and mixed_rules[0]["level"] == "확인해 보세요"


def test_p0_library_offers_existing_data_first_in_browser(page, make_server):
    srv, path = make_server(read(RETAIL), "retail_lib.html")
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect
    page.locator(".workbench-bar").get_by_role("button", name="부품").click()
    expect(page.locator(".picker-tabs button").first).to_have_text("이 시안의 데이터로 추가")
    expect(page.locator(".picker-tabs button").first).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".dataset-chip").first).to_be_visible()
    page.locator(".library-card").first.click()
    expect(page.locator(".toast")).to_contain_text("부품을 편집했어요")
    assert not [f for f in check.static(read(path)) if f["rule"] == "mixed-sample"]


# --- P1: Shared apply_plan, opt-in swap, what-if hypothesis, evidence safety, dedup ---
def test_p1_apply_plan_swaps_and_incompatibility(tmp_path):
    doc = Document(read(SAMPLE))
    model = layout.describe(doc)
    plan = [{"id": s["id"], "width": s["width"]} for s in model["slots"]]
    # Incompatible swap (single -> trend) must fail
    with pytest.raises(ValueError):
        layout.apply_plan(doc, plan, swaps=[{"id": "p2", "kind": "trend"}])
    # Compatible swap (kpi -> bullet) succeeds and preserves data
    html, swaps = layout.apply_plan(doc, plan, swaps=[{"id": "p2", "kind": "bullet"}])
    assert len(swaps) == 1 and swaps[0]["to"] == "bullet"
    after = Document(html)
    assert after.parts["p2"].attrs["data-part"] == "bullet"
    assert parts.data(after, after.parts["p2"])[1] == parts.data(doc, doc.parts["p2"])[1]


def test_p1_opt_in_part_swap_in_browser(page, server, draft):
    doc = Document(read(draft))
    node = doc.parts["p6"]
    _, values = parts.data(doc, node)
    for i, row in enumerate(values["series"]):
        row["label"] = f"구역 {i}"
    updated = doc.source[:node.start] + with_attrs(
        doc.source[node.start:node.body], {"data-values": json.dumps(values)}
    ) + doc.source[node.body:]
    atomic(draft, updated)
    before = draft.read_bytes()

    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    page.locator(".idea").filter(has_text="항목 비교").click()
    expect(page.locator(".swap-optin")).to_be_visible()
    cb = page.locator(".swap-optin input[type=checkbox]")
    expect(cb).not_to_be_checked()
    cb.check()
    expect(page.locator(".accept")).to_be_enabled()
    page.locator(".accept").click()
    expect(page.locator(".toast button")).to_be_visible()
    assert Document(read(draft)).parts["p6"].attrs["data-part"] == "bar-rank"
    page.locator(".toast button").click()
    expect(page.locator(".toast")).to_contain_text("되돌렸어요")
    assert draft.read_bytes() == before


def test_p1_whatif_hypothesis_never_persisted_on_apply(page, make_server):
    srv, path = make_server(read(RETAIL), "retail_hyp.html")
    before = read(path)
    orig_data = {k: parts.data(Document(before), n)[1] for k, n in Document(before).parts.items()}
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect

    page.locator(".idea").nth(1).click()
    page.locator(".whatif-box summary").click()
    gap_cb = page.locator(".whatif-controls input[type=checkbox]")
    gap_cb.check()
    expect(page.locator(".whatif-banner")).to_be_visible()
    expect(page.locator(".whatif-banner")).to_contain_text("가정 실험 중")
    # Reset clears banner
    page.locator(".whatif-reset").click()
    expect(page.locator(".whatif-banner")).to_be_hidden()
    # Re-apply hypothesis and commit layout -> data MUST stay untouched
    gap_cb.check()
    expect(page.locator(".whatif-banner")).to_be_visible()
    if page.locator(".accept").is_enabled():
        page.locator(".accept").click()
        expect(page.locator(".toast")).to_contain_text("가정 실험 값은 저장하지 않고")
        after_doc = Document(read(path))
        after_data = {k: parts.data(after_doc, n)[1] for k, n in after_doc.parts.items()}
        assert after_data == orig_data


def test_p1_extended_ideas_schema_rejects_unsafe_uri(tmp_path):
    ideas_path = tmp_path / "draft.ideas.json"
    atomic(ideas_path, json.dumps([
        {"name": "A", "type": "single", "first": "p2", "width": 2, "why": "요약",
         "question": "현재 가동률은?", "limit": "목표 없음",
         "evidence": {"op": "max", "label": "09시", "unit": "%"},
         "suggestedPart": {"kind": "bullet", "variant": "bullet-target"}},
        {"name": "B", "type": "alerts", "first": "p9", "width": 2, "why": "대응",
         "evidence": {"op": "javascript:alert(1)", "label": "x"}},
        {"name": "C", "type": "time", "first": "p6", "width": 4, "why": "분석",
         "question": "https://evil.example/steal"},
    ], ensure_ascii=False))
    loaded = editor.read_ideas(ideas_path)
    assert len(loaded) == 3
    assert loaded[0]["question"] == "현재 가동률은?"
    assert loaded[0]["evidence"]["op"] == "max"
    assert loaded[0]["suggestedPart"]["kind"] == "bullet"
    assert "evidence" not in loaded[1]
    assert "question" not in loaded[2]


def test_p1_metrology_dedup_and_no_double_count_missing(page, make_server):
    for sample_path in (METRO1, METRO2):
        srv, _ = make_server(read(sample_path), sample_path.parent.name + sample_path.name)
        page.set_viewport_size({"width": 1360, "height": 860})
        page.goto(srv.origin + "/?token=" + srv.token)
        expect = playwright.expect
        expect(page.locator(".idea")).to_have_count(3)
        expect(page.locator(".inventory summary")).to_contain_text("고유 결측")


# --- P2: UI decluttering, split pills, viewport sync, 390px overflow ---
@pytest.mark.parametrize("width", [1360, 768, 390])
def test_p2_split_pills_folded_terms_and_responsive(page, server, width):
    page.set_viewport_size({"width": width, "height": 860})
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    if width >= 700:
        expect(page.locator(".health-pill").first).to_contain_text("화면 검사")
        expect(page.locator(".data-pill")).to_contain_text("데이터 확인")
    page.locator('[data-part-id="p2"] h2').click()
    expect(page.locator(".term-details")).to_be_visible()
    expect(page.locator(".term-details summary")).to_contain_text("이 부품의 이름: KPI 카드")
    # Single "옆에 부품 넣기" button in panel (no duplicate "부품 창고" button in panel bottom row)
    expect(page.locator(".panel").get_by_role("button", name="옆에 부품 넣기")).to_have_count(1)
    expect(page.locator(".panel").get_by_role("button", name="부품 창고")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
