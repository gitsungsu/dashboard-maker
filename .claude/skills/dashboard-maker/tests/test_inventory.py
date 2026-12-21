import json

import pytest

import inventory
import parts
import screen
from htmldoc import Document, atomic, read
from test_browser import page, playwright
from test_editor import SAMPLE, draft, server


@pytest.fixture(scope="module")
def catalog():
    return parts.catalog()


@pytest.mark.parametrize("shape,data,category,first", [
    ("single", {"value": 0, "unit": "%"}, "single", "kpi"),
    ("single", {"value": 0, "target": 20}, "target", "progress"),
    ("single", {"value": -3, "target": 0}, "target", "bullet"),
    ("single", {"value": None, "target": 10}, "empty", None),
    ("series", {"series": [None, None]}, "empty", None),
    ("series", {"series": [{"label": "가", "value": -1}, {"label": "나", "value": 0}]},
     "categories", "bar-rank"),
    ("matrix", {"matrix": [[1, 2], [None, 4]]}, "matrix", "heatmap"),
    ("points", {"points": [{"x": 2, "y": 4}]}, "points", "scatter"),
    ("events", {"events": [{"start": 0, "end": 1}]}, "events", "state-timeline"),
    ("rows", {"rows": [{"segments": {"가": 1}}]}, "segments", "stacked-bar"),
])
def test_evidence_over_title(catalog, shape, data, category, first):
    profile = inventory.profile(shape, data, "시간별 추세", catalog)
    assert profile["type"] == category
    assert next((entry["kind"] for entry in profile["suggestions"]), None) == first


def test_sample_and_compatibility(catalog):
    doc = Document(read(SAMPLE))
    result = inventory.inventory(doc)
    assert len(result) == 12 and result["p6"]["axis"] == ["06시", "09시"]
    assert result["p6"]["missing"] == 1 and result["p6"]["count"] == 6
    assert result["p15"]["target"] == 20
    assert all(item["sample"] for item in result.values())
    for key, item in result.items():
        node = doc.parts[key]
        _, data = parts.data(doc, node)
        for candidate in item["suggestions"]:
            assert not parts.incompatibility(catalog[item["current"]], catalog[candidate["kind"]], data)


def test_changed_axis_invalidates_old_idea(page, server, draft):
    atomic(draft.with_suffix(".ideas.json"), read(SAMPLE.with_suffix(".ideas.json")))
    doc = Document(read(draft))
    node = doc.parts["p6"]
    fields, values = parts.data(doc, node)
    for i, row in enumerate(values["series"]):
        row["label"] = f"구역 {i}"
    from htmldoc import with_attrs
    atomic(draft, doc.source[:node.start] + with_attrs(doc.source[node.start:node.body],
           {"data-values": json.dumps(values)}) + doc.source[node.body:])
    page.goto(server.origin + "/?token=" + server.token)
    expect = playwright.expect
    expect(page.locator(".idea-heading")).to_contain_text("데이터 기반")
    expect(page.locator(".idea-list")).not_to_contain_text("가동률이 변한 시간대")
    page.locator(".inventory summary").click()
    row = page.locator(".reading").filter(has_text=fields["title"])
    expect(row).to_contain_text("가로 막대 그래프")
    row.click()
    page.get_by_role("button", name="가로 막대 그래프 미리보기").click()
    expect(page.locator('select[aria-label="바꿀 부품 종류"]')).to_have_value("bar-rank")
    expect(page.frame_locator(".variant-frame").last.locator("body")).to_contain_text("구역 0")
    assert Document(read(draft)).parts["p6"].attrs["data-part"] == "trend"


def test_foreign_table_and_privacy(tmp_path):
    path = tmp_path / "요약.html"
    atomic(path, '<!doctype html><meta charset="utf-8"><main><section><h2>방문 수</h2>'
           '<table id="visits"><thead><tr><th>날짜</th><th>방문(명)</th></tr></thead>'
           '<tbody><tr><td>2025-10-01</td><td>1,250</td></tr>'
           '<tr><td>2025-10-02</td><td>—</td></tr>'
           '<tr><td>2025-10-03</td><td>0</td></tr></tbody></table></section>'
           '<article><h2>전환율</h2><strong>12%</strong><input value="숨김 정보"></article>'
           '<article><h2>추이</h2><canvas></canvas></article></main>')
    tab = screen.launch(path, headless=True, out=tmp_path)
    try:
        tab.set_default_timeout(5000)
        tab.locator(".inventory summary").click()
        result = tab._dashboard_inventory
        assert [item["type"] for item in result] == ["time", "single", "unknown"]
        assert result[0]["missing"] == 1 and result[0]["unit"] == "명"
        assert result[0]["columns"] == ["날짜", "방문(명)"]
        assert "숨김 정보" not in str(result)
        tab.locator(".reading").filter(has_text="방문 수").click()
        tab.get_by_role("button", name="추세 그래프 메모 초안").click()
        assert "추세 그래프" in tab.get_by_label("요청 내용").input_value()
    finally:
        tab.context.close()
        tab._dashboard_playwright.stop()


@pytest.mark.parametrize("folder", sorted((SAMPLE.parents[1] / "examples").glob("*/plan.json")),
                         ids=lambda path: path.parent.name)
def test_public_examples(folder):
    import check
    import drafts
    import spec
    plan = drafts.validate(json.loads(read(folder)))
    for number, design in enumerate(plan["drafts"], 1):
        path = folder.parent / f"{number}.html"
        source = read(path)
        assert source == drafts.draft_page(plan, design)
        assert not check.static(source)
        assert "가짜 데이터" not in source
        result = inventory.inventory(Document(source))
        assert all(p["source"] and p["suggestions"] and not p["sample"] for p in result.values())
        report = spec.collect(path, source)
        assert plan["data"]["main"]["source"]["url"] in spec.markdown(report)
        assert spec.signature(spec.rebuild(report)) == spec.signature(source)


def test_bundled_design_skills_and_examples_index():
    root = SAMPLE.parents[2]
    design = root / "references" / "design"
    expected_design = {
        "impeccable": ("SKILL.md", "LICENSE", "NOTICE.md"),
        "hallmark": ("SKILL.md", "LICENSE"),
        "unslop": ("SKILL.md", "LICENSE"),
    }
    for name, files in expected_design.items():
        for filename in files:
            assert (design / name / filename).is_file(), f"Missing {name}/{filename}"
    index_path = root / "assets" / "examples" / "index.html"
    assert index_path.is_file()
    html = read(index_path)
    assert "공개 데이터 8종 · 시안 24개" in html
    for topic in ("retail", "bikes", "jobs", "power", "weather", "korea", "climate", "penguins"):
        assert f'"{topic}"' in html

