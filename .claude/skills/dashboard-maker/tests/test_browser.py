
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_editor import draft, server
import editor
import screen
from htmldoc import Document, atomic, read

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def page():
    with playwright.sync_playwright() as runner:
        browser = runner.chromium.launch()
        tab = browser.new_page()
        tab.set_default_timeout(7000)
        yield tab
        browser.close()


def test_draft_browser(page, server, draft):
    content = read(draft).replace("</body>", '<button id="native" onclick="this.textContent=\'작동\'">원래 버튼</button></body>')
    atomic(draft, content)
    page.goto(server.origin + "/?token=" + server.token)
    card = page.locator('[data-part-id="p2"]')
    card.hover()
    playwright.expect(page.locator(".tag")).to_contain_text("KPI 카드 · 가동률 · 윗줄 1번째")
    card.click()
    playwright.expect(page.locator(".panel h2")).to_have_text("KPI 카드 · 가동률")
    page.get_by_role("button", name="작은 추세 그래프", exact=True).click()
    playwright.expect(page.get_by_text("작은 카드에 그래프를 넣으면", exact=False)).to_be_visible()
    with page.expect_response(lambda reply: reply.url.endswith("/api/swap")):
        page.get_by_role("button", name="대안으로 바꾸기").click()
    playwright.expect(page.locator(".toast")).to_have_text("이미 같은 내용이에요.")
    playwright.expect(card).to_have_attribute("data-variant", "basic")
    page.get_by_role("button", name="작은 추세 그래프", exact=True).click()
    page.get_by_role("button", name="그래도 넣기").click()
    playwright.expect(card).to_have_attribute("data-variant", "spark")
    playwright.expect(card).to_have_attribute("data-user-choice", "true")
    field = page.get_by_label("제목", exact=True)
    field.fill("<script>alert(1)</script>")
    field.press("Tab")
    playwright.expect(card.locator('[data-field="title"]')).to_have_text("<script>alert(1)</script>")
    page.get_by_label("요청 내용").fill("상의가 필요해요.")
    page.get_by_role("button", name="이 부품에 메모 남기기").click()
    playwright.expect(page.locator(".pin")).to_have_text("1")
    page.keyboard.press("Escape")
    page.locator("body").press("Control+z")
    playwright.expect(card.locator('[data-field="title"]')).to_have_text("가동률")
    page.reload()
    playwright.expect(card).to_have_attribute("data-variant", "spark")
    playwright.expect(card).to_have_attribute("data-user-choice", "true")
    playwright.expect(page.locator(".pin")).to_have_text("1")
    import notes
    assert notes.main(["done", "n1", "--at", str(draft)]) == 0
    playwright.expect(page.locator(".pin")).to_have_count(0)
    page.locator("#native").click()
    assert page.locator("#native").inner_text() == "원래 버튼"
    page.get_by_role("button", name="에디터 끄기").click()
    page.locator("#native").click()
    assert page.locator("#native").inner_text() == "작동"
    page.wait_for_timeout(1000)
    page.set_viewport_size({"width": 390, "height": 780})
    page.get_by_role("button", name="에디터 켜기").click()
    page.locator('[data-part-id="p3"]').click()
    playwright.expect(page.locator(".panel h2")).to_contain_text("운영 중")
    assert page.evaluate("document.documentElement.scrollWidth") == 390
    assert page.locator(".panel").bounding_box()["width"] <= 390


def test_browser_external_reload_retains_selection(page, server, draft):
    page.goto(server.origin + "/?token=" + server.token)
    card = page.locator('[data-part-id="p2"]')
    card.click()
    playwright.expect(page.locator(".panel h2")).to_have_text("KPI 카드 · 가동률")
    atomic(draft, read(draft).replace("가동률</h2>", "가동 비율</h2>", 1))
    playwright.expect(card.locator("h2")).to_have_text("가동 비율")
    playwright.expect(page.locator(".toast")).to_contain_text("편집기 밖에서 바뀌었어요")
    playwright.expect(page.locator(".panel h2")).to_have_text("KPI 카드 · 가동률")


