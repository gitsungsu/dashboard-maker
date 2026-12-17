import os
import re
from itertools import product
from pathlib import Path

import pytest

import parts
from test_browser import page
from test_editor import draft, server

playwright = pytest.importorskip("playwright.sync_api")

CHECK_LAYOUT = r"""() => {
  const failures = [];
  const roots = [...document.querySelectorAll("[data-part-id]")];
  const ids = roots.map(node => node.dataset.partId);
  if (new Set(ids).size !== ids.length) failures.push("duplicate part id");
  if (document.documentElement.scrollWidth > innerWidth) failures.push("page overflow");
  for (const node of roots) {
    const bounds = node.getBoundingClientRect();
    if (node.scrollWidth > node.clientWidth + 1) failures.push(node.dataset.partId + " part overflow");
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    for (let text = walker.nextNode(); text; text = walker.nextNode()) {
      const parent = text.parentElement;
      if (!text.data.trim() || parent.closest("svg,.dm-scroll,select") ||
          !parent.getClientRects().length) continue;
      const range = document.createRange();
      range.selectNodeContents(text);
      for (const rect of range.getClientRects()) {
        if (rect.left < bounds.left - 1 || rect.right > bounds.right + 1) {
          failures.push(node.dataset.partId + " clipped: " + text.data);
        }
      }
    }
    for (const svg of node.querySelectorAll("svg")) {
      if (svg.getAttribute("role") !== "img" || !svg.getAttribute("aria-label"))
        failures.push(node.dataset.partId + " inaccessible graph");
      const view = svg.viewBox.baseVal;
      const labels = [...svg.querySelectorAll("text")].map(label => label.getBBox());
      for (let i = 0; i < labels.length; i++) {
        const a = labels[i];
        if (a.x < view.x - .5 || a.x + a.width > view.x + view.width + .5 ||
            a.y < view.y - .5 || a.y + a.height > view.y + view.height + .5)
          failures.push(node.dataset.partId + " clipped SVG text");
        for (const b of labels.slice(i + 1)) {
          if (a.x < b.x + b.width && b.x < a.x + a.width &&
              a.y < b.y + b.height && b.y < a.y + a.height)
            failures.push(node.dataset.partId + " overlapping SVG labels");
        }
      }
    }
  }
  return failures;
}"""


@pytest.mark.parametrize("width,theme", tuple(product((1360, 390), ("light", "dark"))))
def test_full_gallery_at_both_widths(page, tmp_path, width, theme):
    gallery = tmp_path / "전체 부품.html"
    parts.gallery(gallery)
    page.set_viewport_size({"width": width, "height": 900})
    page.emulate_media(color_scheme=theme)
    page.goto(gallery.as_uri())
    assert page.locator("[data-part-id]").count() == sum(len(kind["variants"]) for kind in parts.catalog().values())
    assert page.evaluate("document.documentElement.style.colorScheme") == theme
    assert page.evaluate(CHECK_LAYOUT) == []
    if folder := os.environ.get("DM_GALLERY_PHOTOS"):
        page.screenshot(path=Path(folder) / f"{width}-{theme}.png", full_page=True)
    page.locator("#theme").click()
    assert page.evaluate("document.documentElement.style.colorScheme") != theme
    assert page.evaluate(CHECK_LAYOUT) == []


def test_editor_search_and_cross_kind_swap(page, server):
    page.goto(server.origin + "/?token=" + server.token)
    card = page.locator('[data-part-id="p2"]')
    card.locator("h2").click()
    playwright.expect(page.get_by_text("이 부품의 이름: KPI 카드", exact=False)).to_be_visible()
    panel = page.locator(".panel")
    choose = panel.get_by_label("바꿀 부품 종류", exact=True)
    choose.select_option("bullet")
    panel.get_by_role("button", name="목표선 막대", exact=True).click()
    playwright.expect(card).to_have_attribute("data-part", "bullet")
    playwright.expect(card).to_have_attribute("data-name", "KPI 카드 · 가동률")
    panel.get_by_role("button", name="옆에 부품 넣기").click()
    query = panel.get_by_label("부품이나 쓰임새 검색")
    query.fill("그래프 보기")
    suggestion = panel.get_by_role("button", name=re.compile("^비슷한 것"))
    playwright.expect(suggestion.first).to_be_visible()
    query.fill("파이 차트처럼 비중 나누기")
    match = panel.get_by_role("button", name="도넛 / 파이 · 번호로 읽는 도넛")
    playwright.expect(match.locator("iframe")).to_have_count(1)
    match.click()
    playwright.expect(page.locator('[data-part="donut"]')).to_have_count(1)



def test_mobile_extreme_values_use_internal_space(page, tmp_path):
    from test_parts_library import CATALOG, VARIANTS, INJECTION, measurements
    from htmldoc import atomic, read

    datasets = ([1e308, None, -1e308], [3], [0, 0, 0], list(range(40)))
    variants = [
        parts.render(kind, variant, part_id=f"stress-{i}-{j}", name=INJECTION, slot="테스트",
                     values=measurements(CATALOG[kind]["shape"], raw), fields={"title": INJECTION})
        for i, (kind, variant) in enumerate(VARIANTS) for j, raw in enumerate(datasets)
    ]
    file = tmp_path / "stress.html"
    atomic(file, '<!doctype html><html lang="ko"><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1">'
           '<style>' + read(parts.ASSETS / "parts.css") + '</style>'
           '<body class="dm-gallery"><main>' + "".join(variants) + '</main>')
    page.set_viewport_size({"width": 390, "height": 900})
    page.goto(file.as_uri())
    assert page.evaluate(CHECK_LAYOUT) == []

    scroll = page.locator(".dm-scroll:visible").first
    scroll.locator("table").evaluate("table => table.style.minWidth = '720px'")
    assert scroll.evaluate("node => node.scrollWidth > node.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth") == 390
