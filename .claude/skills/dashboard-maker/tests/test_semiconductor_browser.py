"""Exercise the editor on copies, never write to the sample files."""
from pathlib import Path

import pytest

import check
import parts
from htmldoc import Document, atomic, read
from test_browser import page, playwright
from test_editor import draft, server

ROOT = Path(__file__).resolve().parents[1] / "assets" / "semiconductor"


def dataset(source):
    doc = Document(source)
    return {k: parts.data(doc, node)[1] for k, node in doc.parts.items()
            if node.attrs["data-part"] != "header"}


@pytest.mark.parametrize("case", ["equipment", "yield", "metrology"])
@pytest.mark.parametrize("number", [1, 2, 3])
def test_fab_editor(page, draft, server, case, number):
    sample = ROOT / case / f"{number}.html"
    source = read(sample)
    atomic(draft, source)
    initial = draft.read_bytes()
    values = dataset(source)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(server.origin + "/?token=" + server.token)
    cards = page.locator(".idea")
    playwright.expect(cards).to_have_count(3)
    playwright.expect(page.locator(".idea-heading")).to_contain_text("데이터 기반")
    layouts = set()
    changes = []
    for i in range(3):
        with page.expect_response(lambda r: r.url.endswith("/api/layout-preview")) as preview:
            cards.nth(i).click()
        assert preview.value.ok
        result = preview.value.json()["html"]
        assert dataset(result) == values and draft.read_bytes() == initial
        plan = preview.value.request.post_data_json["plan"]
        layouts.add(tuple((item["id"], item["width"]) for item in plan))
        if result != source:
            changes.append(i)
        page.locator(".studio-top > button").click()
    assert len(layouts) == 3 and changes
    cards.nth(changes[0]).click()
    page.locator(".studio-foot .accept").click()
    playwright.expect(page.locator(".toast button")).to_be_visible()
    assert read(draft) != source and dataset(read(draft)) == values
    page.locator(".toast button").click()
    playwright.expect(page.locator(".toast")).to_contain_text("되돌렸어요")
    page.wait_for_load_state("networkidle")
    assert draft.read_bytes() == initial and not errors


def test_closed_grid_does_not_overlap_following_cards():
    findings, skipped = check.inspect(ROOT / "yield" / "2.html")
    if skipped:
        pytest.skip(skipped)
    assert not findings, findings



def test_external_metrology_screen(tmp_path):
    import screen

    path = tmp_path / "기존 계측 시스템.html"
    atomic(path, '<!doctype html><meta charset="utf-8"><main>'
           '<section><h2>CD</h2><table><thead><tr><th>시각</th><th>CD (nm)</th></tr></thead>'
           '<tbody><tr><td>06:00</td><td>50.1 nm</td></tr><tr><td>07:00</td><td>—</td></tr>'
           '<tr><td>08:00</td><td>50.3 nm</td></tr></tbody></table></section>'
           '<section><h2>혼합 단위</h2><table><tr><td>06:00</td><td>50 nm</td></tr>'
           '<tr><td>07:00</td><td>0.051 µm</td></tr></table></section>'
           '<article><h2>현재값</h2><output>51.2 nm</output></article></main>')
    initial = path.read_bytes()
    tab = screen.launch(path, headless=True, out=tmp_path)
    try:
        tab.set_default_timeout(5000)
        tab.locator(".inventory summary").click()
        trend, mixed, latest = tab._dashboard_inventory
        assert (trend["type"], trend["unit"], trend["missing"]) == ("time", "nm", 1)
        assert [s["kind"] for s in mixed["suggestions"]] == ["table"]
        assert (latest["type"], latest["unit"]) == ("single", "nm")
    finally:
        tab.context.close()
        tab._dashboard_playwright.stop()
    assert path.read_bytes() == initial


@pytest.mark.parametrize("width", [390, 768, 1360])
def test_fab_gallery(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto((ROOT / "index.html").as_uri())
    for index, case in enumerate(("equipment", "yield", "metrology")):
        page.locator("nav button").nth(index).click()
        for i in range(3):
            page.locator("#questions button").nth(i).click()
            target = f"{case}/{i+1}.html"
            playwright.expect(page.locator("#open")).to_have_attribute("href", target)
            frame = page.frames[-1]
            frame.wait_for_url("**/" + target)
            playwright.expect(frame.locator("[data-part-id]")).to_have_count(6)
            for view in (page, frame):
                assert view.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