@pytest.mark.parametrize("fake_fiber", [False, True])
def test_other_screen(tmp_path, fake_fiber):
    file = tmp_path / "다른 화면.html"
    atomic(file, '<!doctype html><meta charset="utf-8"><body>'
           '<main><section class="card" data-testid="alarms"><h2>최근 알람</h2>'
           '<input type="password" value="비밀번호는저장금지"><p>온도를 확인하세요.</p>'
           '</section></main></body>'
           + ("""<script>
               function AlarmPanel() {}
               document.querySelector('.card')['__reactFiber$fake'] = {
                 type:AlarmPanel,_debugSource:{fileName:'src/AlarmPanel.jsx',lineNumber:12}
               };
               </script>""" if fake_fiber else ""))
    before = file.read_bytes()
    instance = None
    target = file
    if fake_fiber:
        handler = functools.partial(SimpleHTTPRequestHandler, directory=tmp_path)
        instance = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        worker = threading.Thread(target=instance.serve_forever, daemon=True)
        worker.start()
        from urllib.parse import quote
        target = f"http://127.0.0.1:{instance.server_port}/{quote(file.name)}"
    page = None
    try:
        out = tmp_path / "저장"
        page = screen.launch(target, source=tmp_path, out=out, headless=True)
        page.set_default_timeout(8000)
        page.locator(".card h2").hover()
        playwright.expect(page.locator(".tag")).to_contain_text("최근 알람")
        page.locator(".card h2").click()
        playwright.expect(page.locator(".panel h2")).to_contain_text("최근 알람")
        value = page.get_by_label("보이는 글자")
        value.fill("알림 미리보기")
        value.press("Tab")
        playwright.expect(page.locator("dashboard-maker-preview")).to_contain_text("알림 미리보기")
        page.get_by_role("button", name="저장한 미리보기 다시 보기").wait_for()
        page.reload()
        page.get_by_role("button", name="메모·미리보기 보기").click()
        page.get_by_role("button", name="저장한 미리보기 다시 보기").click()
        playwright.expect(page.locator("dashboard-maker-preview")).to_contain_text("알림 미리보기")
        page.locator("dashboard-maker-preview .dm-part").click()
        page.get_by_label("요청 내용").fill("이 제목을 바꿔 주세요.")
        page.get_by_role("button", name="이 부품에 메모 남기기").click()
        playwright.expect(page.locator(".pin")).to_have_text("1")
        [note] = editor.notes_at(out / ".dashboard-maker")
        assert note["testid"] == "alarms"
        assert "비밀번호는저장금지" not in str(note)
        assert note["preview"]["text"] == "알림 미리보기"
        assert note["react"] == {
            "chain": ["AlarmPanel"] if fake_fiber else [],
            "definition": None,
            "call_site": {"file": "src/AlarmPanel.jsx", "line": 12, "column": None, "approximate": False}
            if fake_fiber else None,
            "debug": "available" if fake_fiber else "none",
        }
        assert all(Path(pic).read_bytes().startswith(b"\x89PNG") for pic in note["screenshots"].values())
        page.reload()
        page.get_by_role("button", name="메모·미리보기 보기").click()
        page.get_by_role("button", name="저장한 미리보기 다시 보기").click()
        playwright.expect(page.locator("dashboard-maker-preview")).to_contain_text("알림 미리보기")
        page.locator("dashboard-maker-preview .dm-part").click()
        page.get_by_role("button", name="바꿔 볼 모양 고르기").click()
        page.get_by_label("부품 종류").select_option("kpi")
        page.get_by_role("button", name="기본 숫자", exact=True).click()
        playwright.expect(page.locator("dashboard-maker-preview [data-part='kpi']")).to_be_visible()
        page.get_by_role("button", name="에디터 끄기").click()
        playwright.expect(page.locator(".card h2")).to_be_visible()
        assert file.read_bytes() == before
    finally:
        if page:
            page.context.close()
            page._dashboard_playwright.stop()
        if instance:
            instance.shutdown()
            instance.server_close()
            worker.join()


def test_project_encyclopedia_read_only(tmp_path):
    source = Path(__file__).resolve().parents[4] / "대시보드 요소 도감.html"
    if not source.is_file():
        pytest.skip("프로젝트의 요소 도감 파일이 없어요.")
    before = source.read_bytes()
    page = screen.launch(source, out=tmp_path, headless=True)
    page.set_default_timeout(8000)
    try:
        item = page.locator("#t-layout h3")
        item.click()
        playwright.expect(page.locator(".panel h2")).to_contain_text("레이아웃")
        page.get_by_label("요청 내용").fill("레이아웃 설명을 확인해 주세요.")
        page.get_by_role("button", name="이 부품에 메모 남기기").click()
        playwright.expect(page.locator(".panel .notes")).to_contain_text("레이아웃 설명을 확인해 주세요.")
        [note] = editor.notes_at(tmp_path / ".dashboard-maker")
        assert note["element_id"] == "t-layout"
        assert source.read_bytes() == before
    finally:
        page.context.close()
        page._dashboard_playwright.stop()


def test_nested_remove_confirmation(page, server, draft):
    source = read(draft)
    outer = Document(source).parts["p2"]
    children = ('<div data-part-id="inner" data-name="안쪽">'
                '<span data-part-id="deep" data-name="더 안쪽"></span></div>')
    atomic(draft, source[:outer.close] + children + source[outer.close:])
    before = draft.read_bytes()
    page.goto(server.origin + "/?token=" + server.token)
    card = page.locator('[data-part-id="p2"]')
    card.locator("h2").click()
    panel = page.locator(".panel")
    panel.get_by_role("button", name="빼기", exact=True).click()
    warning = panel.get_by_text("안에 든 부품 2개도 같이 빠져요: 안쪽, 더 안쪽")
    playwright.expect(warning).to_be_visible()
    panel.get_by_role("button", name="취소", exact=True).click()
    playwright.expect(warning).to_have_count(0)
    assert draft.read_bytes() == before
    panel.get_by_role("button", name="빼기", exact=True).click()
    panel.get_by_text("안에 든 부품 2개도 같이 빠져요", exact=False).locator("..").get_by_role(
        "button", name="빼기", exact=True).click()
    playwright.expect(page.locator('[data-part-id="p2"],[data-part-id="inner"],[data-part-id="deep"]')).to_have_count(0)


