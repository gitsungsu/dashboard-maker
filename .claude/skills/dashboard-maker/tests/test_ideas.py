import json

import pytest

import editor
import layout
import screen
from htmldoc import Document, atomic, digest, read
from test_browser import page, playwright
from test_editor import SAMPLE, draft, server


def test_layout_scope_and_history(tmp_path):
    before = ('<main data-columns="4">\r\n'
              '<article data-part-id="a" style="color: red; grid-column: span 1">'
              '<p data-part-id="inner">값</p></article><!--유지-->'
              '<article data-part-id="b" data-user-choice="true">장비</article>'
              '<div data-part-id="h" data-part="section-title">표</div>'
              '<table data-part-id="c"></table></main>')
    path = tmp_path / "시안.html"
    atomic(path, before)
    instance = editor.Editor(path)
    plan = [{"id": "b", "width": 2}, {"id": "a", "width": 2}, {"id": "c", "width": 4}]
    data = {"version": digest(before), "plan": plan}
    preview = instance.api("layout-preview", data)["html"]
    assert read(path) == before and not instance.api("state", {})["undo"]
    assert list(Document(preview).parts) == ["b", "a", "inner", "h", "c"]
    assert 'data-user-choice="true"' in preview and 'color: red' in preview
    assert '<p data-part-id="inner">값</p>' in preview and '<!--유지-->' in preview
    for bad in [plan[:2], [plan[0], *plan[:1], plan[2]], plan[::-1],
                [dict(plan[0], width=5), *plan[1:]], [dict(plan[0], id="inner"), *plan[1:]]]:
        with pytest.raises(ValueError):
            instance.api("layout", {**data, "plan": bad})
    assert read(path) == before
    instance.api("layout", data)
    assert read(path) == preview
    with pytest.raises(editor.ExternalChange):
        instance.api("layout", data)
    instance.api("undo", {"version": digest(preview)})
    assert read(path) == before
    instance.api("redo", {"version": digest(before)})
    assert read(path) == preview


@pytest.mark.parametrize("width", [1360, 390])
def test_mix(page, server, draft, width):
    before = draft.read_bytes()
    page.set_viewport_size({"width": width, "height": 820})
    atomic(draft.with_suffix(".ideas.json"), read(SAMPLE.with_suffix(".ideas.json")))
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    expect(page.locator(".idea")).to_have_count(3)
    expect(page.locator(".idea-heading")).to_contain_text("에이전트 추천")
    page.locator(".idea").nth(1).click()
    frame = page.frame_locator(".canvas iframe")
    expect(frame.locator('[data-part-id="p9"]')).to_be_in_viewport()
    page.locator(".choices button").filter(has_text="최근 알림").click()
    page.locator(".idea-tabs button").last.click()
    page.locator(".choices button").filter(has_text="시간별 가동률").click()
    page.locator(".idea-tabs button").first.click()
    expect(page.locator(".accept")).to_be_disabled()
    page.locator(".idea-tabs button").nth(1).click()
    expect(page.locator(".choices button[aria-pressed=true]")).to_have_count(2)
    expect(frame.locator('[data-part-id="p6"]')).to_have_attribute("data-slot", "3행 1열")
    assert draft.read_bytes() == before
    page.locator(".accept").click()
    expect(page.locator(".toast button")).to_be_visible()
    doc = Document(read(draft))
    assert layout.span(doc.parts["p6"], "column") == 4
    assert list(doc.parts).index("p9") == list(doc.parts).index("p14") + 1
    expect(page.locator(".ideas")).to_be_hidden()
    page.locator(".toast button").click()
    expect(page.locator(".toast")).to_contain_text("되돌렸어요")
    assert draft.read_bytes() == before


def test_foreign_mix_is_a_note_draft(tmp_path):
    path = tmp_path / "앱.html"
    atomic(path, '<!doctype html><meta charset="utf-8"><main><article id="n"><h2>매출</h2>'
           '<input type=text value="비밀"></article><article id="t"><h2>추이</h2></article>'
           '<article id="a"><h2>경보</h2></article></main>')
    before = path.read_bytes()
    ideas = tmp_path / "앱.ideas.json"
    atomic(ideas, json.dumps([dict(first=k, name=k + " 제안", why="비교") for k in "nat"]))
    tab = screen.launch(path, headless=True, out=tmp_path, ideas=ideas)
    try:
        tab.set_default_timeout(5000)
        tab.locator(".idea").nth(1).click()
        tab.locator(".choices button").first.click()
        tab.locator(".idea-tabs button").last.click()
        tab.locator(".accept").click()
        text = tab.get_by_label("요청 내용").input_value()
        assert text.index("경보") < text.index("추이") < text.index("매출")
        assert "비밀" not in text
        assert not editor.notes_at(tmp_path / ".dashboard-maker")
        assert path.read_bytes() == before
    finally:
        tab.context.close()
        tab._dashboard_playwright.stop()