@pytest.mark.parametrize("width,scheme", [(1360, "light"), (1360, "dark"), (390, "light"), (390, "dark")])
def test_panel_layout(page, server, draft, width, scheme):
    page.set_viewport_size({"width": width, "height": 900})
    page.emulate_media(color_scheme=scheme)
    before = draft.read_bytes()
    page.goto(server.origin + "/?token=" + server.token)
    panel = page.locator(".panel")
    playwright.expect(panel).to_be_hidden()
    toggle = page.locator(".toggle")
    toggle.click()
    main = page.locator("main")
    unedited = main.bounding_box()
    toggle.click()
    card = page.locator('[data-part-id="p5"]')
    card.locator("h2").click()
    playwright.expect(panel.locator("h2")).to_contain_text("이상")
    if width == 1360:
        box = card.bounding_box()
        panel_x = panel.bounding_box()["x"]
        assert box["x"] + box["width"] <= panel_x
        tag = page.locator(".tag").bounding_box()
        assert tag["x"] + tag["width"] <= panel_x
        assert main.bounding_box()["width"] < unedited["width"]
    else:
        assert page.evaluate("document.documentElement.scrollWidth") == width
        last = page.locator('[data-part-id="p11"]')
        page.keyboard.press("Escape")
        last.locator("h2").click()
        playwright.expect(panel.locator("h2")).to_contain_text("확인 완료")
        box = last.bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] < panel.bounding_box()["y"]
        page.mouse.move(width - 15, 890)
        playwright.expect(page.locator(".tag")).to_contain_text("확인 완료")
        page.keyboard.press("Escape")
        card.locator("h2").click()
    toggle.click()
    assert main.bounding_box()["width"] == unedited["width"]
    assert main.bounding_box()["x"] == unedited["x"]
    assert draft.read_bytes() == before



@pytest.mark.parametrize("check", ["theme", "thumbnail", "table"])
def test_panel_visual_details(page, server, check):
    page.emulate_media(color_scheme="dark")
    page.goto(server.origin + "/?token=" + server.token)
    card = page.locator('[data-part-id="p2"]')
    card.locator("h2").click()
    panel = page.locator(".panel")
    if check == "theme":
        assert panel.evaluate("node => getComputedStyle(node).wordBreak") == "keep-all"
        assert panel.evaluate("node => getComputedStyle(node).backgroundColor") == "rgb(32, 40, 44)"
    elif check == "thumbnail":
        frame = page.frame_locator(".variant-frame").first
        assert frame.locator(".dm-meta").evaluate(
            "node => node.getBoundingClientRect().bottom <= innerHeight")
    else:
        table = page.locator('[data-part-id="p8"] table')
        for cell in (table.locator("thead th").last, table.locator("td").first):
            assert cell.evaluate("node => getComputedStyle(node).textAlign") == "right"

@pytest.mark.parametrize("check", ["side", "toast", "mobile-fixed"])
def test_any_screen_fixed_part(tmp_path, check):
    file = tmp_path / "fixed.html"
    atomic(file, '<!doctype html><meta charset="utf-8"><section style="position:fixed;'
           'left:12px;bottom:36px"><h2 style="margin:0">고정 부품</h2></section>')
    page = screen.launch(file, out=tmp_path, headless=True)
    try:
        page.set_default_timeout(7000)
        page.set_viewport_size({"width": 390 if check == "mobile-fixed" else 1360, "height": 900})
        card = page.locator("section").first
        card.click()
        panel = page.locator(".panel")
        if check == "side":
            panel.get_by_role("button", name="패널을 왼쪽으로").click()
            assert panel.bounding_box()["x"] < 20
            panel.get_by_role("button", name="패널을 오른쪽으로").click()
            assert panel.bounding_box()["x"] > 900
            page.keyboard.press("Escape")
            card.evaluate("node => { node.style.left = 'auto'; node.style.right = '12px'; }")
            card.click()
            assert panel.bounding_box()["x"] < 20
        elif check == "mobile-fixed":
            sheet = panel.bounding_box()
            part = card.bounding_box()
            assert sheet["y"] + sheet["height"] <= part["y"]
            playwright.expect(page.locator(".tag")).to_contain_text("고정 부품")
        else:
            page.get_by_label("요청 내용").fill("확인해 주세요.")
            page.get_by_role("button", name="이 부품에 메모 남기기").click()
            toast = page.locator(".toast")
            playwright.expect(toast).to_have_text("메모를 남겼어요.")
            a, b = toast.bounding_box(), page.locator(".tag").bounding_box()
            assert (a["x"] + a["width"] <= b["x"] or b["x"] + b["width"] <= a["x"] or
                    a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"])
    finally:
        page.context.close()
        page._dashboard_playwright.stop()
